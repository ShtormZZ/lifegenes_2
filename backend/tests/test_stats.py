"""Global Info statistics (stats.py): DoStat counters, pages, graph history."""
import numpy as np
import pytest

from lifegenes import helpers as h
from lifegenes.simulation import Simulation
from lifegenes.stats import (
    F_AGE_DEATH, F_BIRTH, F_CELLS, F_DEATH, F_DEATH_BY_ATTACK, F_FOOD, F_MATURE, F_MOVE_BLOCKED,
    F_MOVE_DO, F_MOVE_MASS, F_MOVE_PAID, F_MSG_RCVD, F_MSG_SENT, F_OMNI, F_OMNI_EXTRA, F_PREDATORS, F_SENSORS, F_VIRUSES, LINE_GRAPHS, PERIODS,
    DoStatCounts, Stats,
)
from lifegenes.state import World

LABELS = [
    "Content of CO", "Content of O", "Content of biological waste", "Content of biomass",
    "Died", "Born", "Adult cells", "Average height of evo. tree", "Balance Life/Death",
    "Average Mass", "Average Energy", "Average Energy per 1 Mass", "Average Age",
    "Average Death Age", "Predators", "Omnivores", "Omnivores on main food",
    "Omnivores on extra food", "Viruses", "Number of rescued attacks",
    "Cells can move", "Cells moved", "Cells blocked moving", "Sensor usage index", "All mass",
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
    assert c[F_MOVE_DO] == 0 and c[F_MOVE_BLOCKED] == 0


def test_omnivores_are_counted_with_the_food_they_eat_now():
    # food 7..12, and those with the Memory flag set: on their extra food (2026-10-17)
    w = small_world()
    put(w, 1, 1, g2=7)
    h.FLAGS_SetMemory(put(w, 2, 1, g2=12), True)
    h.FLAGS_SetMemory(put(w, 3, 1, g2=1), True)          # not an omnivore
    c = DoStatCounts(w.BioMass, w.EnvO, w.EnvCO, w.EnvBI)
    assert (c[F_OMNI], c[F_OMNI_EXTRA]) == (2, 1)
    assert c[F_FOOD + 7] == c[F_FOOD + 12] == c[F_FOOD + 1] == 1


def test_move_price_and_messages_are_counted():
    # the moves made, by what they paid and the movers' Mass; messages sent and received
    # (2026-10-17)
    w = small_world()
    a = put(w, 1, 1)
    a["NextMovie"], a["MoveCost"], a["Mass"] = 0xF4, 30, 4
    b = put(w, 2, 1)
    b["NextMovie"], b["MoveCost"], b["Mass"] = 0xF1, 10, 6
    put(w, 3, 1)["Messages"] = 0x30                      # sent
    put(w, 4, 1)["Messages"] = 0x02                      # received
    put(w, 5, 1)["Messages"] = 0x11                      # both
    c = DoStatCounts(w.BioMass, w.EnvO, w.EnvCO, w.EnvBI)
    assert (c[F_MOVE_PAID], c[F_MOVE_MASS]) == (40, 10)
    assert (c[F_MSG_SENT], c[F_MSG_RCVD]) == (2, 2)
    st = Stats()
    w.envp[0]["BIOMoveEn"], w.envp[0]["BIOMoveEnForMass"] = 20, 3
    st.update(w)
    g = st.to_json()["graphs"]
    assert g["move_price"][-1] == 20 + 5 * 3 and g["move_paid"][-1] == 20
    assert g["msg_sent"][-1] == g["msg_rcvd"][-1] == pytest.approx(2 / 5)


def test_moves_made_and_failed_are_counted_apart():
    # Delphi counted a move that failed as made (user decision, 2026-10-16)
    w = small_world()
    put(w, 1, 1)["NextMovie"] = 0xF4                     # moved right
    put(w, 2, 1)["NextMovie"] = 3                        # wanted to go left: taken
    put(w, 3, 1)                                         # did not want to move
    c = DoStatCounts(w.BioMass, w.EnvO, w.EnvCO, w.EnvBI)
    assert (c[F_MOVE_DO], c[F_MOVE_BLOCKED]) == (1, 1)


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
    cap = PERIODS[0][1]
    for k in range(cap + 5):
        w.BioMass[2, 1]["free"] = k % 2 == 0   # alternate 1 / 2 cells
        st.update(w)
    first = st.histories[0]
    assert first.n == cap
    cells = first.lines[:, 0]
    assert set(np.unique(cells)) == {1.0, 2.0}
    assert cells[-1] == (1.0 if (cap + 4) % 2 == 0 else 2.0)
    js = st.to_json()
    assert len(js["graphs"]["cells"]) == cap and len(js["graphs"]["food"][0]) == 8
    assert js["capacity"] == cap == 400              # 20 000 iterations (user decision, 2026-10-05)


def test_stats_without_graphs_have_the_pages_only():
    # for a page whose Graphs list is folded (user decision, 2026-10-16)
    sim = Simulation(seed=43)
    sim.iterate(100)
    full, short = sim.stats.to_json(), sim.stats.to_json(graphs=False)
    assert "graphs" not in short and "append" not in short
    assert short == {k: v for k, v in full.items() if k != "graphs"}
    v = full["periods"][0]["version"]
    assert "append" not in sim.stats.to_json(since=v, graphs=False)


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


# --- long graph histories and the graphs of 2026-10-04 ---------------------------------

def test_mass_energy_and_death_graphs():
    st = Stats()
    w = small_world()
    a = put(w, 1, 1)
    a["Mass"], a["Energy"] = 2, 30
    b = put(w, 2, 1)
    b["Mass"], b["Energy"] = 4, 60
    b["LifeCount"] = 0                               # born in the last iteration
    b["EvoTree"] = 7
    b["DNA"][3] = 5
    h.FLAGS_SetAttack(b, True)                       # attacked and alive: a rescued attack
    st.update(w)
    js = st.to_json()["graphs"]
    assert js["mass_avg"] == [3.0] and js["energy_mass"] == [15.0] and js["health"] == [2.0]
    assert js["evo_max"] == [7.0] and js["rescued"] == [1.0]
    assert js["metab"] == [[0.5, 0, 0, 0, 0, 0.5]]   # metabolism x0.5 and x2.5 (gene 3: 0, 5)
    assert js["death_age"] == [None] and js["born_died"] == [None]   # nobody died
    for x, age in ((3, 10), (4, 20)):                # two died: free cells marked isNew
        d = w.BioMass[x, 1]
        d["BioFlags"], d["LifeCount"] = 1, age
    st.update(w)
    js = st.to_json()["graphs"]
    assert js["death_age"][1] == 15.0
    assert js["born_died"][1] == 0.5                 # 1 newborn per 2 dead


def sample(st, w, its, cells):
    for x in range(1, 5):
        w.BioMass[x, 1]["free"] = x > cells
    w.Its = its
    st.update(w)


def test_long_history_points_are_window_means():
    every = PERIODS[1][0]
    st = Stats()
    w = small_world()
    for k in range(1, every // 50 + 1):              # one window: 1, 2, 3, 4, 1 cells
        sample(st, w, k * 50, (k - 1) % 4 + 1)
        assert st.histories[1].n == (1 if k * 50 == every else 0)
    hist = st.histories[1]
    assert hist.its == every
    assert hist.lines[0, 0] == pytest.approx(np.mean([(k - 1) % 4 + 1 for k in range(1, 6)]))
    assert st.histories[0].n == every // 50 and st.histories[2].n == 0
    assert hist.shares["mass"][0].sum() == pytest.approx(1, abs=1e-3)


def test_long_history_mean_skips_missing_values():
    st = Stats()
    w = small_world()
    put(w, 1, 1)
    for k in range(1, 6):
        d = w.BioMass[3, 1]
        d["BioFlags"], d["LifeCount"] = (1, 10 * k) if k == 2 else (0, 0)   # one death
        w.Its = k * 50
        st.update(w)
    assert st.history_json(1)["graphs"]["death_age"] == [20.0]


def test_long_history_scrolls_and_resets():
    every, cap = PERIODS[1]
    st = Stats()
    w = small_world()
    for p in range(cap + 2):
        sample(st, w, (p + 1) * every, p % 4 + 1)    # one sample a window, for speed
    hist = st.histories[1]
    assert hist.n == cap and hist.lines[-1, 0] == (cap + 1) % 4 + 1
    v = hist.version
    st.reset()
    assert st.history_json(1)["graphs"]["cells"] == [] and hist.version > v


def test_graph_values_have_four_significant_digits():
    from lifegenes.stats import _series
    a = np.array([481302, 0.123456, 17.25, 0, np.nan], np.float64)
    assert _series(a) == [481300.0, 0.1235, 17.25, 0.0, None]


def test_stats_send_only_the_new_points():
    st = Stats()
    w = small_world()
    put(w, 1, 1)
    for _ in range(3):
        st.update(w)
    full = st.to_json()
    v = full["periods"][0]["version"]
    assert len(full["graphs"]["cells"]) == 3 and "append" not in full
    for _ in range(2):
        st.update(w)
    js = st.to_json(v)
    assert "graphs" not in js and js["since"] == v
    assert js["append"]["cells"] == [1.0, 1.0] and len(js["append"]["food"]) == 2
    assert js["append"]["food"][0] == st.to_json()["graphs"]["food"][3]
    assert st.to_json(js["periods"][0]["version"])["append"]["cells"] == []   # up to date


def test_stats_send_everything_when_the_new_points_do_not_fit():
    st = Stats()
    w = small_world()
    put(w, 1, 1)
    st.update(w)
    v = st.to_json()["periods"][0]["version"]
    st.reset()                                       # a new world: the old points go
    assert "graphs" in st.to_json(v) and st.to_json(v)["graphs"]["cells"] == []
    v = st.to_json()["periods"][0]["version"]
    assert st.to_json(v)["append"]["cells"] == []    # right after the reset
    cap = st.histories[0].capacity
    for _ in range(cap + 1):                         # more than the history keeps
        st.update(w)
    assert len(st.to_json(v)["graphs"]["cells"]) == cap
    assert "graphs" in st.to_json(None) and "graphs" in st.to_json(10 ** 9)


def test_stats_block_tells_the_periods():
    st = Stats()
    w = small_world()
    sample(st, w, 50, 1)
    js = st.to_json()
    assert [(p["every"], p["capacity"]) for p in js["periods"]] == list(PERIODS)
    assert js["periods"][0]["its"] == 50 and js["periods"][1]["its"] == 0
    h1 = st.history_json(1)
    assert h1["period"] == 1 and set(h1["graphs"]) == set(LINE_GRAPHS) | {"mass", "food", "metab", "omni", "omnifood"}
