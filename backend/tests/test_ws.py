"""WebSocket push channel (hub.py)."""
import json
import queue
import struct
import threading
import time

import pytest
from conftest import admin_client


@pytest.fixture(scope="module")
def client():
    with admin_client() as c:
        yield c


class Conn:
    """A test WebSocket whose messages a reader thread collects, so waiting for one can
    time out without losing the next."""

    def __init__(self, client, cid):
        self._cm = client.websocket_connect(f"/ws?client={cid}")
        self.ws = self._cm.__enter__()
        self.queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            while True:
                self.queue.put(self.ws.receive())
        except Exception:        # closed
            pass

    def send_json(self, msg):
        self.ws.send_json(msg)

    def close(self):
        self._cm.__exit__(None, None, None)


def receive(conn, timeout=10):
    """The next message: a dict for JSON, (header, bytes) for a picture."""
    try:
        m = conn.queue.get(timeout=timeout)
    except queue.Empty:
        raise TimeoutError("no message") from None
    if m.get("text") is not None:
        return json.loads(m["text"])
    data = m["bytes"]
    n = struct.unpack("<I", data[:4])[0]
    return json.loads(data[4:4 + n]), data[4 + n:]


def wait_for(ws, pred, timeout=10):
    deadline = time.monotonic() + timeout
    while True:
        m = receive(ws, max(deadline - time.monotonic(), 0.01))
        if pred(m):
            return m


def wait_all(ws, preds, timeout=10):
    """The first message matching each of `preds` ({name: pred}), in whatever order they
    come: {name: message}."""
    deadline = time.monotonic() + timeout
    got = {}
    while len(got) < len(preds):
        m = receive(ws, max(deadline - time.monotonic(), 0.01))
        for name, pred in preds.items():
            if name not in got and pred(m):
                got[name] = m
    return got


def is_picture(m):
    return isinstance(m, tuple)


def is_type(kind):
    return lambda m: isinstance(m, dict) and m.get("type") == kind


def connect(client, cid, restore=None):
    conn = Conn(client, cid)
    conn.send_json({"type": "hello", "restore": restore})
    return conn, conn


def picture_of(kind, **fields):
    def pred(m):
        return is_picture(m) and m[0]["kind"] == kind and all(m[0][k] == v for k, v in fields.items())
    return pred


def test_pushes_status_stats_me_and_both_pictures(client):
    ws, s = connect(client, "ws-1")
    try:
        seen = set()
        while seen != {"status", "stats", "me", "world", "zoom"}:
            m = receive(s)
            if is_picture(m):
                header, data = m
                seen.add(header["kind"])
                if header["kind"] == "zoom":                 # v2: cell records
                    assert header["fmt"] == "cells" and header["vis"] == "v2"
                else:
                    assert header["fmt"] == "webp" and data[8:12] == b"WEBP"
                continue
            if m["type"] == "status":
                if not m["ready"]:                   # sent while the engine compiled
                    continue
                assert "its" in m and "view" not in m and m["frontend_version"]
            elif m["type"] == "me":
                assert m["view"]["zoom"]["open"] and m["cell"] is None
            seen.add(m["type"])
    finally:
        ws.close()


def test_view_change_and_flow_control(client):
    ws, s = connect(client, "ws-2")
    try:
        wait_for(s, picture_of("world"))              # the first world picture ...
        s.send_json({"type": "view", "view_type": "world", "subtype": 1})
        me = wait_for(s, lambda m: is_type("me")(m) and m["view"]["world"]["mode"] == 1)
        assert me["message"] == "Biology view (food type+mass)"
        with pytest.raises(TimeoutError):             # ... is not acknowledged yet
            wait_for(s, picture_of("world"), timeout=1.5)
        s.send_json({"type": "ack", "kind": "world"})
        header, data = wait_for(s, picture_of("world"))
        assert header == {"kind": "world", "mode": 1, "fmt": "webp", "count": 1,
                          "its": header["its"], "t": header["t"], "quality": "medium"}
        assert data[8:12] == b"WEBP"
        assert abs(header["t"] - time.time() * 1000) < 10000    # the server's clock, ms
    finally:
        ws.close()


