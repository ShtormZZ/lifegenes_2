"""Current Cell Info window (cellform.py): its tabs, and its Energy balance against
life.Iteration."""
import numpy as np
import pytest

from lifegenes import cellform as cf
from lifegenes import helpers as h
from lifegenes import life, track
from lifegenes.constants import EnvY
from lifegenes.environment import ReCalcDNAConsts, ReCalcEnv, set_default_params
from lifegenes.pascal import seed_rng
from lifegenes.render import View
from lifegenes.state import World

from test_life import put


@pytest.fixture
def w():
    world = World()
    set_default_params(world.envp)
    ReCalcDNAConsts(world.envp)
    ReCalcEnv(world.envp)
    for chem in (world.EnvO, world.EnvCO, world.EnvBI):
        chem[1:, 1:] = 10
    return world


def P(world):
    return world.envp[0]


def blocks(d, kind):
    return [b for tab in d["tabs"] for b in tab["blocks"] if b["type"] == kind]


def field(d, label):
    for b in blocks(d, "fields"):
        for f in b["fields"]:
            if f["label"] == label:
                return f["value"]
    raise KeyError(label)


def ledger(d):
    return blocks(d, "ledger")[0]


def rows(d, label):
    led = ledger(d)
    return [r for r in led["income"] + led["expenses"] if r["label"] == label]


def row(d, label):
    found = rows(d, label)
    assert len(found) == 1, (label, found)
    return found[0]


def form(world, x=5, y=5):
    return cf.cell_info_form(world, x, y)


def test_window_needs_a_live_cell(w):
    assert form(w) is None


def test_five_tabs(w):
    # user decision, 2026-10-27
    put(w, 5, 5)
    d = form(w)
    assert [t["title"] for t in d["tabs"]] == [
        "Current condition", "Global parameters", "Energy balance", "Modules", "Logic and movement"]
    kinds = [[b["type"] for b in t["blocks"]] for t in d["tabs"]]
    assert kinds[0][:2] == ["picture", "bars"] and kinds[2] == ["ledger"]
    assert kinds[3] == ["picture", "modules"]
    pictures = blocks(d, "picture")
    assert pictures[0]["labels"] is None and pictures[1]["labels"]["body"]
    assert pictures[0]["view"]["header"]["w"] == 3          # the cell with its neighbours


def test_details_snapshot_survives_death_and_replacement(w):
    w.Its = 42
    cell = put(w, 5, 5, Mass=6, Life=6)
    v = View()
    v.select(5, 5)
    track.start(v, w)
    opened = form(w)

    def last_state(x, y):
        return None, form(w, x, y)

    w.Its = 43
    cell["Mass"] = 7
    track.follow(v, w, last_state)
    latest = form(w)
    assert opened["its"] == 42 and field(opened, "Mass") == "6"
    assert latest["its"] == 43 and field(latest, "Mass") == "7"
    assert blocks(opened, "picture") != blocks(latest, "picture")

    w.Its = 44
    h.BIO_EraseCell(cell)
    track.follow(v, w, last_state)
    w.Its = 60
    put(w, 5, 5, Mass=1)
    saved = v.cell_dead[1]
    assert saved["its"] == 44 and field(saved, "Mass") == "7"
    assert blocks(saved, "picture") == blocks(latest, "picture")
    assert field(opened, "Mass") == "6"


def test_state_and_costs(w):
    w.EnvCO[5, 5] = 0                                       # no food: the Mass stays
    put(w, 5, 5, dna={3: 2, 5: 10, 13: 3, 21: 50, 22: 150, 23: 195}, Mass=6, Energy=50)
    d = form(w)
    assert field(d, "Mass") == "6"
    assert row(d, "Mass upkeep")["value"] == -6
    assert row(d, "Minimum temperature")["value"] == -int(P(w)["ConstDNATemp"][10])
    assert [row(d, f"Sensor {j}")["value"] for j in (1, 2, 3)] == [-1, -2, -3]
    assert row(d, "Child module 3")["value"] == -2
    assert row(d, "Food: CO -> O")["kind"] == cf.OFF          # no CO here
    assert field(d, "Channel") == ""                         # no communication


