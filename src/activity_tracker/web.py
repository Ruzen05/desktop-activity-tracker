"""FastAPI dark-mode productivity dashboard and JSON/PNG REST API."""

from __future__ import annotations

import html
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from activity_tracker.config import Settings, get_settings
from activity_tracker.db import Database
from activity_tracker.models import WeeklyReport
from activity_tracker.services.charts import (
    render_hourly_focus_chart,
    render_top_apps_chart,
    render_weekly_category_chart,
)
from activity_tracker.services.reports import build_weekly_report, format_duration


class RuleCreateRequest(BaseModel):
    """Payload for creating or updating a custom app categorization rule."""

    app_pattern: str = Field(..., min_length=1, max_length=120)
    category: str = Field(..., min_length=1, max_length=80)
    is_productive: bool = True


async def _get_db(request: Request) -> Database:
    """Retrieve the active Database instance from FastAPI state."""
    db: Database | None = getattr(request.app.state, "db", None)
    if db is None:
        settings: Settings = getattr(request.app.state, "settings", get_settings())
        db = Database(settings.db_path)
        await db.connect()
        request.app.state.db = db
    return db


def _render_dashboard_html(report: WeeklyReport, rules_count: int) -> str:
    """Render the dark-mode HTML productivity and app activity dashboard."""
    peak_label = f"{report.peak_focus_hour:02d}:00" if report.peak_focus_hour is not None else "N/A"

    app_rows = []
    for item in report.top_apps[:12]:
        badge_cls = "badge-prod" if item.is_productive else "badge-dist"
        badge_txt = "Productive" if item.is_productive else "Non-Productive"
        app_rows.append(
            "<tr>"
            f"<td><code>{html.escape(item.app_name)}</code></td>"
            f"<td>{html.escape(item.category)}</td>"
            f"<td><span class='badge {badge_cls}'>{badge_txt}</span></td>"
            f"<td>{item.session_count}</td>"
            f"<td>{format_duration(item.total_seconds)}</td>"
            f"<td>{item.share_percent:.1f}%</td>"
            "</tr>"
        )
    if not app_rows:
        app_rows.append(
            "<tr><td colspan='6' class='empty'>No activity recorded yet. "
            "Run <code>activity-tracker seed-demo</code> or "
            "<code>activity-tracker watch</code>.</td></tr>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Desktop Activity Tracker Dashboard</title>
  <style>
    :root {{
      --bg: #0b1120;
      --surface: #111827;
      --card: #1e293b;
      --border: #334155;
      --text: #e2e8f0;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --green: #22c55e;
      --red: #f43f5e;
      --amber: #f59e0b;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }}
    .container {{
      max-width: 1220px;
      margin: 0 auto;
      padding: 28px 20px 48px;
    }}
    header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 24px;
    }}
    h1 {{
      margin: 0;
      font-size: 1.65rem;
      letter-spacing: -0.02em;
    }}
    .subtitle {{
      color: var(--muted);
      font-size: 0.92rem;
      margin-top: 4px;
    }}
    .pill {{
      background: var(--card);
      border: 1px solid var(--border);
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 0.85rem;
      color: var(--accent);
    }}
    .kpis {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 16px;
      margin-bottom: 24px;
    }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 18px;
    }}
    .kpi-label {{
      color: var(--muted);
      font-size: 0.82rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }}
    .kpi-value {{
      font-size: 1.75rem;
      font-weight: 700;
      margin-top: 6px;
      color: var(--text);
    }}
    .kpi-sub {{
      color: var(--muted);
      font-size: 0.84rem;
      margin-top: 4px;
    }}
    .charts-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
      gap: 18px;
      margin-bottom: 24px;
    }}
    .panel {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 18px;
    }}
    .panel h2 {{
      margin: 0 0 14px;
      font-size: 1.05rem;
      color: var(--text);
    }}
    .panel img {{
      width: 100%;
      height: auto;
      border-radius: 8px;
      display: block;
    }}
    .full-width {{
      grid-column: 1 / -1;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.92rem;
    }}
    th, td {{
      padding: 10px 12px;
      text-align: left;
      border-bottom: 1px solid var(--border);
    }}
    th {{
      color: var(--muted);
      font-weight: 600;
      font-size: 0.8rem;
      text-transform: uppercase;
    }}
    .badge {{
      display: inline-block;
      padding: 2px 9px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
    }}
    .badge-prod {{
      background: rgba(34, 197, 94, 0.16);
      color: var(--green);
    }}
    .badge-dist {{
      background: rgba(244, 63, 94, 0.16);
      color: var(--red);
    }}
    .empty {{
      text-align: center;
      color: var(--muted);
      padding: 24px;
    }}
    .rule-form {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      margin-top: 10px;
    }}
    input, select, button {{
      background: var(--card);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 9px 12px;
      font-size: 0.9rem;
    }}
    button {{
      background: var(--accent);
      color: #0b1120;
      font-weight: 600;
      cursor: pointer;
      border: none;
    }}
    button:hover {{ opacity: 0.92; }}
    #rule-status {{
      color: var(--green);
      font-size: 0.88rem;
      margin-left: 6px;
    }}
    code {{
      background: var(--card);
      padding: 2px 6px;
      border-radius: 5px;
      font-size: 0.86rem;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>Desktop Activity Tracker</h1>
        <div class="subtitle">
          Window: {report.start_date} to {report.end_date} ({report.days} days)
        </div>
      </div>
      <div class="pill">{rules_count} custom rule(s) active</div>
    </header>

    <section class="kpis">
      <div class="kpi">
        <div class="kpi-label">Productivity Score</div>
        <div class="kpi-value" style="color: var(--accent);">{report.productivity_score:.1f}%</div>
        <div class="kpi-sub">Goal: {report.daily_goal_minutes}m / day</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Productive Time</div>
        <div class="kpi-value" style="color: var(--green);">
          {format_duration(report.productive_seconds)}
        </div>
        <div class="kpi-sub">{report.productive_seconds:,}s logged</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Total Active Time</div>
        <div class="kpi-value">{format_duration(report.total_active_seconds)}</div>
        <div class="kpi-sub">Non-productive: {format_duration(report.distraction_seconds)}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Peak Focus Hour</div>
        <div class="kpi-value" style="color: var(--amber);">{peak_label}</div>
        <div class="kpi-sub">Highest productive output</div>
      </div>
    </section>

    <section class="charts-grid">
      <div class="panel">
        <h2>Time by Category</h2>
        <img src="/api/charts/categories.png?days={report.days}" alt="Weekly Category Chart" />
      </div>
      <div class="panel">
        <h2>Top Applications</h2>
        <img src="/api/charts/apps.png?days={report.days}" alt="Top Applications Chart" />
      </div>
      <div class="panel full-width">
        <h2>Hourly Focus Distribution</h2>
        <img src="/api/charts/hourly.png?days={report.days}" alt="Hourly Focus Chart" />
      </div>
    </section>

    <section class="panel" style="margin-bottom: 24px;">
      <h2>Top Applications Breakdown</h2>
      <table>
        <thead>
          <tr>
            <th>Application</th>
            <th>Category</th>
            <th>Classification</th>
            <th>Sessions</th>
            <th>Total Time</th>
            <th>Share</th>
          </tr>
        </thead>
        <tbody>
          {"".join(app_rows)}
        </tbody>
      </table>
    </section>

    <section class="panel">
      <h2>Add Custom Categorization Rule</h2>
      <form class="rule-form" id="rule-form">
        <input type="text" id="app_pattern" placeholder="App pattern (e.g. notion.exe)" required />
        <input type="text" id="category" placeholder="Category (e.g. Deep Work)" required />
        <select id="is_productive">
          <option value="true">Productive</option>
          <option value="false">Non-Productive</option>
        </select>
        <button type="submit">Save Rule</button>
        <span id="rule-status"></span>
      </form>
    </section>
  </div>

  <script>
    document.getElementById("rule-form").addEventListener("submit", async (e) => {{
      e.preventDefault();
      const statusEl = document.getElementById("rule-status");
      statusEl.textContent = "Saving...";
      const payload = {{
        app_pattern: document.getElementById("app_pattern").value,
        category: document.getElementById("category").value,
        is_productive: document.getElementById("is_productive").value === "true",
      }};
      const resp = await fetch("/api/rules", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify(payload),
      }});
      if (resp.ok) {{
        statusEl.textContent = "Rule saved!";
        e.target.reset();
      }} else {{
        statusEl.textContent = "Failed to save rule.";
      }}
    }});
  </script>
