"""Cell helpers from LifeGlobals.pas (everything in its interface except Vis_DrawCell_Mov,
which belongs to rendering).

`B` is a BIO_DTYPE record. Pass a view (`BioMass[x, y]`) for Pascal `var B` parameters
so the mutation lands in the grid. Byte results are masked with `& 0xFF` where Delphi
would silently truncate. Places where the port fixes a Delphi bug are marked
"Delphi bug #N (fixed)" and listed in docs/delphi-bugs.md.
"""
import numpy as np
from numba import njit

from .constants import CENTR, MASS_UPKEEP_SHARE, OMNI_EXTRA, OMNI_FIRST, OMNI_LAST, OMNI_MAIN, EnvX, EnvY
from .pascal import pas_div, pas_random, pas_round

_JIT = dict(cache=True, nogil=True)


# --- flags ------------------------------------------------------------------------

@njit(**_JIT)
def FoodTypeOn(P, food):
    """Whether food type `food` is allowed (Settings > Food types). An omnivore needs both of
    its foods allowed too (user decision, 2026-10-17).
    Delphi bug #9 (fixed): DNAFoodTypeOn[99] (Doomsday viruses) read past the array."""
    if food > OMNI_LAST or P.DNAFoodTypeOn[food] == 0:
        return False
    if food >= OMNI_FIRST:
        k = food - OMNI_FIRST
        return P.DNAFoodTypeOn[OMNI_MAIN[k]] != 0 and P.DNAFoodTypeOn[OMNI_EXTRA[k]] != 0
    return True


@njit(**_JIT)
def FLAGS_GetFlag(b, position):
    return (b & position) == position


@njit(**_JIT)
def _set_flag(B, position, x):
    """FLAGS_SetFlag on B.BioFlags (numba cannot pass a byte field by reference)."""
    if x:
        B.BioFlags = (B.BioFlags | position) & 0xFF
    else:
        B.BioFlags = B.BioFlags & (~position & 0xFF)


@njit(**_JIT)
def FLAGS_GetIsNew(B):
    return FLAGS_GetFlag(B.BioFlags, 1)


@njit(**_JIT)
def FLAGS_SetIsNew(B, status):
    _set_flag(B, 1, status)


@njit(**_JIT)
def FLAGS_GetMature(B):
    return FLAGS_GetFlag(B.BioFlags, 2)


@njit(**_JIT)
def FLAGS_SetMature(B, status):
    _set_flag(B, 2, status)


@njit(**_JIT)
def FLAGS_GetAttack(B):
    return FLAGS_GetFlag(B.BioFlags, 4)


@njit(**_JIT)
def FLAGS_SetAttack(B, status):
    _set_flag(B, 4, status)


@njit(**_JIT)
def FLAGS_GetFree(B):
    return B.free


@njit(**_JIT)
def FLAGS_SetFree(B, status):
    B.free = status


@njit(**_JIT)
def FLAGS_GetMemory(B):
    return FLAGS_GetFlag(B.BioFlags, 8)


@njit(**_JIT)
def FLAGS_SetMemory(B, status):
    _set_flag(B, 8, status)


# --- coordinates ------------------------------------------------------------------
# pos: 1 up, 2 down, 3 left, 4 right. X wraps around (torus); Y does not: stepping
# off the top or bottom yields 0, which callers reject (y < 1).

@njit(**_JIT)
def GetX(x, pos):
    z = x
    if pos == 3:
        z -= 1
        if z == 0:
            z = EnvX
    elif pos == 4:
        z += 1
        if z > EnvX:
            z = 1
    return z


@njit(**_JIT)
def GetY(y, pos):
    z = y
    if pos == 1:
        z -= 1
    elif pos == 2:
        z += 1
        if z > EnvY:
            z = 0
    return z


# --- messages: Messages byte = [MsgOut:4][MsgIn:4] --------------------------------

@njit(**_JIT)
def MSG_GetMessageOut(B):
    return np.int64(B.Messages) >> 4


@njit(**_JIT)
def MSG_SetMessageOut(B, status):
    B.Messages = ((B.Messages & 0xF) | (status << 4)) & 0xFF


@njit(**_JIT)
def MSG_GetMessageIn(B):
    return np.int64(B.Messages) & 0xF


@njit(**_JIT)
def MSG_SetMessageIn(B, status):
    if (B.Messages & 0xF) < status:
        # Delphi bug #1 (fixed): Delphi masked BioFlags instead of Messages, wiping MsgOut.
        B.Messages = ((B.Messages & 0xF0) | status) & 0xFF


@njit(**_JIT)
def MSG_ResetMessages(B):
    B.Messages = 0


