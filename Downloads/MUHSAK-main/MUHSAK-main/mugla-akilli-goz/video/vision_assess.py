"""Municipal field detection assessment for vehicle camera footage."""

from __future__ import annotations

import base64
from collections import Counter
import copy
import json
import os
import random
import re
import time
from typing import Any

import requests

from config.parameters import CITY_ISSUE_CATEGORIES, SEVERITY_LEVELS


SEVERITY_IDS = tuple(SEVERITY_LEVELS.keys())
TARGET_ISSUE_TYPES = {
    "road_surface": {"pothole"},
    "sidewalk_accessibility": {
        "broken_sidewalk",
        "blocked_sidewalk",
        "missing_curb_ramp",
        "damaged_sidewalk",
        "sidewalk_damage",
    },
    "safety_hazard": {"roadside_obstacle"},
}
TARGET_CATEGORY_IDS = tuple(TARGET_ISSUE_TYPES.keys())
ISSUE_TYPE_ALIASES = {
    "potholes": "pothole",
    "road_pothole": "pothole",
    "surface_pothole": "pothole",
    "pavement_pothole": "pothole",
    "damaged_pavement": "pothole",
    "broken_pavement": "pothole",
    "damaged_sidewalk": "broken_sidewalk",
    "sidewalk_damage": "broken_sidewalk",
    "cracked_sidewalk": "broken_sidewalk",
    "uneven_sidewalk": "broken_sidewalk",
    "sidewalk_obstruction": "blocked_sidewalk",
    "obstructed_sidewalk": "blocked_sidewalk",
    "road_side_obstacle": "roadside_obstacle",
    "roadside_obstruction": "roadside_obstacle",
    "road_obstacle": "roadside_obstacle",
    "shoulder_obstacle": "roadside_obstacle",
}


VISION_PROMPT = f"""You are an official municipal field inspection analyst for Mugla, Turkey.

Analyse this municipal vehicle camera frame. Detect ONLY these target findings:
1. Roadside obstacle: objects or barriers on/near the carriageway or shoulder that create a safety risk.
2. Pothole: visible holes/depressions in the vehicle road surface.
3. Sidewalk condition: broken, damaged, blocked, unsafe, or inaccessible sidewalk/curb-ramp condition.

Ignore every other finding even if visible. Do NOT report traffic signs, road markings,
water accumulation, drainage, lighting, bus stops, litter, vegetation, general roughness,
or speculative hazards.

Return ONLY valid JSON, no markdown, no backticks, no explanation.
Write frame_summary, description and recommended_action in formal Turkish.

Schema:
{{
  "frame_summary": "formal Turkish sentence, max 25 words",
  "scene_context": {{
    "environment": "urban or peri_urban or rural or coastal or tourism",
    "land_use": "commercial or residential or institutional or industrial or tourism or mixed or open",
    "traffic_level": "none or low or medium or high",
    "pedestrian_activity": "none or low or medium or high"
  }},
  "issues": [
    {{
      "category": "one of: {', '.join(TARGET_CATEGORY_IDS)}",
      "issue_type": "one of: pothole, broken_sidewalk, blocked_sidewalk, missing_curb_ramp, roadside_obstacle",
      "severity": "one of: {', '.join(SEVERITY_IDS)}",
      "confidence": 0.0,
      "description": "formal Turkish visible observation, max 20 words",
      "recommended_action": "formal Turkish municipal action, max 18 words"
    }}
  ]
}}

Allowed categories:
- road_surface: ONLY pothole.
- sidewalk_accessibility: ONLY broken_sidewalk, blocked_sidewalk, or missing_curb_ramp.
- safety_hazard: ONLY roadside_obstacle.

If none of these target findings is clearly visible, return "issues": [].
Prefer zero findings over speculative or low-confidence findings."""


DEFAULT_ASSESSMENT: dict[str, Any] = {
    "frame_summary": "İşlem gerektiren belirgin bir saha tespiti bulunmamaktadır.",
    "scene_context": {
        "environment": "urban",
        "land_use": "mixed",
        "traffic_level": "medium",
        "pedestrian_activity": "low",
    },
    "issues": [],
}


def _assessment_with_api_error(error: Exception | str) -> dict:
    assessment = copy.deepcopy(DEFAULT_ASSESSMENT)
    assessment["api_error"] = str(error)
    return assessment


