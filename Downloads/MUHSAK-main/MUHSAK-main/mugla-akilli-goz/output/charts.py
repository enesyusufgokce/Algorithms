"""Charts for Muğla municipal field detections."""

from __future__ import annotations

from collections import Counter

import plotly.graph_objects as go

from config.parameters import CITY_ISSUE_CATEGORIES, MUGLA_DISTRICTS, SEVERITY_LEVELS, city_issue_type_label


MAG_COLORS = ["#2d5f4a", "#3d8b6e", "#9a6b2f", "#3a5a80", "#a83a2f", "#6b8f71", "#c4956a"]
MAG_COST_COLOR = "#a83a2f"
MAG_BENEFIT_COLOR = "#2d5f4a"
MAG_NPV_COLOR = "#9a6b2f"
MAG_CHART_LAYOUT = dict(
    font=dict(family="Source Sans 3, sans-serif", size=12, color="#2c2a26"),
    paper_bgcolor="white",
    plot_bgcolor="white",
    margin=dict(l=50, r=20, t=45, b=55),
    title=dict(font=dict(family="Libre Franklin, sans-serif", size=15, color="#2c2a26"), x=0, xanchor="left"),
    xaxis=dict(gridcolor="#f0eeea", linecolor="#ddd9d1"),
    yaxis=dict(gridcolor="#f0eeea", linecolor="#ddd9d1"),
)

# Backward-compatible names used by older modules.
TARA_COLORS = MAG_COLORS
TARA_COST_COLOR = MAG_COST_COLOR
TARA_BENEFIT_COLOR = MAG_BENEFIT_COLOR
TARA_NPV_COLOR = MAG_NPV_COLOR


def _apply_mag_layout(fig: go.Figure, **overrides) -> go.Figure:
    layout = {**MAG_CHART_LAYOUT, **overrides}
    fig.update_layout(**layout)
    return fig


def _apply_tara_layout(fig: go.Figure, **overrides) -> go.Figure:
    return _apply_mag_layout(fig, **overrides)


def _empty_figure(message: str) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=message, x=0.5, y=0.5, showarrow=False, font=dict(size=14, color="#8a8578"))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _apply_mag_layout(fig, height=260)


def _features(issues_geojson: dict) -> list[dict]:
    return issues_geojson.get("features", []) if issues_geojson else []


def create_category_chart(issues_geojson: dict) -> go.Figure:
    """Bar chart of issue counts by category."""
    counts = Counter()
    for feature in _features(issues_geojson):
        category = feature.get("properties", {}).get("category")
        if category:
            counts[category] += 1

    if not counts:
        return _empty_figure("Henüz saha tespiti bulunmamaktadır")

    categories = list(counts.keys())
    labels = [CITY_ISSUE_CATEGORIES.get(c, {}).get("label", c.replace("_", " ").title()) for c in categories]
    colors = [CITY_ISSUE_CATEGORIES.get(c, {}).get("color", "#607d8b") for c in categories]

    fig = go.Figure(go.Bar(
        x=labels,
        y=[counts[c] for c in categories],
        marker_color=colors,
        hovertemplate="%{x}: %{y} tespit<extra></extra>",
    ))
    return _apply_mag_layout(fig, title=dict(text="Kategori Bazında Tespitler"), yaxis_title="Tespit Sayısı", height=310)


def create_severity_chart(issues_geojson: dict) -> go.Figure:
    """Donut chart of issue counts by severity."""
    counts = Counter()
    for feature in _features(issues_geojson):
        severity = feature.get("properties", {}).get("severity", "medium")
        counts[severity] += 1

    if not counts:
        return _empty_figure("Öncelik verisi bulunmamaktadır")

    order = ["critical", "high", "medium", "low"]
    values = [counts[s] for s in order if counts[s]]
    labels = [SEVERITY_LEVELS[s]["label"] for s in order if counts[s]]
    colors = [SEVERITY_LEVELS[s]["color"] for s in order if counts[s]]

    fig = go.Figure(go.Pie(
        labels=labels,
        values=values,
        hole=0.55,
        marker=dict(colors=colors),
        textinfo="label+percent",
        hovertemplate="%{label}: %{value} tespit<extra></extra>",
    ))
    return _apply_mag_layout(fig, title=dict(text="Öncelik Dağılımı"), height=310, showlegend=False)


def create_top_issue_chart(issues_geojson: dict) -> go.Figure:
    """Horizontal bar chart for most common issue types."""
    counts = Counter()
    for feature in _features(issues_geojson):
        issue_type = feature.get("properties", {}).get("issue_type")
        if issue_type:
            counts[city_issue_type_label(issue_type)] += 1

    if not counts:
        return _empty_figure("Henüz tespit türü bulunmamaktadır")

    items = counts.most_common(8)
    labels = [label for label, _ in reversed(items)]
    values = [value for _, value in reversed(items)]
    fig = go.Figure(go.Bar(
        x=values,
        y=labels,
        orientation="h",
        marker_color="#3d8b6e",
        hovertemplate="%{y}: %{x}<extra></extra>",
    ))
    return _apply_mag_layout(fig, title=dict(text="En Sık Görülen Tespit Türleri"), xaxis_title="Tespit Sayısı", height=310)


def create_district_chart(issues_geojson: dict) -> go.Figure:
    """Horizontal bar chart of detections by Muğla district."""
    counts = Counter()
    for feature in _features(issues_geojson):
        district = feature.get("properties", {}).get("district")
        if district:
            counts[district] += 1

    if not counts:
        return _empty_figure("İlçe bazlı tespit verisi bulunmamaktadır")

    items = sorted(counts.items(), key=lambda item: item[1])
    labels = [MUGLA_DISTRICTS.get(d, {}).get("label", d.title()) for d, _ in items]
    values = [value for _, value in items]
    fig = go.Figure(go.Bar(
        x=values,
        y=labels,
        orientation="h",
        marker_color="#2a6496",
        hovertemplate="%{y}: %{x} tespit<extra></extra>",
    ))
    return _apply_mag_layout(fig, title=dict(text="İlçe Bazında Tespitler"), xaxis_title="Tespit Sayısı", height=310)


# Economic chart names retained as no-op compatibility wrappers.
def create_tornado_chart(sensitivity_results: dict) -> go.Figure:
    return _empty_figure("Ekonomik duyarlılık analizi bu belediye tespit panelinin parçası değildir")


def create_waterfall_chart(cba_results: dict) -> go.Figure:
    return _empty_figure("Fayda-maliyet analizi bu belediye tespit panelinin parçası değildir")


def create_traffic_growth_chart(cba_results: dict) -> go.Figure:
    return _empty_figure("Trafik tahmini ana saha tespit akışından kaldırılmıştır")


def create_cashflow_chart(cba_results: dict) -> go.Figure:
    return _empty_figure("Nakit akışı grafiği ana saha tespit akışından kaldırılmıştır")


def create_scenario_chart(sensitivity_results: dict) -> go.Figure:
    return _empty_figure("Senaryo grafiği ana saha tespit akışından kaldırılmıştır")
