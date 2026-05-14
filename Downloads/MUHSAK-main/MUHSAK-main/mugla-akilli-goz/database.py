"""PostgreSQL/PostGIS access for registered field survey data."""

from __future__ import annotations

import os
import json
import tempfile
import uuid
from datetime import datetime, timezone
from typing import Any

from config.parameters import CITY_ISSUE_CATEGORIES, SEVERITY_LEVELS, city_issue_type_label

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - keeps the Dash demo usable before install.
    psycopg = None
    dict_row = None


DB_DATASET_PREFIX = "db:"


def is_database_configured() -> bool:
    """Return whether database settings are available."""
    return bool(os.environ.get("DATABASE_URL") or os.environ.get("PGDATABASE"))


def is_database_dataset_value(value: str | None) -> bool:
    """Return whether a dropdown value points to a PostgreSQL dataset."""
    return bool(value and value.startswith(DB_DATASET_PREFIX))


def database_dataset_id(value: str) -> str:
    """Strip the UI prefix from a database dataset value."""
    return value.removeprefix(DB_DATASET_PREFIX)


def _connect():
    if psycopg is None:
        raise RuntimeError("psycopg kurulu değil. `pip install psycopg[binary]` çalıştırın.")
    if os.environ.get("DATABASE_URL"):
        return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)
    return psycopg.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ.get("PGDATABASE"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
        row_factory=dict_row,
    )


def list_field_datasets() -> list[dict[str, Any]]:
    """Load registered field survey datasets for the dropdown."""
    if not is_database_configured() or psycopg is None:
        return []

    query = """
        SELECT
            id,
            name,
            district_label,
            collection_start,
            collection_end
        FROM field_datasets
        WHERE is_active = TRUE
        ORDER BY collection_start DESC NULLS LAST, name
    """
    try:
        with _connect() as conn:
            rows = conn.execute(query).fetchall()
    except Exception:
        return []

    datasets = []
    for row in rows:
        period = ""
        if row.get("collection_start") and row.get("collection_end"):
            period = f" | {row['collection_start']:%d.%m.%Y} - {row['collection_end']:%d.%m.%Y}"
        district = f"{row['district_label']} | " if row.get("district_label") else ""
        datasets.append({
            "label": f"{district}{row['name']}{period}",
            "value": f"{DB_DATASET_PREFIX}{row['id']}",
            "clips_dir": "",
            "gpx_path": "",
            "clip_count": 0,
            "total_size_mb": 0,
            "has_cache": True,
            "source": "database",
        })
    return datasets


def list_analysis_vehicles() -> list[dict[str, Any]]:
    """Load vehicles that can be used for video analysis."""
    if not is_database_configured() or psycopg is None:
        return []

    query = """
        SELECT
            id,
            display_name,
            vehicle_type,
            plate
        FROM vehicles
        WHERE is_active = TRUE
        ORDER BY display_name
    """
    try:
        with _connect() as conn:
            rows = conn.execute(query).fetchall()
    except Exception:
        return []

    return [
        {
            "label": f"{row['display_name']} - {row['vehicle_type']}",
            "value": row["id"],
            "vehicle_type": row["vehicle_type"],
            "plate": row.get("plate"),
        }
        for row in rows
    ]


def export_vehicle_gps_geojson(vehicle_id: str) -> str | None:
    """Export a vehicle GPS track from PostgreSQL to a temporary GeoJSON file."""
    if not is_database_configured() or psycopg is None:
        return None

    query = """
        SELECT
            recorded_at,
            ST_X(geom) AS lon,
            ST_Y(geom) AS lat
        FROM vehicle_gps_points
        WHERE vehicle_id = %s
        ORDER BY recorded_at
    """
    try:
        with _connect() as conn:
            rows = conn.execute(query, (vehicle_id,)).fetchall()
    except Exception:
        return None

    if not rows:
        return None

    feature = {
        "type": "Feature",
        "properties": {
            "vehicle_id": vehicle_id,
            "coordTimes": [row["recorded_at"].isoformat() for row in rows],
        },
        "geometry": {
            "type": "LineString",
            "coordinates": [[row["lon"], row["lat"]] for row in rows],
        },
    }
    fd, path = tempfile.mkstemp(prefix=f"{vehicle_id}_gps_", suffix=".geojson")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": [feature]}, f, ensure_ascii=False)
    return path


