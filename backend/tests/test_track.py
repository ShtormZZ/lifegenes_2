"""The selected cell is followed (track.py, user decision, 2026-10-27)."""
from lifegenes import helpers as h
from lifegenes import life, track
from lifegenes.constants import EnvX, EnvY
from lifegenes.render import View

from test_life import WHOLE, cell, put, run_iteration, w  # noqa: F401 (w: the fixture)


def selected(world, x, y, follow=False):
    v = View()
    v.select(x, y)
    track.start(v, world)
    if follow:
        v.set_zoom(open=True, follow=True)
    return v


def last_state(world):
    """What the panel would keep: here, the record put back in the cell's place."""
    return lambda x, y: ({"mass": int(world.BioMass[x, y]["Mass"])},
                         {"free": bool(world.BioMass[x, y]["free"])})


def follow(v, world):
    return track.follow(v, world, last_state(world))


def move(world, turn_m=1):
    life.LifeMove(world.BioMass, world.envp, *WHOLE, turn_m)


def test_follows_a_moving_cell(w):
    put(w, 10, 10, NextMovie=4)
    v = selected(w, 10, 10)
    assert v.cell_track
    move(w)
    assert follow(v, w)
    assert (v.cell_x, v.cell_y) == (11, 10) and v.cell_track and v.cell_note is None


def test_a_cell_that_moves_into_its_place_is_not_followed(w):
    put(w, 10, 10, NextMovie=4, Mass=3)
    put(w, 9, 10, NextMovie=4, Mass=7)
    v = selected(w, 10, 10)
    move(w, 3)                                    # right to left: (10, 10) moves first
    assert not cell(w, 10, 10)["free"] and cell(w, 10, 10)["Mass"] == 7
    follow(v, w)
    assert (v.cell_x, v.cell_y) == (11, 10) and v.cell_rec["Mass"] == 3


def test_follows_across_the_world_edge(w):
    put(w, 1, 10, NextMovie=3)
    v = selected(w, 1, 10)
    move(w)
    follow(v, w)
    assert (v.cell_x, v.cell_y) == (EnvX, 10)


def test_gravity_marks_the_way_it_went(w):
    # LifeMove keeps the direction the cell went, down with Gravity (2026-10-27)
    w.envp[0]["Gravity"] = 1                      # random(1) == 0 always
    put(w, 10, 10, NextMovie=1)                   # it wanted to go up
    v = selected(w, 10, 10)
    move(w, 2)
    assert cell(w, 10, 11)["NextMovie"] == 0xF2
    follow(v, w)
    assert (v.cell_x, v.cell_y) == (10, 11)


def test_stays_with_a_cell_that_does_not_move(w):
    put(w, 10, 10, Mass=4)
    put(w, 10, 11, NextMovie=0xF1)               # moved here from below, not from (10, 10)
    v = selected(w, 10, 10)
    assert not follow(v, w)
    assert (v.cell_x, v.cell_y) == (10, 10) and v.cell_track


def test_a_point_without_a_cell_stays_a_point(w):
    v = selected(w, 10, 10)
    assert v.cell_on and not v.cell_track
    put(w, 9, 10, NextMovie=4)
    move(w)
    follow(v, w)
    assert (v.cell_x, v.cell_y) == (10, 10) and not v.cell_track


def test_follows_the_child_of_division(w):
    put(w, 10, 10, dna={4: 5}, mature=True, Mass=8, Life=8, Energy=400)   # fission 60/40
    v = selected(w, 10, 10)
    run_iteration(w)
    assert cell(w, 10, 10)["free"] and cell(w, 10, 10)["Actions"] == 50
    follow(v, w)
    assert v.cell_track and (v.cell_x, v.cell_y) != (10, 10)
    child = cell(w, v.cell_x, v.cell_y)
    assert not child["free"] and 61 <= child["Actions"] <= 64
    others = [cell(w, x, y) for x, y in ((10, 9), (10, 11), (9, 10), (11, 10))
              if (x, y) != (v.cell_x, v.cell_y) and not cell(w, x, y)["free"]]
    assert len(others) == 1 and others[0]["Energy"] < child["Energy"]   # the 60 %
    assert v.cell_note["kind"] == "divided"


