"""Nordic Gear Store — realistic demo storefront with healthy and broken-checkout modes."""

from __future__ import annotations

import argparse
import json
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

VALID_MODES = ("healthy", "broken-checkout")

BASE_CSS = """
:root {
  --bg: #f6f5f2;
  --surface: #ffffff;
  --ink: #13161b;
  --muted: #5a6270;
  --border: #e3e1dc;
  --accent: #1d4d4f;
  --accent-hover: #15393b;
  --copper: #b86b35;
  --ok-bg: #e7f6ee;
  --ok-ink: #14633c;
  --err-bg: #fdecec;
  --err-ink: #9b1c1c;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
  background: var(--bg);
  color: var(--ink);
  line-height: 1.5;
}
header {
  background: #101419;
  color: #f4f1ea;
  padding: 16px 32px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid #242a33;
}
.brand {
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  font-size: 15px;
  color: #f4f1ea;
  text-decoration: none;
}
.brand span { color: #d49b6a; }
nav { display: flex; gap: 20px; font-size: 14px; color: #b7bec9; }
nav a { color: #d6dbe3; text-decoration: none; }
main { max-width: 960px; margin: 40px auto; padding: 0 24px; }
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 28px;
  box-shadow: 0 8px 24px rgba(16, 20, 25, 0.05);
}
.hero {
  display: grid;
  grid-template-columns: 1.2fr 1fr;
  gap: 28px;
  align-items: center;
}
.badge {
  display: inline-block;
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.1em;
  background: #ece8df;
  color: #5a4632;
  padding: 4px 10px;
  border-radius: 999px;
  font-weight: 600;
}
h1 { margin: 10px 0 8px; font-size: 30px; letter-spacing: -0.02em; }
h2 { margin: 0 0 12px; font-size: 22px; }
.price { font-size: 22px; font-weight: 700; color: var(--accent); margin: 12px 0; }
.muted { color: var(--muted); font-size: 14px; }
.product-visual {
  background: linear-gradient(135deg, #162229 0%, #243b45 60%, #3a545e 100%);
  border-radius: 12px;
  min-height: 220px;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  padding: 20px;
  color: #f1ede4;
}
.product-visual .tag { font-size: 12px; color: #d49b6a; letter-spacing: 0.08em; text-transform: uppercase; }
.btn {
  display: inline-block;
  background: var(--accent);
  color: #ffffff;
  border: none;
  border-radius: 9px;
  padding: 12px 22px;
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
  text-decoration: none;
}
.btn:hover { background: var(--accent-hover); }
.field { margin-bottom: 16px; }
label { display: block; font-size: 13px; font-weight: 600; margin-bottom: 6px; }
input, select {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #cfd4dc;
  border-radius: 8px;
  font-size: 15px;
  background: #fff;
}
.summary-row {
  display: flex;
  justify-content: space-between;
  padding: 12px 0;
  border-bottom: 1px solid var(--border);
}
.summary-row.total { font-weight: 700; font-size: 18px; border-bottom: none; }
.banner-ok {
  margin-top: 20px;
  background: var(--ok-bg);
  color: var(--ok-ink);
  border: 1px solid #9ad9b8;
  border-radius: 10px;
  padding: 16px 18px;
  font-weight: 600;
}
.banner-err {
  margin-top: 20px;
  background: var(--err-bg);
  color: var(--err-ink);
  border: 1px solid #f5b5b5;
  border-radius: 10px;
  padding: 16px 18px;
}
.banner-err code {
  display: inline-block;
  margin-top: 6px;
  font-size: 12px;
  background: rgba(155, 28, 28, 0.08);
  padding: 2px 6px;
  border-radius: 4px;
}
.hidden { display: none; }
"""


def _page_shell(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title} — Nordic Gear Store</title>
  <style>{BASE_CSS}</style>
</head>
<body>
  <header>
    <a class="brand" href="/">Nordic <span>Gear</span> Store</a>
    <nav>
      <a href="/">Catalog</a>
      <a href="/product/trail-shell">Trail Shell</a>
      <a href="/cart">Cart (1)</a>
      <a href="/checkout">Checkout</a>
    </nav>
  </header>
  <main>
    {body}
  </main>
