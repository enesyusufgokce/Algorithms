"""Muğla Akıllı Göz: belediye saha tespit ve izleme paneli."""

from __future__ import annotations

import base64
import csv
import io
import json
import os
from typing import Any

from dotenv import load_dotenv

import dash
from dash import Input, Output, State, callback, ctx, dcc, html, no_update
import dash_bootstrap_components as dbc
import dash_leaflet as dl

from config.parameters import (
    CITY_ISSUE_CATEGORIES,
    DEFAULT_CITY_VEHICLE_TYPES,
    MUGLA_DISTRICTS,
    SEVERITY_LEVELS,
    city_issue_type_label,
)
from output.charts import create_category_chart, create_district_chart, create_severity_chart, create_top_issue_chart
from output.maps import (
    assign_district,
    base_map_children,
    build_issue_layer,
    build_issue_legend,
    calculate_geojson_bounds,
    MUGLA_BOUNDS,
)
from output.report import generate_city_report_markdown, generate_city_report_pdf
from video.datasets import scan_datasets
from database import (
    database_dataset_id,
    is_database_dataset_value,
    list_analysis_vehicles,
    list_field_datasets,
    load_field_dataset,
    save_analysis_result,
)


load_dotenv()

GOOGLE_FONTS_URL = (
    "https://fonts.googleapis.com/css2?"
    "family=Source+Sans+3:wght@400;600;700&"
    "family=DM+Mono:wght@400;500&"
    "family=Libre+Franklin:wght@600;700&"
    "display=swap"
)

app = dash.Dash(
    __name__,
    external_stylesheets=[dbc.themes.FLATLY, GOOGLE_FONTS_URL],
    suppress_callback_exceptions=True,
    title="Muğla Akıllı Göz — Saha Tespit ve İzleme Sistemi",
)
server = app.server
server.config["MAX_CONTENT_LENGTH"] = 3 * 1024 * 1024 * 1024

_FILE_DATASETS = scan_datasets()
_DATABASE_DATASETS = list_field_datasets()
_ANALYSIS_VEHICLES = list_analysis_vehicles()
_FALLBACK_ANALYSIS_VEHICLES = [
    {"label": "Otobüs 12 - Belediye Otobüsü", "value": "otobus-12", "vehicle_type": "Belediye Otobüsü"},
    {"label": "Saha 03 - Saha Denetim Aracı", "value": "saha-03", "vehicle_type": "Saha Denetim Aracı"},
    {"label": "Fen 02 - Fen İşleri Hizmet Aracı", "value": "fen-02", "vehicle_type": "Fen İşleri Hizmet Aracı"},
]
_ANALYSIS_VEHICLE_OPTIONS = _ANALYSIS_VEHICLES or _FALLBACK_ANALYSIS_VEHICLES
_ANALYSIS_VEHICLE_TYPES = {vehicle["value"]: vehicle.get("vehicle_type", "Belediye Aracı") for vehicle in _ANALYSIS_VEHICLE_OPTIONS}
_DEFAULT_ANALYSIS_VEHICLE_ID = _ANALYSIS_VEHICLE_OPTIONS[0]["value"]
SAMPLE_MENTESE_DATASET_VALUE = "__sample_mentese_risk__"
SAMPLE_YATAGAN_DATASET_VALUE = "__sample_yatagan_risk__"
SAMPLE_DATASET_VALUE = SAMPLE_MENTESE_DATASET_VALUE
_SAMPLE_DATASETS = [
    {
        "label": "Menteşe Merkez | 14-16 Mayıs 2026 | Çok Araçlı Belediye Saha Gözlem Kaydı",
        "value": SAMPLE_MENTESE_DATASET_VALUE,
        "clips_dir": "",
        "gpx_path": "",
        "clip_count": 0,
        "total_size_mb": 0,
        "has_cache": True,
    },
    {
        "label": "Yatağan | 15-16 Mayıs 2026 | Çok Araçlı Belediye Saha Gözlem Kaydı",
        "value": SAMPLE_YATAGAN_DATASET_VALUE,
        "clips_dir": "",
        "gpx_path": "",
        "clip_count": 0,
        "total_size_mb": 0,
        "has_cache": True,
    },
]
_SAMPLE_DATASET_VALUES = {dataset["value"] for dataset in _SAMPLE_DATASETS}
_SAMPLE_DATASET_BY_VALUE = {dataset["value"]: dataset for dataset in _SAMPLE_DATASETS}
_DATASETS = _SAMPLE_DATASETS + _DATABASE_DATASETS + _FILE_DATASETS
_DATASETS_BY_VALUE = {d["value"]: d for d in _DATASETS}

_SAMPLE_DATASET_METADATA = {
    SAMPLE_MENTESE_DATASET_VALUE: {
        "collection_period": "14.05.2026 07:10 - 16.05.2026 10:00",
        "institutional_scope": "Menteşe merkez belediye hizmet güzergahlarında çok araçlı saha gözlem kaydı",
    },
    SAMPLE_YATAGAN_DATASET_VALUE: {
        "collection_period": "15.05.2026 06:45 - 16.05.2026 09:05",
        "institutional_scope": "Yatağan belediye hizmet güzergahlarında çok araçlı saha gözlem kaydı",
    },
}