def test_zoom_window(client):
    ws, s = connect(client, "ws-8")
    try:
        wait_for(s, picture_of("zoom"))
        s.send_json({"type": "zoom", "mode": 2, "x0": 100, "y0": 50, "vis": "v1"})
        me = wait_for(s, lambda m: is_type("me")(m) and m["view"]["zoom"]["mode"] == 2)
        assert (me["view"]["zoom"]["x0"], me["view"]["zoom"]["y0"]) == (100, 50)
        s.send_json({"type": "ack", "kind": "zoom"})
        wait_for(s, picture_of("zoom", count=10))     # Super slow motion
        s.send_json({"type": "zoom", "vis": "v2"})
        s.send_json({"type": "ack", "kind": "zoom"})
        header, data = wait_for(s, picture_of("zoom", fmt="cells"))
        assert header["vis"] == "v2" and len(data) == header["w"] * header["h"] * header["stride"]
        assert (header["x0"], header["y0"]) == (100, 50)
        s.send_json({"type": "zoom", "rows": 30})         # the page's window got higher
        me = wait_for(s, lambda m: is_type("me")(m) and m["view"]["zoom"]["h"] == 30)
        s.send_json({"type": "ack", "kind": "zoom"})
        header, data = wait_for(s, picture_of("zoom", fmt="cells"))
        assert header["h"] == 32 and len(data) == header["w"] * 32 * header["stride"]
        s.send_json({"type": "zoom_click", "x": 23, "y": 29 * 11})
        me = wait_for(s, lambda m: is_type("me")(m) and m["cell"] is not None)
        assert (me["cell"]["x"], me["cell"]["y"]) == (103, 80)
        s.send_json({"type": "deselect"})
        wait_for(s, lambda m: is_type("me")(m) and m["cell"] is None)
        s.send_json({"type": "zoom", "cols": 80, "rows": 45})    # full screen
        wait_for(s, lambda m: is_type("me")(m) and m["view"]["zoom"]["w"] == 80)
        s.send_json({"type": "ack", "kind": "zoom"})
        header, data = wait_for(s, picture_of("zoom", fmt="cells"))
        assert (header["w"], header["h"]) == (82, 47) and len(data) == 82 * 47 * header["stride"]
        s.send_json({"type": "zoom_click", "x": 79 * 11 + 5, "y": 44 * 11 + 5})   # the far corner
        me = wait_for(s, lambda m: is_type("me")(m) and m["cell"] is not None)
        assert (me["cell"]["x"], me["cell"]["y"]) == (180, 95)
        s.send_json({"type": "zoom", "vis": "v1"})
        s.send_json({"type": "ack", "kind": "zoom"})
        wait_for(s, picture_of("zoom", fmt="webp"))
        s.send_json({"type": "zoom_click", "x": 23, "y": 10})
        me = wait_for(s, lambda m: is_type("me")(m) and m["cell"] is not None)
        assert (me["cell"]["x"], me["cell"]["y"]) == (103, 51)
        s.send_json({"type": "zoom", "open": False})
        wait_for(s, lambda m: is_type("me")(m) and not m["view"]["zoom"]["open"])
        s.send_json({"type": "ack", "kind": "zoom"})
        s.send_json({"type": "ack", "kind": "world"})
        client.post("/api/control/step")
        wait_for(s, picture_of("world"))              # the world goes on ...
        with pytest.raises(TimeoutError):             # ... the closed zoom does not
            wait_for(s, picture_of("zoom"), timeout=1.5)
    finally:
        ws.close()


