"""GET /api/brief  — returns the last saved brief plus demo settings."""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import handle_brief  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, body = handle_brief()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode("utf-8"))