def save_analysis_result(
    vehicle_id: str,
    vehicle_type: str,
    video_path: str,
    result: dict[str, Any],
) -> str | None:
    """Persist a completed video analysis as a registered field dataset."""
    if not is_database_configured() or psycopg is None:
        return None

    dataset_id = f"analysis-{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc)
    dataset_name = f"{vehicle_id} araç kamerası analizi - {now:%d.%m.%Y %H:%M}"
    features = (result.get("issues_geojson") or result.get("geojson") or {}).get("features", [])

    try:
        with _connect() as conn:
            conn.execute(
                """
                INSERT INTO field_datasets (
                    id, name, collection_start, collection_end, institutional_scope
                )
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    dataset_id,
                    dataset_name,
                    now,
                    now,
                    f"{vehicle_id} aracı için video analizi sonucu otomatik oluşturulan saha kaydı",
                ),
            )
            for index, feature in enumerate(features, start=1):
                props = feature.get("properties", {})
                coords = feature.get("geometry", {}).get("coordinates", [None, None])
                if len(coords) < 2 or coords[0] is None or coords[1] is None:
                    continue
                issue_id = f"{dataset_id}-issue-{index:04d}"
                category = props.get("category", "safety_hazard")
                severity = props.get("severity", "medium")
                issue_type = props.get("issue_type", "visible_issue")
                conn.execute(
                    """
                    INSERT INTO field_issues (
                        id, dataset_id, category, category_label, issue_type, issue_type_label,
                        severity, severity_label, severity_weight, confidence, description,
                        recommended_action, location_label, district, district_label, geom
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326)
                    )
                    """,
                    (
                        issue_id,
                        dataset_id,
                        category,
                        props.get("category_label") or CITY_ISSUE_CATEGORIES.get(category, {}).get("label", category),
                        issue_type,
                        props.get("issue_type_label") or city_issue_type_label(issue_type),
                        severity,
                        props.get("severity_label") or SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["medium"])["label"],
                        props.get("severity_weight") or SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["medium"])["weight"],
                        props.get("confidence", 0),
                        props.get("description", ""),
                        props.get("recommended_action", ""),
                        props.get("location_label"),
                        props.get("district"),
                        props.get("district_label"),
                        coords[0],
                        coords[1],
                    ),
                )
                observations = props.get("observations") or [{
                    "vehicle_id": vehicle_id,
                    "vehicle_type": vehicle_type,
                    "pass_id": "analysis-pass-1",
                    "observed_at": now.isoformat(),
                    "detected": True,
                }]
                for observation in observations:
                    conn.execute(
                        """
                        INSERT INTO field_observations (
                            dataset_id, issue_id, vehicle_id, vehicle_type, pass_id, observed_at, detected
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            dataset_id,
                            issue_id,
                            observation.get("vehicle_id") or vehicle_id,
                            observation.get("vehicle_type") or vehicle_type,
                            observation.get("pass_id"),
                            observation.get("observed_at") or now,
                            observation.get("detected", True),
                        ),
                    )
            conn.commit()
    except Exception:
        return None

    return dataset_id


def load_field_dataset(dataset_id: str) -> dict[str, Any] | None:
    """Load a PostgreSQL field dataset as the app's GeoJSON-like structure."""
    if not is_database_configured() or psycopg is None:
        return None

    dataset_query = """
        SELECT
            id,
            name,
            district,
            district_label,
            collection_start,
            collection_end,
            institutional_scope
        FROM field_datasets
        WHERE id = %s
    """
    issue_query = """
        SELECT
            id,
            category,
            category_label,
            issue_type,
            issue_type_label,
            severity,
            severity_label,
            severity_weight,
            confidence,
            description,
            recommended_action,
            location_label,
            district,
            district_label,
            ST_X(geom) AS lon,
            ST_Y(geom) AS lat
        FROM field_issues
        WHERE dataset_id = %s
        ORDER BY severity_weight DESC, confidence DESC
    """
    observation_query = """
        SELECT
            issue_id,
            vehicle_id,
            vehicle_type,
            pass_id,
            observed_at,
            detected
        FROM field_observations
        WHERE dataset_id = %s
        ORDER BY observed_at
    """
    try:
        with _connect() as conn:
            dataset = conn.execute(dataset_query, (dataset_id,)).fetchone()
            if not dataset:
                return None
            issues = conn.execute(issue_query, (dataset_id,)).fetchall()
            observations = conn.execute(observation_query, (dataset_id,)).fetchall()
    except Exception:
        return None

    observations_by_issue: dict[str, list[dict[str, Any]]] = {}
    for observation in observations:
        item = dict(observation)
        if item.get("observed_at"):
            item["observed_at"] = item["observed_at"].isoformat()
        observations_by_issue.setdefault(item["issue_id"], []).append(item)

    features = []
    priority_actions = []
    for issue in issues:
        props = {
            "issue_id": issue["id"],
            "category": issue["category"],
            "category_label": issue["category_label"],
            "issue_type": issue["issue_type"],
            "issue_type_label": issue["issue_type_label"],
            "severity": issue["severity"],
            "severity_label": issue["severity_label"],
            "severity_weight": issue["severity_weight"],
            "confidence": issue["confidence"],
            "description": issue["description"],
            "recommended_action": issue["recommended_action"],
            "location_label": issue["location_label"],
            "district": issue["district"],
            "district_label": issue["district_label"],
            "source_dataset": dataset_id,
            "source_dataset_label": dataset["name"],
            "source_vehicle": "Veritabanı saha kaydı",
            "observations": observations_by_issue.get(issue["id"], []),
        }
        features.append({
            "type": "Feature",
            "properties": props,
            "geometry": {"type": "Point", "coordinates": [issue["lon"], issue["lat"]]},
        })
        priority_actions.append(props)

    issues_geojson = {"type": "FeatureCollection", "features": features}
    collection_period = "-"
    if dataset.get("collection_start") and dataset.get("collection_end"):
        collection_period = f"{dataset['collection_start']:%d.%m.%Y %H:%M} - {dataset['collection_end']:%d.%m.%Y %H:%M}"
    return {
        "issues_geojson": issues_geojson,
        "geojson": issues_geojson,
        "priority_actions": priority_actions,
        "panel_data": {
            "high_priority_issues": sum(1 for issue in issues if issue["severity"] in {"critical", "high"}),
            "distance_km": 0,
            "frames_assessed": len(observations),
        },
        "metadata": {
            "issues_count": len(features),
            "total_distance_km": 0,
            "frames_sent_to_vision": len(observations),
            "source": "saved_field_survey",
            "dataset_label": dataset["name"],
            "collection_period": collection_period,
            "institutional_scope": dataset.get("institutional_scope") or "Veritabanından gelen kayıtlı saha verisi",
            "validation_rule": "Tespit güveni, seçili filtreler sonrası kalan var/yok geçiş oylarından yeniden hesaplanır.",
        },
    }