def test_full_screen_page_gets_no_world_picture_and_no_stats(client):
    engine = client.app.state.engine
    ws, s = connect(client, "ws-11")
    try:
        client.put("/api/refresh", json={"interval_ms": 50})
        wait_all(s, {"world": picture_of("world"), "stats": is_type("stats")})
        s.send_json({"type": "show", "world": False, "stats": False})
        s.send_json({"type": "ack", "kind": "world"})
        s.send_json({"type": "ack", "kind": "zoom"})
        time.sleep(0.5)
        assert not engine.client("ws-11").watching    # the world need not be drawn for it
        for _ in range(50):                           # past a new point of the graphs
            client.post("/api/control/step")
        time.sleep(0.5)
        got = []
        while not s.queue.empty():
            got.append(receive(s))
        assert not any(picture_of("world")(m) or is_type("stats")(m) for m in got)
        assert any(picture_of("zoom")(m) for m in got)   # the zoom goes on
        client.put("/api/refresh", json={"interval_ms": 10000})
        s.send_json({"type": "show", "world": True, "stats": True})
        # the picture at once, not after the interval
        got = wait_all(s, {"world": picture_of("world"), "stats": is_type("stats")}, timeout=5)
        js = got["stats"]["stats"]
        assert "append" in js and len(js["append"]["cells"]) >= 1   # the points it missed
        assert engine.client("ws-11").watching
    finally:
        client.put("/api/refresh", json={"interval_ms": 500})
        ws.close()


def test_stats_come_as_new_points_after_the_first(client):
    ws, s = connect(client, "ws-12")
    try:
        first = wait_for(s, is_type("stats"))["stats"]
        assert "graphs" in first and "append" not in first
        for _ in range(50):
            client.post("/api/control/step")
        js = wait_for(s, lambda m: is_type("stats")(m) and m["stats"]["version"] > first["version"])["stats"]
        assert js["since"] == first["periods"][0]["version"] and "graphs" not in js
        s.send_json({"type": "stats_full"})            # the page could not add them
        js = wait_for(s, is_type("stats"))["stats"]
        assert "graphs" in js and "append" not in js
    finally:
        ws.close()


def test_folded_graphs_come_without_points_and_all_when_unfolded(client):
    # the Graphs list folded: Global Info without the graph points (user decision, 2026-10-16)
    conn = Conn(client, "ws-14")
    conn.send_json({"type": "hello", "restore": None, "show": {"graphs": False}})
    try:
        js = wait_for(conn, is_type("stats"))["stats"]
        assert "pages" in js and "graphs" not in js and "append" not in js
        for _ in range(50):
            client.post("/api/control/step")
        js = wait_for(conn, lambda m: is_type("stats")(m) and m["stats"]["version"] > js["version"])["stats"]
        assert "graphs" not in js and "append" not in js
        conn.send_json({"type": "show", "graphs": True})       # unfolded: at once, all of it
        js = wait_for(conn, is_type("stats"), timeout=5)["stats"]
        assert "graphs" in js and len(js["graphs"]["cells"]) >= 1
        conn.send_json({"type": "show", "graphs": False})
        js = wait_for(conn, is_type("stats"), timeout=5)["stats"]
        assert "graphs" not in js and "append" not in js
    finally:
        conn.close()


def test_a_page_starting_in_full_screen_gets_no_world_picture(client):
    conn = Conn(client, "ws-13")
    conn.send_json({"type": "hello", "restore": None, "show": {"world": False, "stats": False}})
    try:
        wait_for(conn, is_type("me"))
        client.post("/api/control/step")
        with pytest.raises(TimeoutError):
            wait_for(conn, lambda m: picture_of("world")(m) or is_type("stats")(m), timeout=1.5)
    finally:
        conn.close()


def test_the_admin_sets_the_picture_quality_for_everybody(client):
    # Quality: medium (q80) until the admin chooses another for all the pages; a change
    # brings a picture at once, with no new iteration (user decision, 2026-10-16)
    conn = Conn(client, "ws-17")
    conn.send_json({"type": "hello", "restore": None})
    try:
        header, data = wait_for(conn, picture_of("world"))
        assert header["quality"] == "medium" and data[12:16] == b"VP8 "
        assert client.put("/api/quality", json={"level": "best"}).json()["quality"] == "best"
        conn.send_json({"type": "ack", "kind": "world"})
        header, data = wait_for(conn, picture_of("world"))
        assert header["quality"] == "best" and data[12:16] == b"VP8L"   # lossless
        assert client.put("/api/quality", json={"level": "ultra"}).status_code == 422
    finally:
        client.put("/api/quality", json={"level": "medium"})
        conn.close()