# --- DNA queries ------------------------------------------------------------------
# DNA 8, 9: all-time modules; 13: child module; 14, 15: adult modules.

@njit(**_JIT)
def DNA_HaveAlltimeModule(B, mod):
    return B.DNA[8] == mod or B.DNA[9] == mod


@njit(**_JIT)
def DNA_HaveAdultModule(B, mod):
    return B.DNA[14] == mod or B.DNA[15] == mod


@njit(**_JIT)
def DNA_HaveChildModule(B, mod):
    return B.DNA[13] == mod


@njit(**_JIT)
def DNA_IsAntiPredator(B):
    if FLAGS_GetMature(B):
        return DNA_HaveAdultModule(B, 3)
    return B.DNA[13] == 1


@njit(**_JIT)
def DNA_IsAntiPoison(B):
    if FLAGS_GetMature(B):
        return DNA_HaveAdultModule(B, 3) or DNA_HaveAdultModule(B, 68)
    return B.DNA[13] == 1


@njit(**_JIT)
def DNA_IsPoison(B):
    if FLAGS_GetMature(B):
        return DNA_HaveAdultModule(B, 68)
    return False


@njit(**_JIT)
def DNA_IsAntiVirus(B):
    if FLAGS_GetMature(B):
        return DNA_HaveAdultModule(B, 26)
    return B.DNA[13] == 2


@njit(**_JIT)
def DNA_IsKin(B, kin):
    """True if the cell B counts as family `kin` (DNA[1]) for the cell looking at it. The
    cuckoo (all-time module 64) counts as kin of every family, while it still sees only
    its own (user decision, 2026-09-29)."""
    return B.DNA[1] == kin or DNA_HaveAlltimeModule(B, 64)


@njit(**_JIT)
def DNA_CountAdultModules(B):
    if B.DNA[14] == 0 and B.DNA[15] == 0:
        return 0
    if B.DNA[14] > 0 and B.DNA[15] > 0:
        return 2
    # Delphi bug #4 (fixed): Delphi counted DNA[14]=0, DNA[15]>0 as 2 modules.
    return 1


@njit(**_JIT)
def DNA_HaveAlltimeModuleNum(B, mod):
    """Gene index (8 or 9) holding the module, 0 if absent."""
    if B.DNA[8] == mod:
        return 8
    if B.DNA[9] == mod:
        return 9
    return 0


@njit(**_JIT)
def DNA_HaveAlltimeModuleLong(B, dna_start, dna_end):
    """1-based position of the all-time module within [dna_start, dna_end], 0 if none."""
    if dna_start <= B.DNA[8] <= dna_end:
        return B.DNA[8] - dna_start + 1
    if dna_start <= B.DNA[9] <= dna_end:
        return B.DNA[9] - dna_start + 1
    return 0


@njit(**_JIT)
def DNA_CheckAdultModule(B, mod):
    if not FLAGS_GetMature(B):
        return False
    return B.DNA[14] == mod or B.DNA[15] == mod


@njit(**_JIT)
def DNA_GetComplexMark(B):
    m = DNA_CountAdultModules(B) * 30
    if B.DNA[4] == 1:
        m += 20
    if B.DNA[5] > 0:
        m += B.DNA[5]
    if B.DNA[6] > 0:
        m += 5
    for i in (8, 9, 10, 11, 12):
        if B.DNA[i] > 0:
            m += 10
    if B.DNA[13] > 0:
        m += 15
    # movement
    if B.DNA[17] > 0:
        m += 20
    if B.DNA[16] > 1:
        m += 10
        if (B.DNA[18] >> 4) > 10:
            m += 10
        if (B.DNA[18] & 0x0F) > 10:
            m += 10
    if B.DNA[17] == 7 or B.DNA[17] == 8:
        m += 15
    # communication
    if (B.DNA[19] & 0xF) > 0:
        if 19 < B.DNA[17] < 24:
            m += 20
        # Delphi bug #3 (fixed): Delphi had `AND`, which is never true.
        if B.DNA[16] == 18 or B.DNA[16] == 19:
            m += 20
    return min(m, 255)  # Delphi bug #3 (fixed): the byte sum used to wrap


@njit(**_JIT)
def _alltime_group(v):
    # Ranges of all-time module values; see the gene list in LifeGlobals.pas.
    if 1 <= v <= 20:
        return 1
    if v == 21 or v == 22:  # Delphi bug #2 (fixed): Delphi had `22..22`
        return 2
    if 23 <= v <= 32:
        return 3
    if 33 <= v <= 38:
        return 4
    if 39 <= v <= 41:
        return 5
    if 42 <= v <= 45:
        return 6
    if 46 <= v <= 50:
        return 7
    if 51 <= v <= 53:
        return 8
    if 54 <= v <= 58:
        return 9
    return 0


