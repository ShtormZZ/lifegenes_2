"""World view pictures drawn in the background (frames.py)."""
import threading

import pytest

from lifegenes import frames as F
from lifegenes.state import World

from test_life import put


@pytest.fixture
def wf():
    refreshed = threading.Event()
    frames = F.WorldFrames(refreshed.set)
    frames.refreshed = refreshed
    frames.start()
    yield frames
    frames.stop()


def test_submit_draws_all_modes(wf):
    w = World()
    put(w, 5, 5, dna={2: 2}, Mass=2)
    w.Its = 7
    assert wf.submit(w, 1)
    assert wf.wait(0, 30)
    assert wf.version == 1 and wf.its == 7
    assert wf.pics[1, 4, 4].any() and not wf.pics[1, 10, 10].any()   # food type + mass view
    version, its, data = wf.picture(1)
    assert (version, its) == (1, 7) and data[8:12] == b"WEBP"
    assert wf.picture(1)[2] is data                # encoded once per version
    assert wf.picture(1, "png")[2][:4] == b"\x89PNG"
    best = wf.picture(1, "webp", "best")[2]        # each quality encoded on its own
    assert best[12:16] == b"VP8L" and wf.picture(1)[2] is data


def test_a_submit_while_busy_asks_for_a_refresh(wf, monkeypatch):
    release = threading.Event()
    drawing = threading.Event()

    def slow_draw(pics, snap, rows, evo):
        drawing.set()
        release.wait(10)

    monkeypatch.setattr(F, "VisualizeAll", slow_draw)
    w = World()
    assert wf.submit(w, 1)
    assert drawing.wait(10)
    assert not wf.submit(w, 1)                     # busy: skipped, but remembered
    assert not wf.refreshed.is_set()
    release.set()
    assert wf.refreshed.wait(10)                   # the engine is asked for the world again
    assert wf.submit(w, 1)                         # and the render thread takes it
