"""Headless dark-mode Matplotlib PNG chart renderers."""

from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")

from matplotlib import pyplot as plt
from matplotlib.figure import Figure

from activity_tracker.models import WeeklyReport

_BG_COLOR = "#0f172a"
_PANEL_COLOR = "#1e293b"
_GRID_COLOR = "#334155"
_TEXT_COLOR = "#e2e8f0"
_MUTED_COLOR = "#94a3b8"
_PALETTE = [
    "#38bdf8",
    "#22c55e",
    "#a855f7",
    "#f59e0b",
    "#f43f5e",
    "#14b8a6",
    "#ec4899",
    "#eab308",
]


def _style_axes(fig: Figure, ax: plt.Axes, title: str) -> None:
    """Apply consistent dark-mode styling to a Matplotlib figure and axes."""
    fig.patch.set_facecolor(_BG_COLOR)
    ax.set_facecolor(_PANEL_COLOR)
    ax.set_title(title, color=_TEXT_COLOR, fontsize=13, fontweight="bold", pad=12)
    ax.tick_params(colors=_MUTED_COLOR, labelsize=9)
    for spine in ax.spines.values():
        spine.set_color(_GRID_COLOR)
    ax.grid(color=_GRID_COLOR, linestyle="--", linewidth=0.6, alpha=0.55)
    ax.set_axisbelow(True)


def _figure_to_png_bytes(fig: Figure) -> bytes:
    """Render a Matplotlib figure into PNG bytes and always close the figure."""
    buf = io.BytesIO()
    try:
        fig.savefig(
            buf,
            format="png",
            dpi=150,
            bbox_inches="tight",
            facecolor=fig.get_facecolor(),
        )
        return buf.getvalue()
    finally:
        plt.close(fig)


def _render_empty_chart(title: str, message: str = "No activity recorded yet") -> bytes:
    """Render an empty-state dark-mode chart rather than failing on zero data."""
    fig, ax = plt.subplots(figsize=(8.0, 4.2))
    _style_axes(fig, ax, title)
    ax.text(
        0.5,
        0.5,
        message,
        ha="center",
        va="center",
        color=_MUTED_COLOR,
        fontsize=11,
        transform=ax.transAxes,
    )
    ax.set_xticks([])
    ax.set_yticks([])
    return _figure_to_png_bytes(fig)


def render_weekly_category_chart(report: WeeklyReport) -> bytes:
    """Render horizontal bar chart of total hours spent per category."""
    if not report.category_totals or report.total_active_seconds == 0:
        return _render_empty_chart("Weekly Time by Category")

    categories = list(report.category_totals.keys())[::-1]
    hours = [report.category_totals[cat] / 3600.0 for cat in categories]
    colors = [_PALETTE[idx % len(_PALETTE)] for idx in range(len(categories))][::-1]

    fig, ax = plt.subplots(figsize=(8.5, max(3.8, 0.55 * len(categories) + 1.6)))
    _style_axes(
        fig,
        ax,
        f"Weekly Time by Category ({report.start_date} to {report.end_date})",
    )
    bars = ax.barh(categories, hours, color=colors, height=0.6)
    ax.set_xlabel("Hours", color=_TEXT_COLOR, fontsize=10)
    max_h = max(hours) if hours else 1.0
    ax.set_xlim(0, max_h * 1.18 + 0.1)

    for bar, val in zip(bars, hours, strict=True):
        ax.text(
            val + max_h * 0.02,
            bar.get_y() + bar.get_height() / 2.0,
            f"{val:.1f}h",
            va="center",
            color=_TEXT_COLOR,
            fontsize=9,
        )

    return _figure_to_png_bytes(fig)


def render_top_apps_chart(report: WeeklyReport, limit: int = 8) -> bytes:
    """Render horizontal bar chart of top applications colored by productivity."""
    apps = report.top_apps[: max(1, limit)]
    if not apps or report.total_active_seconds == 0:
        return _render_empty_chart("Top Applications")

    reversed_apps = list(reversed(apps))
    labels = [app.app_name for app in reversed_apps]
    minutes = [app.total_seconds / 60.0 for app in reversed_apps]
    colors = ["#22c55e" if app.is_productive else "#f43f5e" for app in reversed_apps]

    fig, ax = plt.subplots(figsize=(8.5, max(3.8, 0.52 * len(labels) + 1.6)))
    _style_axes(fig, ax, f"Top {len(apps)} Applications (Green = Productive)")
    bars = ax.barh(labels, minutes, color=colors, height=0.6)
    ax.set_xlabel("Minutes", color=_TEXT_COLOR, fontsize=10)
    max_m = max(minutes) if minutes else 1.0
    ax.set_xlim(0, max_m * 1.18 + 1.0)

    for bar, val in zip(bars, minutes, strict=True):
        ax.text(
            val + max_m * 0.02,
            bar.get_y() + bar.get_height() / 2.0,
            f"{val:.0f}m",
            va="center",
            color=_TEXT_COLOR,
            fontsize=9,
        )

    return _figure_to_png_bytes(fig)


def render_hourly_focus_chart(report: WeeklyReport) -> bytes:
    """Render 24-hour stacked bar chart showing productive vs non-productive focus."""
    if report.total_active_seconds == 0:
        return _render_empty_chart("Hourly Focus Distribution")

    hours = [bucket.hour for bucket in report.hourly_focus]
    prod_mins = [bucket.productive_seconds / 60.0 for bucket in report.hourly_focus]
    non_prod_mins = [
        max(0, bucket.total_seconds - bucket.productive_seconds) / 60.0
        for bucket in report.hourly_focus
    ]

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    _style_axes(fig, ax, "Hourly Focus Distribution (Productive vs Non-Productive)")
    ax.bar(hours, prod_mins, color="#38bdf8", label="Productive", width=0.72)
    ax.bar(
        hours,
        non_prod_mins,
        bottom=prod_mins,
        color="#f59e0b",
        label="Non-Productive",
        width=0.72,
    )
    ax.set_xticks(hours)
    ax.set_xticklabels([f"{h:02d}" for h in hours], fontsize=8)
    ax.set_xlabel("Hour of Day", color=_TEXT_COLOR, fontsize=10)
    ax.set_ylabel("Minutes", color=_TEXT_COLOR, fontsize=10)

    legend = ax.legend(facecolor=_PANEL_COLOR, edgecolor=_GRID_COLOR, labelcolor=_TEXT_COLOR)
    if legend is not None:
        legend.set_frame_on(True)

    return _figure_to_png_bytes(fig)
