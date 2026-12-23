"""Zoom window v2: cell records and the events between packets (zoom2.py)."""
import numpy as np
import pytest

from lifegenes import helpers as h
from lifegenes import render as R
from lifegenes import zoom2 as Z
from lifegenes.constants import EnvX
from lifegenes.environment import ReCalcDNAConsts, ReCalcEnv, set_default_params
from lifegenes.state import World

from test_life import put

XW, YW = 100, 50          # window origin used below


@pytest.fixture
def w():
    world = World()
    set_default_params(world.envp)
    ReCalcDNAConsts(world.envp)
    ReCalcEnv(world.envp)
    for chem in (world.EnvO, world.EnvCO, world.EnvBI):
        chem[1:, 1:] = 10
    return world


def acc():
    return np.zeros((R.ZoomW + 2, R.ZoomH + 2, Z.N_EVENT_BYTES), np.uint8)


def events(world, x, y, xwin=XW, ywin=YW):
    """Events of world cell (x, y) after one AccumulateEvents."""
    a = acc()
    Z.AccumulateEvents(a, world.BioMass, xwin, ywin)
    return tuple(int(v) for v in a[x - xwin, y - ywin])


def packet(world, xwin=XW, ywin=YW, ev=None):
    v = R.View()
    v.set_zoom(x0=xwin, y0=ywin)
    sl = v.zoom_slice(world)
    data = v.cells_packet(sl, acc() if ev is None else ev)
    return np.frombuffer(data, Z.CELL_DTYPE).reshape(R.ZoomH + 2, R.ZoomW + 2)


def test_packet_layout(w):
    assert Z.CELL_DTYPE.itemsize == 22
    p = packet(w)
    assert p.shape == (R.ZoomH + 2, R.ZoomW + 2)
    assert (p["r"] == 10).all() and (p["g"] == 10).all() and (p["b"] == 10).all()
    assert not (p["flags"] & Z.F_ALIVE).any()


def test_cell_state(w):
    B = put(w, XW + 3, YW + 5, dna={2: 3, 4: 10, 6: 7, 8: 21, 9: 63, 13: 7, 14: 8, 15: 9}, mature=True,
            Mass=6, Life=2, Energy=300, Actions=12)
    h.FLAGS_SetAttack(B, True)
    c = packet(w)[5, 3]                                  # row y, column x
    f = int(c["flags"])
    assert f & Z.F_ALIVE and f & Z.F_MATURE and f & Z.F_ATTACKED and f & Z.F_VIRUS
    assert f & Z.F_LOWLIFE                                # life 2 < mass 6 / 2
    assert (c["food"], c["mass"], c["life"], c["energy"]) == (3, 6, 2, 300)
    assert (c["mod0"], c["mod1"], c["mod2"], c["actions"]) == (7, 8, 9, 12)
    assert (c["prot"], c["at1"], c["at2"]) == (7, 21, 63)


def test_face_is_the_planned_or_made_move(w):
    put(w, XW + 1, YW + 1, NextMovie=243)                # moved left
    put(w, XW + 3, YW + 1, NextMovie=1)                  # wants to go up (blocked)
    put(w, XW + 5, YW + 1)                               # stays
    put(w, XW + 7, YW + 1, NextMovie=240)                # pushed down by gravity
    p = packet(w)
    assert [int(p[1, x]["face"]) for x in (1, 3, 5, 7)] == [3, 1, 0, 0]


def test_sensor_codes_match_the_cell_info():
    from lifegenes.cellinfo import SENSOR_INFO
    assert [c for c in range(256) if Z.SensorEnabled(c)] == sorted(SENSOR_INFO)


def test_sensors_count_the_enabled_ones(w):
    put(w, XW + 1, YW + 1, dna={21: 5, 22: 0, 23: 201, 24: 200})     # 5 and 200
    put(w, XW + 3, YW + 1, dna={21: 1, 22: 100, 23: 150, 24: 188})
    put(w, XW + 5, YW + 1, dna={21: 0, 22: 204, 23: 255, 24: 201})
    p = packet(w)
    assert [int(p[1, x]["sensors"]) for x in (1, 3, 5)] == [2, 4, 0]


def test_doomsday_food_is_capped(w):
    put(w, XW + 1, YW + 1, dna={2: 99})
    assert packet(w)[1, 1]["food"] == 13            # 7 until 2026-10-17: now an omnivore


def test_events(w):
    put(w, XW + 2, YW + 2, NextMovie=243)                # moved left
    assert events(w, XW + 2, YW + 2) == (Z.EV_MOVE, 3, 0, 0)
    put(w, XW + 4, YW + 4, Actions=12)                   # bit the cell below
    assert events(w, XW + 4, YW + 4) == (Z.EV_ATTACK, 0, 2, 2)
    put(w, XW + 6, YW + 6, Actions=41)                   # poisoned the cell above
    assert events(w, XW + 6, YW + 6) == (Z.EV_ATTACK, 0, 1, 3)
    put(w, XW + 8, YW + 8, Actions=24)                   # infected the cell on the right
    assert events(w, XW + 8, YW + 8) == (Z.EV_INFECT, 0, 4 << 4, 0)
    put(w, XW + 10, YW + 10, Actions=55)                 # was eaten... still alive here
    assert events(w, XW + 10, YW + 10)[0] == Z.EV_HIT
    put(w, XW + 12, YW + 12, Actions=51)
    assert events(w, XW + 12, YW + 12)[0] == Z.EV_INFECTED
    B = put(w, XW + 14, YW + 14, Messages=0x30)          # MsgOut 3
    assert events(w, XW + 14, YW + 14)[0] == Z.EV_MSG
    B = put(w, XW + 16, YW + 16, Actions=50)             # divided: died
    B["free"] = True
    h.FLAGS_SetIsNew(B, True)
    assert events(w, XW + 16, YW + 16) == (Z.EV_DIED, 0, 0, 1 << 4)


