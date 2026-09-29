"""DNA statistics page (dnastats.py): what is counted and how."""
import numpy as np
import pytest

from lifegenes import dnastats
from lifegenes.environment import ReCalcDNAConsts, ReCalcEnv, set_default_params
from lifegenes.state import World

from test_life import put


@pytest.fixture
def w():
    world = World()
    set_default_params(world.envp)
    ReCalcDNAConsts(world.envp)
    ReCalcEnv(world.envp)
    put(world, 1, 1, dna={2: 1, 8: 58, 9: 58, 14: 24, 15: 25, 21: 36, 22: 36, 23: 5,
                          16: 0x27, 17: 0x53, 10: 0b1000_0101},
        mature=True, Mass=10, Energy=300, LifeCount=20)
    put(world, 2, 1, dna={2: 1, 14: 24, 21: 5, 20: 7}, Mass=4, Energy=100, LifeCount=4)
    put(world, 3, 1, dna={2: 0, 13: 1}, Mass=2, Energy=50, LifeCount=2)
    return world


def chart(d, cid):
    return {c["id"]: c for c in d["charts"]}[cid]


def row(d, cid, v):
    return {r["v"]: r for r in chart(d, cid)["values"]}[v]


def test_counts_and_means(w):
    d = dnastats.compute(dnastats.snapshot(w))
    assert d["summary"]["cells"] == d["summary"]["selected"] == 3
    food = row(d, "g2", 1)
    assert food["n"] == 2 and food["share"] == pytest.approx(2 / 3)
    assert food["energy"] == 200 and food["mass"] == 7 and food["age"] == 12 and food["adult"] == 0.5
    assert sum(r["n"] for r in chart(d, "g2")["values"]) == 3


def test_a_module_in_both_genes_counts_once(w):
    d = dnastats.compute(dnastats.snapshot(w))
    assert row(d, "g8_9", 58)["n"] == 1                 # genes 8 and 9 both hold 58
    assert row(d, "g8_9", 0)["n"] == 2 and row(d, "g8_9", 0)["label"] == "None"
    assert row(d, "g14_15", 24)["n"] == 2 and row(d, "g14_15", 25)["n"] == 1
    assert row(d, "g14_15", 24)["label"].startswith("Shock resistant")


def test_sensors_are_counted_once_per_cell(w):
    d = dnastats.compute(dnastats.snapshot(w))
    sens = {r["v"]: r["n"] for r in chart(d, "g21_24")["values"]}
    assert sens == {5: 2, 36: 1}                        # 36 in two slots of one cell
    assert [r["n"] for r in chart(d, "nsens")["values"]] == [1, 1, 1, 0, 0]


def test_packed_genes_are_split(w):
    d = dnastats.compute(dnastats.snapshot(w))
    assert row(d, "g16l", 7)["n"] == 1 and row(d, "g16l", 7)["label"] == "Remembers No food"
    assert row(d, "g16h", 2)["n"] == 1 and row(d, "g16h", 2)["label"] == "Forget chance 1 of 3"
    assert row(d, "g17h", 5)["label"] == "If Sensor4" and row(d, "g17l", 3)["label"] == "If Sensor2"
    bits = {r["label"]: r["n"] for r in chart(d, "g10")["values"]}
    assert bits["Sensor1"] == 1 and bits["Sensor3"] == 1 and bits["NOT (inverted)"] == 1
    assert bits["Sensor2"] == 0 and bits["Disabled (0)"] == 2
    assert row(d, "g20", 7)["label"] == "Channel 7" and row(d, "g20", 7)["n"] == 1


def test_filters(w):
    snap = dnastats.snapshot(w)
    d = dnastats.compute(snap, food="1")
    assert d["summary"]["selected"] == 2 and row(d, "g2", 0)["n"] == 0
    d = dnastats.compute(snap, stage="adult")
    assert d["summary"]["selected"] == 1 and d["summary"]["adult"] == 1
    d = dnastats.compute(snap, food="3", stage="young")
    assert d["summary"]["selected"] == 0 and chart(d, "g1")["values"] == []
