"""Fake Open-Meteo for e2e runs. Serves backend/tests/weather_fixtures.py scenarios (14 past + 7 forecast days).
Scenario is read per request from /tmp/ometeo_scenario (default: showery_spell), so a test can switch it live."""
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../backend"))
from tests.weather_fixtures import open_meteo_body  # noqa: E402


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            name = open("/tmp/ometeo_scenario").read().strip()
        except OSError:
            name = "showery_spell"
        b = json.dumps(open_meteo_body(name)).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a): pass


HTTPServer(("127.0.0.1", 8099), H).serve_forever()
