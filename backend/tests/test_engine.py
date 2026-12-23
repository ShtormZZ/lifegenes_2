import time

import pytest

from lifegenes.constants import EnvX, EnvY
from lifegenes.engine import Engine
from lifegenes.render import ZoomH, ZoomW

C = "test-client"


@pytest.fixture(scope="module")
def engine():
    e = Engine(seed=1)
    e.start()
    assert e.wait_ready(timeout=300), e.error
    yield e
    e.shutdown()


def wait_for(cond, timeout=10):
    deadline = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


def test_starts_paused_on_the_first_world(engine):
    st = engine.status(C)
    assert st["ready"] and not st["running"]
    assert st["its"] == 0 and st["cells"] > 40000


def test_step(engine):
    before = engine.status(C)["its"]
    assert engine.command("step")
    st = engine.status(C)
    assert st["its"] == before + 1 and st["message"] == "Step" and not st["running"]


def test_start_and_pause(engine):
    before = engine.status(C)["its"]
    engine.command("start")
    assert engine.status(C)["running"]
    assert wait_for(lambda: engine.status(C)["its"] >= before + 3)
    engine.command("pause")
    st = engine.status(C)
    assert not st["running"] and st["message"] == "Pause"
    its = st["its"]
    time.sleep(0.2)
    assert engine.status(C)["its"] == its  # really stopped


def test_restart_while_paused_is_immediate(engine):
    engine.command("step")
    engine.command("restart")
    st = engine.status(C)
    assert st["its"] == 0 and st["message"] == "World restarted"


def test_restart_while_running_after_iteration(engine):
    engine.command("start")
    assert wait_for(lambda: engine.status(C)["its"] >= 20)
    engine.command("restart")   # applied after the current iteration
    engine.command("pause")
    assert engine.status(C)["its"] < 10


def test_doomsday_makes_viruses(engine):
    engine.command("doomsday")
    dna = engine.sim.world.BioMass["DNA"]
    assert (dna[..., 2] == 99).sum() > 100
    assert engine.status(C)["message"] == "DOOMSDAY"


def test_autorestart_flag(engine):
    engine.set_autorestart(False)
    assert engine.status(C)["autorestart"] is False
    engine.set_autorestart(True)


def test_world_frame_formats(engine):
    engine.set_view(C, "world", 1)
    data, fmt, count, its = engine.frame(C)
    assert fmt == "webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP" and count == 1
    png = engine.frame(C, "png")[0]
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 1000


def test_world_frame_follows_the_world(engine):
    engine.set_view(C, "world", 2)
    engine.command("step")
    its = engine.status(C)["its"]
    assert wait_for(lambda: engine.frame(C)[3] == its)
    data = engine.frame(C)[0]
    assert engine.frame(C)[0] is data          # encoded once per version
    engine.command("step")
    assert wait_for(lambda: engine.frame(C)[3] == its + 1)


def test_clients_have_their_own_views(engine):
    engine.set_view("a", "world", 3)
    engine.set_zoom("a", open=False)
    engine.set_view("b", "zoom", 1)
    engine.set_zoom("b", vis="v1")
    st = engine.status("a")
    assert st["view"]["world"]["mode"] == 3 and st["message"] == "Biology view (adult module 1)"
    assert engine.status("b")["view"]["zoom"]["mode"] == 1
    assert engine.frame("a", kind="zoom") is None and engine.frame("b", kind="zoom")[2] == 8
    engine.set_inspect("a", True)
    assert engine.status("a")["inspect"] and not engine.status("b")["inspect"]
    engine.set_inspect("a", False)


def test_a_click_caption_is_for_the_clicking_client_only(engine):
    engine.command("step")                     # the world's message: "Step"
    engine.set_view("a", "world", 0)
    engine.view_click("a", 1, 1, "left")
    assert engine.status("a")["message"] == "Biology view (food type+mass)"
    assert engine.status("c")["message"] == "Step"


def test_zoom_frames_are_cached_until_something_changes(engine):
    engine.set_view(C, "zoom", 1)
    engine.set_zoom(C, vis="v1")
    data, fmt, count, its = engine.frame(C, kind="zoom")
    assert count == 8 and fmt == "webp" and data[8:12] == b"WEBP"
    assert engine.frame(C, kind="zoom")[0] is data     # same picture: not rendered again
    engine.set_view(C, "world", 3)
    assert engine.frame(C, kind="zoom")[0] is data     # the world mode is not in the zoom
    engine.command("step")
    assert engine.frame(C, kind="zoom")[0] is not data
    assert engine.frame(C, "png", "zoom")[0][:4] == b"\x89PNG"
    engine.set_zoom(C, vis="v2")