</body>
</html>
"""


HOME_HTML = _page_shell(
    "Home",
    """
    <div class="card hero">
      <div>
        <span class="badge">Autumn / Winter Technical Shell</span>
        <h1>Trail Shell Jacket — 1,890 SEK</h1>
        <p class="muted">
          3-layer waterproof breathable alpine shell engineered for Nordic ridges.
          Taped seams, storm hood, 340g packable weight.
        </p>
        <div class="price">1,890 SEK</div>
        <a class="btn" href="/product/trail-shell" data-testid="view-product">View Product</a>
      </div>
      <div class="product-visual">
        <div class="tag">SKU NG-TSJ-2026</div>
        <div style="font-size: 20px; font-weight: 700; margin-top: 4px;">Trail Shell Jacket</div>
        <div style="font-size: 13px; color: #c7d1d8;">Slate Pine · 20,000mm Hydrostatic Head</div>
      </div>
    </div>
    """,
)

PRODUCT_HTML = _page_shell(
    "Trail Shell Jacket",
    """
    <div class="card hero">
      <div class="product-visual">
        <div class="tag">In Stock · Ships in 24h</div>
        <div style="font-size: 22px; font-weight: 700; margin-top: 6px;">Trail Shell Jacket</div>
        <div style="font-size: 13px; color: #c7d1d8;">Free returns within 30 days</div>
      </div>
      <div>
        <span class="badge">Nordic Gear Flagship</span>
        <h1>Trail Shell Jacket</h1>
        <div class="price">1,890 SEK</div>
        <p class="muted">Windproof, 3-layer membrane with articulated elbows and YKK AquaGuard zippers.</p>
        <div class="field">
          <label for="size-select">Select Size</label>
          <select id="size-select" data-testid="size-select">
            <option value="S">Small (S)</option>
            <option value="M" selected>Medium (M)</option>
            <option value="L">Large (L)</option>
            <option value="XL">Extra Large (XL)</option>
          </select>
        </div>
        <button class="btn" id="add-to-cart-btn" data-testid="add-to-cart">Add to Cart — 1,890 SEK</button>
      </div>
    </div>
    <script>
      document.getElementById("add-to-cart-btn").addEventListener("click", async () => {
        const size = document.getElementById("size-select").value;
        const resp = await fetch("/api/cart", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ sku: "NG-TSJ", size, qty: 1, price_sek: 1890 })
        });
        if (resp.ok) {
          window.location.href = "/cart";
        }
      });
    </script>
    """,
)

CART_HTML = _page_shell(
    "Cart",
    """
    <div class="card">
      <span class="badge">Shopping Bag</span>
      <h1>Your Cart</h1>
      <div class="summary-row">
        <div>
          <strong>Trail Shell Jacket</strong>
          <div class="muted">Size M · Qty 1</div>
        </div>
        <div>1,890 SEK</div>
      </div>
      <div class="summary-row">
        <div class="muted">Express Nordic Shipping</div>
        <div>0 SEK</div>
      </div>
      <div class="summary-row total">
        <div>Total (incl. VAT)</div>
        <div>1,890 SEK</div>
      </div>
      <div style="margin-top: 24px;">
        <a class="btn" href="/checkout" data-testid="proceed-checkout">Proceed to Checkout</a>
      </div>
    </div>
    """,
)

CHECKOUT_HTML = _page_shell(
    "Checkout",
    """
    <div class="card">
      <span class="badge">Secure Checkout</span>
      <h1>Payment &amp; Shipping</h1>
      <p class="muted">Order summary: 1 × Trail Shell Jacket — <strong>1,890 SEK</strong></p>
      <form id="checkout-form" style="margin-top: 20px;">
        <div class="field">
          <label for="email-input">Email for Receipt</label>
          <input id="email-input" name="email" type="email" required placeholder="you@example.com" data-testid="email-input" />
        </div>
        <div class="field">
          <label for="address-input">Shipping Address</label>
          <input id="address-input" name="address" type="text" value="Sveavägen 42, 111 34 Stockholm" data-testid="address-input" />
        </div>
        <button class="btn" type="submit" data-testid="pay-button">Pay 1,890 SEK</button>
      </form>

      <div id="order-confirmation" class="banner-ok hidden" data-testid="order-confirmation"></div>
      <div id="checkout-error" class="banner-err hidden" data-testid="checkout-error"></div>
    </div>
    <script>
      document.getElementById("checkout-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const email = document.getElementById("email-input").value;
        const address = document.getElementById("address-input").value;
        const confEl = document.getElementById("order-confirmation");
        const errEl = document.getElementById("checkout-error");
        confEl.classList.add("hidden");
        errEl.classList.add("hidden");

        const resp = await fetch("/api/checkout", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, address, total_sek: 1890 })
        });
        const data = await resp.json();

        if (!resp.ok) {
          errEl.innerHTML =
            "<strong>Checkout failed (HTTP " + resp.status + ")</strong><br/>" +
            (data.message || "Payment gateway error") +
            "<br/><code>" + (data.error || "unknown_error") + "</code>";
          errEl.classList.remove("hidden");
          console.error("Checkout API error (" + resp.status + "): " + (data.error || "unknown"));
          // Simulate realistic post-deploy frontend regression: dereferencing undefined receipt
          const receipt = data.receipt;
          confEl.textContent = "Order #" + receipt.order_id + " confirmed";
          return;
        }

        confEl.textContent = "Order #" + data.order_id + " confirmed";
        confEl.classList.remove("hidden");
      });
    </script>
    """,
)


class StoreHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer carrying the active store mode."""

    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], mode: str = "healthy") -> None:
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported mode {mode!r}; expected one of {VALID_MODES}")
        self.mode = mode
        super().__init__(server_address, StoreRequestHandler)