def test_hidden_page_gets_no_pictures(client):
    ws, s = connect(client, "ws-3")
    try:
        client.put("/api/refresh", json={"interval_ms": 50})
        wait_for(s, is_picture)
        s.send_json({"type": "visible", "on": False})
        s.send_json({"type": "ack", "kind": "world"})
        s.send_json({"type": "ack", "kind": "zoom"})
        time.sleep(0.5)
        while not s.queue.empty():                     # sent before the page hid
            s.queue.get()
        client.post("/api/control/step")               # the world changes
        with pytest.raises(TimeoutError):
            wait_for(s, is_picture, timeout=1.5)
        s.send_json({"type": "visible", "on": True})
        wait_for(s, is_picture)
    finally:
        client.put("/api/refresh", json={"interval_ms": 500})
        ws.close()


def test_ping_gets_a_pong_with_the_server_clock(client):
    ws, s = connect(client, "ws-14")
    try:
        before = time.time() * 1000
        s.send_json({"type": "ping", "id": 7})
        pong = wait_for(s, is_type("pong"))
        # the server's clock is steadier than time.time(), which steps by ~16 ms on Windows
        assert pong["id"] == 7 and before - 20 <= pong["t"] <= time.time() * 1000 + 20
        s.send_json({"type": "ping", "id": "x"})
        assert "invalid literal" in wait_for(s, is_type("error"))["message"]
    finally:
        ws.close()


def test_bad_requests_get_an_error(client):
    ws, s = connect(client, "ws-4")
    try:
        s.send_json({"type": "click", "x": 9999, "y": 0, "button": "left"})
        assert "bad click" in wait_for(s, is_type("error"))["message"]
        s.send_json({"type": "zoom_click", "x": 160 * 11, "y": 0})     # past ZOOM_COLS
        assert "bad zoom click" in wait_for(s, is_type("error"))["message"]
        s.send_json({"type": "view", "view_type": "world", "subtype": 11})
        assert wait_for(s, is_type("error"))["message"] == "no world mode 11"
        s.send_json({"type": "zoom", "mode": 3})
        assert wait_for(s, is_type("error"))["message"] == "no zoom mode 3"
        s.send_json({"type": "zoom", "vis": "v9"})
        assert wait_for(s, is_type("error"))["message"] == "no zoom look v9"
        s.send_json({"type": "ack", "kind": "sound"})
        assert "no picture kind" in wait_for(s, is_type("error"))["message"]
        s.send_json({"type": "explode"})
        assert "unknown message" in wait_for(s, is_type("error"))["message"]
    finally:
        ws.close()


def test_click_selects_a_cell_with_inspect(client):
    ws, s = connect(client, "ws-5")
    try:
        s.send_json({"type": "view", "view_type": "world", "subtype": 0})
        s.send_json({"type": "inspect", "on": True})
        s.send_json({"type": "click", "x": 50, "y": 60, "button": "left"})
        me = wait_for(s, lambda m: is_type("me")(m) and m["cell"] is not None)
        assert me["inspect"] and me["cell"]["x"] in (101, 102) and me["message"] == "Cell info"
        s.send_json({"type": "deselect"})
        wait_for(s, lambda m: is_type("me")(m) and m["cell"] is None)
    finally:
        ws.close()


def test_a_second_page_with_the_same_id_is_told_to_take_a_new_one(client):
    ws, s = connect(client, "ws-6")
    try:
        wait_for(s, is_type("me"))
        s2 = Conn(client, "ws-6")
        try:
            assert receive(s2) == {"type": "new_id"}
        finally:
            s2.close()
    finally:
        ws.close()


