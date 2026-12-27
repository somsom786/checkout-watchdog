"""GitHub Pull Request markdown comment renderer for Checkout Breakage Watchdog."""

from __future__ import annotations

from typing import Any

MARKER = "<!-- checkout-watchdog-comment -->"


def render_pr_comment(run: dict[str, Any], report_url: str | None = None) -> str:
    """Render a sticky GitHub PR comment summarizing the synthetic checkout probe."""
    passed = bool(run.get("passed"))
    meta = run.get("meta", {})
    run_label = meta.get("run_label", "probe")
    total_ms = run.get("total_duration_ms", 0)
    failed_step = run.get("failed_step")
    steps = run.get("steps", [])
    failed_requests = run.get("failed_requests", [])
    page_errors = run.get("page_errors", [])
    console_errors = run.get("console_errors", [])
    trace_path = run.get("artifacts", {}).get("trace", f"artifacts/{run_label}_trace.zip")

    heading = (
        "## ✅ Checkout Watchdog: HEALTHY"
        if passed
        else "## 🚨 Checkout Watchdog: CHECKOUT BROKEN (MERGE BLOCKED)"
    )

    lines: list[str] = [
        MARKER,
        heading,
        "",
        f"- **Run label:** `{run_label}`",
        f"- **Verdict:** `{'PASS' if passed else 'BLOCKED'}`",
        f"- **Total duration:** `{total_ms} ms`",
    ]
    if failed_step:
        lines.append(f"- **Failed step:** `{failed_step}`")
    if report_url:
        lines.append(f"- **Full HTML evidence report:** [View Report]({report_url})")

    lines.extend(
        [
            "",
            "### Step-by-Step Timing",
            "",
            "| Step | Status | Duration | Notes |",
            "| :--- | :---: | ---: | :--- |",
        ]
    )
    for step in steps:
        s_name = step.get("name", "unknown")
        s_ok = step.get("status") == "pass"
        icon = "✅ PASS" if s_ok else "❌ FAIL"
        dur = f"{step.get('duration_ms', 0)} ms"
        err = step.get("error") or "—"
        err_clean = str(err).splitlines()[0].replace("|", "\\|")[:140]
        lines.append(f"| `{s_name}` | {icon} | {dur} | {err_clean} |")

    if failed_requests or page_errors or console_errors:
        lines.extend(["", "### Captured Errors", ""])
        if failed_requests:
            lines.append("**HTTP 4xx/5xx Responses:**")
            for req in failed_requests:
                lines.append(
                    f"- `HTTP {req.get('status')}` `{req.get('method', 'GET')}` `{req.get('url', '')}`"
                )
        if page_errors or console_errors:
            lines.append("")
            lines.append("**Browser JS / Console Errors:**")
            for err in page_errors:
                lines.append(f"- `[pageerror]` `{str(err).splitlines()[0]}`")
            for err in console_errors:
                lines.append(f"- `[console.error]` `{str(err).splitlines()[0]}`")

    lines.extend(
        [
            "",
            "### Trace Replay",
            "",
            "```bash",
            f"playwright show-trace {trace_path}",
            "```",
            "",
        ]
    )
    return "\n".join(lines)
