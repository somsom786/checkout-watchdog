"""Self-contained dark-editorial HTML status & failure evidence dashboard."""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path
from typing import Any


def _encode_screenshot_data_uri(screenshot_path: str | None) -> str | None:
    if not screenshot_path:
        return None
    p = Path(screenshot_path)
    if not p.is_file():
        return None
    raw = p.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _build_latency_svg(runs: list[dict[str, Any]]) -> str:
    """Build an inline SVG comparing step-by-step latency for healthy baseline vs latest/broken run."""
    step_names = ["load_home", "open_product", "add_to_cart", "open_checkout", "submit_payment"]

    healthy_run = next((r for r in runs if r.get("passed")), None)
    broken_run = next((r for r in reversed(runs) if not r.get("passed")), None)
    latest_run = runs[-1] if runs else None

    primary = healthy_run or latest_run
    secondary = broken_run if broken_run is not primary else None

    def step_map(run: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
        if not run:
            return {}
        return {str(s.get("name")): s for s in run.get("steps", [])}

    p_map = step_map(primary)
    s_map = step_map(secondary)

    all_vals = [
        int(s.get("duration_ms", 0))
        for m in (p_map, s_map)
        for s in m.values()
    ]
    max_ms = max(all_vals) if all_vals else 100
    max_ms = max(max_ms, 50)

    width = 760
    left_pad = 148
    right_pad = 78
    bar_area = width - left_pad - right_pad
    row_h = 46
    top_pad = 36
    height = top_pad + len(step_names) * row_h + 24

    svg_rows: list[str] = []
    # Legend
    p_label = html.escape(str((primary or {}).get("meta", {}).get("run_label", "healthy")))
    svg_rows.append(
        f'<rect x="{left_pad}" y="8" width="12" height="12" rx="2" fill="#52c48a"/>'
        f'<text x="{left_pad + 18}" y="18" fill="#c8c3b8" font-size="12">{p_label} (ms)</text>'
    )
    if secondary is not None:
        s_label = html.escape(str(secondary.get("meta", {}).get("run_label", "incident")))
        svg_rows.append(
            f'<rect x="{left_pad + 210}" y="8" width="12" height="12" rx="2" fill="#e05d5d"/>'
            f'<text x="{left_pad + 228}" y="18" fill="#c8c3b8" font-size="12">{s_label} (ms)</text>'
        )

    for idx, step in enumerate(step_names):
        y = top_pad + idx * row_h
        svg_rows.append(
            f'<text x="{left_pad - 12}" y="{y + 18}" text-anchor="end" '
            f'fill="#f1ede4" font-size="12" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">'
            f'{html.escape(step)}</text>'
        )
        # Background track
        svg_rows.append(
            f'<rect x="{left_pad}" y="{y + 4}" width="{bar_area}" height="12" rx="3" fill="#1e232c"/>'
        )
        if step in p_map:
            ms = int(p_map[step].get("duration_ms", 0))
            w = max(4, int((ms / max_ms) * bar_area))
            color = "#52c48a" if p_map[step].get("status") == "pass" else "#e05d5d"
            svg_rows.append(
                f'<rect x="{left_pad}" y="{y + 4}" width="{w}" height="12" rx="3" fill="{color}"/>'
                f'<text x="{left_pad + w + 8}" y="{y + 14}" fill="#c8c3b8" font-size="11">{ms} ms</text>'
            )

        if secondary is not None:
            svg_rows.append(
                f'<rect x="{left_pad}" y="{y + 20}" width="{bar_area}" height="12" rx="3" fill="#1e232c"/>'
            )
            if step in s_map:
                ms2 = int(s_map[step].get("duration_ms", 0))
                w2 = max(4, int((ms2 / max_ms) * bar_area))
                color2 = "#d49b6a" if s_map[step].get("status") == "pass" else "#e05d5d"
                suffix = " FAIL" if s_map[step].get("status") != "pass" else ""
                svg_rows.append(
                    f'<rect x="{left_pad}" y="{y + 20}" width="{w2}" height="12" rx="3" fill="{color2}"/>'
                    f'<text x="{left_pad + w2 + 8}" y="{y + 30}" fill="#e6b0aa" font-size="11">{ms2} ms{suffix}</text>'
                )

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="Step-by-step latency comparison chart" '
        f'style="display:block; max-width:100%; height:auto;">'
        + "".join(svg_rows)
        + "</svg>"
    )