def test_omnivore_eats_now(w):
    B = put(w, 5, 5, dna={2: 8})
    assert field(form(w), "Omnivore eats now") == "Main: O -> CO"
    h.FLAGS_SetMemory(B, True)
    assert field(form(w), "Omnivore eats now") == "Extra: BIOD -> CO"
    assert row(form(w), "Food: BIOD -> CO (extra food, Memory)")["kind"] == cf.STEADY


def test_move_price_by_mass_after_the_turn(w):
    # BIOMoveEn + BIOMoveEnForMass per 1 Mass (2026-10-16), by the Mass it moves with
    P(w)["BIOMoveEn"] = 30
    P(w)["BIOMoveEnForMass"] = 2
    w.EnvCO[5, 5] = 0
    put(w, 5, 5, dna={8: 47, 17: 0x11}, Mass=10)
    d = form(w)
    assert field(d, "Move price") == "50"
    assert field(d, "Price now") == "40"                     # all-time 47: -20 % (2026-10-27)
    assert row(d, "Move")["amount"] == "-40" and row(d, "Move")["kind"] == cf.EVENT
    w.EnvCO[5, 5] = 10                                       # it eats: Mass 11
    assert field(form(w), "Move price") == "52"


def test_mass_upkeep_modules(w):
    def upkeep(**kw):
        put(w, 5, 5, dna={8: 58, 13: 14}, **kw)
        return row(form(w), "Mass upkeep")["value"]
    assert upkeep(Mass=3) == 0
    assert upkeep(Mass=6) == -3
    assert upkeep(Mass=6, mature=True) == -12                # 58 up to Mass 10


def test_alltime_costs(w):
    put(w, 5, 5, dna={8: 12, 9: 64})
    d = form(w)
    assert row(d, "Extra lifetime")["value"] == -12
    assert row(d, "Cuckoo")["value"] == -2
    assert field(d, "Max. Age now") == str(int(P(w)["ConstDNAAge"][2]) + 24)
    put(w, 5, 5, dna={8: 63, 21: 50})
    d = form(w)
    assert row(d, "Free sensors")["value"] == -4
    assert row(d, "Sensor 1")["value"] == 0                  # free


def test_young_and_adult_modules(w):
    put(w, 5, 5, dna={13: 3, 14: 7, 15: 36})
    d = form(w)
    assert row(d, "Child module 3")["kind"] == cf.STEADY
    assert row(d, "Adult module 7")["kind"] == cf.OFF and row(d, "Adult module 7")["note"] == "from adulthood"
    mods = {m["gene"]: m for m in blocks(d, "modules")[0]["modules"]}
    assert mods[13]["active"] and not mods[14]["active"] and mods[14]["note"] == "works from adulthood"
    assert mods[14]["short"] == "Extra lifetime and Energy" and mods[15]["short"] == "Loner"
    put(w, 5, 5, dna={13: 3, 14: 7, 15: 36}, mature=True)
    d = form(w)
    assert row(d, "Child module 3")["kind"] == cf.OFF
    me = int(P(w)["BIOModEnergy"])
    assert row(d, "Adult module 7")["value"] == me
    assert row(d, "Adult module 36")["value"] == me * 10        # nobody around
    put(w, 6, 5)
    assert row(form(w), "Adult module 36")["kind"] == cf.OFF


def test_virus_has_no_childbirth(w):
    put(w, 5, 5, dna={4: 10})
    d = form(w)
    assert not rows(d, "Childbirth") and row(d, "Virus")["value"] == -int(P(w)["BIOVirusEnergyDec"])


