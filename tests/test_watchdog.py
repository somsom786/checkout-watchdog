"""End-to-end Playwright and unit tests for Checkout Breakage Watchdog."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from checkout_watchdog.monitor import run_checkout_probe
from checkout_watchdog.pr_comment import MARKER, render_pr_comment
from checkout_watchdog.report import render_watchdog_html
from demo_store.server import start_server_in_thread


def test_healthy_checkout_e2e(tmp_path: Path) -> None:
    """Real Playwright Chromium run against demo_store in healthy mode."""
    server, base_url = start_server_in_thread(mode="healthy", port=0)
    try:
        result = run_checkout_probe(
            base_url=base_url,
            out_dir=tmp_path,
            run_label="healthy_test",
            timeout_ms=6000,
        )
    finally:
        server.shutdown()
        server.server_close()

    assert result["passed"] is True
    assert result["status"] == "HEALTHY"
    assert result["failed_step"] is None
    assert len(result["steps"]) == 5
    assert all(step["status"] == "pass" for step in result["steps"])
    assert result["console_errors"] == []
    assert result["page_errors"] == []
    assert result["failed_requests"] == []

    trace_file = Path(result["artifacts"]["trace"])
    screenshot_file = Path(result["artifacts"]["screenshot"])
    webhook_file = Path(result["artifacts"]["webhook_alert"])

    assert trace_file.is_file() and trace_file.stat().st_size > 0
    assert screenshot_file.is_file() and screenshot_file.stat().st_size > 0
    assert webhook_file.is_file()
    webhook = json.loads(webhook_file.read_text(encoding="utf-8"))
    assert webhook["status"] == "ok"


def test_broken_checkout_e2e(tmp_path: Path) -> None:
    """Real Playwright Chromium run against demo_store in broken-checkout mode."""
    server, base_url = start_server_in_thread(mode="broken-checkout", port=0)
    try:
        result = run_checkout_probe(
            base_url=base_url,
            out_dir=tmp_path,
            run_label="broken_test",
            timeout_ms=2500,
        )
    finally:
        server.shutdown()
        server.server_close()

    assert result["passed"] is False
    assert result["status"] == "INCIDENT"
    assert result["failed_step"] == "submit_payment"
    assert len(result["steps"]) == 5
    assert result["steps"][-1]["name"] == "submit_payment"
    assert result["steps"][-1]["status"] == "fail"

    assert any(req["status"] == 500 and "/api/checkout" in req["url"] for req in result["failed_requests"])
    assert any("TypeError" in err for err in result["page_errors"])
    assert len(result["console_errors"]) >= 1

    trace_file = Path(result["artifacts"]["trace"])
    screenshot_file = Path(result["artifacts"]["screenshot"])
    webhook_file = Path(result["artifacts"]["webhook_alert"])

    assert trace_file.is_file() and trace_file.stat().st_size > 0
    assert screenshot_file.is_file() and screenshot_file.stat().st_size > 0
    assert webhook_file.is_file()
    webhook = json.loads(webhook_file.read_text(encoding="utf-8"))
    assert webhook["status"] == "incident"
    assert webhook["severity"] == "critical"
    assert webhook["failed_step"] == "submit_payment"


def test_render_watchdog_html_embeds_screenshot_and_escapes(tmp_path: Path) -> None:
    """HTML dashboard embeds base64 PNG screenshot and safely escapes untrusted strings."""
    # Minimal 1x1 valid PNG bytes
    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg=="
    )
    img_path = tmp_path / "fail.png"
    img_path.write_bytes(png_bytes)

    xss_label = '<script>alert("xss")</script>'
    runs = [
        {
            "meta": {"run_label": "healthy_baseline", "timestamp_utc": "2026-12-27T20:00:00Z"},
            "status": "HEALTHY",
            "passed": True,
            "failed_step": None,
            "total_duration_ms": 420,
            "steps": [
                {"name": "load_home", "status": "pass", "duration_ms": 90, "error": None},
                {"name": "open_product", "status": "pass", "duration_ms": 80, "error": None},
                {"name": "add_to_cart", "status": "pass", "duration_ms": 85, "error": None},
                {"name": "open_checkout", "status": "pass", "duration_ms": 75, "error": None},
                {"name": "submit_payment", "status": "pass", "duration_ms": 90, "error": None},
            ],
            "console_errors": [],
            "page_errors": [],
            "failed_requests": [],
            "artifacts": {"trace": "artifacts/healthy_trace.zip", "screenshot": ""},
            "webhook_payload": {"status": "ok"},
        },
        {
            "meta": {"run_label": xss_label, "timestamp_utc": "2026-12-27T21:00:00Z"},
            "status": "INCIDENT",
            "passed": False,
            "failed_step": "submit_payment",
            "total_duration_ms": 2650,
            "steps": [
                {"name": "load_home", "status": "pass", "duration_ms": 95, "error": None},
                {"name": "submit_payment", "status": "fail", "duration_ms": 2500, "error": "Timeout"},
            ],
            "console_errors": ["<img src=x onerror=alert(1)>"],
            "page_errors": ["TypeError: Cannot read properties of undefined (reading 'order_id')"],
            "failed_requests": [{"url": "http://127.0.0.1/api/checkout", "status": 500, "method": "POST"}],
            "artifacts": {"trace": "artifacts/broken_trace.zip", "screenshot": str(img_path)},
            "webhook_payload": {"status": "incident"},
        },
    ]

    html_doc = render_watchdog_html(runs)
    assert html_doc.startswith("<!DOCTYPE html>")
    assert "<svg " in html_doc
    assert "data:image/png;base64," in html_doc
    assert "playwright show-trace artifacts/broken_trace.zip" in html_doc
    # Raw unescaped tags must not appear in the HTML body
    assert '<script>alert("xss")</script>' not in html_doc
    assert "<img src=x onerror=alert(1)>" not in html_doc
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in html_doc


def test_render_pr_comment_pass_and_blocked() -> None:
    """PR comment starts with sticky marker and formats both PASS and BLOCKED states."""
    healthy_run = {
        "meta": {"run_label": "ci_healthy"},
        "passed": True,
        "failed_step": None,
        "total_duration_ms": 512,
        "steps": [
            {"name": "load_home", "status": "pass", "duration_ms": 110, "error": None},
            {"name": "submit_payment", "status": "pass", "duration_ms": 120, "error": None},
        ],
        "console_errors": [],
        "page_errors": [],
        "failed_requests": [],
        "artifacts": {"trace": "artifacts/ci_healthy_trace.zip"},
    }
    pass_md = render_pr_comment(healthy_run, report_url="https://example.com/report.html")
    assert pass_md.startswith(MARKER)
    assert "## ✅ Checkout Watchdog: HEALTHY" in pass_md
    assert "`PASS`" in pass_md
    assert "playwright show-trace artifacts/ci_healthy_trace.zip" in pass_md
    assert "https://example.com/report.html" in pass_md

    broken_run = {
        "meta": {"run_label": "ci_broken"},
        "passed": False,
        "failed_step": "submit_payment",
        "total_duration_ms": 2800,
        "steps": [
            {"name": "load_home", "status": "pass", "duration_ms": 100, "error": None},
            {"name": "submit_payment", "status": "fail", "duration_ms": 2500, "error": "Timeout waiting for confirmation"},
        ],
        "console_errors": ["Checkout API error (500): payment_intent_null_currency"],
        "page_errors": ["TypeError: Cannot read properties of undefined (reading 'order_id')"],
        "failed_requests": [{"url": "http://127.0.0.1/api/checkout", "status": 500, "method": "POST"}],
        "artifacts": {"trace": "artifacts/ci_broken_trace.zip"},
    }
    fail_md = render_pr_comment(broken_run)
    assert fail_md.startswith(MARKER)
    assert "## 🚨 Checkout Watchdog: CHECKOUT BROKEN (MERGE BLOCKED)" in fail_md
    assert "`BLOCKED`" in fail_md
    assert "HTTP 500" in fail_md
    assert "TypeError" in fail_md
    assert "playwright show-trace artifacts/ci_broken_trace.zip" in fail_md
