"""City vision video analysis pipeline."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import time
from datetime import datetime

from video.gps_utils import haversine, match_frames_to_gps, parse_gps_path
from video.video_frames import extract_frames, extract_start_time_from_filename
from video.vision_assess import assess_road
from video.video_map import (
    build_city_summary_panel,
    build_priority_actions,
    frames_to_issues_geojson,
    generate_city_narrative,
    generate_city_narrative_mock,
)


CACHE_VERSION = "city-vision-v3-targeted-10s-rate-safe"
VIDEO_EXTENSIONS = (".mp4", ".avi", ".mov")
MAX_TOTAL_SIZE = 2 * 1024 * 1024 * 1024
MAX_PER_CLIP_SIZE = 100 * 1024 * 1024
MAX_CLIP_COUNT = 100


def _get_cache_dir(video_path: str) -> str:
    """Get cache directory for a video dataset."""
    if os.path.isdir(video_path):
        basename = os.path.basename(video_path)
        parent = os.path.dirname(video_path) if basename in ("clips", "clips_compressed") else video_path
    else:
        parent = os.path.dirname(video_path)
    return os.path.join(parent, "cache")


def _get_cache_path(video_path: str, gpx_path: str, frame_selector: object) -> str:
    """Cache key includes pipeline version, paths, and frame interval."""
    cache_dir = _get_cache_dir(video_path)
    key = f"{CACHE_VERSION}:{video_path}:{gpx_path}:{frame_selector}"
    h = hashlib.md5(key.encode()).hexdigest()[:12]
    return os.path.join(cache_dir, f"city_pipeline_{h}.json")


def _strip_base64_for_cache(result: dict) -> dict:
    """Remove large frame image data while keeping popup thumbnails in GeoJSON."""
    cached = copy.deepcopy(result)
    if "frames" in cached:
        for frame in cached["frames"]:
            frame["image_base64"] = "[cached]"
    return cached


def _select_frames_by_distance(matched_frames: list[dict], interval_meters: int = 25) -> list[dict]:
    """Select frames spaced by GPS distance."""
    geo_frames = [f for f in matched_frames if f.get("lat") is not None and f.get("lon") is not None]
    if not geo_frames:
        return matched_frames

    selected = [geo_frames[0]]
    cumulative = 0.0
    for i in range(1, len(geo_frames)):
        prev = geo_frames[i - 1]
        curr = geo_frames[i]
        cumulative += haversine(prev["lat"], prev["lon"], curr["lat"], curr["lon"])
        if cumulative >= interval_meters:
            selected.append(curr)
            cumulative = 0.0

    if selected[-1] is not geo_frames[-1]:
        selected.append(geo_frames[-1])
    return selected


def _validate_video_input(video_path: str, skip_size_guards: bool) -> tuple[dict | None, dict]:
    """Validate input videos and return error plus metadata."""
    is_dir = os.path.isdir(video_path)
    meta = {"is_dir": is_dir, "n_clips": 1, "size_mb": 0.0}

    if is_dir:
        video_files = sorted(f for f in os.listdir(video_path) if f.lower().endswith(VIDEO_EXTENSIONS))
        meta["n_clips"] = len(video_files)
        total_size = sum(os.path.getsize(os.path.join(video_path, f)) for f in video_files)
        meta["size_mb"] = total_size / (1024 ** 2)

        if not video_files:
            return {"error": True, "message": f"Belirtilen klasörde görüntü kaydı bulunamadı: {video_path}"}, meta
        if not skip_size_guards and len(video_files) > MAX_CLIP_COUNT:
            return {"error": True, "message": f"Görüntü kaydı sayısı çok yüksek ({len(video_files)}). En fazla {MAX_CLIP_COUNT} kayıt desteklenir."}, meta
        if not skip_size_guards and total_size > MAX_TOTAL_SIZE:
            return {"error": True, "message": "Toplam görüntü boyutu çok yüksek. Lütfen kayıtları sıkıştırınız."}, meta
        if not skip_size_guards:
            for vf in video_files:
                fsize = os.path.getsize(os.path.join(video_path, vf))
                if fsize > MAX_PER_CLIP_SIZE:
                    return {"error": True, "message": f"'{vf}' kaydı 100MB üzerinde. Lütfen önce sıkıştırınız."}, meta
    else:
        if not os.path.isfile(video_path):
            return {"error": True, "message": f"Görüntü dosyası bulunamadı: {video_path}"}, meta
        total_size = os.path.getsize(video_path)
        meta["size_mb"] = total_size / (1024 ** 2)
        if not skip_size_guards and total_size > MAX_TOTAL_SIZE:
            return {"error": True, "message": "Görüntü dosyası çok büyük. Lütfen önce sıkıştırınız."}, meta

    return None, meta


def _match_all_frames(frames: list[dict], trackpoints: list[dict], video_start_time: str | None) -> list[dict]:
    """Match GPS for single or multi-clip frame lists."""
    if video_start_time is None and frames:
        auto_time = extract_start_time_from_filename(frames[0].get("clip_filename", ""))
        if auto_time:
            video_start_time = auto_time
            print(f"  Auto-detected start time from filename: {video_start_time}")

    clips: dict[str, list[dict]] = {}
    for frame in frames:
        clips.setdefault(frame.get("clip_filename", ""), []).append(frame)

    if len(clips) <= 1:
        return match_frames_to_gps(frames, trackpoints, video_start_time=video_start_time)

    for clip_filename, clip_frames in clips.items():
        clip_start = clip_frames[0].get("video_start_time") or video_start_time
        original_ts = [f["timestamp_sec"] for f in clip_frames]
        base_ts = clip_frames[0]["timestamp_sec"]
        for frame in clip_frames:
            frame["timestamp_sec"] -= base_ts
        match_frames_to_gps(clip_frames, trackpoints, video_start_time=clip_start)
        for frame, original in zip(clip_frames, original_ts):
            frame["timestamp_sec"] = original
    return frames


def _route_distance_km(trackpoints: list[dict]) -> float:
    total_m = 0.0
    for i in range(1, len(trackpoints)):
        total_m += haversine(
            trackpoints[i - 1]["lat"], trackpoints[i - 1]["lon"],
            trackpoints[i]["lat"], trackpoints[i]["lon"],
        )
    return total_m / 1000


def run_pipeline(
    video_path: str,
    gpx_path: str,
    video_start_time: str = None,
    frame_interval: int = 5,
    max_frames: int = 20,
    frame_interval_meters: int = None,
    use_mock: bool = False,
    api_key: str = None,
    progress_callback=None,
    skip_size_guards: bool = False,
    use_cache: bool = True,
) -> dict:
    """Run municipal video + GPS analysis and return city issue intelligence."""

    def progress(stage: int, message: str) -> None:
        if progress_callback:
            progress_callback(stage, message)
        print(message)

    t0 = time.time()
    frame_selector = f"{frame_interval_meters}m" if frame_interval_meters is not None else f"{frame_interval}s:{max_frames}"

    if use_cache:
        try:
            cache_path = _get_cache_path(video_path, gpx_path, frame_selector)
            if os.path.exists(cache_path):
                progress(1, "Kayıtlı saha tespit sonuçları yükleniyor...")
                with open(cache_path, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                if cached.get("cache_version") == CACHE_VERSION and "issues_geojson" in cached:
                    return cached
        except Exception as exc:
            print(f"  Cache read failed, running pipeline: {exc}")

    validation_error, input_meta = _validate_video_input(video_path, skip_size_guards)
    if validation_error:
        return validation_error

    try:
        print("\n[Muğla Akıllı Göz Saha Tespit Analiz Hattı]")
        print("-" * 40)
        progress(1, f"Saha verisi doğrulanıyor... ({input_meta['n_clips']} kayıt, {input_meta['size_mb']:.0f}MB)")

        progress(2, "Araç kamerası görüntüsünden analiz kareleri çıkarılıyor...")
        frames = extract_frames(video_path, interval_seconds=frame_interval)
        if not frames:
            return {"error": True, "message": "Görüntü kaydından analiz karesi çıkarılamadı."}
        clip_count = len(set(f.get("clip_filename", "") for f in frames))
        print(f"  -> Extracted {len(frames)} frames from {clip_count} clip(s)")

        progress(3, "Konum verisi okunuyor ve görüntü kareleriyle eşleştiriliyor...")
        trackpoints = parse_gps_path(gpx_path)
        if not trackpoints:
            return {"error": True, "message": "Belirtilen konum verisinde GPS noktası bulunamadı."}
        total_dist_km = _route_distance_km(trackpoints)
        frames = _match_all_frames(frames, trackpoints, video_start_time)
        geo_count = sum(1 for f in frames if f.get("lat") is not None and f.get("lon") is not None)
        print(f"  -> {geo_count} frames geo-tagged across {total_dist_km:.2f} km")

        if frame_interval_meters is not None:
            frames_for_vision = _select_frames_by_distance(frames, interval_meters=frame_interval_meters)
            vision_max = None
        else:
            frames_for_vision = frames
            vision_max = max_frames

        for frame in frames_for_vision:
            frame.setdefault("source_vehicle", "Belediye Aracı")

        progress(4, f"Saha tespitleri sınıflandırılıyor... ({len(frames_for_vision)} görüntü karesi)")
        result = assess_road(
            frames_for_vision,
            anthropic_client=None,
            max_frames=vision_max,
            use_mock=use_mock,
            delay=1.0,
        )
        assessed_frames = result["frames"]
        summary = result["summary"]

        progress(5, "Konumsal tespit katmanları oluşturuluyor...")
        issues_geojson = frames_to_issues_geojson(assessed_frames)
        panel_data = build_city_summary_panel(summary, issues_geojson, total_distance_km=total_dist_km)
        priority_actions = build_priority_actions(issues_geojson)
        narrative = (
            generate_city_narrative_mock(summary, issues_geojson)
            if use_mock else generate_city_narrative(summary, issues_geojson)
        )

        output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output")
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, "city_issues.geojson"), "w", encoding="utf-8") as f:
            json.dump(issues_geojson, f, indent=2)
        with open(os.path.join(output_dir, "city_summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        with open(os.path.join(output_dir, "city_narrative.md"), "w", encoding="utf-8") as f:
            f.write(narrative)

        elapsed = time.time() - t0
        dataset_name = os.path.basename(
            os.path.dirname(video_path)
            if os.path.basename(video_path) in ("clips", "clips_compressed")
            else video_path
        )
        video_label = f"{clip_count} clips" if os.path.isdir(video_path) else os.path.basename(video_path)
        gps_label = os.path.basename(gpx_path)

        result_dict = {
            "cache_version": CACHE_VERSION,
            "frames": assessed_frames,
            "summary": summary,
            "issues_geojson": issues_geojson,
            "geojson": issues_geojson,
            "panel_data": panel_data,
            "priority_actions": priority_actions,
            "narrative": narrative,
            "metadata": {
                "dataset_name": dataset_name,
                "video_file": video_label,
                "gps_file": gps_label,
                "gpx_file": gps_label,
                "total_clips": clip_count,
                "total_frames_extracted": len(frames),
                "frames_sent_to_vision": len(assessed_frames),
                "frame_interval_seconds": frame_interval,
                "frame_interval_meters": frame_interval_meters,
                "total_distance_km": round(total_dist_km, 2),
                "issues_count": len(issues_geojson.get("features", [])),
                "processing_time_seconds": round(elapsed, 1),
                "model_used": "mock" if use_mock else os.environ.get("OPENROUTER_MODEL", "gemini-2.0-flash"),
                "gps_trackpoints": len(trackpoints),
                "timestamp": datetime.now().isoformat(),
            },
        }

        progress(6, f"Tamamlandı - {result_dict['metadata']['issues_count']} saha tespiti oluşturuldu")

        if use_cache:
            try:
                cache_dir = _get_cache_dir(video_path)
                os.makedirs(cache_dir, exist_ok=True)
                cache_path = _get_cache_path(video_path, gpx_path, frame_selector)
                with open(cache_path, "w", encoding="utf-8") as f:
                    json.dump(_strip_base64_for_cache(result_dict), f)
            except Exception as exc:
                print(f"  Warning: Could not save cache: {exc}")

        return result_dict

    except (MemoryError, OverflowError) as exc:
        return {
            "error": True,
            "message": f"İşlem sırasında bellek hatası oluştu: {exc}. Görüntüleri sıkıştırmayı veya kayıt sayısını azaltmayı deneyiniz.",
        }
    except Exception as exc:
        return {"error": True, "message": f"Saha tespit analiz hatası: {exc}"}


if __name__ == "__main__":
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    video_dir = os.path.join(base, "data", "videos")
    print(f"Video root: {video_dir}")
