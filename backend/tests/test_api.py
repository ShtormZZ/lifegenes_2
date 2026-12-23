import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import ADMIN_PASSWORD, admin_client
from lifegenes import __version__, auth
from lifegenes.api import app

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def client():
    with admin_client() as c:
        yield c


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_info(client):
    data = client.get("/api/info").json()
    assert data["world"] == {"width": 1458, "height": 844}
    assert data["picture"] == {"width": 729, "height": 422}
    assert "LifeGenes" in data["about"]
    assert data["version"] == __version__ and data["about"].endswith(f"Web port {__version__}")
    # the zoom colours: 14 food colours (13: Doomsday), the omnivores' main and extra food
    assert len(data["colors"]["food"]) == 14
    assert data["colors"]["omni"] == [[0, 5], [1, 2], [2, 5], [5, 2], [2, 1], [5, 0]]


def test_changelog_matches_version():
    """The newest section of Changelog.md is the version in backend/lifegenes/VERSION."""
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)
    text = (ROOT / "Changelog.md").read_text(encoding="utf-8")
    newest = re.search(r"^## \[(\d+\.\d+\.\d+)\]", text, re.M)
    assert newest and newest.group(1) == __version__


def test_dna_stats(client):
    d = client.get("/api/dna-stats").json()
    assert d["summary"]["cells"] == d["summary"]["selected"] > 0
    food = {c["id"]: c for c in d["charts"]}["g2"]
    assert sum(r["n"] for r in food["values"]) == d["summary"]["cells"]
    d = client.get("/api/dna-stats?food=1&stage=adult").json()
    assert d["summary"]["adult"] in (0, 1) and (d["food"], d["stage"]) == ("1", "adult")
    assert client.get("/api/dna-stats?food=13").status_code == 422     # 7..12: omnivores
    assert client.get("/api/dna-stats?stage=old").status_code == 422


def test_stats_history(client):
    h = client.get("/api/stats/history/2").json()
    assert (h["every"], h["period"]) == (2500, 2) and "cells" in h["graphs"]
    assert client.get("/api/stats/history/3").status_code == 404