def render_watchdog_html(
    runs: list[dict[str, Any]],
    title: str = "Checkout Breakage Watchdog — Live Status & Failure Evidence",
) -> str:
    """Render a self-contained dark-editorial HTML dashboard from one or more probe runs."""
    if not runs:
        runs = []

    latest = runs[-1] if runs else {}
    latest_passed = bool(latest.get("passed", False)) if runs else False
    total_runs = len(runs)
    passed_runs = sum(1 for r in runs if r.get("passed"))
    pass_rate = (passed_runs / total_runs * 100.0) if total_runs else 0.0

    # Pick the most informative run for failure evidence (latest failed run, else latest run)
    focus_run = next((r for r in reversed(runs) if not r.get("passed")), latest)
    focus_label = str(focus_run.get("meta", {}).get("run_label", "probe"))
    focus_failed_step = focus_run.get("failed_step") or "None"
    focus_http_errors = focus_run.get("failed_requests", [])
    focus_console_errors = focus_run.get("console_errors", [])
    focus_page_errors = focus_run.get("page_errors", [])
    total_err_count = len(focus_http_errors) + len(focus_console_errors) + len(focus_page_errors)

    trace_path = str(focus_run.get("artifacts", {}).get("trace", f"artifacts/{focus_label}_trace.zip"))
    replay_cmd = f"playwright show-trace {trace_path}"

    # Pre-encode screenshots for every run so JS timeline switcher can show each run cleanly.
    client_runs: list[dict[str, Any]] = []
    for idx, r in enumerate(runs):
        art = r.get("artifacts", {})
        data_uri = _encode_screenshot_data_uri(art.get("screenshot"))
        client_runs.append(
            {
                "index": idx,
                "label": str(r.get("meta", {}).get("run_label", f"run_{idx + 1}")),
                "timestamp": str(r.get("meta", {}).get("timestamp_utc", "")),
                "status": str(r.get("status", "INCIDENT" if not r.get("passed") else "HEALTHY")),
                "passed": bool(r.get("passed")),
                "failed_step": r.get("failed_step"),
                "total_duration_ms": int(r.get("total_duration_ms", 0)),
                "steps": r.get("steps", []),
                "console_errors": r.get("console_errors", []),
                "page_errors": r.get("page_errors", []),
                "failed_requests": r.get("failed_requests", []),
                "trace": str(art.get("trace", "")),
                "screenshot_uri": data_uri,
                "webhook_payload": r.get("webhook_payload", {}),
            }
        )

    focus_screenshot_uri = _encode_screenshot_data_uri(
        focus_run.get("artifacts", {}).get("screenshot")
    )
    svg_chart = _build_latency_svg(runs)

    # Timeline cards HTML
    timeline_cards: list[str] = []
    for idx, cr in enumerate(client_runs):
        pill_cls = "pill-ok" if cr["passed"] else "pill-err"
        active_cls = " active" if idx == len(client_runs) - 1 else ""
        timeline_cards.append(
            f'<button type="button" class="timeline-card{active_cls}" data-run-idx="{idx}">'
            f'  <div class="tl-top">'
            f'    <span class="tl-label">{html.escape(cr["label"])}</span>'
            f'    <span class="pill {pill_cls}">{html.escape(cr["status"])}</span>'
            f'  </div>'
            f'  <div class="tl-meta">{cr["total_duration_ms"]} ms · {len(cr["steps"])} steps</div>'
            f'  <div class="tl-time">{html.escape(cr["timestamp"])}</div>'
            f'</button>'
        )

    # Static fallback HTML for console/HTTP errors & webhook JSON (visible even without JS)
    http_rows_html = ""
    if focus_http_errors:
        for req in focus_http_errors:
            http_rows_html += (
                f'<div class="log-item log-err">'
                f'<strong>HTTP {html.escape(str(req.get("status", "")))}</strong> '
                f'{html.escape(str(req.get("method", "GET")))} '
                f'<code>{html.escape(str(req.get("url", "")))}</code>'
                f'</div>'
            )
    else:
        http_rows_html = '<div class="log-item log-ok">No HTTP 4xx/5xx responses recorded.</div>'

    js_rows_html = ""
    combined_js = [f"[pageerror] {e}" for e in focus_page_errors] + [
        f"[console.error] {e}" for e in focus_console_errors
    ]
    if combined_js:
        for err in combined_js:
            js_rows_html += f'<div class="log-item log-err"><code>{html.escape(err)}</code></div>'
    else:
        js_rows_html = '<div class="log-item log-ok">No browser console or uncaught JS errors.</div>'

    webhook_json_pretty = html.escape(
        json.dumps(focus_run.get("webhook_payload", {}), indent=2)
    )

    if focus_screenshot_uri:
        screenshot_block = (
            f'<img id="evidence-img" src="{focus_screenshot_uri}" '
            f'alt="Captured browser screenshot for {html.escape(focus_label)}" '
            f'class="evidence-img" />'
        )
    else:
        screenshot_block = (
            '<div id="evidence-empty" class="empty-box">'
            'No screenshot file available for this run.'
            '</div>'
        )

    hero_cls = "hero-ok" if latest_passed else "hero-err"
    hero_badge = "ALL CHECKOUT GATES PASSING" if latest_passed else "CHECKOUT REGRESSION DETECTED — MERGE BLOCKED"
    hero_sub = (
        f"Latest synthetic run ({html.escape(str(latest.get('meta', {}).get('run_label', 'probe')))}) completed all 5 checkout steps with zero errors."
        if latest_passed
        else f"Latest synthetic run ({html.escape(str(latest.get('meta', {}).get('run_label', 'probe')))}) failed at step `{html.escape(str(latest.get('failed_step') or 'unknown'))}`."
    )

    # Escape <, >, & as JSON unicode escapes for safe inline <script> embedding
    safe_runs_json = (
        json.dumps(client_runs)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(title)}</title>
  <style>
    :root {{
      --bg: #0c0e11;
      --card: #14171d;
      --card-2: #1a1f27;
      --ink: #f1ede4;
      --muted: #9aa2b1;
      --border: #252b36;
      --copper: #d49b6a;
      --green: #52c48a;
      --red: #e05d5d;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
      line-height: 1.5;
    }}
    .wrap {{ max-width: 1120px; margin: 0 auto; padding: 32px 24px 64px; }}
    .hero {{
      border-radius: 16px;
      padding: 28px 30px;
      border: 1px solid var(--border);
      background: linear-gradient(135deg, #14171d 0%, #191d25 100%);
      margin-bottom: 24px;
    }}
    .hero-ok {{ border-left: 4px solid var(--green); }}
    .hero-err {{ border-left: 4px solid var(--red); }}
    .eyebrow {{
      font-size: 11px;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--copper);
      font-weight: 700;
    }}
    .hero-status {{
      display: inline-block;
      margin-top: 10px;
      padding: 4px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.06em;
    }}
    .hero-ok .hero-status {{ background: rgba(82, 196, 138, 0.14); color: var(--green); }}
    .hero-err .hero-status {{ background: rgba(224, 93, 93, 0.16); color: var(--red); }}
    h1 {{ margin: 12px 0 6px; font-size: 28px; letter-spacing: -0.02em; }}
    h2 {{ margin: 0 0 14px; font-size: 17px; color: var(--ink); letter-spacing: -0.01em; }}
    .muted {{ color: var(--muted); font-size: 14px; margin: 0; }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 16px;
      margin-bottom: 24px;
    }}
    .kpi {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 18px 20px;
    }}
    .kpi-label {{ font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }}
    .kpi-val {{ font-size: 26px; font-weight: 700; margin-top: 6px; }}
    .val-ok {{ color: var(--green); }}
    .val-err {{ color: var(--red); }}
    .val-copper {{ color: var(--copper); }}
    .panel {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 22px 24px;
      margin-bottom: 20px;
    }}
    .timeline-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 12px;
    }}
    .timeline-card {{
      text-align: left;
      background: var(--card-2);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
      color: var(--ink);
      cursor: pointer;
      transition: border-color 0.15s ease, transform 0.15s ease;
    }}
    .timeline-card:hover {{ border-color: var(--copper); transform: translateY(-1px); }}
    .timeline-card.active {{ border-color: var(--copper); box-shadow: 0 0 0 1px var(--copper); }}
    .tl-top {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
    .tl-label {{ font-weight: 700; font-size: 14px; }}
    .tl-meta {{ font-size: 12px; color: var(--muted); margin-top: 6px; }}
    .tl-time {{ font-size: 11px; color: #747d8c; margin-top: 4px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
    .pill {{
      font-size: 10px;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 999px;
      letter-spacing: 0.06em;
    }}
    .pill-ok {{ background: rgba(82, 196, 138, 0.16); color: var(--green); }}
    .pill-err {{ background: rgba(224, 93, 93, 0.18); color: var(--red); }}
    .two-col {{ display: grid; grid-template-columns: 1.15fr 1fr; gap: 20px; }}
    .evidence-img {{
      width: 100%;
      border-radius: 10px;
      border: 1px solid var(--border);
      display: block;
    }}
    .empty-box {{
      padding: 32px;
      text-align: center;
      color: var(--muted);
      background: var(--card-2);
      border-radius: 10px;
      border: 1px dashed var(--border);
    }}
    .log-item {{
      padding: 10px 12px;
      border-radius: 8px;
      margin-bottom: 8px;
      font-size: 13px;
      word-break: break-word;
    }}
    .log-err {{ background: rgba(224, 93, 93, 0.12); border: 1px solid rgba(224, 93, 93, 0.35); color: #f6c7c7; }}
    .log-ok {{ background: rgba(82, 196, 138, 0.10); border: 1px solid rgba(82, 196, 138, 0.3); color: #b9ebd0; }}
    .cmd-box {{
      background: #090b0e;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px 14px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 13px;
      color: var(--copper);
      overflow-x: auto;
      margin-bottom: 14px;
    }}
    pre {{
      background: #090b0e;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px;
      margin: 0;
      font-size: 12px;
      color: #d8d4cb;
      overflow-x: auto;
      max-height: 320px;
    }}
    @media (max-width: 820px) {{
      .kpi-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .two-col {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <section class="hero {hero_cls}">
      <div class="eyebrow">Checkout Breakage Watchdog · Playwright Synthetic Monitor</div>
      <div class="hero-status">{hero_badge}</div>
      <h1>{html.escape(title)}</h1>
      <p class="muted">{hero_sub}</p>
    </section>

    <section class="kpi-grid">
      <div class="kpi">
        <div class="kpi-label">Pass Rate</div>
        <div class="kpi-val val-copper">{pass_rate:.1f}%</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Latest Verdict</div>
        <div class="kpi-val {'val-ok' if latest_passed else 'val-err'}">{'HEALTHY' if latest_passed else 'INCIDENT'}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Failed Step</div>
        <div class="kpi-val {'val-ok' if focus_failed_step == 'None' else 'val-err'}" id="kpi-failed-step">{html.escape(str(focus_failed_step))}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Console / HTTP Errors</div>
        <div class="kpi-val {'val-ok' if total_err_count == 0 else 'val-err'}" id="kpi-error-count">{total_err_count}</div>
      </div>
    </section>

    <section class="panel">
      <h2>Run Timeline</h2>
      <div class="timeline-grid" id="timeline-grid">
        {''.join(timeline_cards)}
      </div>
    </section>

    <section class="panel">
      <h2>Step-by-Step Latency Comparison (Healthy vs Incident)</h2>
      {svg_chart}
    </section>

    <section class="two-col">
      <div class="panel">
        <h2>Captured Browser Screenshot (<span id="active-run-label">{html.escape(focus_label)}</span>)</h2>
        <div id="screenshot-container">{screenshot_block}</div>
      </div>

      <div class="panel">
        <h2>HTTP 4xx/5xx Network &amp; Console Errors</h2>
        <div id="http-errors-box">{http_rows_html}</div>
        <div id="js-errors-box" style="margin-top: 12px;">{js_rows_html}</div>

        <h2 style="margin-top: 20px;">Playwright Trace Replay</h2>
        <div class="cmd-box" id="replay-cmd">{html.escape(replay_cmd)}</div>

        <h2>Slack / Discord / JSON Webhook Alert Payload</h2>
        <pre id="webhook-pre">{webhook_json_pretty}</pre>
      </div>
    </section>
  </div>

  <script>
    const WATCHDOG_RUNS = {safe_runs_json};
    function esc(s) {{
      return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }}
    function selectRun(idx) {{
      const run = WATCHDOG_RUNS[idx];
      if (!run) return;
      document.querySelectorAll(".timeline-card").forEach((el) => {{
        el.classList.toggle("active", Number(el.dataset.runIdx) === idx);
      }});
      document.getElementById("active-run-label").textContent = run.label;
      document.getElementById("kpi-failed-step").textContent = run.failed_step || "None";
      const errCount = run.failed_requests.length + run.console_errors.length + run.page_errors.length;
      document.getElementById("kpi-error-count").textContent = String(errCount);
      document.getElementById("replay-cmd").textContent = "playwright show-trace " + (run.trace || ("artifacts/" + run.label + "_trace.zip"));
      document.getElementById("webhook-pre").textContent = JSON.stringify(run.webhook_payload || {{}}, null, 2);

      const sc = document.getElementById("screenshot-container");
      if (run.screenshot_uri) {{
        sc.innerHTML = '<img class="evidence-img" alt="Screenshot for ' + esc(run.label) + '" src="' + run.screenshot_uri + '" />';
      }} else {{
        sc.innerHTML = '<div class="empty-box">No screenshot file available for this run.</div>';
      }}

      const httpBox = document.getElementById("http-errors-box");
      if (run.failed_requests.length) {{
        httpBox.innerHTML = run.failed_requests.map((r) =>
          '<div class="log-item log-err"><strong>HTTP ' + esc(r.status) + '</strong> ' + esc(r.method) + ' <code>' + esc(r.url) + '</code></div>'
        ).join("");
      }} else {{
        httpBox.innerHTML = '<div class="log-item log-ok">No HTTP 4xx/5xx responses recorded.</div>';
      }}

      const jsBox = document.getElementById("js-errors-box");
      const errs = run.page_errors.map((e) => "[pageerror] " + e).concat(run.console_errors.map((e) => "[console.error] " + e));
      if (errs.length) {{
        jsBox.innerHTML = errs.map((e) => '<div class="log-item log-err"><code>' + esc(e) + '</code></div>').join("");
      }} else {{
        jsBox.innerHTML = '<div class="log-item log-ok">No browser console or uncaught JS errors.</div>';
      }}
    }}
    document.querySelectorAll(".timeline-card").forEach((el) => {{
      el.addEventListener("click", () => selectRun(Number(el.dataset.runIdx)));
    }});
  </script>
</body>
</html>
"""