def test_childbirth_energy(w):
    put(w, 5, 5, dna={4: 4, 8: 24, 9: 34, 14: 5})           # +20, AdultPlus 2, one module
    birth = int(P(w)["BIOBirthEnergy"])
    e_born = birth + 20 - (2 * birth) // 10
    d = form(w)
    assert field(d, "Childbirth Energy now") == str(e_born)
    assert field(d, "Energy cost") == str(e_born)            # fission: two children
    base = (2 * e_born // 3) // 2
    assert field(d, "Children's Energy") == f"{base} / {base}"


def test_protection_colours(w):
    put(w, 5, 5, dna={6: 8, 13: 1})
    d = form(w)
    prot = {f["label"]: f for b in blocks(d, "fields") if b["title"] == "Protection"
            for f in b["fields"]}
    assert prot["CO resistance"]["value"] == "full" and prot["CO resistance"]["swatch"] == "co"
    assert prot["Predators and parasites"]["value"] == "protected"
    assert prot["Viruses"]["value"] == "no" and prot["Viruses"]["swatch"] == "virus"


def test_module_labels(w):
    put(w, 5, 5, dna={2: 3, 8: 5, 14: 35, 15: 26}, mature=True)
    labels = blocks(form(w), "picture")[1]["labels"]
    assert labels["mod1"] == "Adult module 35: Killer"
    assert labels["weapon0"] == "Mandibles: predator" and labels["weapon1"] == "Mandibles: killer (35)"
    assert labels["armor"] == "Spikes: protection from viruses"
    assert labels["at1"] == "All-time 5: Extra lifetime +10"


# Genes whose effects need a neighbour, a chance or a message, or change the place at random:
# left out of the comparison below (the cell is alone anyway).
EVENT_ADULT = {40}


def test_energy_balance_matches_iteration(w):
    """The STEADY rows of a lone cell add up to what one Iteration does to its Energy, for
    random genes, states and places (user decision, 2026-10-27: the balance must follow the
    simulation)."""
    rng = np.random.default_rng(2026_10_27)
    P(w)["BIOMatureEn"] = 255
    adult = [m for m in range(72) if m not in EVENT_ADULT]
    napr = np.ones(4, np.int64)
    compared = 0
    for n in range(400):
        x = 3 + 7 * (n % 150)
        y = int(rng.integers(3, EnvY - 2))
        for dx in range(-2, 3):
            for dy in range(-2, 3):
                w.BioMass[x + dx, y + dy]["free"] = True
                w.BioMass[x + dx, y + dy]["BioFlags"] = 0
        for chem in (w.EnvO, w.EnvCO, w.EnvBI):
            chem[x, y] = float(rng.integers(0, 31))
        dna = {k: int(rng.integers(0, 256)) for k in (1, 7, 10, 11, 16, 18, 20, 21, 22, 23, 24)}
        dna.update({
            2: int(rng.choice([0, 1, 2, 5, 7, 8, 9, 10, 11, 12])),
            3: int(rng.integers(0, 6)), 4: int(rng.choice([13, 13, 13, 10])),
            5: int(rng.integers(0, 26)), 6: int(rng.integers(0, 11)),
            8: int(rng.integers(0, 65)), 9: int(rng.integers(0, 65)), 12: 0,
            13: int(rng.integers(0, 20)), 14: int(rng.choice(adult)), 15: int(rng.choice(adult)),
            17: int(rng.integers(0, 16)), 19: int(rng.integers(0, 16)) << 4,
        })
        mass = int(rng.integers(3, 16))
        B = put(w, x, y, dna=dna, mature=bool(rng.integers(0, 2)), Mass=mass, Life=mass,
                LifeCount=int(rng.integers(0, 12)), Energy=150)
        mature = bool(h.FLAGS_GetMature(B))
        d = form(w, x, y)
        net = ledger(d)["total"]["net"]
        cap = mass * int(P(w)["BIOStoreEn"])
        seed_rng(n)
        life.IterationReset(w.BioMass, x, y, x, y)
        life.Iteration(w.BioMass, w.EnvO, w.EnvCO, w.EnvBI, w.envp, x, y, x, y, 1, napr, 0)
        B = w.BioMass[x, y].copy()
        w.BioMass[x, y]["free"] = True
        # what the balance leaves out: death, growing up, the limits of Energy
        if B["free"] or bool(h.FLAGS_GetMature(B)) != mature or not 0 < B["Energy"] < cap:
            continue
        assert int(B["Energy"]) - 150 == net, (n, dna, mass, mature, ledger(d))
        compared += 1
    assert compared > 250
