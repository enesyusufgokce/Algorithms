"""TARA video dataset scanner — discovers valid dashcam datasets in data/videos/."""

import os
from typing import Any


def scan_datasets(base_dir: str = "data/videos") -> list[dict[str, Any]]:
    if not os.path.isdir(base_dir):
        return []

    datasets: list[dict[str, Any]] = []
    video_extensions = (".mp4", ".avi", ".mov")
    gps_extensions = (".gpx", ".geojson", ".json")

    for entry in sorted(os.listdir(base_dir)):
        dataset_dir = os.path.join(base_dir, entry)
        if not os.path.isdir(dataset_dir):
            continue

        clips_dir = None
        for candidate in ("clips", "clips_compressed"):
            path = os.path.join(dataset_dir, candidate)
            if os.path.isdir(path):
                clips_dir = path
                break

        clip_files = []
        if clips_dir:
            clip_files = [f for f in os.listdir(clips_dir) if f.lower().endswith(video_extensions)]

        gpx_path = None
        gps_files = sorted(f for f in os.listdir(dataset_dir) if f.lower().endswith(gps_extensions))
        if gps_files:
            gpx_path = os.path.join(dataset_dir, gps_files[0])
        else:
            for subdir_name in ("gpx", "gps"):
                gps_subdir = os.path.join(dataset_dir, subdir_name)
                if os.path.isdir(gps_subdir):
                    gps_files = sorted(f for f in os.listdir(gps_subdir) if f.lower().endswith(gps_extensions))
                    if gps_files:
                        gpx_path = os.path.join(gps_subdir, gps_files[0])
                        break

        cache_dir = os.path.join(dataset_dir, "cache")
        has_cache = os.path.isdir(cache_dir) and any(f.endswith(".json") for f in os.listdir(cache_dir))

        if not clips_dir or not clip_files or not gpx_path:
            if has_cache:
                clips_dir = dataset_dir
                gpx_path = "mock.gpx"
            else:
                continue

        total_size_mb = 0
        if clip_files and clips_dir != dataset_dir:
            total_size_mb = sum(os.path.getsize(os.path.join(clips_dir, f)) for f in clip_files) / (1024 * 1024)

        label = entry.replace("_", " ").replace("-", " ").title()
        if clip_files:
            label += f" ({len(clip_files)} clips, {total_size_mb:.0f}MB)"
        else:
            label += " (Cached Report Only)"

        datasets.append({
            "label": label,
            "value": entry,
            "clips_dir": clips_dir,
            "gpx_path": gpx_path,
            "clip_count": len(clip_files),
            "total_size_mb": round(total_size_mb, 1),
            "has_cache": has_cache,
        })

    return datasets