def _upload_dir() -> str:
    """Return the local folder used for browser-uploaded videos."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmp", "uploads")
    os.makedirs(path, exist_ok=True)
    return path


def _safe_upload_filename(filename: str | None) -> str:
    base = os.path.basename(filename or "uploaded_video.mp4")
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in base)
    return safe or "uploaded_video.mp4"


def _save_uploaded_video(contents: str | None, filename: str | None) -> dict[str, Any] | None:
    if not contents:
        return None
    try:
        header, encoded = contents.split(",", 1)
        if "base64" not in header:
            return {"error": "Video yükleme formatı okunamadı."}
        safe_name = _safe_upload_filename(filename)
        path = os.path.join(_upload_dir(), safe_name)
        with open(path, "wb") as f:
            f.write(base64.b64decode(encoded))
        size_mb = os.path.getsize(path) / (1024 * 1024)
        return {"path": path, "filename": safe_name, "size_mb": round(size_mb, 1)}
    except Exception as exc:
        return {"error": f"Video kaydedilemedi: {exc}"}


def _selected_video_path(video_path: str | None, uploaded_video: dict | None) -> str | None:
    uploaded_path = (uploaded_video or {}).get("path")
    if uploaded_path:
        return uploaded_path
    if video_path:
        return video_path.strip()
    return None


def _create_synthetic_gps_path() -> str:
    """Create a temporary reference route around Menteşe center until GeoJSON upload is added."""
    import json as _json
    import tempfile as _tempfile

    mentese_center = MUGLA_DISTRICTS["mentese"]["center"]
    base_lat, base_lon = mentese_center[0], mentese_center[1]
    synthetic_coords = []
    for i in range(50):
        offset_lat = (i * 0.0003) - 0.0075
        offset_lon = (i * 0.0002) - 0.005
        synthetic_coords.append([base_lon + offset_lon, base_lat + offset_lat])
    synthetic_geojson = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {"source": "reference-route"},
            "geometry": {"type": "LineString", "coordinates": synthetic_coords},
        }],
    }
    fd, path = _tempfile.mkstemp(prefix="synthetic_gps_", suffix=".geojson")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        _json.dump(synthetic_geojson, f)
    return path


def _has_vision_api_key() -> bool:
    return bool(os.environ.get("OPENROUTER_API_KEY") or os.environ.get("GEMINI_API_KEY"))


def _vision_provider_label() -> str:
    if os.environ.get("OPENROUTER_API_KEY"):
        return "OpenRouter"
    if os.environ.get("GEMINI_API_KEY"):
        return "Gemini"
    return "AI API"


def _format_api_error(api_error: str) -> str:
    if "free-models-per-day" in api_error or "Rate limit exceeded" in api_error:
        return (
            "Analiz servisi şu anda yoğun görünüyor. Lütfen kısa süre sonra tekrar deneyin."
        )
    try:
        _, payload = api_error.split(": ", 1)
        data = json.loads(payload)
        provider_message = data.get("error", {}).get("message")
        if provider_message:
            return "Analiz servisi yanıt vermedi. Lütfen kısa süre sonra tekrar deneyin."
    except Exception:
        pass
    return "Analiz servisi yanıt vermedi. Lütfen kısa süre sonra tekrar deneyin."



def _metric_card(title: str, value: str, tone: str = "primary") -> html.Div:
    colors = {"primary": "#2d5f4a", "info": "#3a5a80", "warning": "#9a6b2f", "danger": "#a83a2f"}
    return html.Div([
        html.Div(title, style={"fontSize": "0.75rem", "color": "#6f6a60", "fontWeight": "600"}),
        html.Div(value, style={"fontSize": "1.45rem", "fontWeight": "700", "color": colors.get(tone, colors["primary"])}),
    ], style={"background": "white", "border": "1px solid #e5e0d8", "borderRadius": "8px", "padding": "12px 14px"})


def _empty_state(message: str) -> html.Div:
    return html.Div(message, style={"padding": "14px", "border": "1px dashed #d8d2c8", "borderRadius": "8px", "color": "#6f6a60", "background": "#faf8f3"})


def _selected_dataset_values(value: str | list[str] | None) -> list[str]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _apply_observation_metadata(props: dict, observations: list[dict]) -> None:
    """Attach vehicle/pass vote summaries to an issue property dict."""
    yes_votes = sum(1 for obs in observations if obs.get("detected", True))
    no_votes = sum(1 for obs in observations if not obs.get("detected", True))
    pass_count = len(observations)
    unique_vehicles = {obs.get("vehicle_id") for obs in observations if obs.get("vehicle_id")}
    vehicle_types = sorted({obs.get("vehicle_type") for obs in observations if obs.get("vehicle_type")})

    props["observations"] = observations
    props["vote_yes_count"] = yes_votes
    props["vote_no_count"] = no_votes
    props["pass_count"] = pass_count
    props["unique_vehicle_count"] = len(unique_vehicles)
    props["vehicle_types"] = vehicle_types
    props["source_vehicle"] = ", ".join(vehicle_types) if vehicle_types else props.get("source_vehicle", "Bilinmiyor")
    props["vote_summary"] = f"{yes_votes} var / {no_votes} yok ({pass_count} geçiş, {len(unique_vehicles)} araç)"
    if pass_count:
        props["confidence"] = round(yes_votes / pass_count, 2)


def _feature_vehicle_types(feature: dict) -> set[str]:
    props = feature.get("properties", {})
    if props.get("vehicle_types"):
        return set(props["vehicle_types"])
    observations = props.get("observations") or []
    types = {obs.get("vehicle_type") for obs in observations if obs.get("vehicle_type")}
    if types:
        return types
    source_vehicle = props.get("source_vehicle")
    return {source_vehicle} if source_vehicle else set()


def _prepare_loaded_dataset(data: dict | None) -> dict | None:
    """Normalize DB or pipeline data before feeding it into dashboard filters."""
    if not data:
        return None
    for feature in (data.get("issues_geojson") or data.get("geojson") or {}).get("features", []):
        props = feature.setdefault("properties", {})
        props["issue_type_label"] = props.get("issue_type_label") or city_issue_type_label(props.get("issue_type"))
        severity = props.get("severity", "medium")
        props["severity_label"] = props.get("severity_label") or SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["medium"])["label"]
        observations = props.get("observations") or []
        if observations:
            _apply_observation_metadata(props, observations)
    return data


def _filter_observations(
    observations: list[dict],
    vehicle_types: list[str] | None = None,
    vehicle_ids: list[str] | None = None,
    detection_filter: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    start_hour: int | None = None,
    end_hour: int | None = None,
) -> list[dict]:
    selected_vehicle_types = set(DEFAULT_CITY_VEHICLE_TYPES if vehicle_types is None else vehicle_types)
    selected_vehicle_ids = set(vehicle_ids or [])
    filtered = []
    for observation in observations:
        vehicle_type = observation.get("vehicle_type")
        vehicle_id = observation.get("vehicle_id")
        observed_at = observation.get("observed_at", "")
        observed_date = observed_at[:10]
        observed_hour = int(observed_at[11:13]) if len(observed_at) >= 13 and observed_at[11:13].isdigit() else None
        if selected_vehicle_types and vehicle_type not in selected_vehicle_types:
            continue
        if selected_vehicle_ids and vehicle_id not in selected_vehicle_ids:
            continue
        if detection_filter == "detected" and not observation.get("detected", True):
            continue
        if detection_filter == "not_detected" and observation.get("detected", True):
            continue
        if start_date and observed_date and observed_date < start_date:
            continue
        if end_date and observed_date and observed_date > end_date:
            continue
        if start_hour is not None and observed_hour is not None and observed_hour < start_hour:
            continue
        if end_hour is not None and observed_hour is not None and observed_hour > end_hour:
            continue
        filtered.append(observation)
    return filtered


def _sample_city_data(dataset_value: str = SAMPLE_MENTESE_DATASET_VALUE) -> dict:
    """Seed the dashboard with a realistic saved field survey dataset."""
    samples = [
        {
            "issue_id": "sample-001",
            "category": "road_surface",
            "issue_type": "pothole",
            "severity": "critical",
            "confidence": 0.92,
            "lon": 28.3636,
            "lat": 37.2153,
            "description": "Menteşe merkezde taşıt yolunda belirgin çukur oluşumu görülmektedir.",
            "recommended_action": "Acil asfalt yama ekibi yönlendiriniz.",
            "location_label": "Menteşe Merkez",
            "observations": [
                {"vehicle_id": "temizlik-01", "vehicle_type": "Temizlik Aracı", "pass_id": "2026-05-14-0710", "observed_at": "2026-05-14T07:10:00", "detected": True},
                {"vehicle_id": "otobus-12", "vehicle_type": "Belediye Otobüsü", "pass_id": "2026-05-14-0740", "observed_at": "2026-05-14T07:40:00", "detected": True},
                {"vehicle_id": "saha-03", "vehicle_type": "Saha Denetim Aracı", "pass_id": "2026-05-14-0815", "observed_at": "2026-05-14T08:15:00", "detected": True},
                {"vehicle_id": "saha-03", "vehicle_type": "Saha Denetim Aracı", "pass_id": "2026-05-15-0830", "observed_at": "2026-05-15T08:30:00", "detected": True},
                {"vehicle_id": "zabita-07", "vehicle_type": "Zabıta / Denetim Aracı", "pass_id": "2026-05-15-0910", "observed_at": "2026-05-15T09:10:00", "detected": False},
            ],
        },
        {
            "issue_id": "sample-002",
            "category": "road_marking",
            "issue_type": "faded_lane_marking",
            "severity": "high",
            "confidence": 0.87,
            "lon": 28.3698,
            "lat": 37.2112,
            "description": "Şerit çizgileri ve yaya geçidi görünürlüğü zayıflamış durumda.",
            "recommended_action": "Yol çizgilerini yenileme programına alınız.",
            "location_label": "Uğur Mumcu Bulvarı",
            "observations": [
                {"vehicle_id": "otobus-12", "vehicle_type": "Belediye Otobüsü", "pass_id": "2026-05-14-0720", "observed_at": "2026-05-14T07:20:00", "detected": True},
                {"vehicle_id": "otobus-12", "vehicle_type": "Belediye Otobüsü", "pass_id": "2026-05-15-0735", "observed_at": "2026-05-15T07:35:00", "detected": True},
                {"vehicle_id": "fen-02", "vehicle_type": "Fen İşleri Hizmet Aracı", "pass_id": "2026-05-15-1015", "observed_at": "2026-05-15T10:15:00", "detected": True},
                {"vehicle_id": "saha-03", "vehicle_type": "Saha Denetim Aracı", "pass_id": "2026-05-16-0840", "observed_at": "2026-05-16T08:40:00", "detected": False},
            ],
        },
        {
            "issue_id": "sample-003",
            "category": "traffic_sign",
            "issue_type": "damaged_sign",
            "severity": "medium",
            "confidence": 0.81,
            "lon": 28.3569,
            "lat": 37.2204,
            "description": "Trafik levhasında eğilme ve görünürlük kaybı tespit edildi.",
            "recommended_action": "Levha bakım ve yenileme kaydı açınız.",
            "location_label": "Emirbeyazıt",
            "observations": [
                {"vehicle_id": "zabita-07", "vehicle_type": "Zabıta / Denetim Aracı", "pass_id": "2026-05-14-0930", "observed_at": "2026-05-14T09:30:00", "detected": True},
                {"vehicle_id": "saha-03", "vehicle_type": "Saha Denetim Aracı", "pass_id": "2026-05-15-0945", "observed_at": "2026-05-15T09:45:00", "detected": True},
                {"vehicle_id": "temizlik-01", "vehicle_type": "Temizlik Aracı", "pass_id": "2026-05-16-0715", "observed_at": "2026-05-16T07:15:00", "detected": False},
            ],
        },
        {
            "issue_id": "sample-004",
            "category": "street_lighting",
            "issue_type": "dark_segment",
            "severity": "medium",
            "confidence": 0.78,
            "lon": 28.3774,
            "lat": 37.2078,
            "description": "Akşam saatlerinde yetersiz aydınlatma riski olan yol kesimi.",
            "recommended_action": "Aydınlatma armatürü kontrolü planlayınız.",
            "location_label": "Kötekli Bağlantısı",
            "observations": [
                {"vehicle_id": "otobus-12", "vehicle_type": "Belediye Otobüsü", "pass_id": "2026-05-14-2110", "observed_at": "2026-05-14T21:10:00", "detected": True},
                {"vehicle_id": "otobus-12", "vehicle_type": "Belediye Otobüsü", "pass_id": "2026-05-15-2125", "observed_at": "2026-05-15T21:25:00", "detected": True},
                {"vehicle_id": "zabita-07", "vehicle_type": "Zabıta / Denetim Aracı", "pass_id": "2026-05-15-2200", "observed_at": "2026-05-15T22:00:00", "detected": True},
            ],
        },
        {
            "issue_id": "sample-005",
            "category": "sidewalk_accessibility",
            "issue_type": "blocked_sidewalk",
            "severity": "low",
            "confidence": 0.74,
            "lon": 28.3508,
            "lat": 37.2091,
            "description": "Kaldırım üzerinde erişilebilirliği azaltan engel gözlemlendi.",
            "recommended_action": "Saha ekibi ile kaldırım engelini kaldırınız.",
            "location_label": "Eski Garaj Çevresi",
            "observations": [
                {"vehicle_id": "saha-03", "vehicle_type": "Saha Denetim Aracı", "pass_id": "2026-05-16-0830", "observed_at": "2026-05-16T08:30:00", "detected": True},
                {"vehicle_id": "fen-02", "vehicle_type": "Fen İşleri Hizmet Aracı", "pass_id": "2026-05-16-1000", "observed_at": "2026-05-16T10:00:00", "detected": False},
            ],
        },
        {
            "issue_id": "sample-006",
            "category": "road_surface",
            "issue_type": "surface_cracking",
            "severity": "high",
            "confidence": 0.89,
            "lon": 28.1396,
            "lat": 37.3408,
            "description": "Yatağan ilçe merkezinde yol yüzeyinde çatlak ve lokal oturma gözlemlendi.",
            "recommended_action": "Fen işleri ekiplerince kaplama onarım programına alınmalıdır.",
            "location_label": "Yatağan Merkez",
            "observations": [
                {"vehicle_id": "yatagan-otobus-04", "vehicle_type": "Belediye Otobüsü", "pass_id": "2026-05-15-0730", "observed_at": "2026-05-15T07:30:00", "detected": True},
                {"vehicle_id": "yatagan-fen-01", "vehicle_type": "Fen İşleri Hizmet Aracı", "pass_id": "2026-05-15-1045", "observed_at": "2026-05-15T10:45:00", "detected": True},
                {"vehicle_id": "yatagan-saha-02", "vehicle_type": "Saha Denetim Aracı", "pass_id": "2026-05-16-0835", "observed_at": "2026-05-16T08:35:00", "detected": True},
            ],
        },
        {
            "issue_id": "sample-007",
            "category": "public_transport",
            "issue_type": "damaged_stop",
            "severity": "medium",
            "confidence": 0.82,
            "lon": 28.1442,
            "lat": 37.3379,
            "description": "Durak alanında oturma elemanı ve bekleme bölgesi bakım ihtiyacı tespit edildi.",
            "recommended_action": "Toplu ulaşım durağı için bakım ve güvenlik kontrol kaydı açılmalıdır.",
            "location_label": "Yatağan Otogar Çevresi",
            "observations": [
                {"vehicle_id": "yatagan-otobus-04", "vehicle_type": "Belediye Otobüsü", "pass_id": "2026-05-15-0810", "observed_at": "2026-05-15T08:10:00", "detected": True},
                {"vehicle_id": "yatagan-otobus-09", "vehicle_type": "Belediye Otobüsü", "pass_id": "2026-05-15-1740", "observed_at": "2026-05-15T17:40:00", "detected": True},
                {"vehicle_id": "zabita-07", "vehicle_type": "Zabıta / Denetim Aracı", "pass_id": "2026-05-16-0920", "observed_at": "2026-05-16T09:20:00", "detected": False},
            ],
        },
        {
            "issue_id": "sample-008",
            "category": "drainage_environment",
            "issue_type": "blocked_drain",
            "severity": "critical",
            "confidence": 0.91,
            "lon": 28.1327,
            "lat": 37.3451,
            "description": "Yağışta su birikimi riski oluşturabilecek mazgal tıkanıklığı gözlemlendi.",
            "recommended_action": "Acil drenaj temizliği ve yağmur suyu hattı kontrolü yapılmalıdır.",
            "location_label": "Yatağan Sanayi Bağlantısı",
            "observations": [
                {"vehicle_id": "yatagan-temizlik-03", "vehicle_type": "Temizlik Aracı", "pass_id": "2026-05-15-0645", "observed_at": "2026-05-15T06:45:00", "detected": True},
                {"vehicle_id": "yatagan-fen-01", "vehicle_type": "Fen İşleri Hizmet Aracı", "pass_id": "2026-05-15-1115", "observed_at": "2026-05-15T11:15:00", "detected": True},
                {"vehicle_id": "yatagan-temizlik-03", "vehicle_type": "Temizlik Aracı", "pass_id": "2026-05-16-0705", "observed_at": "2026-05-16T07:05:00", "detected": True},
                {"vehicle_id": "yatagan-saha-02", "vehicle_type": "Saha Denetim Aracı", "pass_id": "2026-05-16-0905", "observed_at": "2026-05-16T09:05:00", "detected": True},
            ],
        },
    ]
    if dataset_value == SAMPLE_MENTESE_DATASET_VALUE:
        samples = samples[:5]
    elif dataset_value == SAMPLE_YATAGAN_DATASET_VALUE:
        samples = samples[5:]

    dataset_meta = _SAMPLE_DATASET_METADATA.get(dataset_value, _SAMPLE_DATASET_METADATA[SAMPLE_MENTESE_DATASET_VALUE])
    dataset = _SAMPLE_DATASET_BY_VALUE.get(dataset_value, _SAMPLE_DATASET_BY_VALUE[SAMPLE_MENTESE_DATASET_VALUE])

    features = []
    priority_actions = []
    for item in samples:
        category_meta = CITY_ISSUE_CATEGORIES[item["category"]]
        severity_meta = SEVERITY_LEVELS[item["severity"]]
        district, district_label = assign_district(item["lat"], item["lon"])
        props = {
            "issue_id": item["issue_id"],
            "category": item["category"],
            "category_label": category_meta["label"],
            "issue_type": item["issue_type"],
            "issue_type_label": city_issue_type_label(item["issue_type"]),
            "severity": item["severity"],
            "severity_label": severity_meta["label"],
            "severity_weight": severity_meta["weight"],
            "confidence": item["confidence"],
            "description": item["description"],
            "recommended_action": item["recommended_action"],
            "location_label": item["location_label"],
            "district": district,
            "district_label": district_label,
            "source_dataset": dataset["value"],
            "source_dataset_label": dataset["label"],
            "source_vehicle": "Kayıtlı Saha Taraması",
        }
        _apply_observation_metadata(props, item["observations"])
        features.append({
            "type": "Feature",
            "properties": props,
            "geometry": {"type": "Point", "coordinates": [item["lon"], item["lat"]]},
        })
        priority_actions.append(props)

    issues_geojson = {"type": "FeatureCollection", "features": features}
    return {
        "issues_geojson": issues_geojson,
        "geojson": issues_geojson,
        "priority_actions": sorted(priority_actions, key=lambda action: action["severity_weight"], reverse=True),
        "panel_data": {
            "high_priority_issues": sum(1 for item in samples if item["severity"] in {"critical", "high"}),
            "distance_km": 0,
            "frames_assessed": len(samples),
        },
        "metadata": {
            "issues_count": len(samples),
            "total_distance_km": 0,
            "frames_sent_to_vision": len(samples),
            "source": "saved_field_survey",
            "dataset_label": dataset["label"],
            "collection_period": dataset_meta["collection_period"],
            "institutional_scope": dataset_meta["institutional_scope"],
            "validation_rule": "Tespit güveni, seçili filtreler sonrası kalan var/yok geçiş oylarından yeniden hesaplanır.",
        },
    }


def _combine_city_data(datasets: list[dict]) -> dict | None:
    if not datasets:
        return None

    features = []
    priority_actions = []
    dataset_summaries = []
    for data in datasets:
        metadata = data.get("metadata", {})
        data_features = (data.get("issues_geojson") or data.get("geojson") or {}).get("features", [])
        features.extend(data_features)
        priority_actions.extend([feature.get("properties", {}) for feature in data_features])
        dataset_summaries.append({
            "label": metadata.get("dataset_label", "Kayıtlı Saha Verisi"),
            "collection_period": metadata.get("collection_period", "-"),
            "institutional_scope": metadata.get("institutional_scope", "-"),
            "issues_count": len(data_features),
            "districts": sorted({
                feature.get("properties", {}).get("district_label")
                for feature in data_features
                if feature.get("properties", {}).get("district_label")
            }),
        })

    issues_geojson = {"type": "FeatureCollection", "features": features}
    observations = [
        observation
        for feature in features
        for observation in feature.get("properties", {}).get("observations", [])
    ]
    return {
        "issues_geojson": issues_geojson,
        "geojson": issues_geojson,
        "priority_actions": sorted(priority_actions, key=lambda action: action.get("severity_weight", 0), reverse=True),
        "panel_data": {
            "high_priority_issues": sum(
                1
                for feature in features
                if feature.get("properties", {}).get("severity") in {"critical", "high"}
            ),
            "distance_km": 0,
            "frames_assessed": len(observations),
        },
        "metadata": {
            "issues_count": len(features),
            "total_distance_km": 0,
            "frames_sent_to_vision": len(observations),
            "source": "saved_field_survey",
            "dataset_label": f"{len(datasets)} kayıtlı saha verisi",
            "dataset_count": len(datasets),
            "datasets": dataset_summaries,
            "collection_period": " / ".join(item["collection_period"] for item in dataset_summaries),
            "institutional_scope": "Seçili kayıtlı saha verilerinin birleşik görünümü",
            "validation_rule": "Tespit güveni, seçili filtreler sonrası kalan var/yok geçiş oylarından yeniden hesaplanır.",
        },
    }


def _filter_geojson(
    geojson: dict,
    categories: list[str] | None,
    districts: list[str] | None = None,
    vehicle_types: list[str] | None = None,
    vehicle_ids: list[str] | None = None,
    detection_filter: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    start_hour: int | None = None,
    end_hour: int | None = None,
    locations: list[str] | None = None,
    min_pass_count: int | None = None,
    min_yes_votes: int | None = None,
    min_vehicle_count: int | None = None,
) -> dict:
    selected = set(CITY_ISSUE_CATEGORIES.keys() if categories is None else categories)
    selected_districts = set(MUGLA_DISTRICTS.keys() if districts is None else districts)
    selected_vehicle_types = set(DEFAULT_CITY_VEHICLE_TYPES if vehicle_types is None else vehicle_types)
    selected_locations = set(locations or [])
    min_pass_count = int(min_pass_count or 0)
    min_yes_votes = int(min_yes_votes or 0)
    min_vehicle_count = int(min_vehicle_count or 0)
    features = []

    for feature in geojson.get("features", []):
        props = feature.get("properties", {})
        if props.get("category") not in selected:
            continue
        if props.get("district") not in selected_districts:
            continue
        if selected_locations and props.get("location_label") not in selected_locations:
            continue

        filtered_feature = {
            **feature,
            "properties": dict(props),
        }
        observations = props.get("observations") or []
        if observations:
            filtered_observations = _filter_observations(
                observations,
                vehicle_types,
                vehicle_ids,
                detection_filter,
                start_date,
                end_date,
                start_hour,
                end_hour,
            )
            if not filtered_observations:
                continue
            _apply_observation_metadata(filtered_feature["properties"], filtered_observations)
        elif selected_vehicle_types and not (_feature_vehicle_types(feature) & selected_vehicle_types):
            continue

        filtered_props = filtered_feature["properties"]
        if filtered_props.get("pass_count", 0) < min_pass_count:
            continue
        if filtered_props.get("vote_yes_count", 0) < min_yes_votes:
            continue
        if filtered_props.get("unique_vehicle_count", 0) < min_vehicle_count:
            continue
        features.append(filtered_feature)

    return {
        "type": "FeatureCollection",
        "features": features,
    }


def _map_children(
    issues_geojson: dict,
    selected_categories: list[str] | None,
    selected_districts: list[str] | None,
) -> list:
    return (
        base_map_children()
        + build_issue_layer(issues_geojson, selected_categories)
    )


def _map_bounds(issues_geojson: dict) -> list:
    if not issues_geojson.get("features"):
        return MUGLA_BOUNDS
    return calculate_geojson_bounds(issues_geojson, padding=0.01)


def _category_options(data: dict | None) -> list[dict]:
    features = (data or {}).get("issues_geojson", {}).get("features", [])
    categories = sorted({
        feature.get("properties", {}).get("category")
        for feature in features
        if feature.get("properties", {}).get("category")
    })
    return [
        {"label": CITY_ISSUE_CATEGORIES.get(category, {}).get("label", category), "value": category}
        for category in categories
    ]


def _district_options(data: dict | None) -> list[dict]:
    features = (data or {}).get("issues_geojson", {}).get("features", [])
    districts = sorted({
        (
            feature.get("properties", {}).get("district"),
            feature.get("properties", {}).get("district_label"),
        )
        for feature in features
        if feature.get("properties", {}).get("district")
    })
    return [{"label": label or key, "value": key} for key, label in districts]


def _vehicle_type_options(data: dict | None) -> list[dict]:
    vehicle_types = sorted({
        observation.get("vehicle_type")
        for feature in (data or {}).get("issues_geojson", {}).get("features", [])
        for observation in feature.get("properties", {}).get("observations", [])
        if observation.get("vehicle_type")
    })
    return [{"label": vehicle_type, "value": vehicle_type} for vehicle_type in vehicle_types]


def _location_options(data: dict | None) -> list[dict]:
    features = (data or {}).get("issues_geojson", {}).get("features", [])
    locations = sorted({
        feature.get("properties", {}).get("location_label")
        for feature in features
        if feature.get("properties", {}).get("location_label")
    })
    return [{"label": location, "value": location} for location in locations]


def _vehicle_id_options(data: dict | None) -> list[dict]:
    vehicles: dict[str, str] = {}
    for feature in (data or {}).get("issues_geojson", {}).get("features", []):
        for observation in feature.get("properties", {}).get("observations", []):
            vehicle_id = observation.get("vehicle_id")
            vehicle_type = observation.get("vehicle_type")
            if vehicle_id:
                vehicles[vehicle_id] = f"{vehicle_id} - {vehicle_type}" if vehicle_type else vehicle_id
    return [{"label": label, "value": vehicle_id} for vehicle_id, label in sorted(vehicles.items())]


def _date_bounds(data: dict | None) -> tuple[str | None, str | None]:
    dates = []
    for feature in (data or {}).get("issues_geojson", {}).get("features", []):
        for observation in feature.get("properties", {}).get("observations", []):
            observed_at = observation.get("observed_at", "")
            if observed_at:
                dates.append(observed_at[:10])
    if not dates:
        return None, None
    return min(dates), max(dates)


def _dataset_summary(data: dict | None) -> html.Div:
    if not data:
        return _empty_state("Kayıtlı veri seçildiğinde veri kapsamı burada özetlenir.")

    features = data.get("issues_geojson", {}).get("features", [])
    observations = [
        observation
        for feature in features
        for observation in feature.get("properties", {}).get("observations", [])
    ]
    min_date, max_date = _date_bounds(data)
    vehicle_types = sorted({obs.get("vehicle_type") for obs in observations if obs.get("vehicle_type")})
    vehicle_ids = sorted({obs.get("vehicle_id") for obs in observations if obs.get("vehicle_id")})
    locations = sorted({
        feature.get("properties", {}).get("location_label")
        for feature in features
        if feature.get("properties", {}).get("location_label")
    })
    yes_votes = sum(1 for obs in observations if obs.get("detected", True))
    no_votes = sum(1 for obs in observations if not obs.get("detected", True))
    metadata = data.get("metadata", {})
    datasets = metadata.get("datasets") or [{
        "label": metadata.get("dataset_label", "Kayıtlı Saha Verisi"),
        "collection_period": metadata.get("collection_period", "-"),
        "institutional_scope": metadata.get("institutional_scope", "Belediye saha gözlem kaydı"),
        "issues_count": len(features),
        "districts": sorted({
            feature.get("properties", {}).get("district_label")
            for feature in features
            if feature.get("properties", {}).get("district_label")
        }),
    }]

    dataset_blocks = []
    for item in datasets:
        dataset_blocks.append(html.Div([
            html.Div(item.get("label", "Kayıtlı Saha Verisi"), style={"fontWeight": "700"}),
            html.Ul([
                html.Li(f"Kapsam: {item.get('institutional_scope', '-')}"),
                html.Li(f"Kayıt dönemi: {item.get('collection_period', '-')}"),
                html.Li(f"İlçe: {', '.join(item.get('districts') or []) or '-'}"),
                html.Li(f"Tespit sayısı: {item.get('issues_count', 0)}"),
            ], style={"paddingLeft": "18px", "marginBottom": "8px", "fontSize": "0.82rem"}),
        ]))

    return html.Div([
        html.Div("Gözlem Kaydı Özeti", style={"fontWeight": "700", "marginBottom": "6px"}),
        html.Div(dataset_blocks),
        html.Div("Birleşik Gözlem Kapsamı", style={"fontWeight": "700", "marginTop": "4px"}),
        html.Ul([
            html.Li(f"Tarih aralığı: {min_date or '-'} - {max_date or '-'}"),
            html.Li(f"Konumlar: {', '.join(locations) if locations else '-'}"),
            html.Li(f"Araç türleri: {', '.join(vehicle_types) if vehicle_types else '-'}"),
            html.Li(f"Araç ID'leri: {', '.join(vehicle_ids) if vehicle_ids else '-'}"),
            html.Li(f"Geçiş kayıtları: {len(observations)} toplam, {yes_votes} sorun var, {no_votes} sorun yok"),
            html.Li(metadata.get("validation_rule", "Aynı aracın aynı noktadan her geçişi ayrı oy sayılır.")),
        ], style={"paddingLeft": "18px", "marginBottom": 0, "fontSize": "0.82rem"}),
    ], style={"background": "#faf8f3", "border": "1px solid #e5e0d8", "borderRadius": "8px", "padding": "10px 12px"})


def _format_frame_time(timestamp_sec: Any) -> str:
    try:
        total_seconds = int(float(timestamp_sec))
    except (TypeError, ValueError):
        return "-"
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes}:{seconds:02d}"


def _frame_reference(props: dict[str, Any]) -> html.Div:
    image_base64 = props.get("representative_image")
    frame_index = props.get("frame_index")
    timestamp = _format_frame_time(props.get("timestamp_sec"))
    clip_filename = props.get("clip_filename") or "video"
    meta = f"Kare {frame_index if frame_index is not None else '-'} | {timestamp} | {clip_filename}"

    if not image_base64:
        return html.Div([
            html.Div("Görüntü yok", className="text-muted", style={"fontSize": "0.75rem"}),
            html.Div(meta, style={"fontSize": "0.68rem", "color": "#6f6a60"}),
        ])

    return html.Div([
        html.Img(
            src=f"data:image/jpeg;base64,{image_base64}",
            style={
                "width": "220px",
                "maxWidth": "100%",
                "height": "124px",
                "objectFit": "contain",
                "background": "#111",
                "borderRadius": "6px",
                "border": "1px solid #d8d2c8",
                "display": "block",
            },
        ),
        html.Div(meta, style={"fontSize": "0.68rem", "color": "#6f6a60", "marginTop": "4px", "maxWidth": "220px"}),
    ])


def _issues_table(geojson: dict) -> dbc.Table:
    features = sorted(
        geojson.get("features", []),
        key=lambda feat: (
            feat.get("properties", {}).get("severity_weight", 0),
            feat.get("properties", {}).get("confidence", 0.0),
        ),
        reverse=True,
    )
    rows = []
    for feature in features[:30]:
        props = feature.get("properties", {})
        severity = props.get("severity", "medium")
        severity_meta = SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["medium"])
        color = severity_meta["color"]
        coords = feature.get("geometry", {}).get("coordinates", [None, None])
        vehicle_text = props.get("vote_summary") or props.get("source_vehicle", "-")
        confidence = props.get("confidence")
        confidence_text = f"Güven: {confidence:.0%}" if isinstance(confidence, (int, float)) else "Güven: -"
        rows.append(html.Tr([
            html.Td(_frame_reference(props), style={"width": "240px"}),
            html.Td(html.Span(severity_meta["label"], style={"background": color, "color": "white", "padding": "2px 7px", "borderRadius": "12px", "fontSize": "0.72rem"})),
            html.Td(props.get("category_label", "")),
            html.Td([
                html.Div(props.get("issue_type_label") or city_issue_type_label(props.get("issue_type")), style={"fontWeight": "700"}),
                html.Div(props.get("description", ""), style={"fontSize": "0.78rem", "color": "#4b4740", "marginTop": "3px"}),
                html.Div(props.get("frame_summary", ""), style={"fontSize": "0.72rem", "color": "#6f6a60", "marginTop": "3px"}),
                html.Div(confidence_text, style={"fontSize": "0.7rem", "color": "#6f6a60", "marginTop": "3px"}),
            ]),
            html.Td(vehicle_text, style={"fontSize": "0.78rem"}),
            html.Td(props.get("recommended_action", "")),
            html.Td(
                f"{coords[1]:.5f}, {coords[0]:.5f}"
                if len(coords) >= 2 and coords[0] is not None and coords[1] is not None
                else "-",
                style={"fontFamily": "DM Mono, monospace", "fontSize": "0.75rem"},
            ),
        ]))
    if not rows:
        rows = [html.Tr([html.Td("Seçili kategoriler için tespit bulunmamaktadır.", colSpan=7, className="text-muted")])]
    return dbc.Table([
        html.Thead(html.Tr([
            html.Th("Görüntü Referansı"),
            html.Th("Öncelik"),
            html.Th("Kategori"),
            html.Th("Bulgu"),
            html.Th("Araç / Oy"),
            html.Th("Önerilen İşlem"),
            html.Th("Konum"),
        ])),
        html.Tbody(rows),
    ], hover=True, responsive=True, size="sm")


def _priority_actions(actions: list[dict[str, Any]]) -> html.Div:
    if not actions:
        return _empty_state("Saha işlem listesi için analiz çalıştırınız.")
    cards = []
    for action in actions[:6]:
        severity = action.get("severity", "medium")
        severity_meta = SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["medium"])
        color = severity_meta["color"]
        cards.append(html.Div([
            html.Div([
                html.Span(severity_meta["label"].upper(), style={"background": color, "color": "white", "padding": "2px 7px", "borderRadius": "12px", "fontSize": "0.68rem", "fontWeight": "700", "marginRight": "8px"}),
                html.Span(action.get("category_label", "Tespit"), style={"fontWeight": "700"}),
            ]),
            html.Div(action.get("description", ""), style={"fontSize": "0.85rem", "color": "#4b4740", "marginTop": "4px"}),
            html.Div(action.get("recommended_action", ""), style={"fontSize": "0.82rem", "color": "#6f6a60", "marginTop": "3px"}),
        ], style={
            "background": "white",
            "border": "1px solid #e5e0d8",
            "borderTop": f"4px solid {color}",
            "borderRadius": "8px",
            "padding": "10px 12px",
            "minWidth": "240px",
            "maxWidth": "280px",
            "flex": "1 1 240px",
        }))
    return html.Div(cards, style={"display": "flex", "gap": "10px", "overflowX": "auto", "paddingBottom": "4px"})


app.layout = html.Div([
    dcc.Store(id="city-data-store"),
    dcc.Store(id="uploaded-video-store"),
    dcc.Download(id="issue-csv-download"),
    dcc.Download(id="city-report-download"),
    html.Div([
        html.Div([
            html.Div("Muğla Akıllı Göz", style={"fontFamily": "Libre Franklin, sans-serif", "fontWeight": "700", "fontSize": "1.45rem"}),
            html.Div("Belediye Saha Tespit ve İzleme Sistemi", style={"color": "#d7c9a8", "fontSize": "0.95rem"}),
        ]),
        html.Div("Kentsel altyapı ve kamusal alan gözlemlerinin konumsal takibi", style={"fontSize": "0.9rem", "opacity": 0.85}),
    ], style={"display": "flex", "justifyContent": "space-between", "alignItems": "center", "padding": "18px 24px", "background": "#1f332b", "color": "white"}),
    dbc.Container(fluid=True, children=[
        dbc.Row([
            dbc.Col([
                dbc.Card(dbc.CardBody([
                    html.H5("1. Kayıtlı Saha Verisi"),
                    html.P("Bir veya birden çok kayıtlı saha verisini seçin; filtreler seçili verilerin birleşik içeriğine göre oluşur.", className="text-muted", style={"fontSize": "0.9rem"}),
                    dbc.Label("Kayıtlı Saha Verileri"),
                    dcc.Dropdown(
                        id="video-preset-dropdown",
                        options=[{"label": d["label"], "value": d["value"]} for d in _DATASETS],
                        placeholder="Kayıtlı veri seti seçiniz...",
                        multi=True,
                        className="mb-3",
                    ),
                    html.Div(id="dataset-summary", className="mb-3"),
                    html.H6("Bu Veri İçindeki Filtreler", className="mt-2"),
                    dbc.Label("Tespit Kategorileri"),
                    dcc.Checklist(
                        id="category-filter",
                        options=[],
                        value=[],
                        labelStyle={"display": "block", "marginBottom": "6px"},
                        inputStyle={"marginRight": "6px"},
                        className="mb-2",
                    ),
                    dbc.Label("İlçe"),
                    dcc.Dropdown(
                        id="district-filter",
                        options=[],
                        value=[],
                        multi=True,
                        placeholder="Bu veri paketindeki ilçeler...",
                        className="mb-2",
                    ),
                    dbc.Label("Araç Türü"),
                    dcc.Dropdown(
                        id="vehicle-type-filter",
                        options=[],
                        value=[],
                        multi=True,
                        placeholder="Bu veri paketindeki araç türleri...",
                        className="mb-2",
                    ),
                    dbc.Label("Tarih Aralığı"),
                    dcc.DatePickerRange(
                        id="date-range-filter",
                        display_format="DD.MM.YYYY",
                        clearable=True,
                        className="mb-2",
                    ),
                    dbc.Label("Konum / Bölge"),
                    dcc.Dropdown(
                        id="location-filter",
                        options=[],
                        value=[],
                        multi=True,
                        placeholder="Konum seçiniz...",
                        className="mb-2",
                    ),
                    dbc.Label("Araç ID"),
                    dcc.Dropdown(
                        id="vehicle-id-filter",
                        options=[],
                        value=[],
                        multi=True,
                        placeholder="Araç ID seçiniz...",
                        className="mb-2",
                    ),
                    dbc.Row([
                        dbc.Col([
                            dbc.Label("Gözlem Sonucu"),
                            dcc.Dropdown(
                                id="detection-filter",
                                options=[
                                    {"label": "Tüm geçişler", "value": "all"},
                                    {"label": "Sadece sorun var diyenler", "value": "detected"},
                                    {"label": "Sadece sorun yok diyenler", "value": "not_detected"},
                                ],
                                value="all",
                                clearable=False,
                            ),
                        ], md=7),
                        dbc.Col([
                            dbc.Label("Saat Aralığı"),
                            dcc.RangeSlider(
                                id="hour-range-filter",
                                min=0,
                                max=23,
                                step=1,
                                value=[0, 23],
                                marks={0: "00", 6: "06", 12: "12", 18: "18", 23: "23"},
                                tooltip={"placement": "bottom", "always_visible": False},
                            ),
                        ], md=5),
                    ], className="g-2 mb-2"),
                    dbc.Row([
                        dbc.Col([
                            dbc.Label("Min. Geçiş"),
                            dbc.Input(id="min-pass-filter", type="number", min=0, step=1, value=0),
                        ], md=4),
                        dbc.Col([
                            dbc.Label("Min. Var Oyu"),
                            dbc.Input(id="min-yes-filter", type="number", min=0, step=1, value=0),
                        ], md=4),
                        dbc.Col([
                            dbc.Label("Min. Araç"),
                            dbc.Input(id="min-vehicle-filter", type="number", min=0, step=1, value=0),
                        ], md=4),
                    ], className="g-2"),
                    html.Small("Tarih ve araç filtreleri geçiş oylarını yeniden hesaplar.", className="text-muted d-block mt-2"),
                ]), className="mb-3"),
                dbc.Card(dbc.CardBody([
                    html.H5("2. Video Yükle ve Analiz Et"),
                    html.P("Her 10 saniyeden kare örneklenir; yalnızca çukur, kaldırım durumu ve yol kenarı engeli raporlanır.", className="text-muted", style={"fontSize": "0.9rem"}),
                    html.Div([
                        dcc.Dropdown(
                            id="analysis-vehicle-id-dropdown",
                            options=[{"label": vehicle["label"], "value": vehicle["value"]} for vehicle in _ANALYSIS_VEHICLE_OPTIONS],
                            value=_DEFAULT_ANALYSIS_VEHICLE_ID,
                            clearable=False,
                        ),
                    ], style={"display": "none"}),
                    dbc.Label("Araç Kamerası Videosu"),
                    dcc.Upload(
                        id="video-upload",
                        children=html.Div([
                            html.Div("Video yüklemek için tıklayın", style={"fontWeight": "700"}),
                            html.Small("MP4/MOV/AVI/MKV dosyaları desteklenir.", className="text-muted"),
                        ]),
                        multiple=False,
                        style={
                            "border": "2px dashed #b9ad9a",
                            "borderRadius": "10px",
                            "background": "#faf8f3",
                            "padding": "18px 12px",
                            "textAlign": "center",
                            "cursor": "pointer",
                            "marginBottom": "8px",
                        },
                    ),
                    html.Div(id="video-upload-status", className="mb-2"),
                    dbc.Input(id="video-path-input", type="hidden", value=""),
                    dbc.Input(id="gps-path-input", type="hidden", value=""),
                    html.Div(id="input-status", className="mb-3"),
                    dbc.Button("Saha Analizini Başlat", id="run-video-btn", color="success", className="w-100", disabled=True),
                    dcc.Loading(
                        html.Div(id="analysis-run-status", className="mt-2"),
                        type="default",
                    ),
                    html.Small(
                        "Konum verisi Menteşe referans rotası üzerinde eşleştirilir. GeoJSON yükleme sonraki adımda eklenebilir.",
                        className="text-muted d-block mt-2",
                    ),
                ]), className="mb-3"),
            ], lg=3, md=4),
            dbc.Col([
                dbc.Row([
                    dbc.Col(html.Div(id="metric-total"), md=3),
                    dbc.Col(html.Div(id="metric-critical"), md=3),
                    dbc.Col(html.Div(id="metric-distance"), md=3),
                    dbc.Col(html.Div(id="metric-frames"), md=3),
                ], className="g-2 mb-3"),
                dbc.Card(dbc.CardBody([
                    html.Div([
                        html.H5("Öncelikli Saha İşlemleri", className="mb-0"),
                        html.Div([
                            dbc.Button("Tespit Listesini İndir", id="download-csv-btn", color="outline-secondary", size="sm", className="me-2"),
                            dbc.Button("Kurumsal Özeti İndir", id="download-report-btn", color="outline-secondary", size="sm"),
                        ]),
                    ], style={"display": "flex", "justifyContent": "space-between", "alignItems": "center", "gap": "12px", "marginBottom": "10px"}),
                    html.Div(id="priority-actions"),
                ]), className="mb-3"),
                dbc.Card(dbc.CardBody([
                    html.Div([
                        html.Div([
                            html.H5("Gerçek Leaflet Harita", className="mb-0"),
                            html.Small(
                                "Analizden gelen sorun konumları risk seviyesine göre renklendirilir.",
                                className="text-muted",
                            ),
                        ]),
                        html.Div(id="analysis-status", style={"fontSize": "0.85rem", "color": "#6f6a60"}),
                    ], style={"display": "flex", "justifyContent": "space-between", "alignItems": "center", "marginBottom": "10px"}),
                    html.Div([
                        dl.Map(
                            id="main-map",
                            children=_map_children(
                                {"type": "FeatureCollection", "features": []},
                                list(CITY_ISSUE_CATEGORIES.keys()),
                                list(MUGLA_DISTRICTS.keys()),
                            ),
                            center=MUGLA_DISTRICTS["mentese"]["center"],
                            zoom=9,
                            bounds=MUGLA_BOUNDS,
                            style={"height": "440px", "width": "100%", "borderRadius": "8px", "overflow": "hidden"},
                        ),
                        build_issue_legend(),
                    ], style={"position": "relative"}),
                ]), className="mb-3"),
                dbc.Row([
                    dbc.Col(dbc.Card(dbc.CardBody(dcc.Graph(id="category-chart", config={"displayModeBar": False}))), xl=3, lg=6),
                    dbc.Col(dbc.Card(dbc.CardBody(dcc.Graph(id="severity-chart", config={"displayModeBar": False}))), xl=3, lg=6),
                    dbc.Col(dbc.Card(dbc.CardBody(dcc.Graph(id="top-issue-chart", config={"displayModeBar": False}))), xl=3, lg=6),
                    dbc.Col(dbc.Card(dbc.CardBody(dcc.Graph(id="district-chart", config={"displayModeBar": False}))), xl=3, lg=6),
                ], className="g-2 mb-3"),
                dbc.Card(dbc.CardBody([html.H5("Kategorili Saha Tespit Listesi"), html.Div(id="issue-table")])),
            ], lg=9, md=8),
        ], className="g-3 py-3"),
    ]),
], style={"background": "#f5f2eb", "minHeight": "100vh"})


@callback(Output("video-path-input", "value"), Output("gps-path-input", "value"), Input("video-preset-dropdown", "value"), prevent_initial_call=True)
def populate_preset_paths(preset):
    selected_presets = _selected_dataset_values(preset)
    if not selected_presets:
        return no_update, no_update
    if (
        any(value in _SAMPLE_DATASET_VALUES or is_database_dataset_value(value) for value in selected_presets)
        or len(selected_presets) > 1
    ):
        return "", ""
    dataset = _DATASETS_BY_VALUE.get(selected_presets[0])
    if not dataset:
        return "", ""
    return dataset.get("clips_dir", ""), dataset.get("gpx_path", "")


@callback(
    Output("uploaded-video-store", "data"),
    Output("video-upload-status", "children"),
    Input("video-upload", "contents"),
    State("video-upload", "filename"),
    prevent_initial_call=True,
)
def save_uploaded_video(contents, filename):
    saved = _save_uploaded_video(contents, filename)
    if not saved:
        raise dash.exceptions.PreventUpdate
    if saved.get("error"):
        return None, html.Div(saved["error"], className="text-danger", style={"fontSize": "0.82rem"})
    return saved, html.Div(
        f"Video yüklendi: {saved['filename']} ({saved['size_mb']} MB)",
        className="text-success",
        style={"fontSize": "0.82rem"},
    )


@callback(
    Output("input-status", "children"),
    Output("run-video-btn", "disabled"),
    Input("video-preset-dropdown", "value"),
    Input("analysis-vehicle-id-dropdown", "value"),
    Input("video-path-input", "value"),
    Input("uploaded-video-store", "data"),
    Input("gps-path-input", "value"),
)
def update_input_status(preset, analysis_vehicle_id, video_path, uploaded_video, gps_path):
    selected_presets = _selected_dataset_values(preset)
    selected_sample_count = sum(1 for value in selected_presets if value in _SAMPLE_DATASET_VALUES)
    selected_database_count = sum(1 for value in selected_presets if is_database_dataset_value(value))
    selected_saved_count = selected_sample_count + selected_database_count
    selected_video_path = _selected_video_path(video_path, uploaded_video)
    if selected_saved_count and not selected_video_path:
        return html.Div(
            f"{selected_saved_count} kayıtlı saha verisi seçildi. Filtreler, harita ve grafikler seçili verilerin birleşimine göre güncellendi.",
            className="text-success",
            style={"fontSize": "0.82rem"},
        ), True

    parts = []
    video_ok = bool(selected_video_path and os.path.exists(selected_video_path))
    has_api_key = _has_vision_api_key()
    if selected_video_path:
        parts.append(html.Div(f"Video verisi: {'hazır' if video_ok else 'bulunamadı'}", className="text-success" if video_ok else "text-danger", style={"fontSize": "0.82rem"}))
    else:
        parts.append(html.Div("Video yükleyin, sonra analizi başlatın.", className="text-muted", style={"fontSize": "0.82rem"}))
    parts.append(html.Div("Konum: Menteşe referans rotası hazır", className="text-muted", style={"fontSize": "0.82rem"}))
    if has_api_key:
        parts.append(html.Div(f"{_vision_provider_label()} API: bağlı ✓", className="text-success", style={"fontSize": "0.82rem"}))
    else:
        parts.append(html.Div("AI servis bağlantısı bekleniyor", className="text-warning", style={"fontSize": "0.82rem"}))
    return html.Div(parts), not video_ok


@callback(
    Output("dataset-summary", "children"),
    Output("category-filter", "options"),
    Output("category-filter", "value"),
    Output("district-filter", "options"),
    Output("district-filter", "value"),
    Output("vehicle-type-filter", "options"),
    Output("vehicle-type-filter", "value"),
    Output("location-filter", "options"),
    Output("location-filter", "value"),
    Output("vehicle-id-filter", "options"),
    Output("vehicle-id-filter", "value"),
    Output("date-range-filter", "start_date"),
    Output("date-range-filter", "end_date"),
    Output("date-range-filter", "min_date_allowed"),
    Output("date-range-filter", "max_date_allowed"),
    Input("city-data-store", "data"),
)
def populate_saved_data_filters(data):
    category_options = _category_options(data)
    district_options = _district_options(data)
    vehicle_type_options = _vehicle_type_options(data)
    location_options = _location_options(data)
    vehicle_id_options = _vehicle_id_options(data)
    min_date, max_date = _date_bounds(data)
    return (
        _dataset_summary(data),
        category_options,
        [option["value"] for option in category_options],
        district_options,
        [option["value"] for option in district_options],
        vehicle_type_options,
        [option["value"] for option in vehicle_type_options],
        location_options,
        [option["value"] for option in location_options],
        vehicle_id_options,
        [option["value"] for option in vehicle_id_options],
        min_date,
        max_date,
        min_date,
        max_date,
    )


@callback(
    Output("city-data-store", "data"),
    Output("analysis-status", "children"),
    Output("analysis-run-status", "children"),
    Input("run-video-btn", "n_clicks"),
    Input("video-preset-dropdown", "value"),
    State("video-path-input", "value"),
    State("uploaded-video-store", "data"),
    State("gps-path-input", "value"),
    State("analysis-vehicle-id-dropdown", "value"),
    prevent_initial_call=True,
    running=[
        (Output("run-video-btn", "children"), "Analiz çalışıyor...", "Saha Analizini Başlat"),
        (Output("run-video-btn", "style"), {"pointerEvents": "none", "opacity": 0.65}, {}),
    ],
)
def run_city_analysis(n_clicks, preset, video_path, uploaded_video, gps_path, analysis_vehicle_id):
    if ctx.triggered_id == "video-preset-dropdown":
        selected_presets = _selected_dataset_values(preset)
        sample_presets = [value for value in selected_presets if value in _SAMPLE_DATASET_VALUES]
        database_presets = [value for value in selected_presets if is_database_dataset_value(value)]
        loaded_datasets = [_sample_city_data(value) for value in sample_presets]
        for value in database_presets:
            data = _prepare_loaded_dataset(load_field_dataset(database_dataset_id(value)))
            if data:
                loaded_datasets.append(data)
        if loaded_datasets:
            combined_data = _combine_city_data(loaded_datasets)
            message = f"{len(loaded_datasets)} kayıtlı saha verisi yüklendi; tespitler risk seviyesine göre haritaya işlendi."
            return combined_data, message, html.Div(message, className="text-success", style={"fontSize": "0.82rem"})
        message = "Kayıtlı veri seti seçildi. Yeni analiz için video yükleyip analizi başlatın."
        return None, message, html.Div(message, className="text-muted", style={"fontSize": "0.82rem"})

    if not n_clicks:
        raise dash.exceptions.PreventUpdate
    selected_video_path = _selected_video_path(video_path, uploaded_video)
    analysis_vehicle_id = analysis_vehicle_id or _DEFAULT_ANALYSIS_VEHICLE_ID
    if not selected_video_path:
        message = "Önce araç kamerası videosu yüklenmelidir."
        return no_update, message, html.Div(message, className="text-warning", style={"fontSize": "0.82rem"})

    # The first version of the direct-upload flow uses a synthetic route; real
    # GeoJSON upload can be added without touching the analysis pipeline.
    if gps_path and os.path.exists(gps_path.strip()):
        resolved_gps_path = gps_path.strip()
    else:
        resolved_gps_path = _create_synthetic_gps_path()

    from video.video_pipeline import run_pipeline
    use_mock = not _has_vision_api_key()
    result = run_pipeline(
        video_path=selected_video_path,
        gpx_path=resolved_gps_path,
        frame_interval=10,
        frame_interval_meters=None,
        max_frames=10,
        use_mock=use_mock,
        use_cache=True,
    )
    if result.get("error"):
        message = result.get("message", "Analiz tamamlanamadı.")
        return no_update, message, html.Div(message, className="text-danger", style={"fontSize": "0.82rem"})
    selected_vehicle = _ANALYSIS_VEHICLE_TYPES.get(analysis_vehicle_id, "Belediye Aracı")
    for feature in result.get("issues_geojson", {}).get("features", []):
        props = feature.setdefault("properties", {})
        props["source_vehicle"] = selected_vehicle
        props["issue_type_label"] = city_issue_type_label(props.get("issue_type"))
        severity = props.get("severity", "medium")
        props["severity_label"] = SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["medium"])["label"]
        _apply_observation_metadata(
            props,
            [{
                "vehicle_id": analysis_vehicle_id,
                "vehicle_type": selected_vehicle,
                "pass_id": "analysis-pass-1",
                "detected": True,
            }],
        )
        coords = feature.get("geometry", {}).get("coordinates", [None, None])
        if len(coords) >= 2:
            district, district_label = assign_district(coords[1], coords[0])
            props["district"] = district
            props["district_label"] = district_label
    mode = "AI Vision analizi"
    saved_dataset_id = save_analysis_result(analysis_vehicle_id, selected_vehicle, selected_video_path, result)
    save_note = f" Veritabanına kayıt açıldı: {saved_dataset_id}." if saved_dataset_id else ""
    api_error = result.get("summary", {}).get("api_error")
    if api_error:
        message = _format_api_error(api_error)
        return result, message, html.Div(message, className="text-warning", style={"fontSize": "0.82rem"})
    message = f"Analiz tamamlandı ({mode}): {result.get('metadata', {}).get('issues_count', 0)} tespit haritaya işlendi.{save_note}"
    return result, message, html.Div(message, className="text-success", style={"fontSize": "0.82rem"})


@callback(
    Output("main-map", "children"),
    Output("main-map", "bounds"),
    Output("metric-total", "children"),
    Output("metric-critical", "children"),
    Output("metric-distance", "children"),
    Output("metric-frames", "children"),
    Output("priority-actions", "children"),
    Output("issue-table", "children"),
    Output("category-chart", "figure"),
    Output("severity-chart", "figure"),
    Output("top-issue-chart", "figure"),
    Output("district-chart", "figure"),
    Input("city-data-store", "data"),
    Input("category-filter", "value"),
    Input("district-filter", "value"),
    Input("vehicle-type-filter", "value"),
    Input("date-range-filter", "start_date"),
    Input("date-range-filter", "end_date"),
    Input("location-filter", "value"),
    Input("vehicle-id-filter", "value"),
    Input("detection-filter", "value"),
    Input("hour-range-filter", "value"),
    Input("min-pass-filter", "value"),
    Input("min-yes-filter", "value"),
    Input("min-vehicle-filter", "value"),
)
def render_dashboard(
    data,
    selected_categories,
    selected_districts,
    selected_vehicle_types,
    start_date,
    end_date,
    selected_locations,
    selected_vehicle_ids,
    detection_filter,
    hour_range,
    min_pass_count,
    min_yes_votes,
    min_vehicle_count,
):
    if not data:
        empty_geojson = {"type": "FeatureCollection", "features": []}
        return (
            _map_children(empty_geojson, selected_categories, selected_districts),
            MUGLA_BOUNDS,
            _metric_card("Toplam Tespit", "0"),
            _metric_card("Yüksek Öncelik", "0", "danger"),
            _metric_card("Kayıtlı Veri", "0", "info"),
            _metric_card("Geçiş Kaydı", "0", "warning"),
            _empty_state("Saha işlem listesi için analiz çalıştırınız."),
            _empty_state("Henüz tespit kaydı bulunmamaktadır."),
            create_category_chart(empty_geojson), create_severity_chart(empty_geojson), create_top_issue_chart(empty_geojson),
            create_district_chart(empty_geojson),
        )
    issues_geojson = data.get("issues_geojson") or data.get("geojson") or {"type": "FeatureCollection", "features": []}
    filtered_geojson = _filter_geojson(
        issues_geojson,
        selected_categories,
        selected_districts,
        selected_vehicle_types,
        selected_vehicle_ids,
        None if detection_filter == "all" else detection_filter,
        start_date,
        end_date,
        (hour_range or [0, 23])[0],
        (hour_range or [0, 23])[1],
        selected_locations,
        min_pass_count,
        min_yes_votes,
        min_vehicle_count,
    )
    metadata = data.get("metadata", {})
    panel = data.get("panel_data", {})
    is_saved_data = metadata.get("source") == "saved_field_survey"
    high_priority = sum(
        1
        for feature in filtered_geojson.get("features", [])
        if feature.get("properties", {}).get("severity") in {"critical", "high"}
    )
    filtered_pass_count = sum(feature.get("properties", {}).get("pass_count", 0) for feature in filtered_geojson.get("features", []))
    context_metric = (
        _metric_card("Kayıtlı Veri", str(metadata.get("dataset_count", 1)), "info")
        if is_saved_data
        else _metric_card("Tarama Mesafesi", f"{metadata.get('total_distance_km', panel.get('distance_km', 0))} km", "info")
    )
    observation_metric = (
        _metric_card("Geçiş Kaydı", str(filtered_pass_count), "warning")
        if is_saved_data
        else _metric_card("İncelenen Kare", str(metadata.get("frames_sent_to_vision", panel.get("frames_assessed", 0))), "warning")
    )
    return (
        _map_children(filtered_geojson, selected_categories, selected_districts),
        _map_bounds(filtered_geojson),
        _metric_card("Toplam Tespit", str(len(filtered_geojson.get("features", [])))),
        _metric_card("Yüksek Öncelik", str(high_priority), "danger" if high_priority else "primary"),
        context_metric,
        observation_metric,
        _priority_actions([feature.get("properties", {}) for feature in filtered_geojson.get("features", [])]),
        _issues_table(filtered_geojson),
        create_category_chart(filtered_geojson),
        create_severity_chart(filtered_geojson),
        create_top_issue_chart(filtered_geojson),
        create_district_chart(filtered_geojson),
    )


@callback(Output("issue-csv-download", "data"), Input("download-csv-btn", "n_clicks"), State("city-data-store", "data"), prevent_initial_call=True)
def download_issue_csv(n_clicks, data):
    if not n_clicks or not data:
        raise dash.exceptions.PreventUpdate
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["tespit_id", "kategori", "tespit_turu", "oncelik", "var_oyu", "yok_oyu", "gecis_sayisi", "arac_sayisi", "arac_turleri", "guven_skoru", "enlem", "boylam", "aciklama", "onerilen_islem"])
    for feature in (data.get("issues_geojson") or data.get("geojson") or {}).get("features", []):
        props = feature.get("properties", {})
        lon, lat = feature.get("geometry", {}).get("coordinates", [None, None])[:2]
        severity = props.get("severity", "medium")
        writer.writerow([
            props.get("issue_id"),
            props.get("category_label") or CITY_ISSUE_CATEGORIES.get(props.get("category"), {}).get("label", props.get("category")),
            props.get("issue_type_label") or city_issue_type_label(props.get("issue_type")),
            props.get("severity_label") or SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["medium"])["label"],
            props.get("vote_yes_count"),
            props.get("vote_no_count"),
            props.get("pass_count"),
            props.get("unique_vehicle_count"),
            ", ".join(props.get("vehicle_types", [])),
            props.get("confidence"),
            lat,
            lon,
            props.get("description"),
            props.get("recommended_action"),
        ])
    return dict(content=output.getvalue(), filename="mugla_saha_tespit_listesi.csv")


@callback(Output("city-report-download", "data"), Input("download-report-btn", "n_clicks"), State("city-data-store", "data"), prevent_initial_call=True)
def download_city_report(n_clicks, data):
    if not n_clicks or not data:
        raise dash.exceptions.PreventUpdate
    return dcc.send_bytes(generate_city_report_pdf(data), "mugla_kurumsal_saha_tespit_ozeti.pdf")


if __name__ == "__main__":
    app.run(debug=False, port=8050)