def _parse_model_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def assess_frame_openrouter(image_base64: str, model: str | None = None) -> dict:
    """Send one frame to OpenRouter Vision and return normalized city issues."""
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        return _assessment_with_api_error("OPENROUTER_API_KEY is not set.")

    selected_model = model or os.environ.get("OPENROUTER_MODEL", "openrouter/free")
    response = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://127.0.0.1:8050",
            "X-Title": "Mugla Akilli Goz",
        },
        json={
            "model": selected_model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": VISION_PROMPT},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{image_base64}"},
                    },
                ],
            }],
            "temperature": 0.1,
        },
        timeout=90,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"OpenRouter API error {response.status_code}: {response.text[:500]}")

    data = response.json()
    text = data["choices"][0]["message"]["content"]
    return normalize_assessment(_parse_model_json(text))


def assess_frame_gemini(image_base64: str, model: str = "gemini-2.0-flash") -> dict:
    """Send one frame to Gemini Vision and return normalized city issues."""
    import google.generativeai as genai

    api_key = os.environ.get("GEMINI_API_KEY")
    if api_key:
        genai.configure(api_key=api_key)

    for attempt in range(2):
        try:
            gemini_model = genai.GenerativeModel(model)
            image_bytes = base64.b64decode(image_base64)
            response = gemini_model.generate_content([
                VISION_PROMPT,
                {"mime_type": "image/jpeg", "data": image_bytes},
            ])
            return normalize_assessment(_parse_model_json(response.text))
        except json.JSONDecodeError:
            if attempt == 0:
                continue
            return copy.deepcopy(DEFAULT_ASSESSMENT)
        except Exception as exc:
            if attempt == 0:
                continue
            print(f"  Vision API error: {exc}")
            return _assessment_with_api_error(exc)


def assess_frame(image_base64: str, anthropic_client=None, model: str = "gemini-2.0-flash") -> dict:
    """Send one frame to the configured vision provider and return normalized city issues."""
    if os.environ.get("OPENROUTER_API_KEY"):
        for attempt in range(2):
            try:
                return assess_frame_openrouter(image_base64)
            except json.JSONDecodeError:
                if attempt == 0:
                    continue
                return copy.deepcopy(DEFAULT_ASSESSMENT)
            except Exception as exc:
                if attempt == 0:
                    continue
                print(f"  OpenRouter API error: {exc}")
                return _assessment_with_api_error(exc)

    return assess_frame_gemini(image_base64, model=model)


_MOCK_COUNTER = 0
_MOCK_ISSUES = [
    ("road_surface", "pothole", "high", "Taşıt yolunda belirgin çukur oluşumu görülmektedir.", "Yol bakım ekibine onarım kaydı açınız."),
    ("sidewalk_accessibility", "blocked_sidewalk", "high", "Kaldırım geçişi yol kenarı unsurlarla engellenmiştir.", "Engeli kaldırıp erişilebilirliği kontrol ediniz."),
    ("sidewalk_accessibility", "broken_sidewalk", "medium", "Kaldırım yüzeyinde bozulma ve yaya güvenliği riski görülmektedir.", "Kaldırım bakım-onarım kontrolü planlayınız."),
    ("sidewalk_accessibility", "missing_curb_ramp", "medium", "Kaldırım rampası eksik veya erişilebilirlik açısından yetersizdir.", "Erişilebilir kaldırım rampası düzenleyiniz."),
    ("safety_hazard", "roadside_obstacle", "critical", "Taşıt güzergahına yakın büyük bir engel bulunmaktadır.", "Acil saha müdahalesi için ekip yönlendiriniz."),
]


def assess_frame_mock(image_base64: str) -> dict:
    """Return deterministic city issues for testing without API credits."""
    global _MOCK_COUNTER
    idx = _MOCK_COUNTER
    _MOCK_COUNTER += 1

    issues = []
    category, issue_type, severity, description, action = _MOCK_ISSUES[idx % len(_MOCK_ISSUES)]
    issues.append({
        "category": category,
        "issue_type": issue_type,
        "severity": severity,
        "confidence": round(0.72 + (idx % 4) * 0.06, 2),
        "description": description,
        "recommended_action": action,
    })

    if idx % 5 == 0:
        category, issue_type, severity, description, action = _MOCK_ISSUES[(idx + 3) % len(_MOCK_ISSUES)]
        issues.append({
            "category": category,
            "issue_type": issue_type,
            "severity": severity,
            "confidence": 0.68,
            "description": description,
            "recommended_action": action,
        })

    return normalize_assessment({
        "frame_summary": f"Belediye saha taramasında {len(issues)} adet işlem gerektiren tespit belirlenmiştir.",
        "scene_context": {
            "environment": random.choice(["urban", "peri_urban", "coastal"]),
            "land_use": random.choice(["mixed", "commercial", "residential", "tourism"]),
            "traffic_level": random.choice(["low", "medium", "high"]),
            "pedestrian_activity": random.choice(["low", "medium", "high"]),
        },
        "issues": issues,
    })