class StoreRequestHandler(BaseHTTPRequestHandler):
    """HTTP handler for the Nordic Gear Store demo storefront."""

    server: StoreHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Suppress noisy stderr request logs during tests and CLI runs.
        return

    def _send_html(self, html: str, status: int = HTTPStatus.OK) -> None:
        encoded = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/":
            self._send_html(HOME_HTML)
        elif path == "/product/trail-shell":
            self._send_html(PRODUCT_HTML)
        elif path == "/cart":
            self._send_html(CART_HTML)
        elif path == "/checkout":
            self._send_html(CHECKOUT_HTML)
        elif path == "/health":
            self._send_json({"status": "ok", "mode": self.server.mode})
        else:
            self._send_json({"error": "not_found", "path": path}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        _ = self._read_json_body()
        if path == "/api/cart":
            self._send_json(
                {
                    "status": "added",
                    "sku": "NG-TSJ",
                    "qty": 1,
                    "total_sek": 1890,
                },
                status=HTTPStatus.OK,
            )
            return

        if path == "/api/checkout":
            if self.server.mode == "broken-checkout":
                self._send_json(
                    {
                        "error": "payment_intent_null_currency",
                        "message": "Checkout gateway rejected missing ISO currency field",
                    },
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )
            else:
                self._send_json(
                    {
                        "status": "confirmed",
                        "order_id": "NG-2026-8412",
                        "total_sek": 1890,
                    },
                    status=HTTPStatus.OK,
                )
            return

        self._send_json({"error": "not_found", "path": path}, status=HTTPStatus.NOT_FOUND)


def start_server_in_thread(
    mode: str = "healthy",
    port: int = 0,
    host: str = "127.0.0.1",
) -> tuple[StoreHTTPServer, str]:
    """Start the demo storefront in a daemon thread and return (server, base_url)."""
    server = StoreHTTPServer((host, port), mode=mode)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://{host}:{actual_port}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Nordic Gear Store demo server.")
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default="healthy",
        help="Storefront behavior mode (default: healthy).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=18923,
        help="TCP port to bind (default: 18923).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface to bind (default: 127.0.0.1).",
    )
    args = parser.parse_args(argv)
    server = StoreHTTPServer((args.host, args.port), mode=args.mode)
    print(f"Nordic Gear Store running at http://{args.host}:{args.port} (mode={args.mode})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
