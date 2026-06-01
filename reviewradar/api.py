"""Local scoring API the browser extension calls.

POST /scan           {"reviews":[...]} | {"product_id":..,"reviews":[...]}
                     -> [ProductScore, ...]   (scores ONE page, in isolation)
POST /aggregate      same payload; accumulates across pages, returns store summary
GET  /aggregate/scan -> [ProductScore, ...] over EVERYTHING seen this session
                     (this is where the cross-product **ring** signal can fire)
GET  /health         -> {"ok": true, "engine": ...}

Prefers FastAPI + uvicorn when installed; otherwise falls back to a dependency-free
``http.server`` implementation that exposes the identical routes and CORS headers,
so the extension works either way.

On a single page, only template/burst/account/prose can fire — the **ring** signal
is cross-product. The ``/aggregate`` endpoints fix that: as you browse, each page's
reviews are accumulated and the full engine (ring included) is re-run over the union,
so coordination that spans products becomes visible. See ``aggregate.py`` and
``docs/EXTENSION.md``.
"""

from __future__ import annotations

import json

from . import ingest
from .score import scan as scan_reviews
from .aggregate import AggregateStore

# Process-local aggregation store shared by both server implementations.
_STORE = AggregateStore()

try:
    from .features.template import _HAVE_DATASKETCH
    from .features.ring import _HAVE_NX
except Exception:  # pragma: no cover
    _HAVE_DATASKETCH = _HAVE_NX = False

# Hoist ``Request`` into module globals so the POST endpoints' ``request: Request``
# annotation resolves under ``from __future__ import annotations`` (PEP 563 turns it
# into the string ``"Request"``, which FastAPI looks up in the function's module
# globals — not in ``_build_fastapi``'s locals where it would otherwise be imported).
try:  # pragma: no cover - optional dependency
    from fastapi import Request
except Exception:  # pragma: no cover
    Request = None  # type: ignore[assignment,misc]


def scan_payload(data) -> list[dict]:
    reviews = ingest.load_records(data)
    return [p.to_dict() for p in scan_reviews(reviews)]


def _engine_info() -> dict:
    return {"ok": True,
            "minhash": "datasketch" if _HAVE_DATASKETCH else "stdlib",
            "graph": "networkx" if _HAVE_NX else "stdlib"}


def _demo_scores() -> list[dict]:
    """Score the bundled seeded corpus — what the dashboard shows on load."""
    from . import gendata
    recs, _ = gendata.generate()
    return [p.to_dict() for p in scan_reviews(ingest.load_records(recs))]


def _dashboard_html() -> str:
    from . import ui
    return ui.render(engine=_engine_info())


def _build_fastapi():
    from fastapi import FastAPI, Request
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import JSONResponse

    from fastapi.responses import HTMLResponse

    app = FastAPI(title="ReviewRadar", version="0.1.0")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                       allow_headers=["*"])

    @app.get("/", response_class=HTMLResponse)
    def dashboard():
        return _dashboard_html()

    @app.get("/demo")
    def demo():
        return JSONResponse(_demo_scores())

    @app.get("/health")
    def health():
        return _engine_info()

    @app.post("/scan")
    async def scan(request: Request):
        data = await request.json()
        try:
            return JSONResponse(scan_payload(data))
        except Exception as e:  # noqa: BLE001
            return JSONResponse({"error": str(e)}, status_code=400)

    @app.post("/aggregate")
    async def aggregate(request: Request):
        data = await request.json()
        try:
            return JSONResponse(_STORE.add(data))
        except Exception as e:  # noqa: BLE001
            return JSONResponse({"error": str(e)}, status_code=400)

    @app.get("/aggregate/scan")
    def aggregate_scan():
        return JSONResponse(_STORE.scan())

    @app.post("/aggregate/clear")
    def aggregate_clear():
        _STORE.clear()
        return JSONResponse({"ok": True})

    return app


def _serve_stdlib(host: str, port: int):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def _json(self, obj, status=200):
            payload = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def _html(self, body: str, status=200):
            payload = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self._cors()
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            path = self.path.rstrip("/")
            if path in ("", "/dashboard"):
                self._html(_dashboard_html())
            elif path == "/demo":
                self._json(_demo_scores())
            elif path == "/health":
                self._json(_engine_info())
            elif path == "/aggregate/scan":
                self._json(_STORE.scan())
            else:
                self._json({"error": "not found"}, 404)

        def do_POST(self):
            path = self.path.rstrip("/")
            if path not in ("/scan", "/aggregate", "/aggregate/clear"):
                self._json({"error": "not found"}, 404)
                return
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b"{}"
            try:
                if path == "/aggregate/clear":
                    _STORE.clear()
                    self._json({"ok": True})
                    return
                data = json.loads(raw or b"{}")
                if path == "/aggregate":
                    self._json(_STORE.add(data))
                else:
                    self._json(scan_payload(data))
            except Exception as e:  # noqa: BLE001
                self._json({"error": str(e)}, 400)

        def log_message(self, *_):  # quiet
            pass

    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"ReviewRadar (stdlib http.server) — dashboard at http://{host}:{port}/  "
          f"· engine={_engine_info()}")
    httpd.serve_forever()


def serve(host: str = "127.0.0.1", port: int = 8000, prefer: str = "auto"):
    """Start the API. ``prefer`` in {auto, fastapi, stdlib}."""
    if prefer in ("auto", "fastapi"):
        try:
            import uvicorn
            app = _build_fastapi()
            print(f"ReviewRadar (FastAPI) — dashboard at http://{host}:{port}/  "
                  f"· engine={_engine_info()}")
            uvicorn.run(app, host=host, port=port, log_level="warning")
            return
        except Exception as e:  # noqa: BLE001
            if prefer == "fastapi":
                raise
            print(f"(FastAPI unavailable: {e}; falling back to stdlib server)")
    _serve_stdlib(host, port)


try:  # pragma: no cover - module-level app for `uvicorn reviewradar.api:app`
    app = _build_fastapi()
except Exception:
    app = None
