"""The Android/iOS app calls the API from its WebView origin; the default settings must allow it."""
from app.config import get_settings


def test_app_origins_pass_preflight(client):
    assert {"https://localhost", "capacitor://localhost"} <= set(get_settings().cors_origins)
    for origin in ("https://localhost", "capacitor://localhost"):
        r = client.options("/api/scans", headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                                  "Access-Control-Request-Headers": "authorization,content-type"})
        assert r.status_code == 200 and r.headers.get("access-control-allow-origin") == origin
    r = client.options("/api/scans", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") is None