def test_an_infected_cell_is_still_followed(w):
    B = put(w, 10, 10)
    v = selected(w, 10, 10)
    h.FLAGS_SetIsNew(B, True)
    B["Actions"] = 52
    follow(v, w)
    assert v.cell_track and v.cell_note["kind"] == "infected"


def test_death_keeps_the_last_state(w):
    B = put(w, 10, 10, Mass=5)
    v = selected(w, 10, 10)
    h.BIO_EraseCell(B)
    B["Actions"] = 55                             # killed by another cell
    assert not follow(v, w)
    assert not v.cell_track and v.cell_note["kind"] == "killed"
    panel, window = v.cell_dead
    assert panel == {"mass": 5} and window == {"free": False}     # made with the cell put back
    assert cell(w, 10, 10)["free"] and cell(w, 10, 10)["Mass"] == 0   # and taken away again
    put(w, 9, 10, NextMovie=4)
    move(w)
    follow(v, w)
    assert (v.cell_x, v.cell_y) == (10, 10) and v.cell_dead[0] == {"mass": 5}


def test_a_cell_that_dies_by_itself(w):
    B = put(w, 10, 10)
    v = selected(w, 10, 10)
    h.BIO_EraseCell(B)
    follow(v, w)
    assert v.cell_note["kind"] == "died" and v.cell_dead is not None


def test_a_newborn_in_its_place_means_it_died(w):
    B = put(w, 10, 10, Mass=5)
    v = selected(w, 10, 10)
    put(w, 10, 10, Mass=1)                        # it died, a neighbour's bud took the place
    h.FLAGS_SetIsNew(B, True)
    follow(v, w)
    assert v.cell_note["kind"] == "died" and not v.cell_track


def test_a_new_selection_starts_afresh(w):
    B = put(w, 10, 10)
    v = selected(w, 10, 10)
    h.BIO_EraseCell(B)
    follow(v, w)
    put(w, 20, 20)
    v.select(20, 20)
    track.start(v, w)
    assert v.cell_track and v.cell_dead is None and v.cell_note is None


def test_zoom_follows_the_cell_near_its_edge(w):
    v = View()
    v.set_zoom(open=True, x0=20, y0=10)           # cells 21 .. 20 + cols
    mid = 20 + v.cols // 2
    put(w, mid, 10 + v.rows // 2, NextMovie=4)
    v.select(mid, 10 + v.rows // 2)
    track.start(v, w)
    v.set_zoom(follow=True)
    assert (v.V_XWin, v.V_YWin) == (20, 10)       # well inside: the window stays
    edge = 20 + v.cols - 1                        # the last column but one
    put(w, edge, 10 + v.rows // 2, NextMovie=4)
    v.select(edge, 10 + v.rows // 2)
    track.start(v, w)
    move(w)                                       # into the last column
    follow(v, w)
    assert v.cell_x == edge + 1
    assert v.V_XWin == edge - v.cols // 2 and v.V_YWin == 10   # in the middle along x


def test_moving_the_zoom_by_hand_ends_follow(w):
    put(w, 40, 30)
    v = selected(w, 40, 30, follow=True)
    assert v.zoom_follow and v.state()["zoom"]["follow"]
    v.set_zoom(cols=20)
    assert v.zoom_follow
    v.set_zoom(x0=100)
    assert not v.zoom_follow


def test_zoom_follow_stays_within_the_world(w):
    put(w, EnvX - 1, EnvY - 1)
    v = selected(w, EnvX - 1, EnvY - 1, follow=True)
    assert v.V_XWin == EnvX - v.cols and v.V_YWin == EnvY - v.rows
