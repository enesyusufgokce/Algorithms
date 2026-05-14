"""Map layer generation for Muğla municipal field detections."""

from __future__ import annotations

import json
import os

import dash_leaflet as dl
from dash import html

from config.parameters import CITY_ISSUE_CATEGORIES, MUGLA_DISTRICTS, MUGLA_MAP_BOUNDS, SEVERITY_LEVELS, city_issue_type_label


MUGLA_CENTER = [37.05, 28.45]
MUGLA_BOUNDS = MUGLA_MAP_BOUNDS
DEFAULT_ZOOM = 9
TILE_URL = "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png"
TILE_ATTR = '&copy; <a href="https://carto.com/">CARTO</a> &copy; <a href="https://www.openstreetmap.org/copyright">OSM</a>'
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_MUGLA_PROVINCE_PATH = os.path.join(_BASE_DIR, "data", "mugla_province.geojson")


def base_map_children() -> list:
    return [dl.TileLayer(url=TILE_URL, attribution=TILE_ATTR)]


def build_province_boundary_layer() -> list:
    """Draw the real Muğla province boundary over the road basemap."""
    if not os.path.exists(_MUGLA_PROVINCE_PATH):
        return []

    try:
        with open(_MUGLA_PROVINCE_PATH, encoding="utf-8") as f:
            geojson = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []

    layers = []
    for feature in geojson.get("features", []):
        geom = feature.get("geometry", {})
        coords = geom.get("coordinates", [])
        rings = []
        if geom.get("type") == "Polygon":
            rings = coords[:1]
        elif geom.get("type") == "MultiPolygon":
            rings = [polygon[0] for polygon in coords if polygon]

        for ring in rings:
            positions = [[lat, lon] for lon, lat, *_ in ring]
            layers.append(
                dl.Polygon(
                    positions=positions,
                    color="#1f332b",
                    weight=3,
                    opacity=0.9,
                    fillColor="#2d5f4a",
                    fillOpacity=0.04,
                    children=[dl.Tooltip("Muğla İl Sınırı")],
                )
            )
    return layers


def assign_district(lat: float | None, lon: float | None) -> tuple[str, str]:
    """Assign a GPS point to the most likely Muğla district."""
    if lat is None or lon is None:
        return "unknown", "Bilinmiyor"

    candidates = []
    for district_id, district in MUGLA_DISTRICTS.items():
        south, north, west, east = district["bbox"]
        if south <= lat <= north and west <= lon <= east:
            center_lat, center_lon = district["center"]
            distance = (lat - center_lat) ** 2 + (lon - center_lon) ** 2
            candidates.append((distance, district_id, district["label"]))

    if candidates:
        _, district_id, label = min(candidates)
        return district_id, label

    nearest = min(
        MUGLA_DISTRICTS.items(),
        key=lambda item: (lat - item[1]["center"][0]) ** 2 + (lon - item[1]["center"][1]) ** 2,
    )
    return nearest[0], nearest[1]["label"]


def build_district_layer(selected_districts: list[str] | None = None) -> list:
    """Draw lightweight Muğla district guide polygons."""
    selected = set(MUGLA_DISTRICTS.keys() if selected_districts is None else selected_districts)
    layers = []
    for district_id, district in MUGLA_DISTRICTS.items():
        south, north, west, east = district["bbox"]
        positions = [[south, west], [south, east], [north, east], [north, west]]
        is_selected = district_id in selected
        layers.append(
            dl.Polygon(
                positions=positions,
                color="#2d5f4a" if is_selected else "#8a8578",
                weight=2 if is_selected else 1,
                fillColor="#2d5f4a",
                fillOpacity=0.06 if is_selected else 0.015,
                opacity=0.65 if is_selected else 0.30,
                children=[dl.Tooltip(district["label"])],
            )
        )
    return layers


