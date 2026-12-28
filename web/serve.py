"""Serves this folder and passes /api/ on to the Django backend. For testing on this computer only.

python serve.py [--port 5600] [--backend http://127.0.0.1:8000]
"""

import argparse
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

FORWARDED = ("Authorization", "Content-Type", "Accept")  # no cookies, so an admin site login does not interfere


class Handler(SimpleHTTPRequestHandler):
    # Windows sometimes lists .js as plain text, which browsers refuse to run
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".css": "text/css"}
    backend = ""

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        if self.path.startswith("/api/"):
            self.proxy()
        else:
            super().do_GET()

    def proxy(self):
        if not self.path.startswith("/api/"):
            return self.send_error(404)
        length = int(self.headers.get("Content-Length") or 0)
        request = Request(
            self.backend + self.path,
            data=self.rfile.read(length) if length else None,
            headers={name: self.headers[name] for name in FORWARDED if self.headers[name]},
            method=self.command,
        )
        try:
            with urlopen(request, timeout=30) as reply:
                self.answer(reply.status, reply.headers.get("Content-Type"), reply.read())
        except HTTPError as error:
            self.answer(error.code, error.headers.get("Content-Type"), error.read())
        except (URLError, OSError):
            message = {"detail": f"No answer from the backend at {self.backend}. Is it running?"}
            self.answer(502, "application/json", json.dumps(message).encode())

    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = proxy

    def answer(self, status, content_type, body):
        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        if status != 204:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5600)
    parser.add_argument("--backend", default="http://127.0.0.1:8000")
    options = parser.parse_args()
    Handler.backend = options.backend.rstrip("/")
    server = ThreadingHTTPServer(("127.0.0.1", options.port), partial(Handler, directory=str(Path(__file__).parent)))
    print(f"Website: http://127.0.0.1:{options.port}/   Backend: {Handler.backend}   Stop with Ctrl+C", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
