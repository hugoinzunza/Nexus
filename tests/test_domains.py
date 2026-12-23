from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from core import app, auth, domains

private = domains.ORIGIN
public = "https://nexux.cl"


def test_sites(monkeypatch):
    c = TestClient(app.app, follow_redirects=False)
    monkeypatch.setattr(auth, "enabled", lambda: True)
    for host in (public, "https://www.nexux.cl"):
        assert "Construye mejor" in c.get(host).text
        assert "Bathroom floor calculator" in c.get(host + "/remodeling/").text
        assert c.get(host + "/m/trading/api/dashboard").status_code == 401
        assert c.get(host + "/m/trading/").headers["location"] == private + "/m/trading/"
        assert c.get(host + "/docs").status_code == 404
    assert c.get("https://web-production-2e4bd.up.railway.app/m/trading/").status_code == 404
    assert c.get(private + "/m/trading/api/dashboard").status_code == 401
    assert c.get(private + "/").headers["location"].startswith("/login?")
    assert c.get(private + "/login").status_code == 200
    assert c.get(private + "/m/trading/").status_code == 303
    monkeypatch.setattr(auth, "enabled", lambda: False)
    assert c.get(private + "/").status_code == 503


def test_login_handoff(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "local-tests-only")
    monkeypatch.setattr(auth, "enabled", lambda: True)
    c = TestClient(app.app, follow_redirects=False)
    redirect = c.get(private + "/auth/google?next=/m/trading/")
    params = parse_qs(urlsplit(redirect.headers["location"]).query)
    assert params["redirect_uri"] == [domains.CALLBACK]
    callback = c.get(domains.CALLBACK, params={"state": params["state"][0], "code": "example"})
    url = callback.headers["location"]
    assert url.startswith(private + "/auth/callback?")
    other = TestClient(app.app, follow_redirects=False)
    assert other.get(url).headers["location"] == "/login?e=state"
    def fake_exchange(code, cb):
        assert cb == domains.CALLBACK and code == "example"
        return {"email": auth.ADMIN_EMAIL, "email_verified": True}
    monkeypatch.setattr(auth, "exchange_code", fake_exchange)
    monkeypatch.setattr(auth, "upsert_user", lambda u: dict(u, uid=1, role="admin"))
    resp = c.get(url)
    assert resp.headers["location"] == "/m/trading/"
    assert resp.cookies.get(auth.COOKIE)
    assert all(not k.domain_specified and k.secure for k in resp.cookies.jar)
    monkeypatch.setattr(auth, "current_user", lambda req: {"uid": 1, "role": "admin"})
    assert c.get(private + "/inicio").status_code == 200
    assert "no-store" in c.get(private + "/inicio").headers["cache-control"]
