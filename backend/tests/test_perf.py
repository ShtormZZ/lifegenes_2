"""Where the time of an iteration goes (perf.py)."""
import numpy as np
import pytest

from lifegenes.constants import GraphMax
from lifegenes.perf import PHASES, SAMPLE_ITS, SIM_PHASES, Perf
from lifegenes.simulation import Simulation


def _run(perf, n, sim=(1.0, 2.0, 3.0, 4.0, 5.0), loop=0.020):
    """n loop passes of one iteration: sim phase seconds `sim` (ms / 1000), pass `loop` s."""
    for _ in range(n):
        perf.iterations(1, np.array(sim) / 1000, loop)


def test_a_point_every_sample_its_iterations():
    p = Perf()
    _run(p, SAMPLE_ITS - 1)
    assert p.n == 0
    p.add("handover", 0.5 / 1000 * SAMPLE_ITS)       # 0.5 ms per iteration
    p.add_draw(0.010)
    p.add_draw(0.030)
    _run(p, 1)
    assert p.n == 1 and p.version == 1
    row = dict(zip(PHASES, p.ms[0]))
    assert [row[k] for k in SIM_PHASES] == pytest.approx([1, 2, 3, 4, 5])
    assert row["handover"] == pytest.approx(0.5)
    # the phases add up to the loop's 20 ms per iteration: the rest is "other"
    assert row["other"] == pytest.approx(20 - 15.5, abs=1e-4)
    assert p.ms[0].sum() == pytest.approx(20, abs=1e-3)
    assert p.render_ms[0] == pytest.approx(20) and p.drawn[0] == pytest.approx(2 / SAMPLE_ITS)


def test_history_scrolls():
    p = Perf()
    for k in range(GraphMax + 3):
        _run(p, SAMPLE_ITS, sim=(k, 0, 0, 0, 0), loop=(k + 1) / 1000)
    assert p.n == GraphMax
    assert p.ms[0, 0] == pytest.approx(3) and p.ms[-1, 0] == pytest.approx(GraphMax + 2)


def test_json_only_when_new():
    p = Perf()
    _run(p, SAMPLE_ITS)
    data = p.to_json()
    assert data["phases"] == list(PHASES) and data["every"] == SAMPLE_ITS
    assert len(data["ms"]) == 1 and len(data["ms"][0]) == len(PHASES)
    assert p.to_json(since=data["version"]) == {"version": data["version"]}
    _run(p, SAMPLE_ITS)
    assert len(p.to_json(since=data["version"])["ms"]) == 2


def test_simulation_times_its_phases():
    sim = Simulation(seed=7)
    sim.iterate(3)
    life = SIM_PHASES.index("life")
    assert (sim.timings >= 0).all() and sim.timings[life] > 0
    assert sim.timings[life] == sim.timings.max()        # most of the time is life