</body>
</html>
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI dashboard and API application."""
    resolved_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        db = Database(resolved_settings.db_path)
        await db.connect()
        fastapi_app.state.db = db
        fastapi_app.state.settings = resolved_settings
        try:
            yield
        finally:
            await db.close()

    fastapi_app = FastAPI(
        title="Desktop Activity Tracker",
        version="0.1.0",
        description="Dark-mode productivity & app activity dashboard and API.",
        lifespan=lifespan,
    )
    fastapi_app.state.settings = resolved_settings

    @fastapi_app.get("/health")
    async def health_check(request: Request) -> dict[str, str]:
        db = await _get_db(request)
        ok = await db.ping()
        return {"status": "ok" if ok else "degraded", "database": "ok" if ok else "error"}

    @fastapi_app.get("/", response_class=HTMLResponse)
    async def dashboard(
        request: Request,
        days: int = Query(default=7, ge=1, le=90),
    ) -> HTMLResponse:
        db = await _get_db(request)
        report = await build_weekly_report(
            db,
            days=days,
            default_goal_minutes=resolved_settings.daily_goal_minutes,
        )
        rules = await db.list_rules()
        return HTMLResponse(_render_dashboard_html(report, rules_count=len(rules)))

    @fastapi_app.get("/api/weekly")
    async def api_weekly(
        request: Request,
        days: int = Query(default=7, ge=1, le=90),
    ) -> dict[str, object]:
        db = await _get_db(request)
        report = await build_weekly_report(
            db,
            days=days,
            default_goal_minutes=resolved_settings.daily_goal_minutes,
        )
        return report.to_dict()

    @fastapi_app.get("/api/apps")
    async def api_apps(
        request: Request,
        days: int = Query(default=7, ge=1, le=90),
        limit: int = Query(default=20, ge=1, le=100),
    ) -> dict[str, object]:
        db = await _get_db(request)
        report = await build_weekly_report(
            db,
            days=days,
            default_goal_minutes=resolved_settings.daily_goal_minutes,
        )
        return {
            "start_date": report.start_date,
            "end_date": report.end_date,
            "apps": [item.to_dict() for item in report.top_apps[:limit]],
        }

    @fastapi_app.get("/api/rules")
    async def api_list_rules(request: Request) -> dict[str, object]:
        db = await _get_db(request)
        rules = await db.list_rules()
        return {"rules": [rule.to_dict() for rule in rules]}

    @fastapi_app.post("/api/rules", status_code=status.HTTP_201_CREATED)
    async def api_upsert_rule(request: Request, payload: RuleCreateRequest) -> dict[str, object]:
        db = await _get_db(request)
        rule = await db.upsert_rule(
            app_pattern=payload.app_pattern,
            category=payload.category,
            is_productive=payload.is_productive,
        )
        return rule.to_dict()

    @fastapi_app.get("/api/charts/{kind}.png")
    async def api_chart_png(
        request: Request,
        kind: str,
        days: int = Query(default=7, ge=1, le=90),
    ) -> Response:
        db = await _get_db(request)
        report = await build_weekly_report(
            db,
            days=days,
            default_goal_minutes=resolved_settings.daily_goal_minutes,
        )
        if kind == "categories":
            png_bytes = render_weekly_category_chart(report)
        elif kind == "apps":
            png_bytes = render_top_apps_chart(report)
        elif kind == "hourly":
            png_bytes = render_hourly_focus_chart(report)
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown chart kind '{kind}'. Expected categories, apps, or hourly.",
            )
        return Response(content=png_bytes, media_type="image/png")

    return fastapi_app


app = create_app()
