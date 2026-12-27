"""Playwright synthetic checkout monitor with trace, screenshot, and webhook capture."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from playwright.sync_api import sync_playwright

from checkout_watchdog import __version__


def build_webhook_payload(run_result: dict[str, Any]) -> dict[str, Any]:
    """Build a structured Slack/Discord/JSON webhook alert payload for a probe run."""
    passed = bool(run_result.get("passed"))
    meta = run_result.get("meta", {})
    run_label = meta.get("run_label", "probe")
    base_url = meta.get("base_url", "")
    timestamp = meta.get("timestamp_utc", "")
    failed_step = run_result.get("failed_step")
    failed_requests = run_result.get("failed_requests", [])
    page_errors = run_result.get("page_errors", [])
    console_errors = run_result.get("console_errors", [])
    artifacts = run_result.get("artifacts", {})
    trace_path = artifacts.get("trace", f"artifacts/{run_label}_trace.zip")

    if passed:
        headline = f"[OK] Checkout Watchdog HEALTHY ({run_label})"
        severity = "info"
        status_field = "ok"
        color = "#52c48a"
        summary = (
            f"All {len(run_result.get('steps', []))} synthetic checkout steps passed in "
            f"{run_result.get('total_duration_ms', 0)} ms."
        )
    else:
        headline = f"[INCIDENT] Checkout Watchdog BROKEN at step `{failed_step}` ({run_label})"
        severity = "critical"
        status_field = "incident"
        color = "#e05d5d"
        err_bits: list[str] = []
        if failed_requests:
            first_req = failed_requests[0]
            err_bits.append(f"HTTP {first_req.get('status')} {first_req.get('method')} {first_req.get('url')}")
        if page_errors:
            err_bits.append(page_errors[0])
        elif console_errors:
            err_bits.append(console_errors[0])
        summary = " | ".join(err_bits) if err_bits else f"Step `{failed_step}` failed."

    return {
        "schema": "checkout-watchdog.alert/v1",
        "status": status_field,
        "severity": severity,
        "run_label": run_label,
        "timestamp_utc": timestamp,
        "target_url": base_url,
        "failed_step": failed_step,
        "summary": summary,
        "replay_command": f"playwright show-trace {trace_path}",
        "counts": {
            "failed_requests": len(failed_requests),
            "page_errors": len(page_errors),
            "console_errors": len(console_errors),
        },
        "slack_blocks": [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": headline},
            },
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*{summary}*\nTarget: `{base_url}`"},
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"Replay: `playwright show-trace {trace_path}` | Duration: `{run_result.get('total_duration_ms', 0)} ms`",
                    }
                ],
            },
        ],
        "discord_embed": {
            "title": headline,
            "description": summary,
            "color": int(color.lstrip("#"), 16),
            "fields": [
                {"name": "Failed Step", "value": str(failed_step or "none"), "inline": True},
                {"name": "HTTP Errors", "value": str(len(failed_requests)), "inline": True},
                {"name": "JS Errors", "value": str(len(page_errors) + len(console_errors)), "inline": True},
            ],
        },
    }


def _run_step(name: str, fn: Callable[[], None]) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        fn()
        elapsed_ms = int(round((time.perf_counter() - start) * 1000))
        return {"name": name, "status": "pass", "duration_ms": elapsed_ms, "error": None}
    except Exception as exc:  # noqa: BLE001
        elapsed_ms = int(round((time.perf_counter() - start) * 1000))
        return {"name": name, "status": "fail", "duration_ms": elapsed_ms, "error": str(exc)}


def run_checkout_probe(
    base_url: str,
    out_dir: Path | str,
    run_label: str = "probe",
    timeout_ms: int = 8000,
) -> dict[str, Any]:
    """Execute the 5-step synthetic checkout flow in headless Chromium via Playwright."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    trace_path = out_path / f"{run_label}_trace.zip"
    screenshot_path = out_path / f"{run_label}_screenshot.png"
    webhook_path = out_path / f"{run_label}_webhook_alert.json"

    base = base_url.rstrip("/")
    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_requests: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    failed_step: str | None = None

    started_at = datetime.now(timezone.utc).isoformat()
    overall_start = time.perf_counter()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        context.tracing.start(screenshots=True, snapshots=True, sources=False)
        page = context.new_page()

        def on_console(msg: Any) -> None:
            if msg.type == "error":
                console_errors.append(msg.text)

        def on_pageerror(err: Any) -> None:
            name = getattr(err, "name", "")
            msg = getattr(err, "message", str(err))
            if name and not str(msg).startswith(str(name)):
                page_errors.append(f"{name}: {msg}")
            else:
                page_errors.append(str(msg))

        def on_response(response: Any) -> None:
            if response.status >= 400:
                failed_requests.append(
                    {
                        "url": response.url,
                        "status": response.status,
                        "method": response.request.method,
                    }
                )

        page.on("console", on_console)
        page.on("pageerror", on_pageerror)
        page.on("response", on_response)

        step_defs: list[tuple[str, Callable[[], None]]] = [
            (
                "load_home",
                lambda: (
                    page.goto(f"{base}/", wait_until="networkidle", timeout=timeout_ms),
                    page.locator('[data-testid="view-product"]').wait_for(state="visible", timeout=timeout_ms),
                ),
            ),
            (
                "open_product",
                lambda: (
                    page.locator('[data-testid="view-product"]').click(timeout=timeout_ms),
                    page.wait_for_url("**/product/trail-shell", timeout=timeout_ms),
                    page.locator('[data-testid="add-to-cart"]').wait_for(state="visible", timeout=timeout_ms),
                ),
            ),
            (
                "add_to_cart",
                lambda: (
                    page.locator('[data-testid="add-to-cart"]').click(timeout=timeout_ms),
                    page.wait_for_url("**/cart", timeout=timeout_ms),
                    page.locator('[data-testid="proceed-checkout"]').wait_for(state="visible", timeout=timeout_ms),
                ),
            ),
            (
                "open_checkout",
                lambda: (
                    page.locator('[data-testid="proceed-checkout"]').click(timeout=timeout_ms),
                    page.wait_for_url("**/checkout", timeout=timeout_ms),
                    page.locator('[data-testid="pay-button"]').wait_for(state="visible", timeout=timeout_ms),
                ),
            ),
            (
                "submit_payment",
                lambda: (
                    page.locator('[data-testid="email-input"]').fill("qa-probe@example.com", timeout=timeout_ms),
                    page.locator('[data-testid="pay-button"]').click(timeout=timeout_ms),
                    page.locator('[data-testid="order-confirmation"]').wait_for(state="visible", timeout=timeout_ms),
                ),
            ),
        ]

        try:
            for step_name, step_fn in step_defs:
                result = _run_step(step_name, step_fn)
                steps.append(result)
                if result["status"] == "fail":
                    failed_step = step_name
                    break

            # Always capture latest page screenshot (especially valuable on failure).
            page.screenshot(path=str(screenshot_path), full_page=True)
        finally:
            context.tracing.stop(path=str(trace_path))
            context.close()
            browser.close()

    total_duration_ms = int(round((time.perf_counter() - overall_start) * 1000))
    all_steps_passed = len(steps) == len(step_defs) and all(s["status"] == "pass" for s in steps)
    passed = all_steps_passed and not page_errors and not failed_requests

    if not passed and failed_step is None:
        failed_step = steps[-1]["name"] if steps else "unknown"

    run_result: dict[str, Any] = {
        "meta": {
            "run_label": run_label,
            "base_url": base,
            "timestamp_utc": started_at,
            "tool": "checkout-watchdog",
            "version": __version__,
        },
        "status": "HEALTHY" if passed else "INCIDENT",
        "passed": passed,
        "failed_step": failed_step,
        "total_duration_ms": total_duration_ms,
        "steps": steps,
        "console_errors": console_errors,
        "page_errors": page_errors,
        "failed_requests": failed_requests,
        "artifacts": {
            "trace": str(trace_path),
            "screenshot": str(screenshot_path),
            "webhook_alert": str(webhook_path),
        },
    }

    webhook_payload = build_webhook_payload(run_result)
    run_result["webhook_payload"] = webhook_payload
    webhook_path.write_text(json.dumps(webhook_payload, indent=2), encoding="utf-8")

    return run_result
