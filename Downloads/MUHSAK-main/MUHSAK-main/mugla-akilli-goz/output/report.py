"""Reports and exports for municipal field detections."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Optional

from config.parameters import CITY_ISSUE_CATEGORIES, MUGLA_DISTRICTS, SEVERITY_LEVELS, city_issue_type_label


def generate_city_report_markdown(video_data: Optional[dict] = None) -> str:
    """Generate a compact municipal field detection summary."""
    video_data = video_data or {}
    metadata = video_data.get("metadata", {})
    issues_geojson = video_data.get("issues_geojson") or video_data.get("geojson") or {}
    features = issues_geojson.get("features", [])
    narrative = video_data.get("narrative", "")

    category_counts = Counter(
        feat.get("properties", {}).get("category", "unknown")
        for feat in features
    )
    severity_counts = Counter(
        feat.get("properties", {}).get("severity", "medium")
        for feat in features
    )
    district_counts = Counter(
        feat.get("properties", {}).get("district", "unknown")
        for feat in features
    )

    lines = [
        "# Muğla Akıllı Göz - Saha Tespit ve İzleme Özeti",
        "",
        f"Rapor Tarihi: {datetime.now().strftime('%d %B %Y %H:%M')}",
        f"Veri Seti: {metadata.get('dataset_name', 'Bilinmiyor')}",
        f"Araç Görüntü Kaydı: {metadata.get('video_file', 'Bilinmiyor')}",
        f"Konum Verisi: {metadata.get('gps_file', metadata.get('gpx_file', 'Bilinmiyor'))}",
        "",
        "## Yönetici Özeti",
        narrative or "Özet metni bulunmamaktadır.",
        "",
        "## Temel Göstergeler",
        f"- Toplam tespit: {len(features)}",
        f"- Yüksek öncelikli tespit: {severity_counts.get('high', 0) + severity_counts.get('critical', 0)}",
        (
            f"- Kayıtlı veri paketi: {metadata.get('dataset_count', 1)}"
            if metadata.get("source") == "saved_field_survey"
            else f"- Tarama mesafesi: {metadata.get('total_distance_km', '?')} km"
        ),
        (
            f"- Geçiş kaydı: {metadata.get('frames_sent_to_vision', '?')}"
            if metadata.get("source") == "saved_field_survey"
            else f"- İncelenen görüntü karesi: {metadata.get('frames_sent_to_vision', '?')}"
        ),
        "",
        "## Kategori Dağılımı",
    ]

    if category_counts:
        for category, count in category_counts.most_common():
            label = CITY_ISSUE_CATEGORIES.get(category, {}).get("label", category.replace("_", " ").title())
            lines.append(f"- {label}: {count}")
    else:
        lines.append("- İşlem gerektiren tespit bulunmamaktadır.")

    lines.extend(["", "## İlçe Dağılımı"])
    if district_counts:
        for district, count in district_counts.most_common():
            label = MUGLA_DISTRICTS.get(district, {}).get("label", "Bilinmiyor")
            lines.append(f"- {label}: {count}")
    else:
        lines.append("- İlçe bazlı tespit bulunmamaktadır.")

    lines.extend(["", "## Öncelikli Saha İşlemleri"])
    for action in video_data.get("priority_actions", [])[:10]:
        severity_label = SEVERITY_LEVELS.get(
            action.get("severity", "medium"),
            SEVERITY_LEVELS["medium"],
        )["label"].upper()
        lines.append(
            f"- [{severity_label}] "
            f"{action.get('category_label', 'Tespit')}: "
            f"{action.get('recommended_action', 'Saha incelemesi planlayınız')} "
            f"({action.get('lat'):.5f}, {action.get('lon'):.5f})"
            if action.get("lat") is not None and action.get("lon") is not None
            else f"- [{severity_label}] {action.get('recommended_action', 'Saha incelemesi planlayınız')}"
        )

    return "\n".join(lines)


def _pdf_output_bytes(pdf) -> bytes:
    output = pdf.output(dest="S")
    if isinstance(output, str):
        return output.encode("latin-1")
    return bytes(output)


def _setup_pdf_font(pdf) -> tuple[str, bool]:
    font_candidates = [
        (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
    ]
    for regular, bold in font_candidates:
        if regular.exists() and bold.exists():
            pdf.add_font("ReportFont", "", str(regular))
            pdf.add_font("ReportFont", "B", str(bold))
            return "ReportFont", True
    return "Helvetica", False


def _safe_pdf_text(text: object, unicode_font: bool) -> str:
    value = "" if text is None else str(text)
    if unicode_font:
        return value
    return value.encode("latin-1", "replace").decode("latin-1")


def generate_city_report_pdf(video_data: Optional[dict] = None) -> bytes:
    """Generate a formatted PDF municipal field detection report."""
    from fpdf import FPDF

    video_data = video_data or {}
    metadata = video_data.get("metadata", {})
    issues_geojson = video_data.get("issues_geojson") or video_data.get("geojson") or {}
    features = issues_geojson.get("features", [])

    category_counts = Counter(feat.get("properties", {}).get("category", "unknown") for feat in features)
    severity_counts = Counter(feat.get("properties", {}).get("severity", "medium") for feat in features)
    district_counts = Counter(feat.get("properties", {}).get("district", "unknown") for feat in features)
    high_priority_count = severity_counts.get("high", 0) + severity_counts.get("critical", 0)
    observation_count = sum(feat.get("properties", {}).get("pass_count", 0) for feat in features)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(14, 14, 14)
    pdf.add_page()
    font, unicode_font = _setup_pdf_font(pdf)

    def text(value: object) -> str:
        return _safe_pdf_text(value, unicode_font)

    def section(title: str) -> None:
        pdf.ln(5)
        pdf.set_font(font, "B", 13)
        pdf.set_text_color(31, 51, 43)
        pdf.cell(0, 8, text(title), ln=True)
        pdf.set_draw_color(229, 224, 216)
        pdf.line(14, pdf.get_y(), 196, pdf.get_y())
        pdf.ln(3)

    def multi_line(value: object, height: int = 5) -> None:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, height, text(value))

    pdf.set_fill_color(31, 51, 43)
    pdf.rect(0, 0, 210, 24, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(font, "B", 16)
    pdf.set_xy(14, 7)
    pdf.cell(0, 7, text("Muğla Akıllı Göz - Kurumsal Saha Tespit Özeti"), ln=True)
    pdf.set_font(font, "", 10)
    pdf.set_x(14)
    pdf.cell(0, 6, text(f"Rapor tarihi: {datetime.now().strftime('%d.%m.%Y %H:%M')}"), ln=True)

    pdf.ln(10)
    pdf.set_text_color(44, 42, 38)
    pdf.set_font(font, "B", 11)
    pdf.cell(0, 6, text(metadata.get("dataset_label", "Kayıtlı saha verisi")), ln=True)
    pdf.set_font(font, "", 10)
    multi_line(metadata.get("institutional_scope", "Belediye saha gözlem kaydı"))
    pdf.cell(0, 5, text(f"Kayıt dönemi: {metadata.get('collection_period', '-')}"), ln=True)

    section("Temel Göstergeler")
    metrics = [
        ("Toplam tespit", len(features)),
        ("Yüksek öncelikli tespit", high_priority_count),
        (
            "Kayıtlı veri paketi" if metadata.get("source") == "saved_field_survey" else "Tarama mesafesi",
            metadata.get("dataset_count", 1) if metadata.get("source") == "saved_field_survey" else f"{metadata.get('total_distance_km', 0)} km",
        ),
        (
            "Geçiş kaydı" if metadata.get("source") == "saved_field_survey" else "İncelenen görüntü karesi",
            observation_count or metadata.get("frames_sent_to_vision", 0),
        ),
    ]
    for label, value in metrics:
        pdf.set_font(font, "B", 10)
        pdf.cell(62, 7, text(label), border=1)
        pdf.set_font(font, "", 10)
        pdf.cell(0, 7, text(value), border=1, ln=True)

    section("Kategori Dağılımı")
    if category_counts:
        for category, count in category_counts.most_common():
            label = CITY_ISSUE_CATEGORIES.get(category, {}).get("label", category)
            pdf.cell(0, 6, text(f"- {label}: {count} tespit"), ln=True)
    else:
        pdf.cell(0, 6, text("- İşlem gerektiren tespit bulunmamaktadır."), ln=True)

    section("İlçe Dağılımı")
    if district_counts:
        for district, count in district_counts.most_common():
            label = MUGLA_DISTRICTS.get(district, {}).get("label", "Bilinmiyor")
            pdf.cell(0, 6, text(f"- {label}: {count} tespit"), ln=True)
    else:
        pdf.cell(0, 6, text("- İlçe bazlı tespit bulunmamaktadır."), ln=True)

    section("Öncelikli Saha İşlemleri")
    actions = sorted(
        [feature.get("properties", {}) for feature in features],
        key=lambda props: (props.get("severity_weight", 0), props.get("confidence", 0)),
        reverse=True,
    )
    if not actions:
        pdf.cell(0, 6, text("Öncelikli saha işlemi bulunmamaktadır."), ln=True)
    for index, action in enumerate(actions[:10], start=1):
        severity = action.get("severity", "medium")
        severity_label = SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["medium"])["label"]
        issue_label = action.get("issue_type_label") or city_issue_type_label(action.get("issue_type"))
        category_label = action.get("category_label", "Tespit")
        location = action.get("location_label") or action.get("district_label") or "Konum belirtilmemiş"
        pdf.set_font(font, "B", 10)
        multi_line(f"{index}. [{severity_label}] {category_label} - {issue_label}")
        pdf.set_font(font, "", 9)
        multi_line(f"Konum: {location}")
        multi_line(f"Önerilen işlem: {action.get('recommended_action', 'Saha incelemesi planlayınız')}")
        pdf.ln(2)

    return _pdf_output_bytes(pdf)


def get_report_summary(
    cba_results: Optional[dict] = None,
    sensitivity_results: Optional[dict] = None,
    equity_results: Optional[dict] = None,
    video_data: Optional[dict] = None,
) -> str:
    """Generate a brief summary string."""
    if video_data:
        features = (video_data.get("issues_geojson") or video_data.get("geojson") or {}).get("features", [])
        return f"Saha tespit raporu {len(features)} konumlu kayıt ile oluşturuldu."
    return "Saha tespit raporu oluşturuldu."


# Compatibility wrappers for older app/import paths.
def generate_report_markdown(
    road_data: Optional[dict] = None,
    facilities_data: Optional[dict] = None,
    population_data: Optional[dict] = None,
    cba_results: Optional[dict] = None,
    sensitivity_results: Optional[dict] = None,
    equity_results: Optional[dict] = None,
    condition_data: Optional[dict] = None,
    video_data: Optional[dict] = None,
) -> str:
    return generate_city_report_markdown(video_data or {"geojson": {}, "metadata": {}})


def generate_report_pdf(
    road_data: Optional[dict] = None,
    facilities_data: Optional[dict] = None,
    population_data: Optional[dict] = None,
    cba_results: Optional[dict] = None,
    sensitivity_results: Optional[dict] = None,
    equity_results: Optional[dict] = None,
    condition_data: Optional[dict] = None,
    video_data: Optional[dict] = None,
) -> bytes:
    """Generate a PDF city intelligence report."""
    return generate_city_report_pdf(video_data)