@pytest.mark.parametrize("dna, actions, weapon", [
    ({2: 3}, 2, Z.W_EAT), ({2: 6}, 3, Z.W_EAT),             # predator, small predator
    ({2: 4}, 12, Z.W_BITE), ({2: 4, 15: 57}, 12, Z.W_BITE),  # parasite, its food first
    ({15: 57}, 12, Z.W_PARASITE), ({14: 48}, 11, Z.W_PARASITE),
    ({14: 55}, 13, Z.W_SCAVENGER), ({15: 56}, 14, Z.W_SCAVENGER),
    ({14: 19}, 41, Z.W_POISON), ({15: 20}, 42, Z.W_POISON), ({14: 71}, 43, Z.W_POISON),
    ({14: 35}, 44, Z.W_KILLER), ({14: 19, 15: 35}, 41, Z.W_KILLER),  # gene 15 acted last
    ({}, 12, Z.W_BITE), ({}, 41, Z.W_POISON),                  # no module: as before
])
def test_attack_weapon(w, dna, actions, weapon):
    put(w, XW + 4, YW + 4, dna=dna, mature=True, Actions=actions)
    assert events(w, XW + 4, YW + 4)[3] == weapon


def test_food_attack_is_shown_before_a_module_attack(w):
    # user decision, 2026-09-29
    v = R.View()
    v.set_zoom(x0=XW, y0=YW)
    B = put(w, XW + 2, YW + 2, dna={2: 3, 14: 35}, mature=True, Actions=2)   # ate below
    v.accumulate(w)
    B["Actions"] = 41                                    # then killed above
    v.accumulate(w)
    assert tuple(v.take_events()[2, 2]) == (Z.EV_ATTACK, 0, 2, Z.W_EAT)
    B["Actions"] = 41                                    # a new packet: the killer shows
    v.accumulate(w)
    assert tuple(v.take_events()[2, 2]) == (Z.EV_ATTACK, 0, 1, Z.W_KILLER)


def test_births_know_where_the_parent_is(w):
    put(w, XW + 2, YW + 2, Actions=34)                   # budding: the child is on the right
    C = put(w, XW + 3, YW + 2)
    h.FLAGS_SetIsNew(C, True)
    assert events(w, XW + 3, YW + 2) == (Z.EV_BORN, 3 << 4, 0, 0)    # parent on the left
    put(w, XW + 6, YW + 6, Actions=61)                   # division: placed above the parent
    assert events(w, XW + 6, YW + 6) == (Z.EV_BORN, 2 << 4, 0, 0)    # parent below


def test_events_wrap_around_x(w):
    put(w, EnvX, 5, NextMovie=244)
    a = acc()
    Z.AccumulateEvents(a, w.BioMass, 0, 0)
    assert a[0, 5, 0] == Z.EV_MOVE                        # left of column 1: column EnvX


def test_events_add_up_until_taken(w):
    v = R.View()
    v.set_zoom(x0=XW, y0=YW)
    B = put(w, XW + 2, YW + 2, NextMovie=241)
    v.accumulate(w)
    B["NextMovie"] = 0
    B["Actions"] = 13
    v.accumulate(w)
    ev = v.take_events()
    assert tuple(ev[2, 2]) == (Z.EV_MOVE | Z.EV_ATTACK, 1, 3, 2)
    assert not v.take_events().any()                     # taken: collecting anew
    v.accumulate(w)
    v.set_zoom(x0=XW + 1)                                # the window moved: dropped
    assert not v.take_events().any()


def test_packet_has_the_rows_the_page_asked_for(w):
    v = R.View()
    v.set_zoom(x0=XW, y0=YW, rows=31)
    put(w, XW + 2, YW + 30, NextMovie=241)               # last row of the window
    v.accumulate(w)
    ev = v.take_events()
    assert ev.shape[:2] == (R.ZoomW + 2, 33) and ev[2, 30, 0] == Z.EV_MOVE
    data = v.cells_packet(v.zoom_slice(w), ev)
    p = np.frombuffer(data, Z.CELL_DTYPE).reshape(33, R.ZoomW + 2)
    assert p[30, 2]["ev"] == Z.EV_MOVE and p[30, 2]["flags"] & Z.F_ALIVE


def test_zoom_look_is_part_of_the_view():
    v = R.View()
    assert v.state()["zoom"]["vis"] == "v2"             # the page shows only v2
    v.set_zoom(vis="v1")
    assert v.state()["zoom"]["vis"] == "v1"
    with pytest.raises(ValueError):
        v.set_zoom(vis="v3")
