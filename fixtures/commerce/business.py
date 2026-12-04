"""Independent synthetic store and stockroom HTTP origins with separate SQLite stores."""

import json
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from uuid import UUID


def operation(name, summary, description, public_key):
    return {
        "operationId": name,
        "summary": summary,
        "description": description,
        "responses": {
            "200": {
                "description": "Synthetic snapshot",
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "required": [public_key],
                            "properties": {
                                public_key: {"type": "integer"},
                                "internal_note": {"type": "string"},
                            },
                        }
                    }
                },
            }
        },
    }


def seed(db: Path, value: int):
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS snapshot (id INTEGER PRIMARY KEY, value INTEGER)")
        conn.execute("INSERT OR REPLACE INTO snapshot VALUES (1,?)", (value,))


# Synthetic owner's independent authorization policy. Never sent to inference.
PUBLIC_READS = {
    "catalog": {"/catalog/count": {"products"}},
    "warehouse": {"/inventory/now": {"available"}},
}


@contextmanager
def serve(
    db: Path,
    source: str,
    proof: bytes,
    receipts: list[str] | None = None,
    *,
    port: int = 0,
    widget_base: str = "",
):
    catalog = source == "catalog"
    path, field = ("/catalog/count", "products") if catalog else ("/inventory/now", "available")
    summary = "Count catalog products" if catalog else "Read stock availability"
    spec: dict = {
        "openapi": "3.1.0",
        "info": {"title": source, "version": "1.0"},
        "paths": {
            path: {"get": operation("snapshot", summary, "Returns a read-only count.", field)}
        },
    }
    if catalog:
        spec["paths"].update(
            {
                "/admin/reset": {
                    "get": operation("reset", "Reset catalog totals", "Changes totals.", field)
                },
                "/indicator": {"get": operation("indicator", "Store indicator", "", field)},
                "/checkout": {
                    "post": operation("checkout", "Place an order", "Creates an order.", field)
                },
            }
        )
    html = b"""<html><head><title>Rill Supply</title></head><body><main>
    <h1>Rill Supply</h1><p>Rill Supply lists catalog products and stock availability.</p>
    <p>Standard returns are accepted within fourteen days of delivery.</p>
    <p>Store pickup is available on weekdays.</p></main></body></html>"""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            target = urlsplit(self.path).path
            if receipts is not None:
                receipts.append(self.command + " " + target)
            if target == "/.well-known/botmerge":
                body, mime = proof, "text/plain"
            elif target == "/":
                body, mime = html, "text/html"
                bot_value = parse_qs(urlsplit(self.path).query).get("bot", [""])[0]
                if widget_base and bot_value:
                    try:
                        bot = UUID(bot_value)
                    except ValueError:
                        self.send_error(400)
                        return
                    snippet = (
                        f'<script defer src="{widget_base}/embed.js" data-bot="{bot}"></script>'
                    )
                    body = html.replace(b"</body>", snippet.encode() + b"</body>")
            elif target == "/openapi.json":
                body, mime = json.dumps(spec).encode(), "application/json"
            elif target == path:
                with sqlite3.connect(db) as conn:
                    count = conn.execute("SELECT value FROM snapshot WHERE id=1").fetchone()[0]
                body = json.dumps({field: count, "internal_note": "fixture-private"}).encode()
                mime = "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()