def test_view_click(engine):
    engine.set_zoom(C, open=False)
    st = engine.view_click(C, 10, 20, "right")
    z = st["view"]["zoom"]
    assert z["open"] and (z["x0"], z["y0"]) == (21 - ZoomW // 2, 41 - ZoomH // 2) and st["message"] == "Zoom"
    st = engine.view_click(C, 10, 10, "left")
    assert st["view"]["world"]["name"] == st["message"]


def test_zoom_click_selects_without_inspect(engine):
    engine.set_zoom(C, open=True, x0=100, y0=50)
    st = engine.zoom_click(C, 23, 10)
    assert (st["cell"]["x"], st["cell"]["y"]) == (103, 51) and st["message"] == "Cell info"
    engine.clear_cell(C)


def test_inspect_selects_a_cell(engine):
    engine.set_view(C, "world", 1)
    st = engine.set_inspect(C, True)
    assert st["inspect"] and st["message"] == "Click on the image for cell info"
    st = engine.view_click(C, 99, 49, "left")
    assert st["message"] == "Cell info" and st["view"]["world"]["mode"] == 1   # unchanged
    assert st["cell"]["x"] in (199, 200) and st["cell"]["y"] in (99, 100)   # 2 x 2 cells
    assert engine.client(C).view.cell_on
    st = engine.clear_cell(C)
    assert st["cell"] is None and engine.cell_details(C) is None
    engine.set_inspect(C, False)


def test_cell_details_of_a_live_cell(engine):
    B = engine.sim.world.BioMass
    xs, ys = (~B["free"][1:, 1:]).nonzero()
    engine.set_view(C, "world", 1)
    engine.set_inspect(C, True)
    engine.view_click(C, int(xs[0]) // 2, int(ys[0]) // 2, "left")
    engine.set_inspect(C, False)
    d = engine.cell_details(C)
    assert (d["x"] - 1) // 2 == xs[0] // 2 and len(d["tabs"]) == 5
    engine.clear_cell(C)


def test_the_selected_cell_is_followed(engine):
    # user decision, 2026-10-27: the panel stays with its cell, and keeps its last state
    # once it has died
    B = engine.sim.world.BioMass
    xs, ys = (~B["free"][1:, 1:]).nonzero()
    i = len(xs) // 2                              # away from the edges of the world
    x, y = int(xs[i]) + 1, int(ys[i]) + 1
    engine.set_zoom(C, open=True, x0=x - 3, y0=y - 3)
    engine.zoom_click(C, 2 * 11, 2 * 11)
    st = engine.status(C)
    assert (st["cell"]["x"], st["cell"]["y"]) == (x, y) and st["cell"]["track"]["following"]
    dead = None
    for _ in range(60):
        engine.command("step")
        st = engine.status(C)
        cx, cy = st["cell"]["x"], st["cell"]["y"]
        if st["cell"]["track"]["dead"]:
            if dead is None:
                dead = st["cell"]
            assert st["cell"] == dead and engine.cell_details(C)["track"]["dead"]
            continue
        assert st["cell"]["cell"] is not None and not B[cx, cy]["free"]
        assert min(abs(cx - x), EnvX - abs(cx - x)) + abs(cy - y) <= 1   # one place a turn
        assert engine.cell_details(C)["x"] == cx
        x, y = cx, cy
    engine.clear_cell(C)
    assert engine.status(C)["cell"] is None


def test_restart_after_makes_a_random_world(engine):
    # Settings > Restart the world after (user decision, 2026-10-27): the Its of a long
    # run is set by hand, the setting is the smallest choice
    engine.apply_settings({"RestartAfter": 100_000})
    with engine._lock:
        engine.sim.world.Its = 99_999
        engine.sim.random_par_do = False          # as after a restart with these parameters
    engine.command("step")
    st = engine.status(C)
    assert st["its"] == 0 and st["message"] == "World restarted after 100 000 iterations"
    assert st["indicators"]["restart_after"] == 100_000     # random parameters keep it
    engine.apply_settings({"RestartAfter": 0})
    engine.command("step")
    assert engine.status(C)["its"] == 1


def test_doomsday_comes_before_the_restart(engine):
    # 2000 iterations before Restart the world after (user decision, 2026-10-27)
    engine.apply_settings({"RestartAfter": 100_000})
    with engine._lock:
        engine.sim.world.Its = 97_999
    engine.command("step")
    st = engine.status(C)
    assert st["its"] == 98_000 and st["message"] == "DOOMSDAY"
    assert (engine.sim.world.BioMass["DNA"][..., 2] == 99).sum() > 100
    engine.command("step")
    assert engine.status(C)["message"] != "DOOMSDAY"
    engine.apply_settings({"RestartAfter": 0})


def test_the_world_cools_down_before_the_restart(engine):
    # light and temperature -1 every 100 iterations from 1000 before Restart the world
    # after (user decision, 2026-10-27)
    engine.apply_settings({"RestartAfter": 100_000, "Sun_Up": 10, "Sun_Down": 0,
                           "Temp_Up": 30, "Temp_Down": 10})
    P = engine.sim.world.envp[0]
    for its in (98_998, 99_050):                    # not yet; between the steps
        with engine._lock:
            engine.sim.world.Its = its
        engine.command("step")
        assert (P["Sun_Up"], P["Temp_Up"]) == (10, 30)
    with engine._lock:
        engine.sim.world.Its = 99_099
        season = P["SeasonCurr"]
    top = float(P["EnvTemp"][1])
    engine.command("step")
    assert engine.status(C)["message"] == "The world is cooling down"
    assert (P["Sun_Up"], P["Sun_Down"], P["Temp_Up"], P["Temp_Down"]) == (9, 0, 29, 9)
    assert P["SeasonCurr"] == season + 1 or not P["isSeason"]   # one season step, not two
    assert float(P["EnvTemp"][1]) < top
    engine.apply_settings({"RestartAfter": 0})


def test_the_world_cools_down_after_the_doomsday_button(engine):
    # from 1000 iterations after it, as before a restart, but nothing restarts
    # (user decision, 2026-10-27)
    engine.apply_settings({"RestartAfter": 0, "Sun_Up": 10, "Temp_Up": 30})
    P = engine.sim.world.envp[0]
    with engine._lock:
        engine.sim.world.Its = 5000
    engine.command("doomsday")
    # Its is set by hand: only the steps to 6000, 6100 and 6900 (of ten) are taken
    for its, sun in ((5998, 10), (5999, 9), (6050, 9), (6099, 8), (6899, 7), (6999, 7)):
        with engine._lock:
            engine.sim.world.Its = its
        engine.command("step")
        assert (P["Sun_Up"], P["Temp_Up"]) == (sun, 20 + sun), its
    assert engine.status(C)["its"] == 7000
    engine.command("restart")                       # a new world forgets it
    assert engine._doom_end == 0


def test_view_survives_running(engine):
    engine.set_view(C, "world", 4)
    engine.command("start")
    time.sleep(0.8)                            # past a speed-meter reset (every 0.5 s)
    engine.command("pause")
    assert engine.status(C)["view"]["world"]["name"] == "Biology view (adult module 2)"


def test_stats_block_only_when_outdated(engine):
    assert "stats" not in engine.status(C)      # the answers to commands leave them out
    st = engine.status(C, stats=True)
    assert "stats" in st and st["stats"]["version"] == st["stats_version"]
    assert "stats" not in engine.status(C, st["stats_version"], stats=True)
    for key in ("pages", "graphs", "capacity", "its"):
        assert key in st["stats"]


def test_unknown_command(engine):
    with pytest.raises(ValueError):
        engine.command("explode")


def test_apply_settings(engine):
    engine.command("pause")
    st = engine.apply_settings({"Sun_Up": 20, "BIOTempPenalty": 3, "BIOLifeAdd": 4})
    P = engine.sim.world.envp[0]
    assert st["message"] == "Changes accepted" and P["Sun_Up"] == 20
    assert P["EnvSun"][1] > 19                    # ReCalcEnv ran
    assert P["ConstDNATemp"][0] == 42                                   # ReCalcDNAConsts ran
    # lifetime by metabolism 40, 24, 16, 12, 8, 4 + BIOLifeAdd (user decision, 2026-09-30)
    assert list(P["ConstDNAAge"][:6]) == [44, 28, 20, 16, 12, 8]
    assert engine.settings()["Sun_Up"] == 20
    with pytest.raises(ValueError):
        engine.apply_settings({"Sun_Up": 21})


def test_settings_restart_keeps_the_parameters(engine):
    engine.command("step")
    st = engine.apply_settings({"StartCO": 7, "BioMut": 77, "isSeason": True, "SeasonIts": 300},
                               restart=True)
    P = engine.sim.world.envp[0]
    assert st["its"] == 0 and st["message"] == "World restarted"
    assert (P["StartCO"], P["BioMut"], P["SeasonIts"]) == (7, 77, 300)   # no RandomParams
    engine.command("restart")                     # the toolbar button randomizes again
    assert (P["StartCO"], P["BioMut"], P["SeasonIts"]) != (7, 77, 300)


def test_settings_restart_while_running(engine):
    engine.command("start")
    engine.apply_settings({"BioDef": 11}, restart=True)
    assert wait_for(lambda: engine.status(C)["its"] < 50 and engine._w_reset is False)
    engine.command("pause")
    assert engine.sim.world.envp[0]["BioDef"] == 11


def test_zoom_v2_packets_carry_the_events(engine):
    import numpy as np
    from lifegenes.zoom2 import CELL_DTYPE
    engine.command("pause")
    c = engine.client(C)
    c.connections += 1                         # events are collected for connected clients
    try:
        # the window on the busiest block of its size, so that something happens there
        live = ~engine.sim.world.BioMass["free"][1:, 1:]
        nx, ny = live.shape[0] // ZoomW, live.shape[1] // ZoomH
        counts = live[:nx * ZoomW, :ny * ZoomH].reshape(nx, ZoomW, ny, ZoomH).sum(axis=(1, 3))
        bx, by = np.unravel_index(counts.argmax(), counts.shape)
        x0, y0 = int(bx) * ZoomW, int(by) * ZoomH
        engine.set_zoom(C, open=True, vis="v2", x0=x0, y0=y0)
        key, meta, data = engine.frame_packet(C, "zoom")
        w, h = ZoomW + 2, ZoomH + 2
        assert meta["fmt"] == "cells" and (meta["x0"], meta["y0"], meta["w"], meta["h"]) == (x0, y0, w, h)
        assert len(data) == w * h * CELL_DTYPE.itemsize == w * h * meta["stride"]
        # the light of each row, the border included (0 above the top row)
        sun = engine.sim.world.envp[0]["EnvSun"]
        want = [round(float(sun[y]), 1) if 1 <= y <= EnvY else 0 for y in range(y0, y0 + h)]
        assert meta["sun"] == want
        for _ in range(10):
            engine.command("step")
            recs = np.frombuffer(engine.frame_packet(C, "zoom")[2], CELL_DTYPE)
            if (recs["ev"] != 0).any():
                break
        assert (recs["ev"] != 0).any() and (recs["flags"] & 1).any()
        # taken with the packet: the next one (after another step) starts afresh
        assert engine.frame_packet(C, "zoom")[0] == engine.frame_packet(C, "zoom")[0]
        # cells twice as large: half the columns and rows
        engine.set_zoom(C, scale=2)
        key, meta, data = engine.frame_packet(C, "zoom")
        w, h = ZoomW // 2 + 2, ZoomH // 2 + 2
        assert (meta["w"], meta["h"]) == (w, h) and len(data) == w * h * meta["stride"]
        engine.command("step")
        assert len(engine.frame_packet(C, "zoom")[2]) == w * h * meta["stride"]
    finally:
        engine.set_zoom(C, scale=1)
        c.connections -= 1


def test_sync_paces_the_world_and_queues_a_packet_per_iteration(engine):
    import statistics
    import numpy as np
    from lifegenes.zoom2 import CELL_DTYPE
    engine.command("pause")
    c = engine.client(C)
    c.connections += 1                         # SYNC is for a connected page
    try:
        engine.set_zoom(C, open=True, vis="v2")
        engine.set_refresh(sync=8)
        assert engine.status(C)["sync"] == 8
        its0 = engine.status(C)["its"]
        engine.command("start")
        time.sleep(1.5)
        engine.command("pause")
        its = engine.status(C)["its"] - its0
        assert 6 <= its <= 1.5 * 8 + 2         # at most 8 a second
        # a packet of every iteration, in order, by the beat of 125 ms
        packets = list(c.sync_packets)
        assert [m["its"] for _, m, _ in packets] == list(range(its0 + 1, its0 + its + 1))
        gaps = [b[1]["at"] - a[1]["at"] for a, b in zip(packets, packets[1:])]
        assert abs(statistics.median(gaps) - 125) < 5
        # each took the events of its iteration: none are left for the usual packet
        recs = np.frombuffer(engine.frame_packet(C, "zoom")[2], CELL_DTYPE)
        assert not (recs["ev"] != 0).any()
        engine.set_refresh(sync=0)
        assert engine.status(C)["sync"] == 0 and not c.sync_packets
    finally:
        engine.set_refresh(sync=0)
        c.connections -= 1


def test_refresh_is_one_for_every_page(engine):
    # the admin's choice (user decision, 2026-10-17): no page of its own
    try:
        engine.set_refresh(interval_ms=1000, sync=4)
        st = engine.status("anybody")
        assert (st["interval"], st["sync"]) == (1000, 4) and engine.sync_fps == 4
        with pytest.raises(ValueError):
            engine.set_refresh(interval_ms=100, sync=5)
        assert (engine.frame_interval_ms, engine.sync_fps) == (1000, 4)   # neither changed
        with pytest.raises(ValueError):
            engine.set_refresh(interval_ms=20000)
    finally:
        engine.set_refresh(interval_ms=500, sync=0)
