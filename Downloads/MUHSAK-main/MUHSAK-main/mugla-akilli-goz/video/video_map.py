"""GeoJSON and narrative helpers for municipal field detections."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any

from config.parameters import CITY_ISSUE_CATEGORIES, SEVERITY_LEVELS


def frames_to_issues_geojson(assessed_frames: list[dict]) -> dict:
    """Convert assessed frames into point GeoJSON issue features."""
    features = []
    issue_index = 0

    for frame in assessed_frames:
        lat = frame.get("lat")
        lon = frame.get("lon")
        if lat is None or lon is None:
            continue

        assessment = frame.get("assessment", {})
        for issue in assessment.get("issues", []):
            category = issue.get("category", "safety_hazard")
            severity = issue.get("severity", "medium")
            category_meta = CITY_ISSUE_CATEGORIES.get(category, {})
            severity_meta = SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["medium"])

            feature = {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [lon, lat],
                },
                "properties": {
                    "issue_id": f"issue-{issue_index:05d}",
                    "category": category,
                    "category_label": category_meta.get("label", category.replace("_", " ").title()),
                    "issue_type": issue.get("issue_type", "visible_issue"),
                    "severity": severity,
                    "severity_label": severity_meta["label"],
                    "severity_weight": severity_meta["weight"],
                    "confidence": issue.get("confidence", 0.0),
                    "description": issue.get("description", ""),
                    "recommended_action": issue.get("recommended_action", ""),
                    "frame_index": frame.get("frame_index"),
                    "timestamp_sec": frame.get("timestamp_sec"),
                    "clip_filename": frame.get("clip_filename", ""),
                    "source_vehicle": frame.get("source_vehicle", "Belediye Aracı"),
                    "scene_context": assessment.get("scene_context", {}),
                    "frame_summary": assessment.get("frame_summary", ""),
                    "representative_image": frame.get("image_base64", ""),
                    "status": "new",
                    "detected_at": datetime.now().isoformat(),
                },
            }
            features.append(feature)
            issue_index += 1

    return {"type": "FeatureCollection", "features": features}


def build_city_summary_panel(summary: dict, issues_geojson: dict, total_distance_km: float = 0.0) -> dict:
    """Build dashboard metrics from pipeline summary and issue features."""
    features = issues_geojson.get("features", [])
    severity_counts = Counter()
    category_counts = Counter()

    for feature in features:
        props = feature.get("properties", {})
        severity_counts[props.get("severity", "medium")] += 1
        category_counts[props.get("category", "unknown")] += 1

    total_issues = len(features)
    high_priority = severity_counts.get("critical", 0) + severity_counts.get("high", 0)

    return {
        "total_issues": total_issues,
        "high_priority_issues": high_priority,
        "frames_assessed": summary.get("total_frames_assessed", 0),
        "distance_km": round(total_distance_km, 2),
        "category_counts": dict(category_counts),
        "severity_counts": dict(severity_counts),
        "dominant_category": category_counts.most_common(1)[0][0] if category_counts else "none",
    }


def build_priority_actions(issues_geojson: dict, limit: int = 10) -> list[dict[str, Any]]:
    """Return top issues sorted by severity and confidence."""
    features = issues_geojson.get("features", [])
    sorted_features = sorted(
        features,
        key=lambda feat: (
            feat.get("properties", {}).get("severity_weight", 0),
            feat.get("properties", {}).get("confidence", 0.0),
        ),
        reverse=True,
    )

    actions = []
    for feature in sorted_features[:limit]:
        props = feature.get("properties", {})
        lon, lat = feature.get("geometry", {}).get("coordinates", [None, None])[:2]
        actions.append({
            "issue_id": props.get("issue_id"),
            "category": props.get("category"),
            "category_label": props.get("category_label"),
            "issue_type": props.get("issue_type"),
            "severity": props.get("severity"),
            "confidence": props.get("confidence"),
            "description": props.get("description"),
            "recommended_action": props.get("recommended_action"),
            "lat": lat,
            "lon": lon,
        })
    return actions


def generate_city_narrative(summary: dict, issues_geojson: dict) -> str:
    """Generate a concise deterministic municipal summary."""
    panel = build_city_summary_panel(summary, issues_geojson)
    total = panel["total_issues"]
    if total == 0:
        return "İncelenen görüntü kayıtlarında işlem gerektiren kentsel altyapı tespiti bulunmamıştır."

    dominant = panel["dominant_category"]
    dominant_label = CITY_ISSUE_CATEGORIES.get(dominant, {}).get(
        "label", dominant.replace("_", " ").title()
    )
    high_priority = panel["high_priority_issues"]
    return (
        f"Saha taramasında {total} adet işlem gerektiren tespit belirlenmiştir. "
        f"Bunların {high_priority} adedi yüksek öncelikli olarak sınıflandırılmıştır. "
        f"Yoğunlaşan kategori {dominant_label} olup saha ekiplerinin öncelikli incelemeyi "
        f"bu başlık altındaki kayıtlardan başlatması önerilir."
    )


def generate_city_narrative_mock(summary: dict, issues_geojson: dict) -> str:
    """Compatibility wrapper for mock mode."""
    return generate_city_narrative(summary, issues_geojson)


# Backward-compatible names used by older code paths.
def frames_to_condition_geojson(
    assessed_frames: list[dict],
    trackpoints: list[dict] = None,
    video_start_time: str = None,
    all_frames: list[dict] = None,
) -> dict:
    return frames_to_issues_geojson(assessed_frames)


def frames_to_geojson(assessed_frames: list[dict]) -> dict:
    return frames_to_issues_geojson(assessed_frames)


def build_condition_summary_panel(summary: dict, total_distance_km: float = 0.0) -> dict:
    return {
        "total_issues": summary.get("total_issues", 0),
        "high_priority_issues": summary.get("high_priority_issues", 0),
        "frames_assessed": summary.get("total_frames_assessed", 0),
        "distance_km": round(total_distance_km, 2),
        "category_counts": summary.get("category_counts", {}),
        "severity_counts": summary.get("severity_counts", {}),
    }


def generate_condition_narrative(summary: dict, anthropic_client=None) -> str:
    issues = {"type": "FeatureCollection", "features": []}
    return generate_city_narrative(summary, issues)


def generate_condition_narrative_mock(summary: dict) -> str:
    issues = {"type": "FeatureCollection", "features": []}
    return generate_city_narrative(summary, issues)


def build_popup_html(frame: dict) -> str:
    """Small HTML helper retained for report compatibility."""
    assessment = frame.get("assessment", {})
    return assessment.get("frame_summary", "Saha gözlem karesi")