@njit(**_JIT)
def DNA_IsTheSameAllTime(B, n):
    """True if gene n holds an all-time module of the same group as a gene in 8..n-1."""
    if B.DNA[n] == 0 or n == 8:
        return False
    # Delphi bug #2 (fixed): `Gang` was uninitialised for values outside every group;
    # such modules (59..63) now never match.
    gang = _alltime_group(B.DNA[n])
    for i in range(8, n):
        g = _alltime_group(B.DNA[i])
        if g != 0 and g == gang:
            return True
    return False


# --- cell lifecycle ---------------------------------------------------------------

@njit(**_JIT)
def BIO_EraseCell(B):
    B.Energy = 0
    B.Mass = 0
    B.Life = 0
    B.NextMovie = 0
    B.MoveCost = 0
    B.Messages = 0
    B.free = True
    FLAGS_SetIsNew(B, True)
    FLAGS_SetMemory(B, False)


@njit(**_JIT)
def BIO_EraseCellMassToEnv(EnvO, EnvCO, EnvBI, biomass, x, y):
    """Return a dead cell's mass to the environment as detritus (+1 CO or O)."""
    if biomass > 0:
        if biomass == 1:
            EnvBI[x, y] += 1
        else:
            EnvBI[x, y] += biomass - 1
            if pas_random(2) == 0:
                EnvCO[x, y] += 1
            else:
                EnvO[x, y] += 1


@njit(**_JIT)
def BIO_SetCommonDNA(B):
    return B.DNA[15] ^ B.DNA[14] ^ B.DNA[3] ^ B.DNA[4]


@njit(**_JIT)
def BIO_MassUpkeep(B, Mature):
    """Energy the cell pays for its mass this iteration: 1 per 1 Mass. All-time modules
    54..57 pay a share of the mass (MASS_UPKEEP_SHARE: 0.8, 0.6, 0.4, 0.2) plus a fixed
    part that grows with the mass, so each module suits cells of its own size:
      54: 0.8 * Mass, from Mass 12 plus 1;
      55: 1 + 0.6 * Mass, from Mass 10 plus 2 instead of 1;
      56: 2 + 0.4 * Mass, from Mass 8 plus 3 instead of 2;
      57: 4 + 0.2 * Mass.
    58 pays by mass bands, the heavier the cheaper: 12 up to Mass 10, 8 up to 20, 6 above.
    Child module 14 makes it free up to Mass 3 and 3 above, until adulthood, whatever the
    module (user decision, 2026-10-18; before: 1 in the first iteration of life and 2
    after that, from 2026-10-06; 1 before that).
    (User decisions, 2026-09-28 and 2026-09-29; Delphi: 1..5 plus the share, 58 a flat 5.)"""
    if B.DNA[13] == 14 and not Mature:
        return 0 if B.Mass <= 3 else 3
    t = DNA_HaveAlltimeModuleLong(B, 54, 58)
    if t == 0:
        return np.int64(B.Mass)
    if t == 1:
        if B.Mass < 12:
            return pas_round(B.Mass * MASS_UPKEEP_SHARE[t])
    if t == 2:
        if B.Mass < 10:
            return 1 + pas_round(B.Mass * MASS_UPKEEP_SHARE[t])
    if t == 3:
        if B.Mass < 8:
            return 2 + pas_round(B.Mass * MASS_UPKEEP_SHARE[t])
    if t == 5:
        if B.Mass <= 10:
            return 12
        if B.Mass <= 20:
            return 8
        return 6
    return t + pas_round(B.Mass * MASS_UPKEEP_SHARE[t])


@njit(**_JIT)
def BIO_LifeIsLow(B):
    return B.Life < pas_div(B.Mass, 2)


# --- decisions: DEC_BYTE bits select which conditions take part ---------------------

@njit(**_JIT)
def DEC_Effective(dec_byte, s1, s2, s3, s4):
    """The decision byte (DNA 10 or 11) as Iteration uses it, by the cell's sensor genes
    s1..s4 (DNA 21..24): 0, never true, when it uses sensors (bits 1, 2, 4, 8; 64 is
    sensors 1 and 2) and all of them are disabled, whatever else it uses (Memory, Message,
    NOT): a decision on sensors the cell does not have is no decision (user decision,
    2026-10-26). A byte without sensors (Memory, Message) is kept."""
    used = dec_byte & 15
    if dec_byte & 64:
        used |= 3
    if used == 0:
        return dec_byte
    on = 0
    if s1 > 0:
        on |= 1
    if s2 > 0:
        on |= 2
    if s3 > 0:
        on |= 4
    if s4 > 0:
        on |= 8
    return dec_byte if used & on else 0


