"""Command-line interface for Checkout Breakage Watchdog."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from checkout_watchdog.monitor import run_checkout_probe
from checkout_watchdog.pr_comment import render_pr_comment
from checkout_watchdog.report import render_watchdog_html


def _load_demo_store_starter() -> Any:
    """Import start_server_in_thread from demo_store/server.py regardless of cwd."""
    try:
        from demo_store.server import start_server_in_thread

        return start_server_in_thread
    except ImportError:
        repo_root = Path(__file__).resolve().parents[2]
        server_py = repo_root / "demo_store" / "server.py"
        if not server_py.is_file():
            raise FileNotFoundError(f"Could not locate demo_store/server.py at {server_py}")
        spec = importlib.util.spec_from_file_location("demo_store.server", server_py)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Failed to load spec for {server_py}")
        module = importlib.util.module_from_spec(spec)
        sys.modules["demo_store.server"] = module
        spec.loader.exec_module(module)
        return module.start_server_in_thread


def _cmd_run(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    server = None
    base_url = args.base_url
    if not base_url:
        start_server = _load_demo_store_starter()
        server, base_url = start_server(mode=args.mode, port=0)

    try:
        result = run_checkout_probe(
            base_url=base_url,
            out_dir=out_dir,
            run_label=args.label,
            timeout_ms=args.timeout_ms,
        )
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()

    run_json_path = out_dir / f"{args.label}.json"
    run_json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    if args.comment_out:
        comment_path = Path(args.comment_out)
        comment_path.parent.mkdir(parents=True, exist_ok=True)
        comment_path.write_text(
            render_pr_comment(result, report_url=args.report_url),
            encoding="utf-8",
        )

    if args.html_out:
        html_path = Path(args.html_out)
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(render_watchdog_html([result]), encoding="utf-8")

    status = result["status"]
    print(
        f"[checkout-watchdog] {status} | label={args.label} | "
        f"duration={result['total_duration_ms']}ms | json={run_json_path}"
    )
    return 0 if result["passed"] else 1


def _cmd_report(args: argparse.Namespace) -> int:
    runs: list[dict[str, Any]] = []
    for run_file in args.runs:
        p = Path(run_file)
        runs.append(json.loads(p.read_text(encoding="utf-8")))

    html_doc = render_watchdog_html(runs, title=args.title)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")
    print(f"[checkout-watchdog] Wrote dashboard ({len(runs)} runs) -> {out_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="checkout-watchdog",
        description="Playwright synthetic checkout monitor, trace capturer, and PR gate.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Run the 5-step synthetic checkout probe.")
    p_run.add_argument(
        "--mode",
        choices=("healthy", "broken-checkout"),
        default="healthy",
        help="Built-in demo_store mode when --base-url is omitted.",
    )
    p_run.add_argument(
        "--base-url",
        default=None,
        help="Target storefront URL. If omitted, starts demo_store on an ephemeral port.",
    )
    p_run.add_argument(
        "--out-dir",
        default="artifacts",
        help="Directory for run JSON, Playwright trace, screenshot, and webhook payload.",
    )
    p_run.add_argument(
        "--label",
        default="probe",
        help="Run label prefix for artifact filenames.",
    )
    p_run.add_argument(
        "--timeout-ms",
        type=int,
        default=8000,
        help="Per-step Playwright timeout in milliseconds (default: 8000).",
    )
    p_run.add_argument(
        "--comment-out",
        default=None,
        help="Optional path to write GitHub PR markdown comment.",
    )
    p_run.add_argument(
        "--html-out",
        default=None,
        help="Optional path to write standalone HTML report for this run.",
    )
    p_run.add_argument(
        "--report-url",
        default=None,
        help="Optional report URL to include in the PR comment.",
    )
    p_run.set_defaults(func=_cmd_run)

    p_rep = sub.add_parser("report", help="Render an HTML dashboard from saved run JSON files.")
    p_rep.add_argument(
        "--runs",
        nargs="+",
        required=True,
        help="One or more run JSON files produced by `checkout-watchdog run`.",
    )
    p_rep.add_argument(
        "--out",
        required=True,
        help="Output HTML path (e.g. docs/report.html).",
    )
    p_rep.add_argument(
        "--title",
        default="Checkout Breakage Watchdog — Live Status & Failure Evidence",
        help="Dashboard page title.",
    )
    p_rep.set_defaults(func=_cmd_report)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
