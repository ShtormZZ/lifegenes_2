"""Zoom window v2: the cells of the window as data, drawn and animated by the browser
(frontend/cells2.js). Not in Delphi; v1 (render.ZoomSeries) stays for the Delphi look.

A packet holds the window with its 1-cell border, (ZoomW + 2) x (ZoomH + 2) records of
CELL_DTYPE, row by row (y outer). Besides the state of each cell it carries what happened
since the previous packet: the client may get a packet every few iterations, so the events
of the iterations in between are collected per client (AccumulateEvents, after every
iteration) and cleared when a packet is made.

Directions are Delphi's `pos`: 1 up (y - 1), 2 down, 3 left (x - 1), 4 right.
"""
import numpy as np
from numba import njit

from .constants import FOOD_VIRUS, OMNI_LAST, SENS_LAST, EnvX, EnvY
from .helpers import (BIO_LifeIsLow, FLAGS_GetAttack, FLAGS_GetIsNew, FLAGS_GetMature,
                      FLAGS_GetMemory, MSG_GetMessageOut)
from .pascal import pas_trunc

_JIT = dict(cache=True, nogil=True)

CELL_DTYPE = np.dtype([
    ("flags", np.uint8),      # F_*
    ("food", np.uint8),       # DNA[2], 13 for the Doomsday viruses (99; 7 until 2026-10-17)
    ("mass", np.uint8),       # capped at 255
    ("life", np.uint8),       # health; its maximum is the mass (ShowBioInfo)
    ("energy", np.uint16),    # capped at 65535, 0 below 0
    ("mod0", np.uint8),       # DNA[13] child module
    ("mod1", np.uint8),       # DNA[14], DNA[15] adult modules
    ("mod2", np.uint8),
    ("actions", np.uint8),    # Actions of the last iteration
    ("ev", np.uint8),         # EV_* since the previous packet
    ("dir1", np.uint8),       # low nibble: last move; high: where the parent is
    ("dir2", np.uint8),       # low nibble: last attack; high: last infection
    ("kind", np.uint8),       # low nibble: the weapon of the attack (W_*);
                              # high: death 1 divided, 2 killed, 3 other
    ("r", np.uint8),          # background: the substances, as in the v1 zoom
    ("g", np.uint8),
    ("b", np.uint8),
    ("prot", np.uint8),       # DNA[6] chemical protection
    ("at1", np.uint8),        # DNA[8], DNA[9] all-time modules
    ("at2", np.uint8),
    ("face", np.uint8),       # where the cell faces: its planned or made move,
                              # NextMovie & 15 (Delphi's cellv, Vis_DrawCell_Mov); 0 none
    ("sensors", np.uint8),    # how many of DNA[21..24] are sensors, not disabled
])

F_ALIVE, F_NEW, F_MATURE, F_ATTACKED, F_VIRUS, F_LOWLIFE, F_MEMORY, F_OLD = (
    1, 2, 4, 8, 16, 32, 64, 128)
EV_MOVE, EV_BORN, EV_ATTACK, EV_HIT, EV_INFECT, EV_INFECTED, EV_MSG, EV_DIED = (
    1, 2, 4, 8, 16, 32, 64, 128)

# What an attack was made with (the page draws these weapons): the food type (predator
# and small predator eat, a parasite bites) or an adult module.
W_EAT, W_BITE, W_POISON, W_KILLER, W_SCAVENGER, W_PARASITE = 1, 2, 3, 4, 5, 6

# events per window cell: [ev, dir1, dir2, kind] as in CELL_DTYPE
N_EVENT_BYTES = 4


@njit(**_JIT)
def ModuleWeapon(m):
    """The weapon of adult module m, 0 for none: poisons 19, 20 and the guard 71; the
    killer 35; the scavengers 55, 56; the parasite 57 and the energy vampire 48."""
    if m == 19 or m == 20 or m == 71:
        return W_POISON
    if m == 35:
        return W_KILLER
    if m == 55 or m == 56:
        return W_SCAVENGER
    if m == 48 or m == 57:
        return W_PARASITE
    return 0


@njit(**_JIT)
def AttackWeapon(B, a):
    """The weapon of the attack with Actions `a` (1..4, 11..14 or 41..44) of cell B:
    1..4 its food (predator or small predator); 11..14 its food if it is a parasite, else
    module 48, 55, 56 or 57; 41..44 module 19, 20, 35 or 71. Of two modules the one in
    gene 15 acted last, so its Actions stayed."""
    if a <= 4:
        return W_EAT
    if a <= 14 and B.DNA[2] == 4:
        return W_BITE
    for j in (15, 14):
        w = ModuleWeapon(B.DNA[j])
        if a <= 14 and (w == W_SCAVENGER or w == W_PARASITE):
            return w
        if a >= 41 and (w == W_POISON or w == W_KILLER):
            return w
    return W_BITE if a <= 14 else W_POISON


@njit(**_JIT)
def _opposite(d):
    return (2, 1, 4, 3)[d - 1]


@njit(**_JIT)
def SensorEnabled(code):
    """A sensor code that tests something: 1..SENS_LAST (cellinfo.GetSensorInfo shows
    "[Sensor disabled]" for the rest; the unused 188..190 went on 2026-10-26)."""
    return 1 <= code <= SENS_LAST


