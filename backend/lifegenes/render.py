"""World picture: the Delphi view modes.

Delphi: Unit1.pas (Visualize, VisualizeSmall, VisualizeZoom, VisualizeZoomMove) and
LifeGlobals.pas (Vis_DrawCell_Mov). Delphi draws into Image1's bitmap, which keeps its
content between calls: the world view fades old pixels to 80% before drawing cells (trails),
and the zoom frames blend with the previous picture.

The world is shared by all clients, the view is not: every client has its own `View`
(mode, zoom window, selected cell). The world view pictures are the same for everybody,
so all 11 modes are drawn at once (`VisualizeAll`) in a background thread from a snapshot
of the world (`ExtractSnapshot`, see frames.py). They are drawn one pixel per cell
(shape [EnvY, EnvX, 3], where the trails live); the served picture averages each
SCALE x SCALE block (`Downsample`). Each client marks its selected cell over it.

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
                        BIRTHCOLOR_G, BIRTHCOLOR_R, CENTR, MODCOLOR_B, MODCOLOR_G, MODCOLOR_R,
                        EnvX, EnvY)
from .helpers import (BIO_LifeIsLow, DecodedColor, FLAGS_GetAttack, FLAGS_GetIsNew,
                      FLAGS_GetMature, FLAGS_GetMemory, GetActionPixIn1, GetActionPixIn2,
                      GetActionPixIn3, GetActionPixIn4, GetActionPixOut, MSG_GetMessageIn)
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
WORLD_MODES = ("Environment view", "Biology view (food type+mass)", "Biology view (simple)",
               "Biology view (adult module 1)", "Biology view (adult module 2)", "Messages",
               "Memory", "Wars", "Reproduction", "Evolution tree", "Sensor usage")
ZOOM_MODES = ("Fast motion", "Slow motion", "Super slow motion")
ZOOM_VIS = ("v1", "v2")     # v1: Delphi's frames drawn here; v2: cell data drawn by the browser
N_WORLD_MODES = len(WORLD_MODES)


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
    if v > 100:
        if v < 191:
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
        f = B.DNA[2] if B.DNA[2] < 99 else 7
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
        # Doomsday viruses (DNA[2] = 99); the last colour is used, as elsewhere.
        f = B.DNA[2] if B.DNA[2] < 7 else 7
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
    ("BioFlags", np.uint8),
    ("Messages", np.uint8),
    ("Food", np.uint8),          # DNA[2]
    ("Birth", np.uint8),         # DNA[4]
    ("Mod1", np.uint8),          # DNA[14]
    ("Mod2", np.uint8),          # DNA[15]
    ("Sens1", np.uint8),         # DNA[21..24]
    ("Sens2", np.uint8),
    ("Sens3", np.uint8),
    ("Sens4", np.uint8),
    ("EnvBI", np.float32),       # the chemicals, for the Environment view (R, G, B)
    ("EnvCO", np.float32),
    ("EnvO", np.float32),
    ("LifeCount", np.int16),
    ("Mass", np.int16),
    ("Energy", np.int16),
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
            S.BioFlags = B.BioFlags
            S.EnvBI = EnvBI[i, j]
            S.EnvCO = EnvCO[i, j]
            S.EnvO = EnvO[i, j]
            if not B.free:
                S.Messages = B.Messages
                S.Food = B.DNA[2]
                S.Birth = B.DNA[4]
                S.Mod1 = B.DNA[14]
                S.Mod2 = B.DNA[15]
                S.Sens1 = B.DNA[21]
                S.Sens2 = B.DNA[22]
                S.Sens3 = B.DNA[23]
                S.Sens4 = B.DNA[24]
                S.LifeCount = B.LifeCount
                S.Mass = B.Mass
                S.Energy = B.Energy
                S.EvoTree = B.EvoTree


MASS_BINS = 4096                # WorldNorm's mass histogram; heavier cells go to the last bin
MASS_PERCENTILE = 99            # the mass of full brightness in the food type+mass view
ENV_BIN = 0.25                  # WorldNorm's chemical histogram: bins of this many units,
ENV_BINS = 4096                 # up to ENV_BIN * ENV_BINS = 1024; more goes to the last bin
ENV_PERCENTILE = 90             # the amount of full brightness in the Environment view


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


@njit(**_JIT)
def WorldNorm(snap):
    """What the Environment and Biology (food type+mass) views are relative to now:
    - the amount that ENV_PERCENTILE % of all chemical values (BIOD, CO and O together)
      do not exceed, one scale for the three channels, so the colours keep their balance
      and the view does not change colour as one chemical peaks;
    - the mass that MASS_PERCENTILE % of the living cells do not exceed (the largest mass
      is a few giants: relative to it nearly the whole picture was dark).
    Both are at least 1: traces of chemicals are not stretched to full brightness.
    Not in Delphi, which used fixed scales (user decision, 2026-09-26)."""
    env = np.zeros(ENV_BINS, np.int64)
    mass = np.zeros(MASS_BINS, np.int64)
    cells = 0
    for i in range(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            B = snap[i, j]
            for v in (B.EnvBI, B.EnvCO, B.EnvO):
                k = np.int64(v / ENV_BIN) if v > 0 else 0
                env[min(k, ENV_BINS - 1)] += 1
            if not B.free:
                mass[min(max(np.int64(B.Mass), 0), MASS_BINS - 1)] += 1
                cells += 1
    # the lower edge of the bin: the amount at the percentile, rounded down (by < ENV_BIN)
    me = max(_percentile_bin(env, 3 * EnvX * EnvY, ENV_PERCENTILE) * ENV_BIN, 1.0)
    mm = max(_percentile_bin(mass, cells, MASS_PERCENTILE), 1)
    return me, mm


@njit(inline="always", **_JIT)
def _rel_byte(v, vmax):
    """0..255 for 0..vmax."""
    if v <= 0:
        return 0
    return min(np.int64(v * 255.0 / vmax), 255)


# Inlined: a call that passes arrays costs a reference-count round trip per pixel.
@njit(inline="always", **_JIT)
def _small_px(pic, snap, i, j, subtype, EvolutionMax, norm):
    """Pixel of world cell (i, j) in world view `subtype`. Delphi: Unit1.pas,
    TForm1.VisualizeSmall (the body of its loop). `norm` comes from WorldNorm.

    Delphi also paints the selected cell white here. The picture is shared by all
    clients now, so each client marks its own cell over the picture instead.
    """
    row = j - 1
    col = i - 1
    B = snap[i, j]
    if subtype == 0:
        # Delphi: Trunc(v)*4 up to 63, else 255. Here relative to the amounts in the
        # world now, one scale for all three (WorldNorm); more is 255.
        pic[row, col, 0] = _rel_byte(B.EnvBI, norm[0])
        pic[row, col, 1] = _rel_byte(B.EnvCO, norm[0])
        pic[row, col, 2] = _rel_byte(B.EnvO, norm[0])
        return
    # blur: what was drawn before fades out
    pic[row, col, 0] = (80 * np.int64(pic[row, col, 0])) // 100
    pic[row, col, 1] = (80 * np.int64(pic[row, col, 1])) // 100
    pic[row, col, 2] = (80 * np.int64(pic[row, col, 2])) // 100
    if not B.free:
        R = 0
        G = 0
        Bl = 0
        if subtype == 1:  # food type + mass
            f = B.Food if B.Food < 7 else 7
            R = np.int64(BIOCOLOR_R[f])
            G = np.int64(BIOCOLOR_G[f])
            Bl = np.int64(BIOCOLOR_B[f])
            if B.Birth == 10:  # virus
                R = 0
                G = 240
                Bl = 220
            # Delphi: min(20 + Mass * 5, 100). Here relative to the mass of the heavy
            # cells now (WorldNorm): 20 % to 100 %, heavier ones 100 % too.
            tt = 20 + pas_div(80 * min(max(np.int64(B.Mass), 0), norm[1]), norm[1])
            R = pas_div(tt * R, 100)
            G = pas_div(tt * G, 100)
            Bl = pas_div(tt * Bl, 100)
        elif subtype == 2:  # simple: age and energy
            tt = min(10 + np.int64(B.LifeCount) * 2, 100)
            G = pas_div(tt * 220, 100)
            Bl = pas_div(tt * 220, 100)
            tt = min(tt + pas_div(np.int64(B.Energy), 10), 100)
            R = pas_div(tt * 220, 100)
        elif subtype == 3:
            R = np.int64(MODCOLOR_R[B.Mod1])
            G = np.int64(MODCOLOR_G[B.Mod1])
            Bl = np.int64(MODCOLOR_B[B.Mod1])
        elif subtype == 4:
            R = np.int64(MODCOLOR_R[B.Mod2])
            G = np.int64(MODCOLOR_G[B.Mod2])
            Bl = np.int64(MODCOLOR_B[B.Mod2])
        elif subtype == 5:  # messages
            R = 50 + MSG_GetMessageIn(B) * 12
            G = R
            Bl = 50
        elif subtype == 6:  # memory
            R = 250 if FLAGS_GetMemory(B) else 50
            Bl = R
            G = 50
        elif subtype == 7:  # wars
            f = B.Food if B.Food < 7 else 7
            R = np.int64(BIOCOLOR_R[f]) // 4
            G = np.int64(BIOCOLOR_G[f]) // 4
            Bl = np.int64(BIOCOLOR_B[f]) // 4
            if FLAGS_GetAttack(B):
                R = 200
            if B.Birth == 10 and FLAGS_GetIsNew(B):
                R = 0
                G = 240
                Bl = 220
        elif subtype == 8:
            R = np.int64(BIRTHCOLOR_R[B.Birth])
            G = np.int64(BIRTHCOLOR_G[B.Birth])
            Bl = np.int64(BIRTHCOLOR_B[B.Birth])
        elif subtype == 9:  # evolution tree height
            if EvolutionMax > 0:
                tt = min(pas_div(np.int64(B.EvoTree) * 230, EvolutionMax) + 25, 255)
            else:
                # Delphi bug #20 (fixed): division by zero before the first
                # DoStat (EvolutionMax = 0); the tree is drawn as height 0.
                tt = 25
            R = tt // 4
            G = tt // 3
            Bl = tt
        elif subtype == 10:  # sensor usage
            tt = 50
            for v in (B.Sens1, B.Sens2, B.Sens3, B.Sens4):
                if 1 <= v <= 100:
                    tt += 30
                elif 101 <= v <= 190:
                    tt += 60
                elif 191 <= v <= 203:
                    tt += 120
            # Delphi bug #21 (fixed): R and G wrapped around in a byte for
            # tt > 511 (four vision sensors turned the cell blue).
            R = min(tt // 2, 255)
            G = R
            Bl = min(tt, 255)
        pic[row, col, 0] = R & 0xFF
        pic[row, col, 1] = G & 0xFF
        pic[row, col, 2] = Bl & 0xFF

    if subtype == 7 and B.free and FLAGS_GetAttack(B):
        pic[row, col, 0] = 255


@njit(**_JIT)
def VisualizeSmall(pic, snap, subtype, EvolutionMax):
    """World view `subtype`, one pixel per cell, from a snapshot. Delphi: Unit1.pas,
    TForm1.VisualizeSmall.

    The picture covers the whole world, so Delphi's window offset (V_XWin, V_YWin) is 0.
    Columns run in the outer loop (Delphi: rows) to read the [x, y] grid in order; no
    pixel depends on another, so the order does not change the picture.
    """
    norm = WorldNorm(snap)
    for i in range(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            _small_px(pic, snap, i, j, subtype, EvolutionMax, norm)


@njit(parallel=True, **_JIT)
def VisualizeAll(pics, snap, EvolutionMax):
    """All world view modes at once (pics[m] is mode m), in parallel over columns: what
    VisualizeSmall draws for each mode."""
    norm = WorldNorm(snap)
    for i in prange(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            for m in range(N_WORLD_MODES):
                _small_px(pics[m], snap, i, j, m, EvolutionMax, norm)


@njit(**_JIT)
def Downsample(src, dst):
    """The picture from the full-size world view: each pixel is the rounded average of a
    SCALE x SCALE block."""
    n = SCALE * SCALE
    for row in range(PicH):
        for col in range(PicW):
            for c in range(3):
                s = 0
                for dy in range(SCALE):
                    for dx in range(SCALE):
                        s += np.int64(src[row * SCALE + dy, col * SCALE + dx, c])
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
                         "frames": self.frame_count}}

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
                 cols=None):
        """Open or close the zoom window, pick its mode (v1) or its look (`vis`), set its
        size in columns and rows and how large it draws the cells (v2: `scale`; without
        `cols` and `rows` they follow, so the window keeps its size on the page), move it
        (clamped to the world, as at the top of VisualizeZoom). The rows are cut to keep
        the window within ZOOM_MAX_CELLS. Returns the caption."""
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
        if x0 is not None or cols is not None or vis is not None:
            self.V_XWin = min(max(int(self.V_XWin if x0 is None else x0), 0), EnvX - self.cols)
        if y0 is not None or rows is not None or vis is not None:
            self.V_YWin = min(max(int(self.V_YWin if y0 is None else y0), 0), EnvY - self.rows)
        self._changed()
        return self.zoom_name if mode is not None else ""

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


WEBP_QUALITY = 80


def to_webp(img):
    """Lossy WebP of an RGB image (a series stacked vertically): a third to a sixth of the
    PNG, for the pictures sent to clients."""
    if img.ndim == 4:
        img = img.reshape(-1, img.shape[2], 3)
    buf = io.BytesIO()
    Image.fromarray(img, "RGB").save(buf, format="WEBP", quality=WEBP_QUALITY, method=0)
    return buf.getvalue()


def warm_up_render(world):
    """Compile the drawing code (cached afterwards): the world view modes, the scaling
    down and every zoom mode."""
    snap = np.zeros((EnvX + 1, EnvY + 1), SNAP_DTYPE)
    ExtractSnapshot(snap, world.BioMass, world.EnvO, world.EnvCO, world.EnvBI)
    pics = np.zeros((N_WORLD_MODES, EnvY, EnvX, 3), np.uint8)
    VisualizeAll(pics, snap, 1)
    Downsample(pics[0], np.zeros((PicH, PicW, 3), np.uint8))
    v = View()
    for mode in range(len(ZOOM_MODES)):
        v.set_zoom(mode=mode)
        v.zoom_frames(v.zoom_slice(world))
    v.accumulate(world)
    v.cells_packet(v.zoom_slice(world), v.take_events())
