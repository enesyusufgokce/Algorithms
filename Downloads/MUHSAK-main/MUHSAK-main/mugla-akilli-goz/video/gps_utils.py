"""GPS parsing and GPS-to-frame matching utilities."""

import json
import math
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone


GPX_NS = "{http://www.topografix.com/GPX/1/1}"
GPS_EXTENSIONS = (".gpx", ".geojson", ".json")
TIME_KEYS = (
    "time",
    "timestamp",
    "datetime",
    "dateTime",
    "DateTime",
    "captured_at",
    "gps_time",
    "gpstime",
)
COORD_TIME_KEYS = ("coordTimes", "coordinateTimes", "times", "timestamps")


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return distance in metres between two GPS coordinates."""
    R = 6_371_000  # Earth radius in metres
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def parse_gpx(gpx_path: str) -> list[dict]:
    """Parse GPX file, extract trackpoints with lat, lon, elevation, time."""
    tree = ET.parse(gpx_path)
    root = tree.getroot()

    trackpoints = []
    
    # Handle both namespaced and non-namespaced GPX files
    def get_tag(element_name):
        return [element_name, f"{GPX_NS}{element_name}"]

    for trkpt in root.iter():
        # Strip namespace if present to match 'trkpt' easily, or just check both
        tag_name = trkpt.tag.split("}")[-1]
        if tag_name == "trkpt":
            lat = float(trkpt.attrib["lat"])
            lon = float(trkpt.attrib["lon"])

            ele_el = None
            for child in trkpt:
                if child.tag.split("}")[-1] == "ele":
                    ele_el = child
                    break
            elevation = float(ele_el.text) if ele_el is not None else None

            time_el = None
            for child in trkpt:
                if child.tag.split("}")[-1] == "time":
                    time_el = child
                    break
            
            time_obj = None
            if time_el is not None:
                ts = time_el.text.replace("Z", "+00:00")
                time_obj = datetime.fromisoformat(ts)

            trackpoints.append({
                "lat": lat,
                "lon": lon,
                "elevation": elevation,
                "time": time_obj,
            })

    return trackpoints


def parse_geojson(geojson_path: str) -> list[dict]:
    """Parse GeoJSON into trackpoints with lat, lon, elevation, and time keys.

    GeoJSON coordinates are expected in the standard [lon, lat] order. Time is
    optional; when it is absent, the video pipeline maps frames along the route
    by their order/duration instead of timestamp interpolation.
    """
    with open(geojson_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    trackpoints: list[dict] = []
    _extract_geojson_trackpoints(data, {}, trackpoints)
    return trackpoints


def parse_gps_path(gps_path: str) -> list[dict]:
    """Parse a GPX/GeoJSON file or a directory containing GPS files."""
    if os.path.isfile(gps_path):
        return _parse_gps_file(gps_path)

    if not os.path.isdir(gps_path):
        raise FileNotFoundError(f"GPS path not found: {gps_path}")

    gps_files = sorted(
        f for f in os.listdir(gps_path)
        if f.lower().endswith(GPS_EXTENSIONS)
    )

    if not gps_files:
        raise FileNotFoundError(f"No GPX or GeoJSON files found in: {gps_path}")

    print(f"  Found {len(gps_files)} GPS files in {gps_path}")

    all_trackpoints = []
    for gps_file in gps_files:
        full_path = os.path.join(gps_path, gps_file)
        tps = _parse_gps_file(full_path)
        all_trackpoints.extend(tps)
        print(f"    {gps_file}: {len(tps)} trackpoints")

    if any(tp.get("time") for tp in all_trackpoints):
        all_trackpoints.sort(
            key=lambda tp: tp["time"].timestamp() if tp.get("time") else float("inf")
        )
    return all_trackpoints


def parse_gpx_folder(gpx_path: str) -> list[dict]:
    """Backward-compatible wrapper for parsing GPX or GeoJSON GPS inputs."""
    return parse_gps_path(gpx_path)


def _parse_gps_file(gps_file: str) -> list[dict]:
    ext = os.path.splitext(gps_file)[1].lower()
    if ext == ".gpx":
        return parse_gpx(gps_file)
    if ext in (".geojson", ".json"):
        return parse_geojson(gps_file)
    raise ValueError(f"Unsupported GPS file type: {gps_file}")


def _extract_geojson_trackpoints(obj: dict, inherited_props: dict, out: list[dict]) -> None:
    obj_type = obj.get("type")

    if obj_type == "FeatureCollection":
        collection_props = {**inherited_props, **obj.get("properties", {})}
        for feature in obj.get("features", []):
            _extract_geojson_trackpoints(feature, collection_props, out)
        return

    if obj_type == "Feature":
        props = {**inherited_props, **obj.get("properties", {})}
        geom = obj.get("geometry")
        if geom:
            _extract_geojson_trackpoints(geom, props, out)
        else:
            point = _trackpoint_from_properties(props)
            if point:
                out.append(point)
        return

    if obj_type == "GeometryCollection":
        for geom in obj.get("geometries", []):
            _extract_geojson_trackpoints(geom, inherited_props, out)
        return

    coords = obj.get("coordinates")
    if not coords:
        point = _trackpoint_from_properties(inherited_props)
        if point:
            out.append(point)
        return

    if obj_type == "Point":
        point = _trackpoint_from_coordinate(coords, inherited_props)
        if point:
            out.append(point)
    elif obj_type == "MultiPoint":
        for coord in coords:
            point = _trackpoint_from_coordinate(coord, inherited_props)
            if point:
                out.append(point)
    elif obj_type == "LineString":
        _append_linestring_trackpoints(coords, inherited_props, out)
    elif obj_type == "MultiLineString":
        times = _coordinate_times(inherited_props)
        for idx, line in enumerate(coords):
            line_props = inherited_props
            if isinstance(times, list) and idx < len(times) and isinstance(times[idx], list):
                line_props = {**inherited_props, "_coordinate_times": times[idx]}
            _append_linestring_trackpoints(line, line_props, out)
    elif obj_type == "Polygon":
        # Use polygon rings as ordered GPS traces when supplied as a route area.
        for ring in coords:
            _append_linestring_trackpoints(ring, inherited_props, out)
    elif obj_type == "MultiPolygon":
        for polygon in coords:
            for ring in polygon:
                _append_linestring_trackpoints(ring, inherited_props, out)


def _append_linestring_trackpoints(coords: list, props: dict, out: list[dict]) -> None:
    times = _coordinate_times(props)
    for idx, coord in enumerate(coords):
        time_value = None
        if isinstance(times, list) and idx < len(times):
            time_value = times[idx]
        point = _trackpoint_from_coordinate(coord, props, time_value)
        if point:
            out.append(point)


def _coordinate_times(props: dict):
    if "_coordinate_times" in props:
        return props["_coordinate_times"]
    for key in COORD_TIME_KEYS:
        if key in props:
            return props[key]
    return None


def _trackpoint_from_coordinate(coord, props: dict, time_value=None) -> dict | None:
    if not isinstance(coord, (list, tuple)) or len(coord) < 2:
        return None
    try:
        lon = float(coord[0])
        lat = float(coord[1])
    except (TypeError, ValueError):
        return None

    # Only swap when standard GeoJSON order would be impossible.
    if abs(lat) > 90 and abs(lon) <= 90:
        lat, lon = lon, lat
    if abs(lat) > 90 or abs(lon) > 180:
        return None

    elevation = None
    if len(coord) >= 3:
        try:
            elevation = float(coord[2])
        except (TypeError, ValueError):
            elevation = None
    if elevation is None:
        for key in ("elevation", "ele", "altitude", "alt"):
            if key in props:
                try:
                    elevation = float(props[key])
                except (TypeError, ValueError):
                    elevation = None
                break

    return {
        "lat": lat,
        "lon": lon,
        "elevation": elevation,
        "time": _parse_time(time_value if time_value is not None else _first_time_value(props)),
    }


def _trackpoint_from_properties(props: dict) -> dict | None:
    lat = _first_present(props, ("lat", "latitude", "Latitude", "y"))
    lon = _first_present(props, ("lon", "lng", "longitude", "Longitude", "x"))
    if lat is None or lon is None:
        return None
    return _trackpoint_from_coordinate([lon, lat], props)


def _first_present(props: dict, keys: tuple[str, ...]):
    for key in keys:
        if key in props and props[key] not in (None, ""):
            return props[key]
    return None


def _first_time_value(props: dict):
    return _first_present(props, TIME_KEYS)


def _parse_time(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 10_000_000_000:
            timestamp /= 1000
        return datetime.fromtimestamp(timestamp, timezone.utc)
    if not isinstance(value, str):
        return None

    text = value.strip()
    if not text:
        return None
    try:
        timestamp = float(text)
        if timestamp > 10_000_000_000:
            timestamp /= 1000
        return datetime.fromtimestamp(timestamp, timezone.utc)
    except ValueError:
        pass

    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None



def get_trackpoints_between(
    trackpoints: list[dict],
    start_epoch: float,
    end_epoch: float,
) -> list[list[float]]:
    """Get all timed GPS trackpoints between two timestamps as [lon, lat] coordinates.

    Returns all trackpoints whose time falls between start_epoch and end_epoch
    (inclusive), as [lon, lat] pairs suitable for GeoJSON coordinates.

    This is critical for building dense LineStrings that follow the actual road
    rather than drawing straight lines between frame GPS points.

    Args:
        trackpoints: list of trackpoint dicts from parse_gps_path,
            each containing 'lat', 'lon', and 'time' (datetime) keys.
        start_epoch: start of the time window (seconds since Unix epoch, inclusive).
        end_epoch: end of the time window (seconds since Unix epoch, inclusive).

    Returns:
        List of [lon, lat] pairs (GeoJSON coordinate order) for every trackpoint
        whose timestamp falls within the window.  Empty list if none match.
    """
    coords: list[list[float]] = []
    for tp in trackpoints:
        t = tp.get("time")
        if t is None:
            continue
        ts = t.timestamp()
        if start_epoch <= ts <= end_epoch:
            coords.append([tp["lon"], tp["lat"]])
    return coords


def get_trackpoints_between_fraction(
    trackpoints: list[dict],
    start_fraction: float,
    end_fraction: float,
) -> list[list[float]]:
    """Get route coordinates between two fractions for untimed GeoJSON tracks."""
    if not trackpoints:
        return []

    start_fraction = max(0.0, min(1.0, start_fraction))
    end_fraction = max(0.0, min(1.0, end_fraction))
    if start_fraction > end_fraction:
        start_fraction, end_fraction = end_fraction, start_fraction

    cumulative = _cumulative_distances(trackpoints)
    total_m = cumulative[-1] if cumulative else 0.0
    if total_m <= 0:
        tp = trackpoints[0]
        return [[tp["lon"], tp["lat"]]]

    start_m = total_m * start_fraction
    end_m = total_m * end_fraction
    coords = []

    coords.append(_interpolate_route_by_distance(trackpoints, cumulative, start_m)[:2])
    for tp, dist_m in zip(trackpoints, cumulative):
        if start_m < dist_m < end_m:
            coords.append([tp["lon"], tp["lat"]])
    coords.append(_interpolate_route_by_distance(trackpoints, cumulative, end_m)[:2])

    deduped = []
    for coord in coords:
        if not deduped or coord != deduped[-1]:
            deduped.append(coord)
    return deduped


def match_frames_to_gps(
    frames: list[dict],
    trackpoints: list[dict],
    video_start_time: str = None,
    utc_offset_hours: int = 3,
) -> list[dict]:
    """Match each frame to a GPS coordinate by timestamp interpolation.

    Args:
        frames: output from extract_frames()
        trackpoints: output from parse_gpx()
        video_start_time: local time string "2026-02-12 14:18:00" (optional)
        utc_offset_hours: local timezone offset from UTC (Turkey = 3)

    Returns: frames list with added lat, lon, elevation keys.
    """
    if not trackpoints:
        return frames

    if len(trackpoints) == 1:
        tp = trackpoints[0]
        for frame in frames:
            frame["lat"] = tp["lat"]
            frame["lon"] = tp["lon"]
            frame["elevation"] = tp.get("elevation")
            frame["gps_route_fraction"] = 0.0
            frame["gps_route_distance_m"] = 0.0
        return frames

    timed_trackpoints = sum(1 for tp in trackpoints if tp.get("time") is not None)
    if timed_trackpoints < 2:
        return _match_frames_to_route(frames, trackpoints)

    tz_local = timezone(timedelta(hours=utc_offset_hours))

    # Determine video start in UTC
    if video_start_time:
        local_dt = datetime.strptime(video_start_time, "%Y-%m-%d %H:%M:%S")
        local_dt = local_dt.replace(tzinfo=tz_local)
        start_utc = local_dt.astimezone(timezone.utc)
    else:
        # Use first timed trackpoint as approximate start.
        start_utc = next(tp["time"] for tp in trackpoints if tp.get("time") is not None)

    # Pre-compute trackpoint UTC timestamps in seconds since epoch
    tp_times = []
    for tp in trackpoints:
        if tp["time"] is not None:
            tp_times.append(tp["time"].timestamp())
        else:
            tp_times.append(None)

    start_epoch = start_utc.timestamp()

    for frame in frames:
        frame_epoch = start_epoch + frame["timestamp_sec"]
        lat, lon, ele = _interpolate_gps(frame_epoch, trackpoints, tp_times)
        frame["lat"] = lat
        frame["lon"] = lon
        frame["elevation"] = ele

    return frames


def _match_frames_to_route(frames: list[dict], trackpoints: list[dict]) -> list[dict]:
    """Map frames along an untimed route by frame timestamp/order."""
    if not frames:
        return frames

    cumulative = _cumulative_distances(trackpoints)
    total_m = cumulative[-1] if cumulative else 0.0

    timestamps = [
        f.get("timestamp_sec") for f in frames
        if isinstance(f.get("timestamp_sec"), (int, float))
    ]
    min_ts = min(timestamps) if timestamps else 0.0
    max_ts = max(timestamps) if timestamps else 0.0
    duration = max_ts - min_ts
    last_index = max(1, len(frames) - 1)

    for idx, frame in enumerate(frames):
        ts = frame.get("timestamp_sec")
        if duration > 0 and isinstance(ts, (int, float)):
            fraction = (ts - min_ts) / duration
        else:
            fraction = idx / last_index
        fraction = max(0.0, min(1.0, fraction))

        if total_m > 0:
            lon, lat, ele, route_m = _interpolate_route_by_distance(
                trackpoints, cumulative, total_m * fraction
            )
        else:
            tp = trackpoints[0]
            lon, lat, ele, route_m = tp["lon"], tp["lat"], tp.get("elevation"), 0.0

        frame["lat"] = lat
        frame["lon"] = lon
        frame["elevation"] = ele
        frame["gps_route_fraction"] = fraction
        frame["gps_route_distance_m"] = route_m

    return frames


def _cumulative_distances(trackpoints: list[dict]) -> list[float]:
    cumulative = [0.0]
    for i in range(1, len(trackpoints)):
        prev = trackpoints[i - 1]
        curr = trackpoints[i]
        cumulative.append(
            cumulative[-1] + haversine(
                prev["lat"], prev["lon"],
                curr["lat"], curr["lon"],
            )
        )
    return cumulative


def _interpolate_route_by_distance(
    trackpoints: list[dict],
    cumulative: list[float],
    target_m: float,
) -> tuple[float, float, float | None, float]:
    """Return lon, lat, elevation, and route distance for a target route metre."""
    if not trackpoints:
        return 0.0, 0.0, None, 0.0
    if len(trackpoints) == 1 or not cumulative:
        tp = trackpoints[0]
        return tp["lon"], tp["lat"], tp.get("elevation"), 0.0

    total_m = cumulative[-1]
    target_m = max(0.0, min(total_m, target_m))

    for i in range(1, len(trackpoints)):
        seg_start = cumulative[i - 1]
        seg_end = cumulative[i]
        if target_m <= seg_end:
            if seg_end == seg_start:
                tp = trackpoints[i]
                return tp["lon"], tp["lat"], tp.get("elevation"), target_m

            frac = (target_m - seg_start) / (seg_end - seg_start)
            prev = trackpoints[i - 1]
            curr = trackpoints[i]
            lon = prev["lon"] + frac * (curr["lon"] - prev["lon"])
            lat = prev["lat"] + frac * (curr["lat"] - prev["lat"])

            ele = None
            if prev.get("elevation") is not None and curr.get("elevation") is not None:
                ele = prev["elevation"] + frac * (curr["elevation"] - prev["elevation"])
            return lon, lat, ele, target_m

    tp = trackpoints[-1]
    return tp["lon"], tp["lat"], tp.get("elevation"), total_m


def _interpolate_gps(
    target_epoch: float,
    trackpoints: list[dict],
    tp_times: list[float],
) -> tuple[float, float, float | None]:
    """Find the two nearest trackpoints and linearly interpolate."""
    if len(trackpoints) == 1:
        tp = trackpoints[0]
        return tp["lat"], tp["lon"], tp.get("elevation")

    best_idx = 0
    best_diff = abs(tp_times[0] - target_epoch) if tp_times[0] else float("inf")

    for i, t in enumerate(tp_times):
        if t is None:
            continue
        diff = abs(t - target_epoch)
        if diff < best_diff:
            best_diff = diff
            best_idx = i

    # Find neighbor for interpolation
    if best_idx == 0:
        neighbor = 1
    elif best_idx == len(trackpoints) - 1:
        neighbor = best_idx - 1
    else:
        # Pick the neighbor on the side closer to the target
        diff_prev = abs(tp_times[best_idx - 1] - target_epoch) if tp_times[best_idx - 1] else float("inf")
        diff_next = abs(tp_times[best_idx + 1] - target_epoch) if tp_times[best_idx + 1] else float("inf")
        neighbor = best_idx - 1 if diff_prev < diff_next else best_idx + 1

    t1 = tp_times[best_idx]
    t2 = tp_times[neighbor]
    if t1 is None or t2 is None or t1 == t2:
        tp = trackpoints[best_idx]
        return tp["lat"], tp["lon"], tp["elevation"]

    # Interpolation factor
    frac = (target_epoch - t1) / (t2 - t1)
    frac = max(0.0, min(1.0, frac))  # clamp

    tp1 = trackpoints[best_idx]
    tp2 = trackpoints[neighbor]
    lat = tp1["lat"] + frac * (tp2["lat"] - tp1["lat"])
    lon = tp1["lon"] + frac * (tp2["lon"] - tp1["lon"])

    ele = None
    if tp1["elevation"] is not None and tp2["elevation"] is not None:
        ele = tp1["elevation"] + frac * (tp2["elevation"] - tp1["elevation"])

    return lat, lon, ele