def normalize_assessment(raw: dict) -> dict:
    """Validate and normalize AI output into the city issue schema."""
    result = copy.deepcopy(DEFAULT_ASSESSMENT)
    if not isinstance(raw, dict):
        return result

    result["frame_summary"] = str(raw.get("frame_summary") or result["frame_summary"])[:180]
    if isinstance(raw.get("scene_context"), dict):
        result["scene_context"].update(raw["scene_context"])

    normalized_issues = []
    for issue in raw.get("issues", []):
        if not isinstance(issue, dict):
            continue
        category = str(issue.get("category", "")).strip()
        if category not in TARGET_ISSUE_TYPES:
            continue

        severity = str(issue.get("severity", "medium")).strip().lower()
        if severity not in SEVERITY_LEVELS:
            severity = "medium"

        try:
            confidence = float(issue.get("confidence", 0.7))
        except (TypeError, ValueError):
            confidence = 0.7
        confidence = max(0.0, min(1.0, confidence))

        issue_type = str(issue.get("issue_type") or "visible_issue").strip().lower()
        issue_type = re.sub(r"[^a-z0-9_]+", "_", issue_type).strip("_") or "visible_issue"
        issue_type = ISSUE_TYPE_ALIASES.get(issue_type, issue_type)
        if issue_type not in TARGET_ISSUE_TYPES[category]:
            continue

        normalized_issues.append({
            "category": category,
            "issue_type": issue_type,
            "severity": severity,
            "confidence": round(confidence, 2),
            "description": str(issue.get("description") or "İşlem gerektiren saha tespiti belirlenmiştir.")[:220],
            "recommended_action": str(issue.get("recommended_action") or "Saha incelemesi planlayınız.")[:180],
        })

    result["issues"] = normalized_issues[:5]
    return result


def assess_road(
    frames_with_gps: list[dict],
    anthropic_client=None,
    max_frames: int = None,
    delay: float = 1.0,
    use_mock: bool = False,
    model: str = "gemini-2.0-flash",
) -> dict:
    """Assess sampled frames and return city issue summary data."""
    frames = list(frames_with_gps)

    if max_frames and len(frames) > max_frames:
        step = len(frames) / max_frames
        indices = [int(i * step) for i in range(max_frames)]
        frames = [frames[i] for i in indices]

    total = len(frames)
    for i, frame in enumerate(frames):
        if use_mock:
            assessment = assess_frame_mock(frame.get("image_base64", ""))
        else:
            assessment = assess_frame(frame.get("image_base64", ""), anthropic_client, model=model)
            if i < total - 1:
                time.sleep(delay)

        frame["assessment"] = assessment
        issue_count = len(assessment.get("issues", []))
        print(f"    Assessing frame {i + 1}/{total}... [{issue_count} issue(s)]")
        if assessment.get("api_error") and not use_mock:
            for remaining in frames[i + 1:]:
                skipped = copy.deepcopy(DEFAULT_ASSESSMENT)
                skipped["api_error"] = assessment["api_error"]
                skipped["api_skipped"] = True
                remaining["assessment"] = skipped
            break

    return {"frames": frames, "summary": summarize_assessments(frames)}


def summarize_assessments(frames: list[dict]) -> dict:
    """Build dashboard-ready counts from assessed frames."""
    category_counts: Counter[str] = Counter()
    severity_counts: Counter[str] = Counter()
    issue_type_counts: Counter[str] = Counter()
    api_errors: list[str] = []
    total_issues = 0
    high_priority = 0

    for frame in frames:
        api_error = frame.get("assessment", {}).get("api_error")
        if api_error:
            api_errors.append(api_error)
        for issue in frame.get("assessment", {}).get("issues", []):
            total_issues += 1
            category_counts[issue["category"]] += 1
            severity_counts[issue["severity"]] += 1
            issue_type_counts[issue["issue_type"]] += 1
            if issue["severity"] in ("high", "critical"):
                high_priority += 1

    return {
        "total_frames_assessed": len(frames),
        "total_issues": total_issues,
        "high_priority_issues": high_priority,
        "category_counts": dict(category_counts),
        "severity_counts": dict(severity_counts),
        "top_issue_types": dict(issue_type_counts.most_common(8)),
        "dominant_category": category_counts.most_common(1)[0][0] if category_counts else "none",
        "api_error": api_errors[0] if api_errors else None,
        "api_error_count": len(api_errors),
    }
