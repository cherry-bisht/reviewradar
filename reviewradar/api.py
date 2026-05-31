"""Local scoring API the browser extension calls.

POST /scan  {"reviews": [...]}  or  {"product_id": "...", "reviews": [...]}
            -> [ProductScore, ...]  (JSON)
GET  /health -> {"ok": true, "engine": ...}

Prefers FastAPI + uvicorn when installed; otherwise falls back to a dependency-free
``http.server`` implementation that exposes the identical routes and CORS headers,
so the extension works either way. (Live single-page scrapes contain one product,
so the ring signal — which is cross-product — won't fire there; template/burst/
account/prose still do. This is expected and documented.)
"""

from __future__ import annotations

import json

from . import ingest
from .score import scan as scan_reviews

try:
    from .features.template import _HAVE_DATASKETCH
    from .features.ring import _HAVE_NX
except Exception:  # pragma: no cover
    _HAVE_DATASKETCH = _HAVE_NX = False


def scan_payload(data) -> list[dict]:
    reviews = ingest.load_records(data)
    return [p.to_dict() for p in scan_reviews(reviews)]


def _engine_info() -> dict:
    return {"ok": True,
            "minhash": "datasketch" if _HAVE_DATASKETCH else "stdlib",
            "graph": "networkx" if _HAVE_NX else "stdlib"}


def _build_fastapi():
    from fastapi import FastAPI, Request
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import JSONResponse

    app = FastAPI(title="ReviewRadar", version="0.1.0")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                       allow_headers=["*"])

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

        def do_GET(self):
            if self.path.rstrip("/") in ("", "/health"):
                self._json(_engine_info())
            else:
                self._json({"error": "not found"}, 404)

        def do_POST(self):
            if self.path.rstrip("/") != "/scan":
                self._json({"error": "not found"}, 404)
                return
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b"{}"
            try:
                data = json.loads(raw or b"{}")
                self._json(scan_payload(data))
            except Exception as e:  # noqa: BLE001
                self._json({"error": str(e)}, 400)

        def log_message(self, *_):  # quiet
            pass

    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"ReviewRadar API (stdlib http.server) on http://{host}:{port}  "
          f"engine={_engine_info()}")
    httpd.serve_forever()


def serve(host: str = "127.0.0.1", port: int = 8000, prefer: str = "auto"):
    """Start the API. ``prefer`` in {auto, fastapi, stdlib}."""
    if prefer in ("auto", "fastapi"):
        try:
            import uvicorn
            app = _build_fastapi()
            print(f"ReviewRadar API (FastAPI) on http://{host}:{port}  engine={_engine_info()}")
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