def build_issue_layer(issues_geojson: dict, selected_categories: list[str] | None = None) -> list:
    """Build dash-leaflet issue markers from city issue GeoJSON."""
    selected = set(selected_categories or CITY_ISSUE_CATEGORIES.keys())
    layers = []

    for feature in issues_geojson.get("features", []):
        props = feature.get("properties", {})
        category = props.get("category")
        if category not in selected:
            continue

        geom = feature.get("geometry", {})
        if geom.get("type") != "Point":
            continue
        coords = geom.get("coordinates", [])
        if len(coords) < 2:
            continue
        lon, lat = coords[0], coords[1]

        severity = props.get("severity", "medium")
        category_meta = CITY_ISSUE_CATEGORIES.get(category, {})
        severity_meta = SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["medium"])
        color = severity_meta["color"]
        radius = 6 + severity_meta["weight"] * 2
        issue_type_label = city_issue_type_label(props.get("issue_type"))

        popup_children = []
        image = props.get("representative_image", "")
        if image and image != "[cached]":
            popup_children.append(
                html.Img(
                    src=f"data:image/jpeg;base64,{image}",
                    style={"width": "280px", "borderRadius": "4px", "marginBottom": "8px"},
                )
            )

        popup_children.extend([
            html.Div(props.get("category_label", category), style={"fontWeight": "700", "fontSize": "14px"}),
            html.Div(
                f"İlçe: {props.get('district_label', 'Bilinmiyor')}",
                style={"fontSize": "12px", "color": "#5c5950", "marginTop": "3px"},
            ),
            html.Div(
                f"Araç/Oy: {props.get('vote_summary', props.get('source_vehicle', 'Bilinmiyor'))}",
                style={"fontSize": "12px", "color": "#5c5950", "marginTop": "3px"},
            ),
            html.Div(
                f"Araç türleri: {', '.join(props.get('vehicle_types', [])) or props.get('source_vehicle', 'Bilinmiyor')}",
                style={"fontSize": "11px", "color": "#8a8578", "marginTop": "2px"},
            ),
            html.Div(
                issue_type_label,
                style={"fontSize": "13px", "color": "#2c2a26"},
            ),
            html.Div(
                props.get("description", ""),
                style={"fontSize": "12px", "color": "#5c5950", "marginTop": "6px"},
            ),
            html.Div(
                f"Önerilen işlem: {props.get('recommended_action', 'Saha incelemesi planlayınız')}",
                style={"fontSize": "12px", "marginTop": "6px"},
            ),
            html.Div(
                f"Öncelik: {severity_meta['label']} | Güven skoru: {props.get('confidence', 0):.0%}",
                style={"fontSize": "11px", "color": "#8a8578", "marginTop": "4px"},
            ),
        ])

        layers.append(
            dl.CircleMarker(
                center=[lat, lon],
                radius=radius,
                color="white",
                weight=2,
                fillColor=color,
                fillOpacity=0.9,
                children=[
                    dl.Tooltip(
                        f"{severity_meta['label']} | {props.get('category_label', category)} | "
                        f"{issue_type_label}"
                    ),
                    dl.Popup(html.Div(popup_children, style={"maxWidth": "300px"}), maxWidth=330),
                ],
            )
        )

    return layers


def build_issue_legend() -> html.Div:
    """Floating severity legend for the city issue map."""
    items = []
    for severity, meta in SEVERITY_LEVELS.items():
        items.append(
            html.Span([
                html.Span("●", style={"color": meta["color"], "fontSize": "14px"}),
                f" {meta['label']} ",
            ], style={"marginRight": "8px"})
        )

    return html.Div([
        html.Div("Öncelik Düzeyi", style={"fontWeight": "700", "fontSize": "0.75rem"}),
        html.Div(items, style={"fontSize": "0.72rem"}),
    ], style={
        "position": "absolute",
        "bottom": "10px",
        "right": "10px",
        "background": "rgba(255,255,255,0.92)",
        "padding": "7px 10px",
        "borderRadius": "4px",
        "zIndex": "1000",
        "border": "1px solid #ddd9d1",
    })


def calculate_geojson_bounds(geojson: dict, padding: float = 0.005):
    """Calculate Dash Leaflet bounds from Point/LineString/MultiLineString GeoJSON."""
    lats, lons = [], []
    for feature in geojson.get("features", []):
        geom = feature.get("geometry", {})
        coords = geom.get("coordinates", [])
        if geom.get("type") == "Point" and len(coords) >= 2:
            lons.append(coords[0])
            lats.append(coords[1])
        elif geom.get("type") == "LineString":
            for coord in coords:
                if len(coord) >= 2:
                    lons.append(coord[0])
                    lats.append(coord[1])
        elif geom.get("type") == "MultiLineString":
            for line in coords:
                for coord in line:
                    if len(coord) >= 2:
                        lons.append(coord[0])
                        lats.append(coord[1])

    if not lats:
        return MUGLA_BOUNDS
    return [
        [min(lats) - padding, min(lons) - padding],
        [max(lats) + padding, max(lons) + padding],
    ]


# Compatibility wrappers for older imports.
def build_condition_layer(geojson: dict) -> list:
    return build_issue_layer(geojson)


def create_road_map(road_data: dict, facilities_data: dict | None = None, condition_data: list | None = None) -> dict:
    return {
        "children": base_map_children(),
        "center": MUGLA_CENTER,
        "zoom": DEFAULT_ZOOM,
        "bounds": MUGLA_BOUNDS,
    }
