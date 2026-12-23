"""World picture: the Delphi view modes.

Delphi: Unit1.pas (Visualize, VisualizeSmall, VisualizeZoom, VisualizeZoomMove) and
LifeGlobals.pas (Vis_DrawCell_Mov). Delphi draws into Image1's bitmap, which keeps its
content between calls: the world view fades old pixels to 80% before drawing cells (trails),
and the zoom frames blend with the previous picture. The world view here has no trails
(2026-10-16): each picture shows one iteration.

The world is shared by all clients, the view is not: every client has its own `View`
(mode, zoom window, selected cell). The world view pictures are the same for everybody,
so all 8 modes are drawn at once (`VisualizeAll`) in a background thread from a snapshot
of the world (`ExtractSnapshot`, see frames.py). They are drawn one pixel per cell,
x-major like the world (shape [EnvX, EnvY, 3]: written in the order the
snapshot is read, see VisualizeAll); the served picture averages each SCALE x SCALE block
(`Downsample`, which also turns it into rows). Each client marks its selected cell over it.

The zoom is a window of its own (in Delphi it replaced the world picture): ZoomW x ZoomH
cells, 11 x 11 pixels each, drawn into the client's `View.pic` from a copy of the window.
It draws a series of 2/8/10 animation frames per call, when the client asks for a
picture, which decouples the animation from the simulation speed (a deliberate
difference, see docs/delphi-bugs.md).

Not ported: VisualizePixels, V_PixelShader, V_NearVis and V_isEqual are never called in
the Delphi code.
"""
import io

import numpy as np
from numba import njit, prange
from PIL import Image

from .constants import (BIOCOLOR_B, BIOCOLOR_BS1, BIOCOLOR_BS2, BIOCOLOR_G, BIOCOLOR_GS1,
                        BIOCOLOR_GS2, BIOCOLOR_R, BIOCOLOR_RS1, BIOCOLOR_RS2, BIRTHCOLOR_B,
                        BIRTHCOLOR_G, BIRTHCOLOR_R, CENTR, FOOD_VIRUS, MODCOLOR_B, MODCOLOR_G,
                        MODCOLOR_R, OMNI_LAST, EnvX, EnvY, SENS_INNER_LAST, SENS_LAST,
                        SENS_LOOK_LAST)
from .helpers import (BIO_LifeIsLow, DecodedColor, FLAGS_GetAttack, FLAGS_GetIsNew,
                      FLAGS_GetMature, FLAGS_GetMemory, GetActionPixIn1, GetActionPixIn2,
                      GetActionPixIn3, GetActionPixIn4, GetActionPixOut)
from .pascal import pas_div, pas_trunc
from .zoom2 import CELL_DTYPE, N_EVENT_BYTES, AccumulateEvents, PackCells

_JIT = dict(cache=True, nogil=True)

# Delphi: Image1 is 729x422 (Unit1.dfm), its bitmap EnvX x EnvY (TForm1.FormCreate).
# Here the world is SCALE times larger on each side than the picture.
PicW = 729
PicH = 422
SCALE = EnvX // PicW
assert (EnvX, EnvY) == (SCALE * PicW, SCALE * PicH)
ZOOM = 11                                   # zoomed cell size in pixels
MAX_FRAMES = 10                             # super slow motion
# Delphi also had Messages, Memory and Wars (5..7), removed to save drawing time (user
# decision, 2026-10-05): the zoom window shows messages and attacks of each cell. Genome
# (2) replaced Delphi's Biology view (simple), age and energy (user decision, 2026-10-16).
WORLD_MODES = ("Environment view", "Biology view (food type+mass)", "Biology view (genome)",
               "Biology view (adult module 1)", "Biology view (adult module 2)", "Reproduction",
               "Evolution tree", "Sensor usage")
ZOOM_MODES = ("Fast motion", "Slow motion", "Super slow motion")
ZOOM_VIS = ("v1", "v2")     # v1: Delphi's frames drawn here; v2: cell data drawn by the browser
N_WORLD_MODES = len(WORLD_MODES)
FRAMES_SHAPE = (N_WORLD_MODES, EnvX, EnvY, 3)   # all world views, one pixel per cell


# --- RNG for the cell jitter --------------------------------------------------------

@njit(**_JIT)
def _vis_random(rng, n):
    """Delphi `Random(n)` (the RTL's linear congruential generator) on a private state.

    Delphi's render shares `Random` with the simulation threads. The port keeps them
    apart so drawing never changes how the world evolves.
    """
    s = (rng[0] * 0x08088405 + 1) & 0xFFFFFFFF
    rng[0] = s
    if n <= 0:
        return 0
    return (s * n) >> 32


# --- Vis_DrawCell_Mov: one zoomed cell, 11x11 pixels ---------------------------------

@njit(**_JIT)
def _c(r, g, b):
    return (np.int64(r), np.int64(g), np.int64(b))


@njit(**_JIT)
def _px(cell, x, y, c):
    cell[x, y, 0] = c[0]
    cell[x, y, 1] = c[1]
    cell[x, y, 2] = c[2]


@njit(**_JIT)
def _dots(cell, cx, cy, offsets, c):
    for d in offsets:
        _px(cell, cx + d[0], cy + d[1], c)


@njit(**_JIT)
def _cross(cell, cx, cy, B, mcol):
    """Cross of mcol; the centre is magenta when the memory flag is set (Mass 3, 4, >=5)."""
    _dots(cell, cx, cy, ((-1, 0), (1, 0), (0, 1), (0, -1)), mcol)
    if FLAGS_GetMemory(B):
        _px(cell, cx, cy, _c(250, 50, 250))
    else:
        _px(cell, cx, cy, mcol)


@njit(**_JIT)
def _modcols_near(cell, cx, cy, cellv, m1, m2):
    if cellv == 1:    # up
        _px(cell, cx + 1, cy + 1, m1)
        _px(cell, cx - 1, cy + 1, m2)
    elif cellv == 2:  # down
        _px(cell, cx + 1, cy - 1, m2)
        _px(cell, cx - 1, cy - 1, m1)
    elif cellv == 3:  # left
        _px(cell, cx + 1, cy + 1, m2)
        _px(cell, cx + 1, cy - 1, m1)
    elif cellv == 4:  # right
        _px(cell, cx - 1, cy + 1, m1)
        _px(cell, cx - 1, cy - 1, m2)


@njit(**_JIT)
def _birth_near(cell, cx, cy, cellv, bc):
    if cellv == 1:
        _px(cell, cx, cy + 1, bc)
    elif cellv == 2:
        _px(cell, cx, cy - 1, bc)
    elif cellv == 3:
        _px(cell, cx + 1, cy, bc)
    elif cellv == 4:
        _px(cell, cx - 1, cy, bc)


@njit(**_JIT)
def _energy_col(B):
    if B.Energy < 60:
        r = (np.int64(B.Energy) * 4) & 0xFF
        return _c(r, r, 0)
    return _c(255, 255, 0)


@njit(**_JIT)
def _energy_marks(cell, cx, cy, cellv, t):
    if cellv == 1:
        _dots(cell, cx, cy, ((-1, -1), (1, -1)), t)
    elif cellv == 2:
        _dots(cell, cx, cy, ((-1, 1), (1, 1)), t)
    elif cellv == 3:
        _dots(cell, cx, cy, ((-1, -1), (-1, 1)), t)
    elif cellv == 4:
        _dots(cell, cx, cy, ((1, -1), (1, 1)), t)


@njit(**_JIT)
def _move_small(cell, cx, cy, cellv, sh):
    """Movement (small), Mass 2 and 3."""
    if cellv == 2:
        _dots(cell, cx, cy, ((0, -2), (0, -3)), sh)
    elif cellv == 1:
        _dots(cell, cx, cy, ((0, 2), (0, 3)), sh)
    elif cellv == 3:
        _dots(cell, cx, cy, ((2, 0), (3, 0)), sh)
    elif cellv == 4:
        _dots(cell, cx, cy, ((-2, 0), (-3, 0)), sh)


@njit(**_JIT)
def _move_big(cell, cx, cy, cellv, B, sh):
    """Movement (large), Mass 4 and >=5: a flickering tail."""
    even = (B.LifeCount % 2) == 0
    if cellv == 3:
        if even:
            _dots(cell, cx, cy, ((4, -1), (3, -1)), sh)
        else:
            _dots(cell, cx, cy, ((3, 1), (4, 1)), sh)
    elif cellv == 4:
        if even:
            _dots(cell, cx, cy, ((-3, -1), (-4, -1)), sh)
        else:
            _dots(cell, cx, cy, ((-3, 1), (-4, 1)), sh)
    elif cellv == 2:
        if even:
            _dots(cell, cx, cy, ((-1, -3), (-1, -4)), sh)
        else:
            _dots(cell, cx, cy, ((1, -3), (1, -4)), sh)
    elif cellv == 1:
        if even:
            _dots(cell, cx, cy, ((-1, 3), (-1, 4)), sh)
        else:
            _dots(cell, cx, cy, ((1, 3), (1, 4)), sh)


@njit(**_JIT)
def _dir_px(cell, cx, cy, cellv, d, a, c):
    """Pixel at distance d; `a` = which side for cellv 1..4, as 0=left 1=right 2=down 3=up."""
    side = a[cellv - 1]
    if side == 0:
        _px(cell, cx - d, cy, c)
    elif side == 1:
        _px(cell, cx + d, cy, c)
    elif side == 2:
        _px(cell, cx, cy + d, c)
    else:
        _px(cell, cx, cy - d, c)