def test_restore_brings_back_the_zoom_scale(client):
    view = {"zoom": {"open": True, "mode": 0, "vis": "v2", "x0": 300, "y0": 100, "h": 15, "scale": 2}}
    ws, s = connect(client, "ws-9", restore={"view": view})
    try:
        z = wait_for(s, is_type("me"))["view"]["zoom"]
        assert (z["scale"], z["w"], z["h"], z["x0"], z["y0"]) == (2, 12, 15, 300, 100)
        s.send_json({"type": "zoom", "scale": 1})
        z = wait_for(s, lambda m: is_type("me")(m) and m["view"]["zoom"]["scale"] == 1)["view"]["zoom"]
        assert (z["w"], z["h"]) == (24, 30)
    finally:
        ws.close()


def test_restore_of_a_removed_world_mode_keeps_the_rest(client):
    # a page from before 2026-10-05 had 11 world modes: mode 9 is gone
    view = {"world": {"mode": 9}, "zoom": {"open": True, "mode": 1, "x0": 200, "y0": 100}}
    ws, s = connect(client, "ws-10", restore={"view": view})
    try:
        me = wait_for(s, is_type("me"))
        assert me["view"]["world"]["mode"] == 0 and me["view"]["zoom"]["x0"] == 200
    finally:
        ws.close()


def test_restore_brings_back_a_forgotten_view(client):
    view = {"world": {"mode": 4}, "zoom": {"open": True, "mode": 1, "x0": 200, "y0": 100}}
    state = {"view": view, "inspect": True, "cell": {"x": 10, "y": 20}}
    ws, s = connect(client, "ws-7", restore=state)
    try:
        me = wait_for(s, is_type("me"))
        z = me["view"]["zoom"]
        assert me["view"]["world"]["mode"] == 4 and (z["mode"], z["x0"], z["y0"]) == (1, 200, 100)
        assert me["inspect"] and me["cell"]["x"] == 10
    finally:
        ws.close()
    # the server still knows this client: a restore does not override its view
    view["world"]["mode"] = 6
    ws, s = connect(client, "ws-7", restore=state)
    try:
        assert wait_for(s, is_type("me"))["view"]["world"]["mode"] == 4
    finally:
        ws.close()


def test_the_admin_sets_refresh_and_sync_for_every_page(client):
    # Refresh is the admin's for every page, SYNC too, and stays when the page that set it
    # goes (user decision, 2026-10-17; each page had its own before)
    engine = client.app.state.engine
    assert client.put("/api/refresh", json={"sync": 5}).status_code == 422
    assert client.put("/api/refresh", json={"interval_ms": 20}).status_code == 422
    st = client.put("/api/refresh", json={"interval_ms": 250}).json()
    assert (st["interval"], st["sync"]) == (250, 0)
    ws, s = connect(client, "ws-sync")
    try:
        # the pages see it (the first status may be from before)
        wait_all(s, {"status": lambda m: is_type("status")(m) and (m.get("interval"), m.get("sync")) == (250, 0),
                     "zoom": picture_of("zoom")})
        assert client.put("/api/refresh", json={"sync": 8}).json()["sync"] == 8
        client.post("/api/control/start")
        # no acks: the packets of the iterations still come, every one, in order
        got = [wait_for(s, picture_of("zoom", fmt="cells"))[0] for _ in range(6)]
        client.post("/api/control/pause")
        its = [h["its"] for h in got]
        assert its[1:] == list(range(its[1], its[1] + 5))      # the first may be the usual one
        assert all(b["at"] > a["at"] for a, b in zip(got[1:], got[2:]))
    finally:
        ws.close()
    time.sleep(0.3)
    assert engine.sync_fps == 8                       # SYNC stays until the admin ends it
    st = client.put("/api/refresh", json={"interval_ms": 500, "sync": 0}).json()
    assert (st["interval"], st["sync"]) == (500, 0)


def wait_for_engine(cond, timeout=5):
    deadline = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True