@njit(**_JIT)
def AccumulateEvents(acc, BioMass, xwin, ywin):
    """Add what happened in the last iteration to `acc` (uint8[xs, ys, 4] for world cells
    (xwin + lx, ywin + ly), X wrapped). Call under the engine lock after each iteration."""
    xs = acc.shape[0]
    ys = acc.shape[1]
    for lx in range(xs):
        x = xwin + lx
        if x < 1:
            x += EnvX
        elif x > EnvX:
            x -= EnvX
        for ly in range(ys):
            y = ywin + ly
            if y < 1 or y > EnvY:
                continue
            B = BioMass[x, y]
            a = np.int64(B.Actions)
            if B.free:
                if FLAGS_GetIsNew(B):              # died in this iteration
                    acc[lx, ly, 0] |= EV_DIED
                    k = 1 if a == 50 else (2 if 53 <= a <= 55 else 3)
                    acc[lx, ly, 3] = (acc[lx, ly, 3] & 0x0F) | (k << 4)
                continue
            nm = np.int64(B.NextMovie)
            if nm > 240:
                acc[lx, ly, 0] |= EV_MOVE
                acc[lx, ly, 1] = (acc[lx, ly, 1] & 0xF0) | (nm - 240)
            if FLAGS_GetIsNew(B):
                acc[lx, ly, 0] |= EV_BORN
            if 1 <= a <= 4 or 11 <= a <= 14 or 41 <= a <= 44:
                acc[lx, ly, 0] |= EV_ATTACK
                w = AttackWeapon(B, a)
                # the food's attack is shown before a module's (user decision, 2026-09-29)
                old = acc[lx, ly, 3] & 0x0F
                if not ((old == W_EAT or old == W_BITE) and w >= W_POISON):
                    acc[lx, ly, 2] = (acc[lx, ly, 2] & 0xF0) | (a % 10)
                    acc[lx, ly, 3] = (acc[lx, ly, 3] & 0xF0) | w
            elif 21 <= a <= 24:
                acc[lx, ly, 0] |= EV_INFECT
                acc[lx, ly, 2] = (acc[lx, ly, 2] & 0x0F) | ((a - 20) << 4)
            elif 31 <= a <= 34:
                # budding: the child is at pos; tell it where its parent is
                d = a - 30
                cx = lx
                cy = ly
                if d == 1:
                    cy -= 1
                elif d == 2:
                    cy += 1
                elif d == 3:
                    cx -= 1
                else:
                    cx += 1
                if 0 <= cx < xs and 0 <= cy < ys:
                    acc[cx, cy, 0] |= EV_BORN
                    acc[cx, cy, 1] = (acc[cx, cy, 1] & 0x0F) | (_opposite(d) << 4)
            elif 61 <= a <= 64:
                # division: a child placed at pos from its parent
                acc[lx, ly, 0] |= EV_BORN
                acc[lx, ly, 1] = (acc[lx, ly, 1] & 0x0F) | (_opposite(a - 60) << 4)
            if 51 <= a <= 52:
                acc[lx, ly, 0] |= EV_INFECTED
            elif 53 <= a <= 55 or FLAGS_GetAttack(B):
                acc[lx, ly, 0] |= EV_HIT
            if MSG_GetMessageOut(B) != 0:
                acc[lx, ly, 0] |= EV_MSG


@njit(**_JIT)
def PackCells(out, W, EO, ECO, EBI, ConstDNAAge, acc):
    """Fill `out` (CELL_DTYPE[ys, xs], row by row) from the window copy (render.zoom_slice,
    indexed [lx, ly]) and the events collected since the last packet."""
    xs = W.shape[0]
    ys = W.shape[1]
    for ly in range(ys):
        for lx in range(xs):
            B = W[lx, ly]
            O = out[ly, lx]
            f = 0
            if not B.free:
                f |= F_ALIVE
            if FLAGS_GetIsNew(B):
                f |= F_NEW
            if FLAGS_GetMature(B):
                f |= F_MATURE
            if FLAGS_GetAttack(B):
                f |= F_ATTACKED
            if B.DNA[4] == 10:
                f |= F_VIRUS
            if not B.free and BIO_LifeIsLow(B):
                f |= F_LOWLIFE
            if FLAGS_GetMemory(B):
                f |= F_MEMORY
            if not B.free and B.LifeCount > ConstDNAAge[B.DNA[3]]:
                f |= F_OLD
            O.flags = f
            O.food = B.DNA[2] if B.DNA[2] <= OMNI_LAST else FOOD_VIRUS
            O.mass = min(max(np.int64(B.Mass), 0), 255)
            O.life = min(max(np.int64(B.Life), 0), 255)
            O.energy = min(max(np.int64(B.Energy), 0), 65535)
            O.mod0 = B.DNA[13]
            O.mod1 = B.DNA[14]
            O.mod2 = B.DNA[15]
            O.actions = B.Actions
            O.ev = acc[lx, ly, 0]
            O.dir1 = acc[lx, ly, 1]
            O.dir2 = acc[lx, ly, 2]
            O.kind = acc[lx, ly, 3]
            # the same background as the v1 zoom (render._zoom_env_row)
            O.r = pas_trunc(EO[lx, ly]) & 0xFF if EO[lx, ly] < 40 else 40
            O.g = pas_trunc(ECO[lx, ly]) & 0xFF if ECO[lx, ly] < 40 else 40
            O.b = pas_trunc(EBI[lx, ly]) & 0xFF if EBI[lx, ly] < 40 else 40
            O.prot = B.DNA[6]
            O.at1 = B.DNA[8]
            O.at2 = B.DNA[9]
            O.face = B.NextMovie & 0x0F
            n = 0
            for k in range(21, 25):
                if SensorEnabled(B.DNA[k]):
                    n += 1
            O.sensors = n