@njit(**_JIT)
def _sensors(cell, cx, cy, cellv, B, s1, s2, s3, s4, d):
    """External sensors (DNA 21..24 > 100) on the rim, rotated with the movement direction."""
    if cellv < 1 or cellv > 4:
        return
    if B.DNA[21] > 100:
        _dir_px(cell, cx, cy, cellv, d, (0, 1, 2, 3), s1)
    if B.DNA[22] > 100:
        _dir_px(cell, cx, cy, cellv, d, (3, 2, 0, 1), s2)
    if B.DNA[23] > 100:
        _dir_px(cell, cx, cy, cellv, d, (1, 0, 3, 2), s3)
    if B.DNA[24] > 100:
        _dir_px(cell, cx, cy, cellv, d, (2, 3, 1, 0), s4)


@njit(**_JIT)
def _sens_col(v, shded):
    if v > SENS_INNER_LAST:
        if v <= SENS_LOOK_LAST:
            return _c(150, 150, 150)
        return _c(250, 250, 50)
    return shded


@njit(**_JIT)
def Vis_DrawCell_Mov(B, ConstDNAAge, rng, cell):
    """Draw cell B into `cell` (uint8[11, 11, 3], indexed [x, y]).

    Delphi: LifeGlobals.pas:743. Pixels that stay black show the environment.
    """
    cell[:] = 0
    if not B.free:
        dx = 0
        dy = 0
        if B.Mass < 13:
            if B.Actions == 0:
                if B.NextMovie > 0:
                    nm = B.NextMovie
                    if nm == 241 or nm == 1:
                        dy = -1
                    elif nm == 242 or nm == 2:
                        dy = 1
                    elif nm == 243 or nm == 3:
                        dx = -1
                    elif nm == 244 or nm == 4:
                        dx = 1
                elif _vis_random(rng, B.Mass) == 0:  # small random wobble
                    dx = _vis_random(rng, 3) - 1
                    dy = _vis_random(rng, 3) - 1

        cellv = 3
        nm = B.NextMovie
        if nm == 241 or nm == 1:
            cellv = 1
        elif nm == 242 or nm == 2:
            cellv = 2
        elif nm == 243 or nm == 3:
            cellv = 3
        elif nm == 244 or nm == 4:
            cellv = 4

        cx = CENTR + dx
        cy = CENTR + dy

        # base colours
        f = B.DNA[2] if B.DNA[2] <= OMNI_LAST else FOOD_VIRUS
        mcol = _c(BIOCOLOR_R[f], BIOCOLOR_G[f], BIOCOLOR_B[f])
        shded = _c(BIOCOLOR_RS1[f], BIOCOLOR_GS1[f], BIOCOLOR_BS1[f])
        glow = _c(BIOCOLOR_RS2[f], BIOCOLOR_GS2[f], BIOCOLOR_BS2[f])
        birthcol = _c(BIRTHCOLOR_R[B.DNA[4]], BIRTHCOLOR_G[B.DNA[4]], BIRTHCOLOR_B[B.DNA[4]])

        if FLAGS_GetMature(B):
            m = B.DNA[14]
            modcol1 = _c(MODCOLOR_R[m], MODCOLOR_G[m], MODCOLOR_B[m]) if m > 0 else mcol
            m = B.DNA[15]
            modcol2 = _c(MODCOLOR_R[m], MODCOLOR_G[m], MODCOLOR_B[m]) if m > 0 else mcol
            adult = True
        else:
            modcol1 = shded
            modcol2 = shded
            adult = False

        if not adult:
            mcol = shded

        if B.DNA[4] == 10:  # virus
            mcol = _c(0, 220, 190) if adult else _c(0, 110, 95)

        # actions
        if FLAGS_GetAttack(B) and B.Mass > 5:
            shded = _c(255, 0, 0)
        if (B.Actions == 51 or B.Actions == 52) and B.Mass > 5:
            shded = _c(0, 240, 220)
        if B.Actions == 53:  # poison
            mcol = _c(0, 125, 0)
        if B.Actions == 54:  # bitten
            mcol = _c(mcol[0] + 50 if mcol[0] < 205 else 255, mcol[1], mcol[2])
        if BIO_LifeIsLow(B):
            mcol = _c(mcol[0] + 75 if mcol[0] < 180 else 255, mcol[1], mcol[2])
            shded = _c(shded[0] + 75 if shded[0] < 180 else 255, shded[1], shded[2])
        if B.LifeCount > ConstDNAAge[B.DNA[3]]:  # older than its age limit
            mcol = _c(pas_div(mcol[0] * 7, 10), pas_div(mcol[1] * 7, 10), pas_div(mcol[2] * 7, 10))

        s1 = _sens_col(B.DNA[21], shded)
        s2 = _sens_col(B.DNA[22], shded)
        s3 = _sens_col(B.DNA[23], shded)
        s4 = _sens_col(B.DNA[24], shded)
        tmpcol = _c(0, 0, 0)
        mass = B.Mass

        if mass == 1:
            _px(cell, cx, cy, mcol)
            _dots(cell, cx, cy, ((0, -1), (1, 0), (0, 1), (-1, 0)), shded)
            _dots(cell, cx, cy, ((-1, -1), (1, -1), (-1, 1), (1, 1)), glow)

        if mass == 2:
            _dots(cell, cx, cy, ((0, 0), (-1, 0), (1, 0), (0, 1), (0, -1)), mcol)
            _dots(cell, cx, cy, ((-1, -1), (1, -1), (-1, 1), (1, 1)), shded)
            _dots(cell, cx, cy, ((-2, 0), (0, -2), (2, 0), (0, 2)), glow)
            if B.NextMovie > 240:
                _move_small(cell, cx, cy, cellv, shded)

        if mass == 3:
            _cross(cell, cx, cy, B, mcol)
            _modcols_near(cell, cx, cy, cellv, modcol1, modcol2)
            _birth_near(cell, cx, cy, cellv, birthcol)
            _dots(cell, cx, cy, ((-2, 0), (0, -2), (2, 0), (0, 2)), shded)
            _dots(cell, cx, cy, ((-2, -1), (2, 1), (-1, 2), (1, -2),
                                 (-1, -2), (2, -1), (1, 2), (-2, 1)), glow)
            tmpcol = _energy_col(B)
            _energy_marks(cell, cx, cy, cellv, tmpcol)
            if B.NextMovie > 240:
                _move_small(cell, cx, cy, cellv, shded)

        if mass == 4:
            _cross(cell, cx, cy, B, mcol)
            _modcols_near(cell, cx, cy, cellv, modcol1, modcol2)
            _birth_near(cell, cx, cy, cellv, birthcol)
            _dots(cell, cx, cy, ((-2, 0), (0, -2), (2, 0), (0, 2),
                                 (-2, -1), (2, 1), (-1, 2), (1, -2)), shded)
            _dots(cell, cx, cy, ((-1, -2), (2, -1), (1, 2), (-2, 1)), glow)
            tmpcol = _energy_col(B)
            _energy_marks(cell, cx, cy, cellv, tmpcol)
            if B.NextMovie > 0:
                _move_big(cell, cx, cy, cellv, B, shded)

        if mass >= 5:
            _cross(cell, cx, cy, B, mcol)
            _modcols_near(cell, cx, cy, cellv, modcol1, modcol2)
            _birth_near(cell, cx, cy, cellv, birthcol)
            _dots(cell, cx, cy, ((-2, 0), (0, -2), (2, 0), (0, 2),
                                 (-2, -1), (2, 1), (-1, 2), (1, -2),
                                 (-1, -2), (2, -1), (1, 2), (-2, 1)), shded)
            _dots(cell, cx, cy, ((0, -3), (3, 0), (-3, 0), (0, 3),
                                 (2, 2), (-2, -2), (2, -2), (-2, 2)), glow)
            tmpcol = _energy_col(B)
            _energy_marks(cell, cx, cy, cellv, tmpcol)
            if B.NextMovie > 0:
                _move_big(cell, cx, cy, cellv, B, shded)

        if mass == 6:
            _dots(cell, cx, cy, ((-2, -2), (2, -2), (-2, 2), (2, 2)), shded)
            _dots(cell, cx, cy, ((-1, -3), (3, -1), (-3, 1), (1, 3),
                                 (1, -3), (3, 1), (-3, -1), (-1, 3)), glow)

        if mass == 7:
            _dots(cell, cx, cy, ((0, -2), (-2, 0), (0, 2), (2, 0)), mcol)
            _dots(cell, cx, cy, ((0, -3), (3, 0), (-3, 0), (0, 3)), shded)
            _dots(cell, cx, cy, ((-1, -3), (3, -1), (-3, 1), (1, 3),
                                 (1, -3), (3, 1), (-3, -1), (-1, 3)), glow)
            _sensors(cell, cx, cy, cellv, B, s1, s2, s3, s4, 3)

        if mass == 8:
            _dots(cell, cx, cy, ((0, -2), (-2, 0), (0, 2), (2, 0),
                                 (-2, 1), (1, 2), (-1, -2), (2, -1)), mcol)
            _dots(cell, cx, cy, ((0, -3), (3, 0), (-3, 0), (0, 3),
                                 (-3, 1), (1, 3), (-1, -3), (3, -1)), shded)
            _dots(cell, cx, cy, ((1, -3), (3, 1), (-3, -1), (-1, 3)), glow)
            _sensors(cell, cx, cy, cellv, B, s1, s2, s3, s4, 3)

        if mass >= 9:
            _dots(cell, cx, cy, ((0, -2), (-2, 0), (0, 2), (2, 0),
                                 (-2, 1), (1, 2), (-1, -2), (2, -1),
                                 (-2, -1), (1, -2), (2, 1), (-1, 2)), mcol)
            _dots(cell, cx, cy, ((0, -3), (3, 0), (-3, 0), (0, 3),
                                 (-3, 1), (1, 3), (-1, -3), (3, -1),
                                 (-3, -1), (1, -3), (3, 1), (-1, 3),
                                 (-2, -2), (-2, 2), (2, -2), (2, 2)), shded)
            _dots(cell, cx, cy, ((3, -2), (3, 2), (-3, -2), (-3, 2),
                                 (2, -3), (-2, -3), (2, 3), (-2, 3),
                                 (0, -4), (4, 0), (-4, 0), (0, 4)), glow)
            _sensors(cell, cx, cy, cellv, B, s1, s2, s3, s4, 3)
            if adult:
                if cellv == 1:
                    _dots(cell, cx, cy, ((2, 1), (1, 2)), modcol1)
                    _px(cell, cx - 2, cy + 1, modcol2)
                    _px(cell, cx - 1, cy + 2, modcol2)
                elif cellv == 2:
                    _px(cell, cx + 2, cy - 1, modcol2)
                    _px(cell, cx - 2, cy - 1, modcol1)
                    _px(cell, cx + 1, cy - 2, modcol2)
                    _px(cell, cx - 1, cy - 2, modcol1)
                elif cellv == 3:
                    _px(cell, cx + 1, cy + 2, modcol2)
                    _px(cell, cx + 1, cy - 2, modcol1)
                    _px(cell, cx + 2, cy + 1, modcol2)
                    _px(cell, cx + 2, cy - 1, modcol1)
                elif cellv == 4:
                    _px(cell, cx - 2, cy + 1, modcol1)
                    _px(cell, cx - 2, cy - 1, modcol2)
                    _px(cell, cx - 1, cy + 2, modcol1)
                    _px(cell, cx - 1, cy - 2, modcol2)
            if cellv == 1:
                _dots(cell, cx, cy, ((-2, -1), (2, -1)), tmpcol)
            elif cellv == 2:
                _dots(cell, cx, cy, ((-2, 1), (2, 1)), tmpcol)
            elif cellv == 3:
                _dots(cell, cx, cy, ((-1, -2), (-1, 2)), tmpcol)
            elif cellv == 4:
                _dots(cell, cx, cy, ((1, -2), (1, 2)), tmpcol)
            if nm == 1:  # Delphi uses NextMovie here, not cellv
                _px(cell, cx, cy + 2, birthcol)
            elif nm == 2:
                _px(cell, cx, cy - 2, birthcol)
            elif nm == 3:
                _px(cell, cx + 2, cy, birthcol)
            elif nm == 4:
                _px(cell, cx - 2, cy, birthcol)

        if mass == 10:
            _dots(cell, cx, cy, ((-2, 2), (-2, -2), (2, 2), (2, -2)), mcol)
            _dots(cell, cx, cy, ((-3, 2), (-2, -3), (2, 3), (3, -2),
                                 (-3, -2), (2, -3), (-2, 3), (3, 2)), shded)
            _dots(cell, cx, cy, ((-1, -4), (4, -1), (-4, -1), (-1, 4),
                                 (1, -4), (4, 1), (-4, 1), (1, 4)), glow)

        if mass == 11:
            _dots(cell, cx, cy, ((-2, 2), (-2, -2), (2, 2), (2, -2),
                                 (0, 3), (0, -3), (3, 0), (-3, 0)), mcol)
            _dots(cell, cx, cy, ((0, 4), (0, -4), (4, 0), (-4, 0),
                                 (-3, 2), (-2, -3), (2, 3), (3, -2),
                                 (-3, -2), (2, -3), (-2, 3), (3, 2)), shded)
            _dots(cell, cx, cy, ((-1, -4), (4, -1), (-4, -1), (-1, 4),
                                 (1, -4), (4, 1), (-4, 1), (1, 4),
                                 (-2, -4), (4, -2), (-4, -2), (-2, 4),
                                 (2, -4), (4, 2), (-4, 2), (2, 4),
                                 (3, -3), (3, 3), (-3, -3), (-3, 3)), glow)
            _sensors(cell, cx, cy, cellv, B, s1, s2, s3, s4, 4)

        if mass == 12:
            _dots(cell, cx, cy, ((1, 3), (-1, -3), (3, -1), (-3, 1)), mcol)
            _dots(cell, cx, cy, ((1, 4), (-1, -4), (4, -1), (-4, 1)), shded)
            _dots(cell, cx, cy, ((-2, 2), (-2, -2), (2, 2), (2, -2),
                                 (0, 3), (0, -3), (3, 0), (-3, 0)), mcol)
            _dots(cell, cx, cy, ((0, 4), (0, -4), (4, 0), (-4, 0),
                                 (-3, 2), (-2, -3), (2, 3), (3, -2),
                                 (-3, -2), (2, -3), (-2, 3), (3, 2)), shded)
            _dots(cell, cx, cy, ((-1, 4), (4, 1), (1, -4), (-4, -1),
                                 (-2, -4), (4, -2), (-4, -2), (-2, 4),
                                 (2, -4), (4, 2), (-4, 2), (2, 4),
                                 (3, -3), (3, 3), (-3, -3), (-3, 3)), glow)
            _sensors(cell, cx, cy, cellv, B, s1, s2, s3, s4, 4)

        if mass >= 13:  # dx = dy = 0 here, so the radius-5 pixels stay inside
            _dots(cell, cx, cy, ((-1, 3), (1, -3), (3, 1), (-3, -1)), mcol)
            _dots(cell, cx, cy, ((-1, 4), (1, -4), (4, 1), (-4, -1)), shded)
            _dots(cell, cx, cy, ((1, 3), (-1, -3), (3, -1), (-3, 1)), mcol)
            _dots(cell, cx, cy, ((1, 4), (-1, -4), (4, -1), (-4, 1)), shded)
            _dots(cell, cx, cy, ((-2, 2), (-2, -2), (2, 2), (2, -2),
                                 (0, 3), (0, -3), (3, 0), (-3, 0)), mcol)
            _dots(cell, cx, cy, ((0, 4), (0, -4), (4, 0), (-4, 0),
                                 (-3, 2), (-2, -3), (2, 3), (3, -2),
                                 (-3, -2), (2, -3), (-2, 3), (3, 2)), shded)
            _dots(cell, cx, cy, ((-2, -4), (4, -2), (-4, -2), (-2, 4),
                                 (2, -4), (4, 2), (-4, 2), (2, 4),
                                 (3, -3), (3, 3), (-3, -3), (-3, 3),
                                 (5, 0), (-5, 0), (0, -5), (0, 5),
                                 (5, -1), (-5, -1), (-1, -5), (-1, 5),
                                 (5, 1), (-5, 1), (1, -5), (1, 5)), glow)
            _sensors(cell, cx, cy, cellv, B, s1, s2, s3, s4, 4)

        if mass == 14:
            _dots(cell, cx, cy, ((-2, 3), (2, -3), (3, 2), (-3, -2)), mcol)
            _dots(cell, cx, cy, ((-2, 4), (2, -4), (4, 2), (-4, -2),
                                 (3, 3), (-3, -3), (3, -3), (-3, 3)), shded)
            _dots(cell, cx, cy, ((-2, 5), (2, -5), (5, 2), (-5, -2)), glow)

        if mass >= 15:
            _dots(cell, cx, cy, ((-2, 3), (2, -3), (3, 2), (-3, -2)), mcol)
            _dots(cell, cx, cy, ((-2, 4), (2, -4), (4, 2), (-4, -2),
                                 (3, 3), (-3, -3), (3, -3), (-3, 3)), shded)
            _dots(cell, cx, cy, ((2, 3), (-2, -3), (3, -2), (-3, 2)), mcol)
            _dots(cell, cx, cy, ((2, 4), (-2, -4), (4, -2), (-4, 2)), shded)
            _dots(cell, cx, cy, ((-2, 5), (2, -5), (5, 2), (-5, -2),
                                 (2, 5), (-2, -5), (5, -2), (-5, 2),
                                 (3, 4), (-4, -3), (3, -4), (-4, 3),
                                 (4, 3), (-3, -4), (4, -3), (-3, 4)), glow)
            if cellv == 1:
                _px(cell, cx + 2, cy + 2, modcol1)
                _px(cell, cx - 2, cy + 2, modcol2)
            elif cellv == 2:
                _px(cell, cx + 2, cy - 2, modcol2)
                _px(cell, cx - 2, cy - 2, modcol1)
            elif cellv == 3:
                _px(cell, cx + 2, cy + 2, modcol2)
                _px(cell, cx + 2, cy - 2, modcol1)
            elif cellv == 4:
                _px(cell, cx - 2, cy + 2, modcol1)
                _px(cell, cx - 2, cy - 2, modcol2)
            if cellv == 1:
                _px(cell, cx, cy + 3, birthcol)
            elif cellv == 2:
                _px(cell, cx, cy - 3, birthcol)
            elif cellv == 3:
                _px(cell, cx + 3, cy, birthcol)
            elif cellv == 4:
                _px(cell, cx - 3, cy, birthcol)

    elif FLAGS_GetIsNew(B):
        # a cell that died this iteration: a short splash
        cx = CENTR + _vis_random(rng, 3) - 1
        cy = CENTR + _vis_random(rng, 3) - 1
        # Delphi bug #22 (fixed): BIOCOLOR_*[DNA[2]] read past the [0..7] tables for
        # Doomsday viruses (DNA[2] = 99); their colour is used, as elsewhere.
        f = B.DNA[2] if B.DNA[2] <= OMNI_LAST else FOOD_VIRUS
        a = B.Actions
        if a == 50:  # division
            mcol = _c(BIOCOLOR_R[f] // 2, BIOCOLOR_G[f] // 2, BIOCOLOR_B[f] // 2)
            _dots(cell, cx, cy, ((0, 0), (0, -1), (1, 0), (0, 1), (-1, 0),
                                 (0, -2), (2, 0), (0, 2), (-2, 0)), mcol)
        elif a == 53 or a == 54:
            _dots(cell, cx, cy, ((0, 0), (0, -1), (1, 0), (0, 1)), _c(250, 0, 0))
        elif a == 55:
            r = BIOCOLOR_R[f] // 2
            mcol = _c(r + 105 if r < 150 else 255, BIOCOLOR_G[f] // 2, BIOCOLOR_B[f] // 2)
            _dots(cell, cx, cy, ((0, 0), (-4, 2), (3, -3), (2, -1), (1, 4),
                                 (-1, 3), (-3, -2), (4, -1), (-2, 1)), mcol)
        else:
            _dots(cell, cx, cy, ((0, 0), (0, -1), (1, 0), (0, 1), (-1, 0)), _c(70, 70, 110))


# --- world view ---------------------------------------------------------------------
# The world view is drawn in a background thread (frames.WorldFrames) while the simulation
# runs on, so it reads a snapshot of the world taken between iterations (ExtractSnapshot):
# only the fields VisualizeSmall uses. Where a field matches BioVar it keeps its name, so
# the FLAGS_*/MSG_* helpers work on snapshot records too. Fields are scalars: a sub-array
# field would cost a view (a reference-count round trip) on every access.

SNAP_DTYPE = np.dtype([
    ("free", np.bool_),
    ("Food", np.uint8),          # DNA[2]
    ("Metab", np.uint8),         # DNA[3]
    ("Birth", np.uint8),         # DNA[4]
    ("All1", np.uint8),          # DNA[8]
    ("All2", np.uint8),          # DNA[9]
    ("Child", np.uint8),         # DNA[13]
    ("Mod1", np.uint8),          # DNA[14]
    ("Mod2", np.uint8),          # DNA[15]
    ("Sens1", np.uint8),         # DNA[21..24]
    ("Sens2", np.uint8),
    ("Sens3", np.uint8),
    ("Sens4", np.uint8),
    ("EnvBI", np.float32),       # the chemicals, for the Environment view (R, G, B)
    ("EnvCO", np.float32),
    ("EnvO", np.float32),
    ("Mass", np.int16),
    ("EvoTree", np.uint16),
])


@njit(**_JIT)
def ExtractSnapshot(snap, BioMass, EnvO, EnvCO, EnvBI):
    """Copy what the world view needs into `snap` (shape [EnvX+1, EnvY+1], SNAP_DTYPE)."""
    for i in range(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            B = BioMass[i, j]
            S = snap[i, j]
            S.free = B.free
            S.EnvBI = EnvBI[i, j]
            S.EnvCO = EnvCO[i, j]
            S.EnvO = EnvO[i, j]
            if not B.free:
                S.Food = B.DNA[2]
                S.Metab = B.DNA[3]
                S.Birth = B.DNA[4]
                S.All1 = B.DNA[8]
                S.All2 = B.DNA[9]
                S.Child = B.DNA[13]
                S.Mod1 = B.DNA[14]
                S.Mod2 = B.DNA[15]
                S.Sens1 = B.DNA[21]
                S.Sens2 = B.DNA[22]
                S.Sens3 = B.DNA[23]
                S.Sens4 = B.DNA[24]
                S.Mass = B.Mass
                S.EvoTree = B.EvoTree


def ExtractRows(rows, envp):
    """Copy the light and temperature of each world row into `rows` ([EnvY+1, 2] float32):
    the background of the world views, with the snapshot."""
    rows[:, 0] = envp[0]["EnvSun"]
    rows[:, 1] = envp[0]["EnvTemp"]


# The background of the world views but the Environment view, where no cell is: up to
# BG_PART of full brightness each for the chemicals (the Environment view's colour), the
# light (yellow) and the temperature (white), on fixed scales (the settings' ranges), so
# the seasons show. Cells are at least CELL_MIN_BRIGHT in their brightest channel, above
# the background (user decision, 2026-10-06).
BG_PART = 25                    # 10 % of 255
BG_SUN_FULL = 20.0              # light of the full yellow part
BG_TEMP_FULL = 40.0             # temperature of the full white part
CELL_MIN_BRIGHT = 100


@njit(**_JIT)
def _row_parts(rows):
    """The yellow and white parts of each row's background ([EnvY+1, 2], 0..BG_PART)."""
    parts = np.zeros((EnvY + 1, 2), np.int64)
    for j in range(1, EnvY + 1):
        parts[j, 0] = np.int64(BG_PART * min(max(rows[j, 0] / BG_SUN_FULL, 0.0), 1.0))
        parts[j, 1] = np.int64(BG_PART * min(max(rows[j, 1] / BG_TEMP_FULL, 0.0), 1.0))
    return parts


MASS_BINS = 4096                # WorldNorm's mass histogram; heavier cells go to the last bin
MASS_PERCENTILE = 99            # the mass of full brightness in the food type+mass view
ENV_BIN = 0.25                  # WorldNorm's chemical histogram: bins of this many units,
ENV_BINS = 4096                 # up to ENV_BIN * ENV_BINS = 1024; more goes to the last bin
ENV_PERCENTILE = 90             # the amount of full brightness in the Environment view
EVO_BINS = 4096                 # WorldNorm's EvoTree histogram; higher goes to the last bin
EVO_PERCENTILE_LO = 1           # the Evolution tree view's scale: from this percentile of
EVO_PERCENTILE_HI = 99          # the living cells' EvoTree to this one


@njit(**_JIT)
def _percentile_bin(hist, n, pct):
    """The first bin at which `pct` % of the `n` counted values are reached."""
    need = (n * pct + 99) // 100
    seen = 0
    for k in range(hist.shape[0]):
        seen += hist[k]
        if seen >= need:
            return k
    return hist.shape[0] - 1


NORM_STRIPS = 32               # WorldNorm counts in this many strips of columns at once


@njit(parallel=True, **_JIT)
def WorldNorm(snap):
    """What the Environment and Biology (food type+mass) views are relative to now:
    - the amount that ENV_PERCENTILE % of all chemical values (BIOD, CO and O together)
      do not exceed, one scale for the three channels, so the colours keep their balance
      and the view does not change colour as one chemical peaks;
    - the mass that MASS_PERCENTILE % of the living cells do not exceed (the largest mass
      is a few giants: relative to it nearly the whole picture was dark);
    - the EvoTree of the living cells at EVO_PERCENTILE_LO % and EVO_PERCENTILE_HI %, the
      ends of the Evolution tree view's scale (0, 0 without cells; 2026-10-26).
    The first two are at least 1: traces of chemicals are not stretched to full brightness.
    Not in Delphi, which used fixed scales (user decision, 2026-09-26).
    Each strip of columns has histograms of its own, added up at the end (2026-10-05:
    counted in one thread it took a third of the drawing)."""
    env_s = np.zeros((NORM_STRIPS, ENV_BINS), np.int64)
    mass_s = np.zeros((NORM_STRIPS, MASS_BINS), np.int64)
    evo_s = np.zeros((NORM_STRIPS, EVO_BINS), np.int64)
    cells_s = np.zeros(NORM_STRIPS, np.int64)
    for s in prange(NORM_STRIPS):
        env = env_s[s]
        mass = mass_s[s]
        evo = evo_s[s]
        for i in range(1 + s * EnvX // NORM_STRIPS, 1 + (s + 1) * EnvX // NORM_STRIPS):
            for j in range(1, EnvY + 1):
                B = snap[i, j]
                for v in (B.EnvBI, B.EnvCO, B.EnvO):
                    k = np.int64(v / ENV_BIN) if v > 0 else 0
                    env[min(k, ENV_BINS - 1)] += 1
                if not B.free:
                    mass[min(max(np.int64(B.Mass), 0), MASS_BINS - 1)] += 1
                    evo[min(np.int64(B.EvoTree), EVO_BINS - 1)] += 1
                    cells_s[s] += 1
    env = env_s.sum(axis=0)
    mass = mass_s.sum(axis=0)
    evo = evo_s.sum(axis=0)
    cells = cells_s.sum()
    # the lower edge of the bin: the amount at the percentile, rounded down (by < ENV_BIN)
    me = max(_percentile_bin(env, 3 * EnvX * EnvY, ENV_PERCENTILE) * ENV_BIN, 1.0)
    mm = max(_percentile_bin(mass, cells, MASS_PERCENTILE), 1)
    elo = 0
    ehi = 0
    if cells > 0:
        elo = _percentile_bin(evo, cells, EVO_PERCENTILE_LO)
        ehi = _percentile_bin(evo, cells, EVO_PERCENTILE_HI)
    return me, mm, elo, ehi


@njit(inline="always", **_JIT)
def _rel_byte(v, vmax):
    """0..255 for 0..vmax."""
    if v <= 0:
        return 0
    return min(np.int64(v * 255.0 / vmax), 255)


@njit(inline="always", **_JIT)
def _lift(R, G, Bl):
    """A cell colour scaled up, hue kept, until its brightest channel is at least
    CELL_MIN_BRIGHT: above the background."""
    m = max(R, G, Bl)
    if m >= CELL_MIN_BRIGHT:
        return R, G, Bl
    if m <= 0:
        return CELL_MIN_BRIGHT, CELL_MIN_BRIGHT, CELL_MIN_BRIGHT
    return R * CELL_MIN_BRIGHT // m, G * CELL_MIN_BRIGHT // m, Bl * CELL_MIN_BRIGHT // m


# The genome view: a colour for each combination of the genes that make a kind of cell
# (food, metabolism, reproduction, alltime, child and adult modules: DNA 2..4, 8, 9,
# 13..15; not the minimum temperature, chemical protection and favourite direction, 5..7),
# from their hash. A module counts the same in either gene of its pair (8/9, 14/15), so
# the pair is hashed in order. Hue 0..359, saturation GENOME_SAT_MIN..100 % and value GENOME_VAL_MIN..100 %
# from the hash: no colour is dark (the brightest channel is at least 75 % of 255) or
# grey (user decision, 2026-10-16).
GENOME_SAT_MIN = 55
GENOME_VAL_MIN = 75


@njit(inline="always", **_JIT)
def _fnv(h, v):
    """One byte more of a 32-bit FNV-1a hash."""
    return ((h ^ np.int64(v)) * 16777619) & 0xFFFFFFFF


@njit(inline="always", **_JIT)
def _genome_hash(B):
    """32-bit hash of the genes of the genome view in snapshot record B."""
    h = np.int64(2166136261)
    for v in (B.Food, B.Metab, B.Birth, min(B.All1, B.All2), max(B.All1, B.All2), B.Child,
              min(B.Mod1, B.Mod2), max(B.Mod1, B.Mod2)):
        h = _fnv(h, v)
    # MurmurHash3's finaliser: FNV leaves the low bits (the hue) poorly mixed
    h ^= h >> 16
    h = (h * 0x85EBCA6B) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * 0xC2B2AE35) & 0xFFFFFFFF
    h ^= h >> 16
    return h


@njit(inline="always", **_JIT)
def _genome_col(h):
    """The genome view colour (R, G, B) of hash h: HSV to RGB, in integers."""
    hue = h % 360
    sat = GENOME_SAT_MIN + ((h >> 9) & 0xFF) * (100 - GENOME_SAT_MIN) // 255
    val = (GENOME_VAL_MIN + ((h >> 17) & 0xFF) * (100 - GENOME_VAL_MIN) // 255) * 255 // 100
    lo = val * (100 - sat) // 100                       # the weakest channel
    part = hue % 60
    up = lo + (val - lo) * part // 60                   # rising toward the next primary
    down = val - (val - lo) * part // 60                # falling from this one
    sector = hue // 60
    if sector == 0:
        return val, up, lo
    if sector == 1:
        return down, val, lo
    if sector == 2:
        return lo, val, up
    if sector == 3:
        return lo, down, val
    if sector == 4:
        return up, lo, val
    return val, lo, down


# The Evolution tree view's colour scale, from the oldest branches to the newest: the
# middle 80 % of Google's Turbo (blue, cyan, green, yellow, orange), whose dark ends are
# lost on the background; 256 colours (user decision, 2026-10-26: one blue of brightness
# 100..255 left nearly the whole world in a few dozen shades).
_TURBO = np.array([[0.0, 48, 18, 59], [0.15, 67, 118, 240], [0.3, 27, 207, 212],
                   [0.45, 97, 252, 108], [0.6, 210, 233, 53], [0.75, 254, 155, 45],
                   [0.9, 218, 57, 7], [1.0, 122, 4, 3]])
_EVO_T = np.linspace(0.1, 0.9, 256)
EVO_LUT = np.stack([np.round(np.interp(_EVO_T, _TURBO[:, 0], _TURBO[:, c])) for c in (1, 2, 3)],
                   axis=1).astype(np.int64)


@njit(inline="always", **_JIT)
def _evo_index(evo, lo, hi):
    """The place of EvoTree `evo` on the 0..255 scale from `lo` to `hi` (WorldNorm); the
    middle if all the cells are alike."""
    if hi <= lo:
        return 128
    return min(max((np.int64(evo) - lo) * 255 // (hi - lo), 0), 255)


# Inlined: a call that passes arrays costs a reference-count round trip per pixel.
@njit(inline="always", **_JIT)
def _small_px(pic, snap, i, j, subtype, norm, er, eg, eb, bgr, bgg, bgb):
    """Pixel of world cell (i, j) in world view `subtype`. Delphi: Unit1.pas,
    TForm1.VisualizeSmall (the body of its loop). `norm` comes from WorldNorm; (er, eg, eb)
    is the cell's Environment view colour and (bgr, bgg, bgb) its background (_world_px).

    Delphi also paints the selected cell white here. The picture is shared by all
    clients now, so each client marks its own cell over the picture instead.
    """
    x = i - 1
    y = j - 1
    B = snap[i, j]
    if subtype == 0:
        pic[x, y, 0] = er
        pic[x, y, 1] = eg
        pic[x, y, 2] = eb
        return
    # the background, then the cell: no fading trail of what was here before
    # (user decision, 2026-10-16; was 80 % of it kept per picture, as in Delphi)
    pic[x, y, 0] = bgr
    pic[x, y, 1] = bgg
    pic[x, y, 2] = bgb
    if not B.free:
        R = 0
        G = 0
        Bl = 0
        if subtype == 1:  # food type + mass
            f = B.Food if B.Food <= OMNI_LAST else FOOD_VIRUS
            R = np.int64(BIOCOLOR_R[f])
            G = np.int64(BIOCOLOR_G[f])
            Bl = np.int64(BIOCOLOR_B[f])
            if B.Birth == 10:  # virus
                R = 0
                G = 240
                Bl = 220
            # Delphi: min(20 + Mass * 5, 100). Here relative to the mass of the heavy
            # cells now (WorldNorm): 40 % (20 % before the background, 2026-10-06) to
            # 100 %, heavier ones 100 % too.
            tt = 40 + pas_div(60 * min(max(np.int64(B.Mass), 0), norm[1]), norm[1])
            R = pas_div(tt * R, 100)
            G = pas_div(tt * G, 100)
            Bl = pas_div(tt * Bl, 100)
        elif subtype == 2:  # genome
            R, G, Bl = _genome_col(_genome_hash(B))
        elif subtype == 3:
            R = np.int64(MODCOLOR_R[B.Mod1])
            G = np.int64(MODCOLOR_G[B.Mod1])
            Bl = np.int64(MODCOLOR_B[B.Mod1])
        elif subtype == 4:
            R = np.int64(MODCOLOR_R[B.Mod2])
            G = np.int64(MODCOLOR_G[B.Mod2])
            Bl = np.int64(MODCOLOR_B[B.Mod2])
        elif subtype == 5:  # reproduction
            R = np.int64(BIRTHCOLOR_R[B.Birth])
            G = np.int64(BIRTHCOLOR_G[B.Birth])
            Bl = np.int64(BIRTHCOLOR_B[B.Birth])
        elif subtype == 6:  # evolution tree height
            # Delphi: a blue of 25 + height * 230 / max. Here a colour scale over the
            # middle of the living cells' heights (WorldNorm; user decision, 2026-10-26).
            k = _evo_index(B.EvoTree, norm[2], norm[3])
            R = EVO_LUT[k, 0]
            G = EVO_LUT[k, 1]
            Bl = EVO_LUT[k, 2]
        else:  # 7: sensor usage
            tt = 100                # Delphi: 50; brighter over the background (2026-10-06)
            for v in (B.Sens1, B.Sens2, B.Sens3, B.Sens4):
                if 1 <= v <= SENS_INNER_LAST:
                    tt += 30
                elif SENS_INNER_LAST < v <= SENS_LOOK_LAST:
                    tt += 60
                elif SENS_LOOK_LAST < v <= SENS_LAST:
                    tt += 120
            # Delphi bug #21 (fixed): R and G wrapped around in a byte for
            # tt > 511 (four vision sensors turned the cell blue).
            R = min(tt // 2, 255)
            G = R
            Bl = min(tt, 255)
        R, G, Bl = _lift(R, G, Bl)
        pic[x, y, 0] = R & 0xFF
        pic[x, y, 1] = G & 0xFF
        pic[x, y, 2] = Bl & 0xFF


@njit(inline="always", **_JIT)
def _world_px(snap, parts, i, j, norm):
    """The Environment view colour of world cell (i, j) and its background in the other
    views: (er, eg, eb, bgr, bgg, bgb). Once per cell, for all the views."""
    B = snap[i, j]
    # Delphi: Trunc(v)*4 up to 63, else 255. Here relative to the amounts in the
    # world now, one scale for all three (WorldNorm); more is 255.
    er = _rel_byte(B.EnvBI, norm[0])
    eg = _rel_byte(B.EnvCO, norm[0])
    eb = _rel_byte(B.EnvO, norm[0])
    sun = parts[j, 0]
    temp = parts[j, 1]
    return (er, eg, eb, er * BG_PART // 255 + sun + temp, eg * BG_PART // 255 + sun + temp,
            eb * BG_PART // 255 + temp)


@njit(**_JIT)
def VisualizeSmall(pic, snap, rows, subtype):
    """World view `subtype`, one pixel per cell (`pic`: [EnvX, EnvY, 3]), from a
    snapshot and its rows (ExtractRows). Delphi: Unit1.pas, TForm1.VisualizeSmall.

    The picture covers the whole world, so Delphi's window offset (V_XWin, V_YWin) is 0.
    Columns run in the outer loop (Delphi: rows) to read the [x, y] grid in order; no
    pixel depends on another, so the order does not change the picture.
    """
    norm = WorldNorm(snap)
    parts = _row_parts(rows)
    for i in range(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            er, eg, eb, bgr, bgg, bgb = _world_px(snap, parts, i, j, norm)
            _small_px(pic, snap, i, j, subtype, norm, er, eg, eb, bgr, bgg, bgb)


@njit(parallel=True, **_JIT)
def VisualizeAll(pics, snap, rows):
    """All world view modes at once (pics[m] is mode m, [EnvX, EnvY, 3]), in parallel over
    columns: what VisualizeSmall draws for each mode. The pictures are x-major like the
    snapshot, so both are read and written in order: with [y, x] pictures every pixel
    went to another cache line, and the drawing took 1.6 times as long (2026-10-05)."""
    norm = WorldNorm(snap)
    parts = _row_parts(rows)
    for i in prange(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            er, eg, eb, bgr, bgg, bgb = _world_px(snap, parts, i, j, norm)
            for m in range(N_WORLD_MODES):
                _small_px(pics[m], snap, i, j, m, norm, er, eg, eb, bgr, bgg, bgb)


@njit(**_JIT)
def Downsample(src, dst):
    """The picture ([PicH, PicW, 3], rows) from the full-size world view ([EnvX, EnvY, 3]):
    each pixel is the rounded average of a SCALE x SCALE block."""
    n = SCALE * SCALE
    for row in range(PicH):
        for col in range(PicW):
            for c in range(3):
                s = 0
                for dy in range(SCALE):
                    for dx in range(SCALE):
                        s += np.int64(src[col * SCALE + dx, row * SCALE + dy, c])
                dst[row, col, c] = (s + n // 2) // n


# --- zoom ---------------------------------------------------------------------------
# The zoom window shows ZoomW x ZoomH cells, 11 x 11 pixels each, in a picture of its own
# (in Delphi it replaced the world picture). It is drawn from a copy of the window and a
# 1-cell border (zoom_slice, taken under the engine lock in microseconds), so the drawing
# does not hold up the simulation. In the copy W[lx, ly] is world cell (xwin + lx,
# ywin + ly) with X wrapped around; world rows outside 1..EnvY are never read (the same
# bounds checks as in Delphi use the world row yc = ywin + ly).
# Hot loops index scalars (arr[a, b, c]) instead of taking sub-array views: each view
# costs a reference-count round trip in Numba, which dominated the frame time.

ZoomW = 24                                  # cells in the zoom window (docs/PLAN2.md, 4): the page
ZoomH = 28                                  # draws them 16 px each, 384 x 448
ZoomPicW = ZoomW * ZOOM
ZoomPicH = ZoomH * ZOOM
# v2: the page asks for as many columns and rows as fill its window (beside the world
# picture: ZoomW // scale columns, as high as the picture; full screen: as many cells of the
# chosen size as fit), within these bounds; v1 keeps ZoomW x ZoomH (its frame buffers are
# fixed). ZOOM_MAX_CELLS keeps a packet small: at most ~130 KB before compression.
ZOOM_COLS = (6, 160)
ZOOM_ROWS = (6, 100)
ZOOM_MAX_CELLS = 6000
# v2: how many times larger the page draws the cells (right click in the zoom window);
# the window keeps its size on the page, so it shows ZoomW // scale columns
ZOOM_SCALES = (1, 2)
ZOOM_START = (23, 5)                        # V_XWin, V_YWin: the middle of the logo


def zoom_slice(world, xwin, ywin, xsize=ZoomW, ysize=ZoomH):
    """Copy of the cells and substances of a zoom window with a 1-cell border:
    (W, EO, ECO, EBI), each indexed [lx, ly] for world cell (xwin + lx, ywin + ly)."""
    xs = (np.arange(xwin, xwin + xsize + 2) - 1) % EnvX + 1
    ys = np.minimum(np.arange(ywin, ywin + ysize + 2), EnvY)   # rows past EnvY: not read
    ix = np.ix_(xs, ys)
    return world.BioMass[ix], world.EnvO[ix], world.EnvCO[ix], world.EnvBI[ix]


def rows_sun(world, y0, n):
    """The light of world rows y0 .. y0 + n - 1 (0 outside the world), rounded to 0.1:
    the `sun` of a v2 packet."""
    ys = np.arange(y0, y0 + n)
    inside = (ys >= 1) & (ys <= EnvY)
    sun = np.where(inside, world.envp[0]["EnvSun"][np.clip(ys, 0, EnvY)], 0)
    return [round(float(v), 1) for v in sun]


def cell_packet(world, x, y):
    """World cell (x, y) as a v2 packet with its 8 neighbours as the border, for the
    Current Cell panel: (header {x0, y0, w, h, stride, sun}, bytes). No events."""
    W, EO, ECO, EBI = zoom_slice(world, x - 1, y - 1, xsize=1, ysize=1)
    out = np.zeros((3, 3), CELL_DTYPE)
    PackCells(out, W, EO, ECO, EBI, world.envp[0]["ConstDNAAge"],
              np.zeros((3, 3, N_EVENT_BYTES), np.uint8))
    header = {"x0": x - 1, "y0": y - 1, "w": 3, "h": 3, "stride": CELL_DTYPE.itemsize,
              "sun": rows_sun(world, y - 1, 3)}
    return header, out.tobytes()


@njit(**_JIT)
def _zoom_env_row(env, EO, ECO, EBI, xwin, ywin, ly, xsize, cell_on, cell_x, cell_y):
    """Background of the zoomed cells in window row ly: the substances, dim; grey for the
    selected cell. Delphi computes it per pixel; it is the same for the whole cell."""
    y = ly + ywin
    for j in range(1, xsize + 1):
        x = j + xwin
        if cell_on and x == cell_x and y == cell_y:
            env[j, 0] = 128
            env[j, 1] = 128
            env[j, 2] = 128
        else:
            env[j, 0] = pas_trunc(EO[j, ly]) & 0xFF if EO[j, ly] < 40 else 40
            env[j, 1] = pas_trunc(ECO[j, ly]) & 0xFF if ECO[j, ly] < 40 else 40
            env[j, 2] = pas_trunc(EBI[j, ly]) & 0xFF if EBI[j, ly] < 40 else 40


@njit(**_JIT)
def _put(pic, row, col, r, g, b, blur, new_pct):
    """Store a pixel, or blend it over the old one: MixColors (50% new), MixColors2 (70%),
    MixColors3 (90%)."""
    if blur:
        old = 100 - new_pct
        pic[row, col, 0] = (new_pct * r + old * np.int64(pic[row, col, 0])) // 100
        pic[row, col, 1] = (new_pct * g + old * np.int64(pic[row, col, 1])) // 100
        pic[row, col, 2] = (new_pct * b + old * np.int64(pic[row, col, 2])) // 100
    else:
        pic[row, col, 0] = r
        pic[row, col, 1] = g
        pic[row, col, 2] = b


@njit(**_JIT)
def VisualizeZoom(pic, W, EO, ECO, EBI, ConstDNAAge, rng, xwin, ywin,
                  step, blurtype, blur, cell_on, cell_x, cell_y):
    """Zoomed cells with action rays. Delphi: Unit1.pas, TForm1.VisualizeZoom.

    step 1-2 draws the ray of the cell's own action, step 2-3 the rays of neighbours
    acting on it. blurtype 1/2/3 blends 50/70/90% of the new frame over the picture.
    """
    xsize = W.shape[0] - 2
    ysize = W.shape[1] - 2
    cells = np.zeros((xsize + 1, ZOOM, ZOOM, 3), np.uint8)
    is_cell = np.zeros(xsize + 1, np.bool_)
    act = np.zeros((xsize + 1, 6), np.int64)
    env = np.zeros((xsize + 1, 3), np.int64)
    new_pct = 50 if blurtype == 1 else (70 if blurtype == 2 else 90)
    for lnum in range(1, ysize + 1):
        yc = lnum + ywin
        for j in range(1, xsize + 1):
            B = W[j, lnum]
            is_cell[j] = (not B.free) or FLAGS_GetIsNew(B)
            if is_cell[j]:
                Vis_DrawCell_Mov(B, ConstDNAAge, rng, cells[j])
                if step > 0:
                    act[j, 1] = B.Actions
                    # Delphi bug #19 (fixed): the neighbour below was skipped on row EnvY-1
                    # (`yc+1 < EnvY`) and X did not wrap around at the world's edges.
                    act[j, 2] = W[j, lnum - 1].Actions if yc - 1 > 0 else 0
                    act[j, 3] = W[j, lnum + 1].Actions if yc + 1 <= EnvY else 0
                    act[j, 4] = W[j - 1, lnum].Actions
                    act[j, 5] = W[j + 1, lnum].Actions
        _zoom_env_row(env, EO, ECO, EBI, xwin, ywin, lnum, xsize, cell_on, cell_x, cell_y)

        for row in range((lnum - 1) * ZOOM, lnum * ZOOM):
            y = row - (lnum - 1) * ZOOM
            for col in range(xsize * ZOOM):
                cuce = col // ZOOM
                x = col - cuce * ZOOM
                j = cuce + 1
                r = np.int64(0)
                g = np.int64(0)
                b = np.int64(0)
                if is_cell[j]:
                    r = np.int64(cells[j, x, y, 0])
                    g = np.int64(cells[j, x, y, 1])
                    b = np.int64(cells[j, x, y, 2])
                    if step == 1 or step == 2:
                        if GetActionPixOut(x, y, act[j, 1]):
                            r, g, b = DecodedColor(act[j, 1])
                    if step == 2 or step == 3:
                        if GetActionPixIn1(x, y, act[j, 2]):
                            r, g, b = DecodedColor(act[j, 2])
                        if GetActionPixIn2(x, y, act[j, 3]):
                            r, g, b = DecodedColor(act[j, 3])
                        if GetActionPixIn3(x, y, act[j, 4]):
                            r, g, b = DecodedColor(act[j, 4])
                        if GetActionPixIn4(x, y, act[j, 5]):
                            r, g, b = DecodedColor(act[j, 5])
                if r == 0 and g == 0 and b == 0:
                    r = env[j, 0]
                    g = env[j, 1]
                    b = env[j, 2]
                _put(pic, row, col, r, g, b, blur, new_pct)


@njit(**_JIT)
def _cell_px(cells, is_cell, r, j, xf, yf):
    """Pixel (xf, yf) of zoomed cell (r, j) as 0xRRGGBB, or -1 when there is no cell,
    the pixel lies outside the 11x11 box, or it is black (transparent)."""
    if not is_cell[r, j] or xf < 0 or yf < 0 or xf > 10 or yf > 10:
        return -1
    c = ((np.int64(cells[r, j, xf, yf, 0]) << 16) | (np.int64(cells[r, j, xf, yf, 1]) << 8)
         | np.int64(cells[r, j, xf, yf, 2]))
    return c if c != 0 else -1


@njit(**_JIT)
def VisualizeZoomMove(pic, W, EO, ECO, EBI, ConstDNAAge, rng, xwin, ywin,
                      pixshift, cell_on, cell_x, cell_y):
    """Zoomed cells shifted `pixshift` pixels back along their move, blended 70% over
    the picture. Delphi: Unit1.pas, TForm1.VisualizeZoomMove.

    Delphi redraws each row three times (as the row itself and as the neighbour of the
    rows above and below), each time with a new random wobble. The port draws every
    cell once per frame.
    """
    xsize = W.shape[0] - 2
    ysize = W.shape[1] - 2
    # window rows 0 .. ysize+1 (world rows ywin .. ywin+ysize+1)
    cells = np.zeros((ysize + 2, xsize + 2, ZOOM, ZOOM, 3), np.uint8)
    is_cell = np.zeros((ysize + 2, xsize + 2), np.bool_)
    shx = np.zeros((ysize + 2, xsize + 2), np.int64)
    shy = np.zeros((ysize + 2, xsize + 2), np.int64)
    env = np.zeros((xsize + 1, 3), np.int64)
    for r in range(ysize + 2):
        yc = r + ywin
        # Delphi bug #19 (fixed): rows were valid only for 0 < y < EnvY, so the bottom
        # row of the world showed the cells of the row above it.
        if yc < 1 or yc > EnvY:
            continue
        for j in range(1, xsize + 1):
            B = W[j, r]
            if (not B.free) or FLAGS_GetIsNew(B):
                is_cell[r, j] = True
                Vis_DrawCell_Mov(B, ConstDNAAge, rng, cells[r, j])
                nm = B.NextMovie
                if nm == 241:
                    shy[r, j] = pixshift
                elif nm == 242:
                    shy[r, j] = -pixshift
                elif nm == 243:
                    shx[r, j] = pixshift
                elif nm == 244:
                    shx[r, j] = -pixshift
                a = B.Actions
                if a == 61:
                    shy[r, j] = pixshift
                elif a == 62:
                    shy[r, j] = -pixshift
                elif a == 63:
                    shx[r, j] = pixshift
                elif a == 64:
                    shx[r, j] = -pixshift

    for lnum in range(1, ysize + 1):
        r = lnum  # centre row; r-1 above, r+1 below
        _zoom_env_row(env, EO, ECO, EBI, xwin, ywin, lnum, xsize, cell_on, cell_x, cell_y)
        for row in range((lnum - 1) * ZOOM, lnum * ZOOM):
            y = row - (lnum - 1) * ZOOM
            for col in range(xsize * ZOOM):
                j = col // ZOOM + 1
                x = col - (j - 1) * ZOOM
                # the cell itself, then neighbours sliding in: left, right, above, below
                c = _cell_px(cells, is_cell, r, j, x - shx[r, j], y - shy[r, j])
                if c < 0 and j - 1 > 0:
                    c = _cell_px(cells, is_cell, r, j - 1, x - shx[r, j - 1] + ZOOM, y)
                if c < 0 and j + 1 <= xsize:
                    c = _cell_px(cells, is_cell, r, j + 1, x - shx[r, j + 1] - ZOOM, y)
                if c < 0:
                    c = _cell_px(cells, is_cell, r - 1, j, x, y - shy[r - 1, j] + ZOOM)
                if c < 0:
                    c = _cell_px(cells, is_cell, r + 1, j, x, y - shy[r + 1, j] - ZOOM)
                if c < 0:
                    _put(pic, row, col, env[j, 0], env[j, 1], env[j, 2], True, 70)
                else:
                    _put(pic, row, col, c >> 16, (c >> 8) & 0xFF, c & 0xFF, True, 70)


@njit(**_JIT)
def ZoomSeries(pic, frames, W, EO, ECO, EBI, ConstDNAAge, rng, xwin, ywin,
               subtype, cell_on, cell_x, cell_y):
    """The animation Visualize draws for one iteration in zoom mode; each frame is copied
    into `frames`. Returns the number of frames. Delphi: Unit1.pas, TForm1.Visualize."""
    n = 0
    if subtype == 0:  # fast motion
        VisualizeZoomMove(pic, W, EO, ECO, EBI, ConstDNAAge, rng, xwin, ywin,
                          5, cell_on, cell_x, cell_y)
        frames[n] = pic
        n += 1
        VisualizeZoom(pic, W, EO, ECO, EBI, ConstDNAAge, rng, xwin, ywin,
                      2, 3, True, cell_on, cell_x, cell_y)
        frames[n] = pic
        n += 1
        return n
    if subtype == 1:  # slow motion
        shifts = (7, 5, 3)
        for s in shifts:
            VisualizeZoomMove(pic, W, EO, ECO, EBI, ConstDNAAge, rng, xwin, ywin,
                              s, cell_on, cell_x, cell_y)
            frames[n] = pic
            n += 1
    else:  # super slow motion
        for i in range(5):
            VisualizeZoomMove(pic, W, EO, ECO, EBI, ConstDNAAge, rng, xwin, ywin,
                              7 - i, cell_on, cell_x, cell_y)
            frames[n] = pic
            n += 1
    # then the action rays: out and in, out, in, none (the last three without blending)
    for k in range(5):
        step = (0, 3, 2, 1, 0)[k]
        blur = k < 2
        VisualizeZoom(pic, W, EO, ECO, EBI, ConstDNAAge, rng, xwin, ywin,
                      step, 1, blur, cell_on, cell_x, cell_y)
        frames[n] = pic
        n += 1
    return n


# --- view state and clicks ----------------------------------------------------------

class View:
    """What one client looks at. Delphi's view globals: the world view mode (V_SubType
    with V_Type = 1), the zoom (V_XWin, V_YWin, V_SubType with V_Type = 0), Inspect
    (V_ClickType = 3) and the selected cell (CellInfo). In Delphi the zoom replaced the
    world picture; here it is a window of its own next to it, and the picture always
    shows the world. The world is shared; every client has its own View."""

    def __init__(self, seed=1):
        self.world_mode = 0
        self.zoom_on = True              # Delphi starts zoomed in, on the logo
        self.zoom_mode = 0
        self.zoom_vis = "v2"             # the page shows only v2; v1 is for the tools
        self.zoom_cols = ZoomW           # v2: columns and rows the page asked for
        self.zoom_rows = ZoomH
        self.zoom_scale = 1              # v2: ZOOM_SCALES
        self.V_XWin, self.V_YWin = ZOOM_START
        self.inspect = False
        self.cell_on = False             # CellInfo.isON, X, Y
        self.cell_x = 0
        self.cell_y = 0
        # the selected cell is followed (track.py, user decision, 2026-10-27)
        self.cell_track = False          # the selection is a living cell, followed
        self.cell_rec = None             # its record after the last iteration
        self.cell_note = None            # {"kind", "its", "text"}: what has become of it
        self.cell_dead = None            # its last state when it died: (panel, window)
        self.zoom_follow = False         # the zoom window moves with the selected cell
        self.rng = np.array([seed & 0xFFFFFFFF], np.int64)
        self.pic = np.zeros((ZoomPicH, ZoomPicW, 3), np.uint8)   # zoom frames blend over it
        self._frames = np.zeros((MAX_FRAMES, ZoomPicH, ZoomPicW, 3), np.uint8)
        self.serial = 0                  # bumps whenever this view changes
        self.zoom_serial = 0             # bumps whenever the zoom picture may change
        # v2: what happened in the window since the last packet (zoom2.AccumulateEvents)
        self.events = np.zeros((ZoomW + 2, ZoomH + 2, N_EVENT_BYTES), np.uint8)
        self._events_at = self._window()

    # view -------------------------------------------------------------------------

    @property
    def world_name(self):
        return WORLD_MODES[self.world_mode]

    @property
    def zoom_name(self):
        return ZOOM_MODES[self.zoom_mode]

    @property
    def rows(self):
        """Rows in the zoom window: the page's choice for v2, ZoomH for v1."""
        return self.zoom_rows if self.zoom_vis == "v2" else ZoomH

    @property
    def cols(self):
        """Columns in the zoom window: the page's choice for v2, ZoomW for v1."""
        return self.zoom_cols if self.zoom_vis == "v2" else ZoomW

    def _window(self):
        return self.V_XWin, self.V_YWin, self.cols, self.rows

    @property
    def frame_count(self):
        """Frames in a zoom series. Delphi: TForm1.Visualize."""
        return (2, 8, 10)[self.zoom_mode]

    def state(self):
        return {"world": {"mode": self.world_mode, "name": self.world_name},
                "zoom": {"open": self.zoom_on, "mode": self.zoom_mode, "name": self.zoom_name,
                         "vis": self.zoom_vis, "x0": self.V_XWin, "y0": self.V_YWin,
                         "w": self.cols, "h": self.rows, "scale": self.zoom_scale,
                         "frames": self.frame_count, "follow": self.zoom_follow}}

    def _changed(self, zoom=True):
        self.serial += 1
        if zoom:
            self.zoom_serial += 1

    def click(self, x, y, button):
        """Mouse click on the world picture at pixel (x, y). Returns the Label7 caption.

        Delphi: Unit1.pas, TForm1.Image1MouseUp (V_ClickType < 3): the left button cycles
        the view mode, the right button zooms in around the click. Here the right button
        centres the zoom window on the cell under the pointer (a pixel covers SCALE x
        SCALE cells: the first of them) and opens it.
        """
        if button == "right":
            self.set_zoom(open=True, x0=x * SCALE + 1 - self.cols // 2, y0=y * SCALE + 1 - self.rows // 2)
            return "Zoom"
        if button == "left":
            return self.set_world_mode((self.world_mode + 1) % len(WORLD_MODES))
        return ""

    def set_world_mode(self, mode):
        if not 0 <= mode < len(WORLD_MODES):
            raise ValueError(f"no world mode {mode}")
        self.world_mode = mode
        self._changed(zoom=False)
        return self.world_name

    def set_zoom(self, open=None, mode=None, x0=None, y0=None, vis=None, rows=None, scale=None,
                 cols=None, follow=None):
        """Open or close the zoom window, pick its mode (v1) or its look (`vis`), set its
        size in columns and rows and how large it draws the cells (v2: `scale`; without
        `cols` and `rows` they follow, so the window keeps its size on the page), move it
        (clamped to the world, as at the top of VisualizeZoom). The rows are cut to keep
        the window within ZOOM_MAX_CELLS. `follow`: the window moves with the selected cell
        (follow_zoom); moving the window by hand ends that. Returns the caption."""
        if mode is not None:
            if not 0 <= mode < len(ZOOM_MODES):
                raise ValueError(f"no zoom mode {mode}")
            self.zoom_mode = mode
        if vis is not None:
            if vis not in ZOOM_VIS:
                raise ValueError(f"no zoom look {vis}")
            self.zoom_vis = vis
        if scale is not None:
            if scale not in ZOOM_SCALES:
                raise ValueError(f"no zoom scale {scale}")
            if cols is None:
                cols = self.zoom_cols * self.zoom_scale // scale
            if rows is None:
                rows = self.zoom_rows * self.zoom_scale // scale
            self.zoom_scale = scale
        if cols is not None:
            self.zoom_cols = min(max(int(cols), ZOOM_COLS[0]), ZOOM_COLS[1])
        if rows is not None or cols is not None:
            rows = self.zoom_rows if rows is None else int(rows)
            rows = min(rows, ZOOM_MAX_CELLS // self.zoom_cols)
            self.zoom_rows = min(max(rows, ZOOM_ROWS[0]), ZOOM_ROWS[1])
        if open is not None:
            self.zoom_on = bool(open)
        if follow is not None:
            self.zoom_follow = bool(follow)
        elif x0 is not None or y0 is not None:
            self.zoom_follow = False
        if x0 is not None or cols is not None or vis is not None:
            self.V_XWin = min(max(int(self.V_XWin if x0 is None else x0), 0), EnvX - self.cols)
        if y0 is not None or rows is not None or vis is not None:
            self.V_YWin = min(max(int(self.V_YWin if y0 is None else y0), 0), EnvY - self.rows)
        if follow:
            self.follow_zoom()
        self._changed()
        return self.zoom_name if mode is not None else ""

    def follow_zoom(self):
        """Follow: a followed cell near the edge of the open zoom window (within a fifth of
        it) is brought to the middle, along that axis. Not at every step: after the window
        moves, the page shows no slides (cells2.js)."""
        if not (self.zoom_follow and self.zoom_on and self.cell_on and self.cell_track):
            return
        x0, y0 = self.V_XWin, self.V_YWin
        lx = self.cell_x - x0 - 1                 # the window shows cells x0 + 1 ..
        ly = self.cell_y - y0 - 1
        mx = max(1, self.cols // 5)
        my = max(1, self.rows // 5)
        if not mx <= lx < self.cols - mx:
            x0 = self.cell_x - 1 - self.cols // 2
        if not my <= ly < self.rows - my:
            y0 = self.cell_y - 1 - self.rows // 2
        self.V_XWin = min(max(x0, 0), EnvX - self.cols)
        self.V_YWin = min(max(y0, 0), EnvY - self.rows)

    def set_mode(self, view_type, subtype):
        """Pick a mode from a list: a world view mode, or a zoom mode (opens the zoom)."""
        if view_type == "zoom":
            return self.set_zoom(open=True, mode=subtype)
        return self.set_world_mode(subtype)

    def select(self, x, y):
        """Select the cell at world (x, y), or deselect with None."""
        self.cell_on = x is not None
        if self.cell_on:
            self.cell_x = x
            self.cell_y = y
        self._changed()

    # drawing ------------------------------------------------------------------------

    def zoom_slice(self, world):
        """What drawing the zoom needs from the world. Take it under the engine lock;
        drawing it (zoom_frames) does not need the lock."""
        return (zoom_slice(world, self.V_XWin, self.V_YWin, xsize=self.cols, ysize=self.rows),
                world.envp[0]["ConstDNAAge"].copy(), self.V_XWin, self.V_YWin)

    def zoom_sun(self, world):
        """v2: the light of each window row, the border included. Under the engine lock."""
        return rows_sun(world, self.V_YWin, self.rows + 2)

    def accumulate(self, world):
        """v2: add the events of the last iteration in the window. Under the engine lock."""
        self._events_follow()
        AccumulateEvents(self.events, world.BioMass, self.V_XWin, self.V_YWin)

    def _events_follow(self):
        """The window moved or changed its size: start collecting afresh."""
        at = self._window()
        if at == self._events_at:
            return
        shape = (self.cols + 2, self.rows + 2, N_EVENT_BYTES)
        if self.events.shape != shape:
            self.events = np.zeros(shape, np.uint8)
        else:
            self.events[:] = 0
        self._events_at = at

    def take_events(self):
        """v2: the events since the last packet, and start collecting anew."""
        self._events_follow()
        ev = self.events.copy()
        self.events[:] = 0
        return ev

    def cells_packet(self, sl, events):
        """v2: the window with its border as CELL_DTYPE records, row by row, as bytes.
        `sl` comes from zoom_slice, `events` from take_events."""
        (W, EO, ECO, EBI), age, _, _ = sl
        out = np.zeros((W.shape[1], W.shape[0]), CELL_DTYPE)
        PackCells(out, W, EO, ECO, EBI, age, events)
        return out.tobytes()

    def zoom_frames(self, sl):
        """The zoom animation series drawn over this view's picture, shape
        (n, ZoomPicH, ZoomPicW, 3). `sl` comes from zoom_slice."""
        (W, EO, ECO, EBI), age, xwin, ywin = sl
        n = ZoomSeries(self.pic, self._frames, W, EO, ECO, EBI, age, self.rng, xwin, ywin,
                       self.zoom_mode, self.cell_on, self.cell_x, self.cell_y)
        return self._frames[:n].copy()


def to_png(img):
    """PNG of an RGB image; a frame series is stacked vertically."""
    if img.ndim == 4:
        img = img.reshape(-1, img.shape[2], 3)
    buf = io.BytesIO()
    Image.fromarray(img, "RGB").save(buf, format="PNG", compress_level=1)
    return buf.getvalue()


# The picture qualities a page can choose (Quality, user decision, 2026-10-16), each
# encoded once per version and view for all the pages that chose it. Sizes and times of a
# world picture at 1500 iterations (~200 000 cells):
# - medium: q80, ~45-60 KB. Method 4 (of 0..6) is the effort, not the quality: at q80 the
#   picture looks as at method 0 and is ~16 % smaller, ~50 ms instead of ~13 ms to encode.
#   q60 made it visibly worse (user decision, 2026-10-07).
# - high: q95, ~85-110 KB, ~50 ms. Sharper, but lossy WebP keeps the colour at half the
#   resolution (4:2:0) at any quality: the colours of single cells blur together.
# - best: lossless, ~350-400 KB, ~55 ms: exact colours. Method 1 is ~12 % smaller than 0
#   (~13 ms); more effort saves another 2-4 % for twice the time.
WEBP_LEVELS = {
    "medium": dict(quality=80, method=4),
    "high": dict(quality=95, method=4),
    "best": dict(lossless=True, quality=0, method=1),
}
DEFAULT_QUALITY = "medium"


def to_webp(img, quality=DEFAULT_QUALITY):
    """WebP of an RGB image (a series stacked vertically) at `quality` (WEBP_LEVELS): lossy
    a sixth to a twelfth of the PNG, lossless ~0.8 of it, for the pictures sent to clients."""
    if img.ndim == 4:
        img = img.reshape(-1, img.shape[2], 3)
    buf = io.BytesIO()
    Image.fromarray(img, "RGB").save(buf, format="WEBP", **WEBP_LEVELS[quality])
    return buf.getvalue()


def warm_up_render(world):
    """Compile the drawing code (cached afterwards): the world view modes, the scaling
    down and every zoom mode."""
    snap = np.zeros((EnvX + 1, EnvY + 1), SNAP_DTYPE)
    ExtractSnapshot(snap, world.BioMass, world.EnvO, world.EnvCO, world.EnvBI)
    rows = np.zeros((EnvY + 1, 2), np.float32)
    ExtractRows(rows, world.envp)
    pics = np.zeros(FRAMES_SHAPE, np.uint8)
    VisualizeAll(pics, snap, rows)
    Downsample(pics[0], np.zeros((PicH, PicW, 3), np.uint8))
    v = View()
    for mode in range(len(ZOOM_MODES)):
        v.set_zoom(mode=mode)
        v.zoom_frames(v.zoom_slice(world))
    v.accumulate(world)
    v.cells_packet(v.zoom_slice(world), v.take_events())