@njit(**_JIT)
def BIO_DecisionA(s1, s2, s3, s4, mem, msg, dec_byte):
    """AND-combination of the selected conditions; bit 128 inverts."""
    if dec_byte == 0:
        return False
    res = True
    if dec_byte & 1:
        res = s1
    if dec_byte & 2:
        res = res and s2
    if dec_byte & 4:
        res = res and s3
    if dec_byte & 8:
        res = res and s4
    if dec_byte & 16:
        res = res and mem
    if dec_byte & 32:
        res = res and msg
    if dec_byte & 64:
        res = res and (s1 or s2)
    if dec_byte & 128:
        res = not res
    return res


@njit(**_JIT)
def BIO_DecisionB(s1, s2, s3, s4, mem, msg, dec_byte):
    """OR-combination of the selected conditions; bit 128 inverts."""
    if dec_byte == 0:
        return False
    res = False
    if dec_byte & 1:
        res = s1
    if dec_byte & 2:
        res = res or s2
    if dec_byte & 4:
        res = res or s3
    if dec_byte & 8:
        res = res or s4
    if dec_byte & 16:
        res = res or mem
    if dec_byte & 32:
        res = res or msg
    if dec_byte & 64:
        res = res or (s1 and s2)
    if dec_byte & 128:
        res = not res
    return res


# --- misc -------------------------------------------------------------------------

@njit(**_JIT)
def MISC_Left4Bits(b):
    return np.int64(b) >> 4


@njit(**_JIT)
def MISC_Right4Bits(b):
    return np.int64(b) & 0xF


@njit(**_JIT)
def MISC_GetRandomFromTwo(r1, r2):
    return r1 if pas_random(2) == 0 else r2


@njit(**_JIT)
def MISC_GetRandomFromThree(r1, r2, r3):
    k = pas_random(3)
    if k == 0:
        return r1
    if k == 1:
        return r2
    return r3


# --- action codes for zoomed rendering: 1..4 direction, tens digit = action kind ----

@njit(**_JIT)
def DecodedAction(a):
    if 1 <= a <= 4:
        return a
    if 11 <= a <= 14:
        return a - 10
    if 21 <= a <= 24:
        return a - 20
    if 31 <= a <= 34:
        return a - 30
    if 41 <= a <= 44:
        return a - 40
    return 0  # Delphi bug #5 (fixed): result was undefined for other values


@njit(**_JIT)
def DecodedColor(a):
    """(r, g, b) of an action code."""
    if 1 <= a <= 4:
        return 240, 0, 0
    if 11 <= a <= 14:
        return 140, 0, 0
    if 21 <= a <= 24:
        return 0, 240, 220
    if 31 <= a <= 34:
        return 120, 100, 100
    if 41 <= a <= 44:  # Delphi bug #5 (fixed): Delphi had 40..44, unlike DecodedAction
        return 20, 200, 50
    return 0, 0, 0  # Delphi bug #5 (fixed): result was undefined for other values


@njit(**_JIT)
def GetActionPixOut(x, y, action):
    """Pixel (x, y) of an 11x11 cell lies on the ray the cell acts toward."""
    d = DecodedAction(action)
    if d == 1:
        return x == CENTR and y < CENTR
    if d == 2:
        return x == CENTR and y > CENTR
    if d == 3:
        return y == CENTR and x < CENTR
    if d == 4:
        return y == CENTR and x > CENTR
    return False


@njit(**_JIT)
def GetActionPixIn1(x, y, a1):
    return DecodedAction(a1) == 2 and x == CENTR and y < CENTR


@njit(**_JIT)
def GetActionPixIn2(x, y, a2):
    return DecodedAction(a2) == 1 and x == CENTR and y > CENTR


@njit(**_JIT)
def GetActionPixIn3(x, y, a3):
    return DecodedAction(a3) == 4 and y == CENTR and x < CENTR


@njit(**_JIT)
def GetActionPixIn4(x, y, a4):
    return DecodedAction(a4) == 3 and y == CENTR and x > CENTR


@njit(**_JIT)
def GetActionPixIn(x, y, a1, a2, a3, a4):
    """Pixel lies on a ray from a neighbour (a1 above, a2 below, a3 left, a4 right) acting on this cell."""
    return (GetActionPixIn1(x, y, a1) or GetActionPixIn2(x, y, a2)
            or GetActionPixIn3(x, y, a3) or GetActionPixIn4(x, y, a4))