def test_http_answers_are_compressed(client):
    # a graph history was ~100 KB of JSON (2026-10-07)
    r = client.get("/app.js", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"


def test_species(client):
    data = client.get("/api/info/species").json()
    assert int(data["combinations"]) > 10 ** 32
    assert data["text"].startswith("Maximum number of unique DNA combinations")


def test_status_and_step(client):
    st = client.get("/api/status").json()
    assert st["ready"] and not st["running"]
    st2 = client.post("/api/control/step").json()
    assert st2["its"] == st["its"] + 1
    assert "stats" in st and "stats" not in st2   # the page gets them over the WebSocket
    assert set(st2["indicators"]) == {"season", "flow", "no_viruses", "gravity", "no_predators", "no_messages", "restart_after", "errors"}


def test_unknown_control(client):
    assert client.post("/api/control/explode").status_code == 404


def test_autorestart(client):
    assert client.put("/api/autorestart", json={"on": False}).json()["autorestart"] is False
    assert client.put("/api/autorestart", json={"on": True}).json()["autorestart"] is True


def test_frame(client):
    r = client.get("/api/frame?mode=1")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    assert r.headers["cache-control"] == "no-store"
    assert client.get("/api/frame?format=png").headers["content-type"] == "image/png"
    assert client.get("/api/frame?format=gif").status_code == 422
    assert client.get("/api/frame?mode=11").status_code == 422
    assert client.get("/api/frame?mode=1").content != client.get("/api/frame?mode=7").content


def test_frame_headers(client):
    client.app.state.engine.set_view("default", "zoom", 2)
    client.app.state.engine.set_zoom("default", vis="v1")      # Delphi's frames
    r = client.get("/api/frame?kind=zoom")
    assert r.headers["x-frame-count"] == "10" and int(r.headers["x-its"]) >= 0
    assert r.headers["content-type"] == "image/webp"
    client.app.state.engine.set_zoom("default", open=False, vis="v2")
    assert client.get("/api/frame?kind=zoom").status_code == 404


def test_view_modes_and_no_rest_for_changing_the_view(client):
    modes = client.get("/api/view").json()
    assert len(modes["world"]) == 8 and len(modes["zoom"]) == 3
    # the view lives in the WebSocket session now (test_ws.py)
    assert client.put("/api/view", json={"type": "world", "subtype": 5}).status_code == 405
    for method, path in (("post", "/api/view/click"), ("put", "/api/inspect"), ("delete", "/api/cell")):
        assert getattr(client, method)(path).status_code in (404, 405), path


def test_cell_endpoints(client):
    engine = client.app.state.engine
    engine.clear_cell("default")
    assert client.get("/api/cell").status_code == 404
    assert client.get("/api/cell/details").status_code == 404
    engine.set_zoom("default", open=True, x0=10, y0=30)
    st = engine.zoom_click("default", 11 * 8, 11 * 9)     # window cell (9, 10)
    assert (st["cell"]["x"], st["cell"]["y"]) == (19, 40)
    assert client.get("/api/cell").json()["x"] == 19
    engine.clear_cell("default")


# --- admin sign-in ------------------------------------------------------------------------

def anonymous():
    return TestClient(app)   # the engine of the running `client`, no cookie


def test_changing_the_world_needs_admin(client):
    anon = anonymous()
    assert anon.get("/api/me").json() == {"admin": False, "admin_enabled": True}
    assert anon.post("/api/control/step").status_code == 401
    assert anon.put("/api/autorestart", json={"on": False}).status_code == 401
    assert anon.put("/api/settings", json={"BIOMoveEn": 33}).status_code == 401
    assert anon.put("/api/refresh", json={"sync": 4}).status_code == 401
    assert anon.put("/api/refresh", json={"interval_ms": 100}).status_code == 401
    assert anon.get("/api/dna-stats").status_code == 401        # the admin's (2026-10-17)
    assert anon.put("/api/quality", json={"level": "best"}).status_code == 401
    anon.cookies.set(auth.COOKIE, "9999999999.forged")
    assert anon.post("/api/control/step").status_code == 401
    # watching is for everybody
    for path in ("/api/status", "/api/frame", "/api/settings", "/api/view", "/api/info"):
        assert anon.get(path).status_code == 200, path


def test_perf_is_for_the_admin(client):
    assert anonymous().get("/api/perf").status_code == 401
    before = client.get("/api/perf").json()
    assert before["phases"][:2] == ["reset", "life"] and before["every"] == 50
    for _ in range(50):
        client.post("/api/control/step")
    after = client.get("/api/perf").json()
    assert after["version"] > before["version"] and len(after["ms"]) > len(before["ms"])
    assert after["ms"][-1][1] > 0                        # life took some time
    assert client.get(f"/api/perf?since={after['version']}").json() == {"version": after["version"]}


def test_login_and_logout(client):
    anon = anonymous()
    r = anon.post("/api/login", json={"password": "guess"})
    assert r.status_code == 401 and auth.COOKIE not in r.cookies
    r = anon.post("/api/login", json={"password": ADMIN_PASSWORD})
    assert r.status_code == 200
    set_cookie = r.headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "samesite=strict" in set_cookie
    assert anon.get("/api/me").json()["admin"] is True
    assert anon.post("/api/control/step").status_code == 200
    anon.post("/api/logout")
    assert anon.get("/api/me").json()["admin"] is False
    assert anon.post("/api/control/step").status_code == 401


def test_admin_page_is_the_same_page(client):
    r = client.get("/admin")
    assert r.status_code == 200 and "LifeGenes" in r.text and r.headers["cache-control"] == "no-cache"
    assert r.text == client.get("/").text


def test_tokens():
    a = auth.Admin("pw", secret="s")
    t = a.token(now=1000)
    assert a.valid(t, now=1000 + auth.TTL_S - 1)
    assert not a.valid(t, now=1000 + auth.TTL_S + 1)          # expired
    assert not a.valid(t.replace(".", ".0", 1), now=1000)     # tampered
    assert not auth.Admin("other", secret="s").valid(t, now=1000)   # new password: signed out
    assert not auth.Admin("pw", secret="t").valid(t, now=1000)      # new secret: signed out
    assert a.check_password("pw") and not a.check_password("PW")
    off = auth.Admin(None)
    assert not off.enabled and not off.check_password("") and not off.valid(off.token())


def test_frontend_version_follows_the_files(client, tmp_path, monkeypatch):
    from lifegenes import api
    v = client.get("/api/status").json()["frontend_version"]
    assert v == api.frontend_version() and len(v) == 12
    (tmp_path / "app.js").write_text("a")
    monkeypatch.setattr(api, "FRONTEND_DIR", tmp_path)
    before = api.frontend_version()
    (tmp_path / "app.js").write_text("ab")
    assert api.frontend_version() != before


def test_frontend_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "LifeGenes" in r.text


def test_frontend_is_revalidated(client):
    for path in ("/", "/app.js", "/graphs.js", "/styles.css"):
        r = client.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", path


def test_settings(client):
    data = client.get("/api/settings").json()
    assert len(data["tabs"]) == 6 and data["values"]["Diff"] in (0.001, 0.01, 0.02, 0.03, 0.04, 0.05)
    st = client.put("/api/settings", json={"BIOMoveEn": 33}).json()
    assert st["settings"]["BIOMoveEn"] == 33 and st["message"] == "Changes accepted"
    r = client.put("/api/settings", json={"BIOMoveEn": 5})
    assert r.status_code == 422 and "10 to 50" in r.json()["detail"]
    assert client.put("/api/settings", json={"isViruses": "yes"}).status_code == 422
    st = client.put("/api/settings?restart=true", json={"StartBIO": 9}).json()
    assert st["its"] == 0 and st["settings"]["StartBIO"] == 9 and st["settings"]["BIOMoveEn"] == 33
