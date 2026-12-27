# Checkout Breakage Watchdog

Playwright synthetic checkout & signup breakage monitor with trace capture, console/HTTP error telemetry, webhook alert payloads, self-contained offline HTML status dashboards, and GitHub Actions PR gating.

> Built in Python 3.10+ + Playwright. Catches silent post-deploy checkout outages (`HTTP 500`, uncaught frontend JS `TypeError`, broken Pay confirmation) before customers do.

## Live Demo: Blocked Pull Request & Status Dashboard

See **[Pull Request #1 (`demo: broken checkout deploy`)](https://github.com/somsom786/checkout-watchdog/pull/1)** — headless Chromium in GitHub Actions catches the `HTTP 500` + JS `TypeError` regression on `submit_payment` and blocks merge (`exit 1`):

![Checkout Watchdog blocking broken deploy PR #1](docs/pr_blocked_watchdog.png)

![Checkout Watchdog offline interactive HTML dashboard](docs/dashboard_desktop.png)

## What It Captures On Every Run

1. **5-Step Synthetic User Journey:** `load_home` → `open_product` → `add_to_cart` → `open_checkout` → `submit_payment` (with per-step millisecond latency).
2. **Real Failure Evidence:** Full-page PNG screenshot, **Playwright Trace `.zip`** (`playwright show-trace artifacts/broken_checkout_trace.zip`), browser `console.error` / uncaught `pageerror`, and failed network requests (`status >= 400`).
3. **Structured Webhook Alert Payload:** Ready-to-send Slack/Discord/JSON incident payload (`artifacts/*_webhook_alert.json`).
4. **Offline Interactive HTML Status Dashboard (`docs/report.html`):** Zero external CDNs — run timeline switcher, inline SVG step-latency comparison, base64-embedded failure screenshot, error logs, and webhook payload viewer.
5. **GitHub Actions PR Gate (`.github/workflows/watchdog.yml`):** Runs real headless Chromium Playwright checks on every push & PR, posts an auto-updating Markdown incident comment, uploads the trace + screenshot + HTML dashboard, and blocks merge (`exit 1`) on broken checkout flows.

## Quickstart

```bash
# 1. Install Playwright + Chromium & run E2E + unit tests
pip install playwright pytest
playwright install chromium
python -m pytest -v

# 2. Run a healthy checkout probe (exits 0)
python -m checkout_watchdog run --mode healthy --out-dir artifacts --label healthy_run1

# 3. Run a simulated post-deploy outage probe (exits 1 + saves trace, screenshot & webhook alert)
python -m checkout_watchdog run --mode broken-checkout --out-dir artifacts --label broken_checkout

# 4. Generate self-contained offline HTML dashboard
python -m checkout_watchdog report \
  --runs artifacts/healthy_run1.json artifacts/healthy_run2.json artifacts/broken_checkout.json \
  --out docs/report.html
```

## Honest Scope & Limitations

- The included `demo_store/server.py` is a deterministic local sandbox storefront designed to demonstrate real Playwright failure detection, tracing, and CI blocking without hammering third-party production sites.
- For client storefronts, the monitor targets authorized staging or production URLs via `--base-url` using dedicated test accounts and never bypasses CAPTCHAs or payment-gateway fraud controls.

## License

[MIT](LICENSE)
