"""The Current Cell panel follows a selected cell as it moves, divides or gets infected.
When it dies, save its last state for the panel and for future openings of Details.
An already open Details window keeps its own snapshot. An empty point stays a point.

After each iteration (`follow`, under the engine lock) the cell is looked for where it can
be: a cell moves at most one place a turn, and the one that came from its place says so
(LifeMove: NextMovie = 0xF0 | the direction it went). A cell that divides dies and leaves
its children next to it (Actions 61..64: the direction from the parent). Nothing else gives
a cell a new place, so no ids are needed.
"""
from .helpers import GetX, GetY

# BioFlags bit (state.BIO_DTYPE)
_IS_NEW = 1
# Actions (life.Iteration)
_DIVIDED = 50          # the parent of two children (it dies)
_INFECTED = 52         # turned into a virus: the same cell, new genes
_CHILD = 60            # 61..64: a child of division, placed at that direction


def start(v, world):
    """View `v` has just selected its point: follow the cell there, if any."""
    v.cell_note = None
    v.cell_dead = None
    v.cell_rec = None
    v.cell_track = False
    if v.cell_on and not world.BioMass[v.cell_x, v.cell_y]["free"]:
        v.cell_track = True
        v.cell_rec = world.BioMass[v.cell_x, v.cell_y].copy()


def stop(v):
    """The world was made anew: the selection is a point again."""
    v.cell_track = False
    v.cell_rec = None
    v.cell_note = None
    v.cell_dead = None


def _moved_to(BioMass, x, y):
    """The place the cell at (x, y) moved to in this iteration, or None."""
    for d in range(1, 5):
        ny = GetY(y, d)
        if ny == 0:
            continue
        nx = GetX(x, d)
        n = BioMass[nx, ny]
        if not n["free"] and int(n["NextMovie"]) == 0xF0 | d:
            return nx, ny
    return None


def _child(BioMass, x, y):
    """Where the child of division of the parent at (x, y) is, the one with more Energy
    (with fission 5..7 the first child; then Mass, then the direction), or None."""
    best = None
    for d in range(1, 5):
        ny = GetY(y, d)
        if ny == 0:
            continue
        nx = GetX(x, d)
        n = BioMass[nx, ny]
        if n["free"] or int(n["Actions"]) != _CHILD + d or not int(n["BioFlags"]) & _IS_NEW:
            continue
        key = (int(n["Energy"]), int(n["Mass"]))
        if best is None or key > best[0]:
            best = (key, nx, ny)
    return None if best is None else best[1:]


def where(BioMass, x, y):
    """What became of the cell that was at (x, y) before this iteration:
    ("here" | "moved" | "infected" | "divided", x, y) while it lives (a child of its
    division counts), or ("killed" | "died", x, y)."""
    to = _moved_to(BioMass, x, y)
    if to is not None:
        return ("moved",) + to
    B = BioMass[x, y]
    a = int(B["Actions"])
    if not B["free"]:
        if int(B["BioFlags"]) & _IS_NEW:
            if a == _INFECTED:
                return "infected", x, y
            return "died", x, y          # it died and a newborn took its place
        return "here", x, y
    if a == _DIVIDED:
        child = _child(BioMass, x, y)
        if child is not None:
            return ("divided",) + child
    if 53 <= a <= 55:                    # poisoned, bitten or killed by another cell
        return "killed", x, y
    return "died", x, y


NOTES = {
    "infected": "Infected at iteration {its}: a virus now",
    "divided": "Divided at iteration {its}: following its child",
    "killed": "Killed by another cell at iteration {its}",
    "died": "Died at iteration {its}",
}


def follow(v, world, last_state):
    """After an iteration: move View `v`'s selection with its cell. When the cell has died,
    `last_state(x, y)` gives what the panel and the window keep (they are computed with
    the cell's last record put back in its place). Returns whether the selection moved."""
    if not (v.cell_on and v.cell_track):
        return False
    BioMass = world.BioMass
    x, y = v.cell_x, v.cell_y
    what, nx, ny = where(BioMass, x, y)
    its = int(world.Its)
    if what in NOTES:
        v.cell_note = {"kind": what, "its": its, "text": NOTES[what].format(its=its)}
    if what in ("killed", "died"):
        now = BioMass[x, y].copy()
        BioMass[x, y] = v.cell_rec
        try:
            v.cell_dead = last_state(x, y)
        finally:
            BioMass[x, y] = now
        v.cell_track = False
        v.cell_rec = None
        return False
    v.cell_rec = BioMass[nx, ny].copy()
    if (nx, ny) == (x, y):
        return False
    v.cell_x, v.cell_y = nx, ny
    v.follow_zoom()
    v._changed()
    return True
