"""
Run the Portfolio Pulse web app on your own computer.

    cp .env.example .env      (once, then paste your key into .env)
    python3 serve.py
    -> open http://localhost:8000

Serves public/index.html and the same /api/brief and /api/run endpoints
that Vercel runs in production.
"""

import json
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))


def load_env(path=os.path.join(ROOT, ".env")):
    """Read KEY=VALUE lines from .env into the environment (never overrides an existing value)."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()
sys.path.insert(0, os.path.join(ROOT, "api"))
import _lib  # noqa: E402

PORT = int(os.environ.get("PORT", 8000))



class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=os.path.join(ROOT, "public"), **kw)

    def _json(self, status, body):
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/api/brief"):
            return self._json(*_lib.handle_brief())
        return super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/run"):
            length = int(self.headers.get("content-length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            return self._json(*_lib.handle_run(payload))
        self.send_error(404)

    def log_message(self, fmt, *args):
        # Only log API calls; skip static files and the browser's favicon request.
        msg = fmt % args
        if "/api/" in msg:
            sys.stderr.write("  " + msg + "\n")


if __name__ == "__main__":
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Note: ANTHROPIC_API_KEY isn't set, so checks will fail.\n"
              "      Run: cp .env.example .env   then paste your key into .env\n")
    print(f"Portfolio Pulse running at http://localhost:{PORT}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
