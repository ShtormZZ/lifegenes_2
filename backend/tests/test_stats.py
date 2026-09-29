"""Global Info statistics (stats.py): DoStat counters, pages, graph history."""
import numpy as np
import pytest

from lifegenes import helpers as h
from lifegenes.constants import GraphMax
from lifegenes.simulation import Simulation
from lifegenes.stats import (
    F_AGE_DEATH, F_BIRTH, F_CELLS, F_DEATH, F_DEATH_BY_ATTACK, F_FOOD, F_MATURE, F_PREDATORS,
    F_SENSORS, F_VIRUSES, DoStatCounts, Stats,
)
from lifegenes.state import World

LABELS = [
    "Content of CO", "Content of O", "Content of biological waste", "Content of biomass",
    "Died", "Born", "Adult cells", "Average height of evo. tree", "Balance Life/Death",
    "Average Mass", "Average Energy", "Average Energy per 1 Mass", "Average Age",
    "Average Death Age", "Predators", "Viruses", "Number of rescued attacks",
    "Cells can move", "Cells perform movement", "Sensor usage index", "All mass",
]


def small_world():
    w = World()
    for chem in (w.EnvO, w.EnvCO, w.EnvBI):
        chem[1:, 1:] = 1.0
    return w


def put(w, x, y, **dna):
    B = w.BioMass[x, y]
    B["free"] = False
    B["Mass"], B["Life"], B["Energy"], B["LifeCount"], B["EvoTree"] = 2, 2, 30, 5, 3
    B["DNA"][:] = 0
    for k, v in dna.items():
        B["DNA"][int(k[1:])] = v
    return B


def test_counters():
    w = small_world()
    put(w, 1, 1, g2=3)                    # predator
    put(w, 2, 1, g2=99, g4=10, g21=150)   # Doomsday virus, outer sensor (x2)
    m = put(w, 3, 1, g2=5)
    h.FLAGS_SetMature(m, True)
    m["LifeCount"] = 0                    # just born
    dead = w.BioMass[4, 1]
    dead["free"] = True
    dead["LifeCount"] = 12
    h.FLAGS_SetIsNew(dead, True)          # died this iteration ...
    h.FLAGS_SetAttack(dead, True)         # ... from an attack
    c = DoStatCounts(w.BioMass, w.EnvO, w.EnvCO, w.EnvBI)
    assert c[F_CELLS] == 3 and c[F_PREDATORS] == 1 and c[F_VIRUSES] == 1
    assert c[F_MATURE] == 1 and c[F_BIRTH] == 1 and c[F_SENSORS] == 2
    assert c[F_DEATH] == 1 and c[F_AGE_DEATH] == 12 and c[F_DEATH_BY_ATTACK] == 1
    food = c[F_FOOD:F_FOOD + 7]
    assert food[3] == 1 and food[5] == 1 and food[0] == 1  # 99 is counted as food 0


def test_pages_need_two_samples():
    sim = Simulation(seed=41)
    st = sim.stats
    st.update(sim.world)
    assert st.pages == []                  # no previous sample yet
    sim.iterate(1)
    st.update(sim.world)
    assert [p["label"] for p in st.pages] == LABELS
    assert all(p["value"] for p in st.pages)


def test_content_shares_add_up():
    sim = Simulation(seed=42)
    sim.iterate(100)                       # two DoStat samples at 50 and 100
    shares = [float(p["value"].split()[0]) for p in sim.stats.pages[:4]]
    assert sum(shares) == pytest.approx(100, abs=0.05)


def test_zero_division_is_guarded():       # Delphi bug #16 fixed
    st = Stats()
    w = small_world()
    put(w, 1, 1)
    st.update(w)
    st.update(w)                           # no deaths at all
    pages = {p["label"]: p for p in st.pages}
    assert pages["Average Death Age"]["value"] == "n/a"
    assert pages["Balance Life/Death"]["value"] == "n/a"
    assert pages["Died"]["change"] is None


def test_graph_history_scrolls():
    st = Stats()
    w = small_world()
    put(w, 1, 1)
    for k in range(GraphMax + 5):
        w.BioMass[2, 1]["free"] = k % 2 == 0   # alternate 1 / 2 cells
        st.update(w)
    assert st.GrPos == GraphMax
    cells = st.graph_lines[:, 0]
    assert set(np.unique(cells)) == {1.0, 2.0}
    assert cells[-1] == (1.0 if (GraphMax + 4) % 2 == 0 else 2.0)
    js = st.to_json()
    assert len(js["graphs"]["cells"]) == GraphMax and len(js["graphs"]["food"][0]) == 7
    assert js["capacity"] == GraphMax


def test_mass_graph_shares():
    sim = Simulation(seed=43)
    sim.iterate(50)
    row = sim.stats.to_json()["graphs"]["mass"][0]
    assert sum(row) == pytest.approx(1, abs=1e-3)


def test_reset_clears_graph_and_pages():
    sim = Simulation(seed=44)
    sim.iterate(100)
    v = sim.stats.version
    sim.reset_board()
    js = sim.stats.to_json()
    assert js["pages"] == [] and js["graphs"]["cells"] == [] and js["version"] > v


def test_energy_and_adults_graph():        # web addition, not in Delphi
    st = Stats()
    w = small_world()
    put(w, 1, 1)["Energy"] = 10
    m = put(w, 2, 1)
    m["Energy"] = 30
    h.FLAGS_SetMature(m, True)
    st.update(w)
    js = st.to_json()["graphs"]
    assert js["energy"] == [20.0] and js["adults"] == [0.5]
