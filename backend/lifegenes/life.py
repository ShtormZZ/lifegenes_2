"""Cell simulation: port of LifeThread from LifeThreads.pas.

Delphi runs four LifeThread instances, one per world quadrant. Here the same code runs
quadrant by quadrant (see simulation.py). Per-thread state is the round-robin neighbour
pointer `Napr`, kept in `napr[q]` for quadrant q.

Every local of Iteration is set for each cell before it is read: nothing carries over
from the previous cell (2026-10-01). Byte-typed locals are wrapped with u8() where the
arithmetic can leave 0..255.
"""
import numpy as np
from numba import njit

from .constants import (DOOMSDAY_EVO_MAX, DNAMax, DNAVar, OMNI_EXTRA, OMNI_EXTRA_PCT, OMNI_FIRST, OMNI_LAST, OMNI_MAIN,
                        OMNI_MAIN_PCT, SENS_ENV_LAST, SENS_INNER_LAST, SENS_LAST, SENS_LOOK_LAST, EnvX,
                        EnvY)
from .helpers import (
    BIO_DecisionA, BIO_DecisionB, BIO_EraseCell, DEC_Effective, BIO_EraseCellMassToEnv, BIO_LifeIsLow,
    BIO_MassUpkeep, BIO_SetCommonDNA, DNA_CheckAdultModule, DNA_CountAdultModules, DNA_HaveAdultModule,
    DNA_HaveAlltimeModule, DNA_HaveAlltimeModuleLong, DNA_IsAntiPoison, DNA_IsAntiPredator,
    DNA_IsAntiVirus, DNA_IsKin, DNA_IsPoison, FLAGS_GetAttack, FoodTypeOn, FLAGS_GetIsNew, FLAGS_GetMature,
    FLAGS_GetMemory, FLAGS_SetAttack, FLAGS_SetFree, FLAGS_SetIsNew, FLAGS_SetMature,
    FLAGS_SetMemory, GetX, GetY, MISC_GetRandomFromThree, MISC_GetRandomFromTwo,
    MISC_Left4Bits, MISC_Right4Bits, MSG_GetMessageIn, MSG_GetMessageOut, MSG_ResetMessages,
    MSG_SetMessageIn, MSG_SetMessageOut,
)
from .pascal import pas_div, pas_random, pas_round, pas_trunc, u8

_JIT = dict(cache=True, nogil=True)


# --- neighbour queries (Delphi: LifeThreads.pas:2210-2491) --------------------------

@njit(**_JIT)
def _wrap_x(x):
    if x < 1:
        return EnvX
    if x > EnvX:
        return 1
    return x


@njit(**_JIT)
def isFree(BioMass, x, y):
    if y < 1 or y > EnvY:
        return False
    x = _wrap_x(x)
    return BioMass[x, y].free and not FLAGS_GetIsNew(BioMass[x, y])


@njit(**_JIT)
def isUsed(BioMass, x, y):
    if y < 1 or y > EnvY:
        return False
    x = _wrap_x(x)
    return not BioMass[x, y].free


@njit(**_JIT)
def isPredator(BioMass, x, y):
    if y < 1 or y > EnvY:
        return False
    x = _wrap_x(x)
    food = BioMass[x, y].DNA[2]
    return (not BioMass[x, y].free) and (food == 3 or food == 4 or food == 6)


@njit(**_JIT)
def isUsedDNA(BioMass, x, y, dna):
    if y < 1 or y > EnvY:
        return False
    x = _wrap_x(x)  # Delphi bug #12 (fixed): X did not wrap here
    return (not BioMass[x, y].free) and DNA_IsKin(BioMass[x, y], dna)  # cuckoo included


@njit(**_JIT)
def isPartner(BioMass, x, y):
    if y < 1 or y > EnvY:
        return 0
    x = _wrap_x(x)
    if (not BioMass[x, y].free) and not FLAGS_GetIsNew(BioMass[x, y]):
        return np.int64(BioMass[x, y].Life)
    return 0


@njit(**_JIT)
def BioNearCount(BioMass, x, y):
    """Living neighbours, of any family: sensors 188..190."""
    return (isUsed(BioMass, x, y - 1) + isUsed(BioMass, x, y + 1)
            + isUsed(BioMass, x - 1, y) + isUsed(BioMass, x + 1, y))


@njit(**_JIT)
def BioNearCountRelated(BioMass, x, y, kin):
    """Living neighbours of the family `kin` (DNA[1], cuckoos included): sensors 191..193 and
    the cluster of the collective modules (adult 37, 38, 39, 42, 70, 71; child 15, 16).
    Until 2026-10-01 one function counted both, and kin 0 meant "any family", so for a cell
    of family 0 the sensors 194..196 counted strangers too (user decision, 2026-10-01).
    Delphi's cluster was the neighbours with a collective module, of any family (user
    decision, 2026-09-29)."""
    return (isUsedDNA(BioMass, x, y - 1, kin) + isUsedDNA(BioMass, x, y + 1, kin)
            + isUsedDNA(BioMass, x - 1, y, kin) + isUsedDNA(BioMass, x + 1, y, kin))


@njit(**_JIT)
def BioPredatorCount(BioMass, x, y):
    return (isPredator(BioMass, x, y - 1) + isPredator(BioMass, x, y + 1)
            + isPredator(BioMass, x - 1, y) + isPredator(BioMass, x + 1, y))


@njit(**_JIT)
def _pick(v1, v2, v3, v4, k):
    if k == 1:
        return v1
    if k == 2:
        return v2
    if k == 3:
        return v3
    return v4


@njit(**_JIT)
def _round_robin(v1, v2, v3, v4, napr, q):
    """Advance the thread's Napr pointer to the next direction where v is true."""
    while True:
        napr[q] += 1
        if napr[q] > 4:
            napr[q] = 1
        if _pick(v1, v2, v3, v4, napr[q]):
            return napr[q]


@njit(**_JIT)
def LookForNearLife(BioMass, x, y, pref, napr, q):
    """Direction (1..4) of an occupied neighbour, preferring `pref`; 0 if none."""
    v1 = isUsed(BioMass, x, y - 1)
    v2 = isUsed(BioMass, x, y + 1)
    v3 = isUsed(BioMass, x - 1, y)
    v4 = isUsed(BioMass, x + 1, y)
    if not (v1 or v2 or v3 or v4):
        return 0
    if _pick(v1, v2, v3, v4, pref):  # callers always pass pref in 1..4
        return pref
    return _round_robin(v1, v2, v3, v4, napr, q)


@njit(**_JIT)
def LookForNearFree(BioMass, x, y, pref, napr, q):
    """Direction (1..4) of a free, not-just-vacated neighbour, preferring `pref`; 0 if none."""
    v1 = isFree(BioMass, x, y - 1)
    v2 = isFree(BioMass, x, y + 1)
    v3 = isFree(BioMass, x - 1, y)
    v4 = isFree(BioMass, x + 1, y)
    if not (v1 or v2 or v3 or v4):
        return 0
    if _pick(v1, v2, v3, v4, pref):  # callers always pass pref in 1..4
        return pref
    return _round_robin(v1, v2, v3, v4, napr, q)


@njit(**_JIT)
def LookForNearPartner(BioMass, x, y, pref):
    """Direction of the healthiest neighbour for sexual reproduction; 0 if none."""
    v1 = isPartner(BioMass, x, y - 1)
    v2 = isPartner(BioMass, x, y + 1)
    v3 = isPartner(BioMass, x - 1, y)
    v4 = isPartner(BioMass, x + 1, y)
    # Delphi bug #10 (fixed): only neighbours with positive health count as partners.
    # Delphi could pick an empty direction (v=0) when neighbours had negative health,
    # and kept the running maximum in a byte.
    if v1 <= 0 and v2 <= 0 and v3 <= 0 and v4 <= 0:
        return 0
    vp = _pick(v1, v2, v3, v4, pref)
    if vp > 0 and vp >= v1 and vp >= v2 and vp >= v3 and vp >= v4:
        return pref
    m = 0
    n = 0
    for k in range(1, 5):
        vk = _pick(v1, v2, v3, v4, k)
        if vk > m:
            m = vk
            n = k
    return n


@njit(**_JIT)
def LookForNearCollectiveWithNoEnergy(BioMass, x, y, dna_spec):
    """Direction of the same-group neighbour with the least energy; 0 if none."""
    v1 = isUsedDNA(BioMass, x, y - 1, dna_spec)
    v2 = isUsedDNA(BioMass, x, y + 1, dna_spec)
    v3 = isUsedDNA(BioMass, x - 1, y, dna_spec)
    v4 = isUsedDNA(BioMass, x + 1, y, dna_spec)
    if not (v1 or v2 or v3 or v4):
        return 0
    xl = _wrap_x(x - 1)  # isUsedDNA wraps X (bug #12 fixed), so read the same cells
    xr = _wrap_x(x + 1)
    minv = 0
    mine = 32767
    if v1 and BioMass[x, y - 1].Energy < mine:
        mine = BioMass[x, y - 1].Energy
        minv = 1
    if v2 and BioMass[x, y + 1].Energy < mine:
        mine = BioMass[x, y + 1].Energy
        minv = 2
    if v3 and BioMass[xl, y].Energy < mine:
        mine = BioMass[xl, y].Energy
        minv = 3
    if v4 and BioMass[xr, y].Energy < mine:
        minv = 4
    return minv


@njit(**_JIT)
def _has_collective_module(BioMass, x, y):
    if y < 1 or y > EnvY:
        return False
    x = _wrap_x(x)  # Delphi bug #12 (fixed): X did not wrap here
    if BioMass[x, y].free:  # Delphi bug #11 (fixed): dead cells' genes were counted
        return False
    n = BioMass[x, y].DNA[14]
    m = BioMass[x, y].DNA[15]
    return (n == 37 or n == 38 or n == 39 or n == 42 or m == 37 or m == 38 or m == 39 or m == 42
            or n == 63 or n == 64 or m == 63 or m == 64
            or n == 70 or n == 71 or m == 70 or m == 71)  # 70, 71: added 2026-09-29


@njit(**_JIT)
def BioCollectModuleCount(BioMass, x, y):
    """Neighbours with a collective adult module (37, 38, 39, 42, 63, 64, 70, 71), of any family:
    sensors 194..196."""
    return (_has_collective_module(BioMass, x, y - 1) + _has_collective_module(BioMass, x, y + 1)
            + _has_collective_module(BioMass, x - 1, y) + _has_collective_module(BioMass, x + 1, y))


@njit(**_JIT)
def LookInDir(BioMass, EnvO, EnvCO, EnvBI, x, y, pos, LookType, LookPar):
    y1 = GetY(y, pos)
    x1 = GetX(x, pos)
    if y1 <= 0:
        return False
    if LookType == 0:
        # Delphi bug #29 (fixed): Delphi tested `FLAGS_GetFree(...) = false` (occupied),
        # though sensor 169 is "preferred cell is free" (the Delphi comment says so too).
        return BioMass[x1, y1].free
    if LookType == 1:
        return EnvCO[x1, y1] > LookPar
    if LookType == 2:
        return EnvO[x1, y1] > LookPar
    if LookType == 3:
        return EnvBI[x1, y1] > LookPar
    if LookType == 4:
        return EnvCO[x1, y1] < LookPar
    if LookType == 5:
        return EnvO[x1, y1] < LookPar
    if LookType == 6:
        return EnvBI[x1, y1] < LookPar
    return False


# --- sensors (Delphi: LifeThreads.pas:1288-1495) -----------------------------------
# The value of sensor gene `code` (DNA 21..24, constants.SENS_*). 86 (Has given birth) is
# False here and set to true by the reproduction, for the rest of the cell's turn.
# Iteration calls the function of the code's group. A jitted call that gets arrays updates
# their reference counts atomically on entry and on every return (~70 ns for the 4 arrays),
# so only the sensors that look at the neighbours get them (2026-10-01: the life phase -25 %).

@njit(**_JIT)
def _move_price(P, Bio):
    """What a move of the cell costs before the discounts: BIOMoveEn, and BIOMoveEnForMass
    more per 1 Mass (user decision, 2026-10-16; before, the same for all)."""
    return np.int64(P.BIOMoveEn) + max(np.int64(Bio.Mass), 0) * np.int64(P.BIOMoveEnForMass)


@njit(**_JIT)
def _sensor_inner(code, Bio, P, NoFood, Shock, DAge, isAttacked, Mature, MsgRcvd, Memory):
    """Sensors 1..100: the cell itself."""
    if code == 1:
        return NoFood
    if code == 2:
        return not NoFood
    if code == 3:
        return Shock == 0
    if 4 <= code <= 7:
        return Shock > code - 4
    if code == 8:
        return Bio.LifeCount > DAge
    if 9 <= code <= 11:
        return Bio.LifeCount > pas_div(DAge, code - 7)
    if 12 <= code <= 15:
        return Bio.LifeCount < code - 10
    if 16 <= code <= 26:
        return Bio.Energy < (code - 16) * 10
    if 27 <= code <= 37:
        return Bio.Energy > (code - 27) * 10
    # the price of the cell's own move (2026-10-16; was BIOMoveEn, the same for all)
    if 38 <= code <= 41:
        return Bio.Energy > _move_price(P, Bio) * (code - 37)
    if code == 42:
        return Bio.Energy < _move_price(P, Bio) * 5
    if code == 43:
        return Bio.Energy > P.BIOModEnergy * 5
    if code == 44:
        return Bio.Energy < P.BIOModEnergy * 5
    if code == 45:
        return Bio.Energy > P.BIOMatureEn
    if code == 46:
        return Bio.Energy < P.BIOMatureEn
    if code == 47:
        return Bio.Energy < pas_div(P.BIOMatureEn, 2)
    if code == 48:
        return Bio.Energy > P.BIOBirthEnergy
    if code == 49:
        return Bio.Energy > P.BIOBirthEnergy * 2
    if code == 50:
        return Bio.Energy < P.BIOBirthEnergy
    if 51 <= code <= 53:
        return Bio.Energy < pas_div(P.BIOBirthEnergy, code - 49)
    if code == 54:
        return Bio.Energy > P.BIOVirusEnergyDec
    if code == 55:
        return Bio.Energy < P.BIOVirusEnergyDec
    if code == 56:
        return BIO_LifeIsLow(Bio)
    if code == 57:
        return not BIO_LifeIsLow(Bio)
    if 58 <= code <= 62:
        return Bio.Life > (code - 58) * 2 + 1
    if 63 <= code <= 66:
        return Bio.Life < (code - 63) * 2 + 3
    if code == 67:
        return isAttacked
    if code == 68:
        return not isAttacked
    if code == 69:
        return Mature
    if code == 70:
        return not Mature
    if code == 71:
        return MsgRcvd == 0
    if code == 72:
        return MsgRcvd > 0
    if 73 <= code <= 76:
        return MsgRcvd > (code - 72) * 3
    if 77 <= code <= 80:
        return MsgRcvd < (code - 76) * 3
    if code == 81:
        # wanted to move, but the place was taken; until 2026-10-01 a cell that did not try
        # counted too (user decision)
        return 0 < Bio.NextMovie < 5
    if code == 82:
        return Bio.NextMovie > 5
    if code == 83:
        return Bio.NextMovie == 0
    if code == 84:
        return Memory
    if code == 85:
        return not Memory
    # 86: set after reproduction (isBirth)
    if code == 87:
        return Bio.Mass > 5
    if code == 88:
        return Bio.Mass > 10
    if code == 89:
        return Bio.Mass < 5
    if code == 90:
        return Bio.Mass < 10
    if 91 <= code <= 100:
        return pas_random(code - 89) == 0
    return False


@njit(**_JIT)
def _sensor_env(code, co, o, bi, ESun, ETemp):
    """Sensors 101..168: the substances (co, o, bi), light and temperature of the cell's place."""
    # 101..148 substance thresholds: CO, O, BIOD, 16 each (>5..>40, <5..<40)
    if code <= 148:
        block = (code - 101) // 16
        k = (code - 101) % 16
        if block == 0:
            v = co
        elif block == 1:
            v = o
        else:
            v = bi
        if k < 8:
            return v > (k + 1) * 5
        return v < (k - 7) * 5
    if code == 149:
        return o < co
    if code == 150:
        return o < bi
    if code == 151:
        return co < o
    if code == 152:
        return co < bi
    if code == 153:
        return bi < co
    if code == 154:
        return bi < o
    if 155 <= code <= 158:
        return ESun > 10 - (code - 155) * 2
    if 159 <= code <= 162:
        return ESun < 10 - (code - 159) * 2
    if code == 163:
        return ETemp > 25
    if code == 164:
        return ETemp > 15
    if code == 165:
        return ETemp > 10
    if code == 166:
        return ETemp < 25
    if code == 167:
        return ETemp < 15
    if code == 168:
        return ETemp < 10
    return False


@njit(**_JIT)
def _sensor_look(code, BioMass, EnvO, EnvCO, EnvBI, x, y, likemove):
    """Sensors 169..187: the neighbouring place in the favourite direction."""
    if code == 169:
        return LookInDir(BioMass, EnvO, EnvCO, EnvBI, x, y, likemove, 0, 0)
    if 170 <= code <= 187:
        look_type = (code - 170) // 3 + 1
        look_par = ((code - 170) % 3 + 1) * 10
        return LookInDir(BioMass, EnvO, EnvCO, EnvBI, x, y, likemove, look_type, look_par)
    return False


@njit(**_JIT)
def _sensor_vision(code, Bio, BioMass, x, y):
    """Sensors 188..200: the 4 neighbours (191..203 until 2026-10-26)."""
    if code == 188:
        return BioNearCount(BioMass, x, y) > 2
    if code == 189:
        return BioNearCount(BioMass, x, y) < 2
    if code == 190:
        return BioNearCount(BioMass, x, y) == 0
    if code == 191:
        return BioNearCountRelated(BioMass, x, y, Bio.DNA[1]) > 2
    if code == 192:
        return BioNearCountRelated(BioMass, x, y, Bio.DNA[1]) < 2
    if code == 193:
        return BioNearCountRelated(BioMass, x, y, Bio.DNA[1]) == 0
    if code == 194:
        return BioCollectModuleCount(BioMass, x, y) < 2
    if code == 195:
        return BioCollectModuleCount(BioMass, x, y) > 2
    if code == 196:
        return BioCollectModuleCount(BioMass, x, y) == 0
    if code == 197:
        return BioPredatorCount(BioMass, x, y) == 0
    if code == 198:
        return BioPredatorCount(BioMass, x, y) == 1
    if code == 199:
        return BioPredatorCount(BioMass, x, y) < 2
    if code == 200:
        return BioPredatorCount(BioMass, x, y) > 2
    return False


@njit(**_JIT)
def _condition(code, Sensor, Memory, MsgRcvd, dna10, dna11, NoFood, isAttacked):
    """Shared decision table of movement (DNA 17), communication (DNA 19), etc.

    Codes 0..11; callers map their 'always true' codes to 1 beforehand.
    """
    if code == 1:
        return True
    if 2 <= code <= 5:
        return Sensor[code - 1]
    if code == 6:
        return BIO_DecisionA(Sensor[1], Sensor[2], Sensor[3], Sensor[4], Memory, MsgRcvd > 0, dna10)
    if code == 7:
        return BIO_DecisionB(Sensor[1], Sensor[2], Sensor[3], Sensor[4], Memory, MsgRcvd > 0, dna11)
    if code == 8:
        return NoFood
    if code == 9:
        return isAttacked
    if code == 10:
        return Memory
    if code == 11:
        return MsgRcvd > 0
    return False


@njit(**_JIT)
def _emergency_condition(k, Sensor, Memory, MsgRcvd, dna10, dna11):
    """Condition of the emergency module (DNA 12) by its place k in a group of three:
    0 Sensor 3, 1 Decision 1, 2 Decision 2. Evaluated only when the module needs it."""
    if k == 0:
        return Sensor[3]
    if k == 1:
        return BIO_DecisionA(Sensor[1], Sensor[2], Sensor[3], Sensor[4], Memory, MsgRcvd > 0, dna10)
    return BIO_DecisionB(Sensor[1], Sensor[2], Sensor[3], Sensor[4], Memory, MsgRcvd > 0, dna11)


LIKE_AS_OTHER = 15     # a half of gene 7 that takes the other half's direction


@njit(**_JIT)
def _like_one(v):
    """A favourite direction (1..4) from a half of gene 7 (0..14). Delphi's values 0..14
    (LifeThreads.pas:356); its 15..26, one direction twice as likely, are gone."""
    if v == 0:
        return pas_random(4) + 1
    if v <= 4:
        return np.int64(v)
    if v == 5:
        return MISC_GetRandomFromTwo(1, 2)
    if v == 6:
        return MISC_GetRandomFromTwo(1, 3)
    if v == 7:
        return MISC_GetRandomFromTwo(1, 4)
    if v == 8:
        return MISC_GetRandomFromTwo(2, 3)
    if v == 9:
        return MISC_GetRandomFromTwo(2, 4)
    if v == 10:
        return MISC_GetRandomFromTwo(3, 4)
    if v == 11:
        return MISC_GetRandomFromThree(1, 2, 3)
    if v == 12:
        return MISC_GetRandomFromThree(1, 2, 4)
    if v == 13:
        return MISC_GetRandomFromThree(1, 3, 4)
    return MISC_GetRandomFromThree(2, 3, 4)  # 14


@njit(**_JIT)
def _likepos(dna7):
    """The two favourite directions of gene 7 (user decision, 2026-10-16; before, one for
    all): (where the cell goes, from the high half: moves, its children, the Look sensors;
    whom it picks, from the low half: whom it eats, attacks, bites or infects, and its
    partner). LIKE_AS_OTHER in a half: the same direction as the other half, the same draw;
    in both: random."""
    hi = dna7 >> 4
    lo = dna7 & 0x0F
    if hi == LIKE_AS_OTHER and lo == LIKE_AS_OTHER:
        d = pas_random(4) + 1
        return d, d
    if hi == LIKE_AS_OTHER:
        d = _like_one(lo)
        return d, d
    if lo == LIKE_AS_OTHER:
        d = _like_one(hi)
        return d, d
    return _like_one(hi), _like_one(lo)


@njit(**_JIT)
def _food_type_on(P, food):
    return FoodTypeOn(P, food)


@njit(**_JIT)
def _mutation_rate(P, Bio):
    # `mut` is a byte in Delphi.
    mut = u8(P.EnvCurRad)
    if DNA_HaveAlltimeModule(Bio, 51):
        mut = u8(P.EnvCurRad - 5)
        if mut < 5:
            mut = 5
    if DNA_HaveAlltimeModule(Bio, 52):
        mut = u8(P.EnvCurRad + 5)
    if DNA_HaveAlltimeModule(Bio, 53):
        mut = u8(P.EnvCurRad + 10)
    return mut


@njit(**_JIT)
def _mutate(P, child):
    """One random gene of 2..24 gets a random value. Returns True if applied.
    Gene 1 (the family) is left out: the caller recomputes it from genes 3, 4, 14 and 15
    right after, so its mutation was lost while EvoTree still grew (user decision,
    2026-10-01; Delphi drew 1..24)."""
    tmp = pas_random(DNAMax - 1) + 2
    tmp2 = pas_random(DNAVar[tmp] + 1)
    if tmp != 2 or FoodTypeOn(P, tmp2):
        child.DNA[tmp] = tmp2
        return True
    return False


# --- what one cell does to another (user decision, 2026-10-01) -------------------------
# The limits a cell's own turn ends with (Health and Energy caps, death) apply to its
# neighbour at once. Before, a neighbour that had had its turn kept the change until its
# next turn, in the next iteration: it lived on with no Health, or over its Energy cap.

@njit(**_JIT)
def _wound(EnvO, EnvCO, EnvBI, V, x, y, d):
    """Another cell takes d Health from the cell V at (x, y); V dies when it runs out."""
    V.Life = V.Life - d
    if V.Life <= 0:
        FLAGS_SetAttack(V, True)  # marks the kill (World cruelty counts it)
        BIO_EraseCellMassToEnv(EnvO, EnvCO, EnvBI, V.Mass, x, y)
        BIO_EraseCell(V)
        V.Actions = 55


@njit(**_JIT)
def _give_energy(P, V, e):
    """Another cell gives the cell V e Energy, up to V's storage limit."""
    en = np.int64(V.Energy) + e
    cap = np.int64(V.Mass) * P.BIOStoreEn
    V.Energy = cap if en > cap else en


# Eaters get a share of the victim's Energy, not Energy per Mass eaten: the % by their
# metabolism gene (DNA 3: x0.5, x0.75, x1, x1.5, x2, x2.5); module 9 of a parasite or
# small predator +30 %, up to 100 % (user decision, 2026-10-15; the shares 2026-10-16,
# first 20..100, 40 % per x1)
EAT_SHARE = np.array([40, 50, 60, 70, 85, 100], dtype=np.int64)
EAT_SHARE_9 = 30

# Energy for 1 Mass a cell eats of itself: adult module 25 and emergency gene 12 = 1..3,
# module 65 (+ ModEnergy for the modules). Fixed at what the removed BIOEX 25 gave
# (div 3, div 2) (user decision, 2026-10-16)
OWN_MASS_ENERGY = 8
OWN_MASS_ENERGY_65 = 12


@njit(**_JIT)
def _eaten_energy(energy, d3, extra):
    """Energy an eater with metabolism gene d3 gets from `energy` of its victim: its share,
    plus `extra` %, up to all of it."""
    share = EAT_SHARE[d3] + extra
    if share > 100:
        share = 100
    if energy <= 0:
        return np.int64(0)
    return pas_div(np.int64(energy) * share, 100)


@njit(**_JIT)
def _bitten_energy(V, d):
    """The Energy in d Mass of the cell V (its Energy per Mass): it goes with the Mass."""
    if V.Energy <= 0 or V.Mass <= 0:
        return np.int64(0)
    return pas_div(np.int64(V.Energy) * d, V.Mass)


@njit(**_JIT)
def _lose_mass(P, V, d):
    """Another cell takes d Mass from the cell V: its Health and Energy limits shrink too."""
    V.Mass = V.Mass - d
    if V.Life > V.Mass:
        V.Life = V.Mass
    cap = np.int64(V.Mass) * P.BIOStoreEn
    if V.Energy > cap:
        V.Energy = cap


# --- Iteration (Delphi: LifeThreads.pas:80-2208) -------------------------------------

@njit(**_JIT)
def IterationReset(BioMass, x1, y1, x2, y2):
    """Start of LifeThread.Iteration: clear isNew and Actions in the quadrant.

    Split out so that all quadrants reset before any is processed, as the four Delphi
    threads do in practice.
    """
    for i in range(x1, x2 + 1):
        for j in range(y1, y2 + 1):
            FLAGS_SetIsNew(BioMass[i, j], False)
            BioMass[i, j].Actions = 0


@njit(**_JIT)
def Iteration(BioMass, EnvO, EnvCO, EnvBI, envp, x1, y1, x2, y2, turn, napr, q):
    """One life step of every cell in the quadrant. Returns the quadrant's cell count."""
    P = envp[0]
    CurBio = 0

    DefBioAct = u8(pas_round(P.BioDef / 2.5))
    AdultEnMod = P.BIOModEnergy * 4 + 25

    if P.BioMut == 0:
        P.EnvCurRad = 0

    buf = np.zeros(1, BioMass.dtype)  # Pascal local `Bio` (a copy of the cell)
    Sensor = np.zeros(5, np.bool_)

    for ii in range(x1, x2 + 1):
        for zz in range(y1, y2 + 1):
            i = ii if turn < 3 else x2 - ii + x1
            z = zz if (turn == 2 or turn == 4) else y2 - zz + y1

            if BioMass[i, z].free or FLAGS_GetIsNew(BioMass[i, z]):
                continue

            buf[0] = BioMass[i, z]
            Bio = buf[0]

            dead = False
            Memory = FLAGS_GetMemory(Bio)
            isBirth = False
            x = i
            y = z

            ESun = P.EnvSun[y]
            ETemp = P.EnvTemp[y]
            Mature = FLAGS_GetMature(Bio)

            # --- DNA decoding ---
            Enrgy = 0
            Enrgy -= BIO_MassUpkeep(Bio, Mature)  # 54..58 and child 14: not Delphi

            # lifetime
            DAge = np.int64(P.ConstDNAAge[Bio.DNA[3]])
            Mbz = P.ConstDNAMbz[Bio.DNA[3]]
            tmp4 = DNA_HaveAlltimeModuleLong(Bio, 1, 20)
            if tmp4 > 0:
                # 2 lifetime per 1 Energy (user decision, 2026-09-30); Delphi: 1 per 2 Energy
                DAge += tmp4 * 2
                Enrgy -= tmp4

            # temperature
            Enrgy -= P.ConstDNATemp[Bio.DNA[5]]
            MinTemp = np.int64(Bio.DNA[5])
            if DNA_HaveAdultModule(Bio, 10):
                MinTemp -= 10
            if DNA_HaveAdultModule(Bio, 17):
                MinTemp -= 5
            d3 = Bio.DNA[3]  # 0: -6, 5: +4 (user decision, 2026-10-01; was -5, +3)
            if d3 == 0:
                MinTemp -= 6
            elif d3 == 1:
                MinTemp -= 2
            elif d3 == 3:
                MinTemp += 1
            elif d3 == 4:
                MinTemp += 2
            elif d3 == 5:
                MinTemp += 4

            # health
            Bio.Life += 1
            if DNA_HaveAlltimeModule(Bio, 21):
                Bio.Life += 1
                Enrgy -= 5
            if DNA_HaveAlltimeModule(Bio, 22):
                Bio.Life += 2
                Enrgy -= 10

            # take the incoming message, clear the old ones
            MsgRcvd = MSG_GetMessageIn(Bio)
            MSG_ResetMessages(Bio)

            # chemical protection
            d6 = Bio.DNA[6]
            if d6 == 0:
                DefCO = P.BioDef
                DefO = P.BioDef
                DefBioD = P.BioDef
            elif d6 == 1:
                DefCO = u8(P.BioDef + 5)
                DefO = P.BioDef
                DefBioD = P.BioDef
                Enrgy -= 3
            elif d6 == 2:
                DefCO = P.BioDef
                DefO = u8(P.BioDef + 5)
                DefBioD = P.BioDef
                Enrgy -= 3
            elif d6 == 3:  # +3, +3 (user decision, 2026-10-05; was +2, +2)
                DefCO = u8(P.BioDef + 3)
                DefO = u8(P.BioDef + 3)
                DefBioD = P.BioDef
                Enrgy -= 3
            elif d6 == 4:
                DefCO = P.BioDef
                DefO = P.BioDef
                DefBioD = u8(P.BioDef + 3)  # user decision, 2026-10-05; was +2
                Enrgy -= 3
            elif d6 == 5:  # +2, +2, +1 (user decision, 2026-10-05; was +1, +1, +1)
                DefCO = u8(P.BioDef + 2)
                DefO = u8(P.BioDef + 2)
                DefBioD = u8(P.BioDef + 1)
                Enrgy -= 3
            elif d6 == 6:
                DefCO = 200
                DefO = P.BioDef
                DefBioD = P.BioDef
                Enrgy -= 6
            elif d6 == 7:
                DefCO = P.BioDef
                DefO = 200
                DefBioD = P.BioDef
                Enrgy -= 6
            elif d6 == 8:
                DefCO = 200
                DefO = 200
                DefBioD = P.BioDef
                Enrgy -= 12
            elif d6 == 9:
                DefCO = P.BioDef
                DefO = P.BioDef
                DefBioD = 200
                Enrgy -= 12
            else:  # 10, the largest value (DNAVar[6])
                DefCO = 200
                DefO = 200
                DefBioD = 200
                Enrgy -= 20
            if DNA_HaveAdultModule(Bio, 5):  # BIOD +2 (user decision, 2026-10-05; was +3)
                DefCO = u8(DefCO + 3)
                DefO = u8(DefO + 3)
                DefBioD = u8(DefBioD + 2)

            # birth energy
            ModNum = DNA_CountAdultModules(Bio)
            tmp4 = DNA_HaveAlltimeModuleLong(Bio, 23, 32)
            AdultPlus = DNA_HaveAlltimeModuleLong(Bio, 33, 38)
            if Memory:
                tmp4 = u8(tmp4 + DNA_HaveAlltimeModuleLong(Bio, 59, 62))
            # the discount of 33..38 needs adult modules: cells without them mature at any
            # Mass, so they would not pay its extra mature Mass
            if tmp4 == 0:
                if ModNum == 0 or AdultPlus == 0:
                    EBorn = np.int64(P.BIOBirthEnergy)
                else:
                    EBorn = P.BIOBirthEnergy - pas_div(AdultPlus * P.BIOBirthEnergy, 10)
            else:
                if ModNum == 0 or AdultPlus == 0:
                    EBorn = P.BIOBirthEnergy + tmp4 * 10
                else:
                    EBorn = P.BIOBirthEnergy + tmp4 * 10 - pas_div(AdultPlus * P.BIOBirthEnergy, 10)

            AdultMinus = DNA_HaveAlltimeModuleLong(Bio, 39, 41)
            Enrgy -= AdultMinus * 8

            if Bio.DNA[4] == 10:  # virus: all systems of the cell are disturbed
                Bio.Life -= P.BIOVirusLifeDec
                Enrgy -= P.BIOVirusEnergyDec

            # shock resistance
            ShockResist = DNA_HaveAlltimeModuleLong(Bio, 42, 45)
            if ShockResist > 0:
                if ShockResist < 4:
                    Enrgy -= 2 * ShockResist
                if ShockResist == 4:
                    Enrgy -= 8

            # where it goes and whom it picks (gene 7's halves)
            likemove, liketarget = _likepos(Bio.DNA[7])

            # movement discount: all-time 46..50 take 10..50 % off the move price (user
            # decision, 2026-10-27; was 1..5 Energy, Delphi 2..10), for 0..4 Energy per
            # iteration: 1 less than in Delphi, so 46 is free (user decision, 2026-09-27).
            # MoveDiscount: what the child modules take off besides, in Energy.
            MovePct = DNA_HaveAlltimeModuleLong(Bio, 46, 50) * 10
            MoveDiscount = 0
            if MovePct > 0:
                Enrgy -= pas_div(MovePct, 10) - 1

            isAttacked = FLAGS_GetAttack(Bio)

            if DNA_HaveAlltimeModule(Bio, 63):  # free sensors (user decision, 2026-10-06; was 8)
                Enrgy -= 4
            if DNA_HaveAlltimeModule(Bio, 64):  # cuckoo (user decision, 2026-09-29)
                Enrgy -= 2

            # --- feeding ---
            if Mbz <= 1:
                tmp = 2
            else:
                tmp = pas_trunc(Mbz * 2)  # amount of food eaten

            NoFood = True
            Shock = 0  # from here: a predator beaten off takes some
            adult11 = DNA_HaveAdultModule(Bio, 11) and Mature
            adult9 = DNA_HaveAdultModule(Bio, 9) and Mature
            # An omnivore (7..12) eats its main food, or its extra food while the Memory flag
            # is set, for the % of the Energy it keeps (user decision, 2026-10-17). The
            # others eat their food for all of it.
            food = np.int64(Bio.DNA[2])
            foodpct = np.int64(100)
            if OMNI_FIRST <= food <= OMNI_LAST:
                if Memory:
                    foodpct = OMNI_EXTRA_PCT[food - OMNI_FIRST]
                    food = OMNI_EXTRA[food - OMNI_FIRST]
                else:
                    foodpct = np.int64(OMNI_MAIN_PCT)
                    food = OMNI_MAIN[food - OMNI_FIRST]

            if food == 0:  # CO -> O, needs light
                if EnvCO[x, y] >= tmp and ESun > 0:
                    EnvCO[x, y] -= tmp
                    EnvO[x, y] += tmp - 1
                    e = pas_round(P.BIOECO * ESun * Mbz)
                    if adult11:
                        e += pas_round(P.BIOModEnergy * Mbz * 3)
                    Enrgy += pas_div(e * foodpct, 100)
                    Bio.Mass += 1
                    NoFood = False
            elif food == 1:  # O -> CO
                if EnvO[x, y] >= tmp:
                    EnvO[x, y] -= tmp
                    EnvCO[x, y] += tmp - 1
                    e = pas_round(P.BIOEO * Mbz)
                    if adult11:
                        e += pas_round(P.BIOModEnergy * Mbz * 3)
                    Enrgy += pas_div(e * foodpct, 100)
                    Bio.Mass += 1
                    NoFood = False
            elif food == 3:  # predator
                # 1 of 2 (user decision, 2026-10-15; was 1 of 3, Delphi's)
                if pas_random(2) == 0 or adult9:
                    pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                    if pos > 0:
                        ypos = GetY(y, pos)
                        xpos = GetX(x, pos)
                        V = BioMass[xpos, ypos]
                        zzz = (not FLAGS_GetIsNew(V)) and V.DNA[2] != 3  # not our own kind
                        if zzz and V.Life > 1 and DNA_IsAntiPredator(V):
                            zzz = False
                            Bio.Actions = pos
                            FLAGS_SetAttack(V, True)
                        # Prey healthier than the predator fights back: each Health point
                        # more takes 1 of 10 off its chance, 10 more and it is safe. Weak prey
                        # (Life under half its Mass) does not; a predator beaten off takes
                        # +1 Shock (user decision, 2026-10-15). Health, not Mass: a small
                        # healthy predator can eat a large old or sick cell (with Mass,
                        # predators were 3 times rarer in test worlds: the young starved).
                        if zzz and not BIO_LifeIsLow(V):
                            # its own Health counts 1 less: the +1 it healed at the start
                            # of its turn (user decision, 2026-10-15)
                            stronger = np.int64(V.Life) - (np.int64(Bio.Life) - 1)
                            if stronger > 0 and pas_random(10) < stronger:
                                zzz = False
                                Shock += 1
                                Bio.Actions = pos
                                FLAGS_SetAttack(V, True)
                        if zzz and DNA_IsPoison(V):
                            Bio.Life -= V.Mass * 2
                        if zzz:
                            # a share of its Energy (user decision, 2026-10-15; was
                            # BIOEX * Mbz per Mass, 11: ModEnergy per Mass)
                            Enrgy += _eaten_energy(V.Energy, Bio.DNA[3], 0)
                            if adult11:
                                Enrgy += P.BIOModEnergy * 2 * V.Mass
                            Bio.Mass += V.Mass
                            FLAGS_SetAttack(V, True)
                            BIO_EraseCell(V)
                            Bio.Actions = pos
                            V.Actions = 55
                            NoFood = False
            elif food == 4:  # parasite
                # it bites a little: 1 Mass at metabolism up to x1, 1 less than the
                # food amount above that (user decision, 2026-10-15; was tmp - 1)
                bite = 1 if Mbz <= 1 else tmp - 2
                pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                if pos > 0:
                    ypos = GetY(y, pos)
                    xpos = GetX(x, pos)
                    V = BioMass[xpos, ypos]
                    zzz = ((not FLAGS_GetIsNew(V)) and V.DNA[2] != 4
                           and not DNA_IsAntiPredator(V) and V.Mass >= bite)
                    if zzz and DNA_IsPoison(V):
                        Bio.Life -= 3
                    if zzz:
                        # the Energy in the bitten Mass goes with it, the parasite gets its
                        # share (9: +30 %; 11: +2 ModEnergy per Mass) (user decision,
                        # 2026-10-15; was BIOEX * Mbz a bite, 9: 4 and 11: 2 ModEnergy * Mbz)
                        bitten = _bitten_energy(V, bite)
                        V.Energy = V.Energy - bitten
                        _lose_mass(P, V, bite)
                        Bio.Mass = Bio.Mass + bite
                        Enrgy += _eaten_energy(bitten, Bio.DNA[3], EAT_SHARE_9 if adult9 else 0)
                        if adult11:
                            Enrgy += P.BIOModEnergy * 2 * bite
                        FLAGS_SetAttack(V, True)
                        NoFood = False
                        Bio.Actions = pos + 10
                        V.Actions = 54
                        if V.Mass == 0:
                            BIO_EraseCell(V)
            elif food == 2:  # BIOD -> CO
                if EnvBI[x, y] >= tmp:
                    EnvBI[x, y] -= tmp
                    EnvCO[x, y] += tmp - 1
                    e = pas_round(P.BIOEB * Mbz)
                    if adult11:
                        e += pas_round(P.BIOModEnergy * Mbz * 3)
                    Enrgy += pas_div(e * foodpct, 100)
                    Bio.Mass += 1
                    NoFood = False
            elif food == 5:  # BIOD -> O
                if EnvBI[x, y] >= tmp:
                    EnvBI[x, y] -= tmp
                    EnvO[x, y] += tmp - 1
                    e = pas_round(P.BIOEB * Mbz)
                    if adult11:
                        e += pas_round(P.BIOModEnergy * Mbz * 3)
                    Enrgy += pas_div(e * foodpct, 100)
                    Bio.Mass += 1
                    NoFood = False
            elif food == 6:  # small predator
                pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                if pos > 0:
                    ypos = GetY(y, pos)
                    xpos = GetX(x, pos)
                    V = BioMass[xpos, ypos]
                    zzz = ((not FLAGS_GetIsNew(V)) and V.DNA[2] != 6
                           and (BIO_LifeIsLow(V) or V.Mass < Bio.Mass or not FLAGS_GetMature(V))
                           and not DNA_IsAntiPredator(V))
                    if zzz and V.Life == V.Mass:
                        zzz = pas_random(3) == 0
                        Bio.Actions = pos
                        if not zzz:
                            FLAGS_SetAttack(V, True)
                    # poison 68 hurts every attacker (user decision, 2026-09-30)
                    if zzz and DNA_IsPoison(V):
                        Bio.Life -= V.Mass * 2
                    if zzz:
                        # as the predator; 9: +30 % (user decision, 2026-10-15; was 4
                        # ModEnergy per Mass)
                        Enrgy += _eaten_energy(V.Energy, Bio.DNA[3], EAT_SHARE_9 if adult9 else 0)
                        if adult11:
                            Enrgy += P.BIOModEnergy * 2 * V.Mass
                        Bio.Mass += V.Mass
                        FLAGS_SetAttack(V, True)
                        BIO_EraseCell(V)
                        Bio.Actions = pos
                        V.Actions = 55
                        NoFood = False
            elif food == 99:  # Doomsday virus
                if Bio.LifeCount < 200 and Bio.EvoTree < DOOMSDAY_EVO_MAX and Bio.DNA[4] == 10:
                    Enrgy += 200
                    Bio.Life = Bio.Mass
                    DAge += 100
                    Mature = True
                    NoFood = False
            FoodAct = Bio.Actions  # the food's attack, if any (see after the adult modules)

            # --- child module ---
            Hibernate = False
            if (not Mature) and Bio.DNA[13] > 0:
                c13 = Bio.DNA[13]
                # 1, 2: 1 Energy per 1 Mass, so small children pay little. Not in Delphi,
                # which took a flat 10 (user decision, 2026-09-27).
                if c13 == 1:    # protection from predators
                    Enrgy -= Bio.Mass
                elif c13 == 2:  # protection from viruses
                    Enrgy -= Bio.Mass
                elif c13 == 3:  # 3, 4: +8 (user decision, 2026-10-05; was +5)
                    DefCO = u8(DefCO + 8)
                    Enrgy -= 2
                elif c13 == 4:
                    DefO = u8(DefO + 8)
                    Enrgy -= 2
                elif c13 == 5:
                    DefBioD = u8(DefBioD + 5)
                    Enrgy -= 3
                elif c13 == 6:  # BIOD +5 (user decision, 2026-10-05; was +10)
                    DefCO = u8(DefCO + 10)
                    DefO = u8(DefO + 10)
                    DefBioD = u8(DefBioD + 5)
                    Enrgy -= 8
                elif c13 == 7:
                    Shock -= 3
                    Enrgy -= 4
                elif c13 == 8:
                    Shock -= 6
                    Enrgy -= 6
                elif c13 == 9:
                    # the Energy it has, not only this iteration's income (user decision,
                    # 2026-10-01; Delphi compared Enrgy, the income so far)
                    if BIO_LifeIsLow(Bio) and Bio.Energy + Enrgy > 20:
                        Bio.Life = Bio.Mass
                        Enrgy -= 20
                elif c13 == 10:
                    if BIO_LifeIsLow(Bio):
                        Bio.Life += 1
                        Enrgy -= 5
                # 11..13 add to the discount of all-time 46..50, as 16 does (user decision,
                # 2026-10-01; Delphi replaced it)
                elif c13 == 11:
                    MoveDiscount += 5
                    Enrgy -= 1
                elif c13 == 12:
                    MoveDiscount += 10
                    Enrgy -= 2
                elif c13 == 13:  # BIOD +3 (user decision, 2026-10-05; was +5)
                    DefCO = u8(DefCO + 5)
                    DefO = u8(DefO + 5)
                    DefBioD = u8(DefBioD + 3)
                    MoveDiscount += 3
                    Shock -= 2
                    Enrgy -= 10
                # 14: free mass maintenance (BIO_MassUpkeep). Not in Delphi, whose child
                # modules end at 13 (user decision, 2026-09-28).
                # 15, 16: the family around helps the young (user decision, 2026-09-29).
                elif c13 == 15:  # collective defence: -2 Shock per kin neighbour
                    pos = BioNearCountRelated(BioMass, x, y, Bio.DNA[1])
                    Shock -= pos * 2
                elif c13 == 16:  # collective move: the move costs 3 less per kin neighbour
                    pos = BioNearCountRelated(BioMass, x, y, Bio.DNA[1])
                    MoveDiscount = MoveDiscount + pos * 3
                # 17: hibernation (user decision, 2026-09-30). With no food it survives with
                # 1 Health for 5 Energy, but only until old age: LifeCount (before this
                # iteration's +1) below DAge, so it does not live forever
                elif c13 == 17:
                    if NoFood and Bio.LifeCount < DAge:
                        Hibernate = True
                        Enrgy -= 5
                # 18, 19: small cells with no food move far cheaper, to look for it; free
                # (user decision, 2026-10-06). 30 is the default BIOMoveEn: a free move
                elif c13 == 18:
                    if NoFood and Bio.Mass < 3:
                        MoveDiscount += 30
                elif c13 == 19:
                    if NoFood and Bio.Mass < 5:
                        MoveDiscount += 20

            # --- adult modules ---
            if Mature and ModNum > 0:
                # Delphi bug #4 (fixed): run the modules actually present in genes 14 and 15
                # (Delphi ran gene 14 for j=1 and gene 15 for j=2 of ModNum).
                for j in range(14, 16):
                    modn = Bio.DNA[j]
                    if modn == 0:
                        continue
                    if modn == 1:
                        if ESun > 6:
                            Enrgy += pas_round((ESun - 6) * P.BIOModEnergy)
                    elif modn == 2:
                        if ESun > 9:
                            Enrgy += pas_round((ESun - 9) * P.BIOModEnergy * 2)
                    # 3: protection from predators, parasites, poison; 4: sleep without energy
                    elif modn == 5:
                        if DefCO < 200:
                            DefCO = u8(DefCO + P.BioDef)
                        if DefO < 200:
                            DefO = u8(DefO + P.BioDef)
                        if DefBioD < 200:
                            DefBioD = u8(DefBioD + 5)  # user decision, 2026-10-05; was +BioDef
                    elif modn == 6:
                        DAge += P.BIOModEnergy + 3
                    elif modn == 7:
                        DAge += 3
                        Enrgy += P.BIOModEnergy
                    # 8: after the loop
                    # 9: predator bonus
                    elif modn == 10:  # min temperature -10 from birth (above); Shock above 15
                        if ETemp > 15:
                            Shock += pas_round(ETemp - 15)
                    # 11: extra feeding bonus
                    elif modn == 12:
                        EBorn = pas_div(3 * EBorn, 4)
                    elif modn == 13:
                        if EnvCO[x, y] > DefBioAct:
                            Enrgy += P.BIOModEnergy * 3
                    elif modn == 14:
                        if EnvO[x, y] > DefBioAct:
                            Enrgy += P.BIOModEnergy * 3
                    elif modn == 15:
                        if EnvBI[x, y] > DefBioAct:
                            Enrgy += P.BIOModEnergy * 3
                    elif modn == 16:
                        if (EnvCO[x, y] > DefBioAct - 2 and EnvO[x, y] > DefBioAct - 2
                                and EnvBI[x, y] > DefBioAct - 2):
                            Enrgy += P.BIOModEnergy * 5
                    elif modn == 17:  # cold: min temperature -5 from birth (above); Shock above 10
                        if Bio.DNA[3] < 4:
                            if ETemp > 10:
                                Shock += pas_round(ETemp - 10) * 2
                            DefCO = u8(DefCO + 10)
                            DefO = u8(DefO + 10)
                            DefBioD = u8(DefBioD + 5)  # user decision, 2026-10-05; was +10
                            DAge += 25
                    elif modn == 18:
                        if ETemp >= 30:
                            Enrgy += P.BIOModEnergy * 5
                            DAge -= 5
                    # 19, 20, 35: user decision, 2026-09-28 (see cellinfo for what Delphi did)
                    elif modn == 19:  # energy poison
                        if pas_random(2) == 0:
                            pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                            if pos > 0:
                                ypos = GetY(y, pos)
                                xpos = GetX(x, pos)
                                V = BioMass[xpos, ypos]
                                zzz = not (DNA_HaveAdultModule(V, 19))
                                if zzz:
                                    zzz = (not FLAGS_GetIsNew(V)) and not DNA_IsAntiPoison(V)
                                if zzz:
                                    V.Energy = V.Energy - P.BIOModEnergy * 4
                                    FLAGS_SetAttack(V, True)
                                    if V.Energy < 0:
                                        V.Energy = 0
                                    Bio.Actions = 40 + pos
                                    V.Actions = 53
                    elif modn == 20:  # strong poison
                        if pas_random(2) == 0:
                            pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                            if pos > 0:
                                ypos = GetY(y, pos)
                                xpos = GetX(x, pos)
                                V = BioMass[xpos, ypos]
                                zzz = not (DNA_HaveAdultModule(V, 20))
                                if zzz:
                                    zzz = (not FLAGS_GetIsNew(V)) and not DNA_IsAntiPoison(V)
                                if zzz:
                                    Shock += 3
                                    FLAGS_SetAttack(V, True)
                                    Bio.Actions = 40 + pos
                                    V.Actions = 53
                                    _wound(EnvO, EnvCO, EnvBI, V, xpos, ypos, 3)
                    elif modn == 21:
                        if EnvCO[x, y] >= DefBioAct:
                            EnvCO[x, y] -= 1
                            Bio.Mass += 1
                    elif modn == 22:
                        if EnvO[x, y] >= DefBioAct:
                            EnvO[x, y] -= 1
                            Bio.Mass += 1
                    elif modn == 23:
                        if EnvBI[x, y] >= DefBioAct:
                            EnvBI[x, y] -= 1
                            Bio.Mass += 1
                    # 24: shock protection + extra energy on shock
                    elif modn == 25:
                        # OWN_MASS_ENERGY + ModEnergy per Mass (Delphi: BIOEX div 2 + ModEnergy)
                        # (user decision, 2026-09-27)
                        if Bio.Mass > P.BIOMatureAge:
                            Bio.Mass -= 1
                            Bio.Life -= 1
                            Enrgy += OWN_MASS_ENERGY + P.BIOModEnergy
                            EnvBI[x, y] += 1
                    # 26: protection from viruses
                    elif modn == 27:
                        if Bio.Life < Bio.Mass:
                            Bio.Life = Bio.Life + 2
                    elif modn == 28:
                        if Bio.Mass > 12:
                            if Bio.Mass < 42:
                                Enrgy += Bio.Mass - 12
                            else:
                                Enrgy += 30
                    elif modn == 29:
                        if Bio.Life == Bio.Mass:
                            EBorn = pas_div(2 * EBorn, 3)
                    elif modn == 30:
                        if Bio.Life == Bio.Mass:
                            DAge += 25
                    elif modn == 31:
                        if Bio.Life == Bio.Mass:
                            Enrgy += P.BIOModEnergy * 3
                    elif modn == 32:
                        if not NoFood:
                            pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                            if pos > 0:
                                ypos = GetY(y, pos)
                                xpos = GetX(x, pos)
                                V = BioMass[xpos, ypos]
                                if DNA_IsKin(V, Bio.DNA[1]):
                                    _give_energy(P, V, P.BIOModEnergy * 5)
                                Enrgy -= P.BIOModEnergy
                    elif modn == 33:
                        pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                        if pos > 0:
                            ypos = GetY(y, pos)
                            xpos = GetX(x, pos)
                            V = BioMass[xpos, ypos]
                            if DNA_IsKin(V, Bio.DNA[1]):
                                V.Life = V.Mass
                    # 34: kills a virus on attack for 20 energy
                    elif modn == 35:  # killer
                        if (not NoFood) and Enrgy > 20 and pas_random(2) == 0:
                            pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                            if pos > 0:
                                ypos = GetY(y, pos)
                                xpos = GetX(x, pos)
                                V = BioMass[xpos, ypos]
                                if ((not FLAGS_GetIsNew(V)) and not DNA_IsKin(V, Bio.DNA[1])
                                        and not DNA_IsAntiPredator(V)):
                                    if DNA_IsPoison(V):  # (user decision, 2026-09-30)
                                        Bio.Life -= V.Mass * 2
                                    Shock += 2 + pas_div(V.Mass, 2)
                                    Enrgy -= 20
                                    Enrgy -= V.Life * 3
                                    Enrgy -= V.Mass * 3
                                    FLAGS_SetAttack(V, True)
                                    BIO_EraseCellMassToEnv(EnvO, EnvCO, EnvBI, V.Mass, xpos, ypos)
                                    BIO_EraseCell(V)
                                    Bio.Actions = 40 + pos
                                    V.Actions = 55
                    elif modn == 36:  # loner
                        pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                        if pos == 0:
                            Enrgy += P.BIOModEnergy * 10
                    elif modn == 37:  # collective energy
                        pos = BioNearCountRelated(BioMass, x, y, Bio.DNA[1])
                        if pos > 0:
                            Enrgy += P.BIOModEnergy * pos
                    elif modn == 38:
                        pos = BioNearCountRelated(BioMass, x, y, Bio.DNA[1])
                        if pos > 0:
                            Bio.Life = Bio.Life + pos
                    elif modn == 39:
                        pos = BioNearCountRelated(BioMass, x, y, Bio.DNA[1])
                        if pos > 0:
                            EBorn = EBorn - pas_div(EBorn, 10) * pos
                    elif modn == 40:  # pulls CO from a neighbour when hungry
                        if NoFood:
                            pos = pas_random(4) + 1
                            ypos = GetY(y, pos)
                            xpos = GetX(x, pos)
                            if ypos > 0:
                                tmp3 = np.float32(EnvCO[xpos, ypos] * 0.2)  # `single` in Delphi
                                EnvCO[xpos, ypos] -= tmp3
                                EnvCO[x, y] += tmp3
                    # 41: free movement
                    elif modn == 42:
                        pos = BioNearCountRelated(BioMass, x, y, Bio.DNA[1])
                        if pos == 0:
                            Enrgy -= P.BIOModEnergy
                        if pos == 1:
                            EBorn = pas_div(7 * EBorn, 10)
                        if pos == 2:
                            Enrgy += P.BIOModEnergy * 4
                        if pos == 3:
                            Bio.Life += 1
                        if pos == 4:
                            DAge += P.BIOModEnergy
                    elif modn == 43:  # long life with low metabolism
                        if Bio.DNA[3] == 0:
                            DAge += 40  # user decision, 2026-10-06; was +100
                        if Bio.DNA[3] == 1:
                            DAge += 20
                    # 44: food choice (O or CO) on maturity; 45: BIOD 1/2 choice
                    elif modn == 46:  # prion
                        if P.isViruses:
                            Bio.Life -= 3
                            Enrgy -= P.BIOVirusEnergyDec
                            if not NoFood:
                                pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                                if pos > 0:
                                    ypos = GetY(y, pos)
                                    xpos = GetX(x, pos)
                                    V = BioMass[xpos, ypos]
                                    # already a prion in either gene (Delphi looked at gene
                                    # 14 only; user decision, 2026-10-01)
                                    zzz = ((not FLAGS_GetIsNew(V)) and not DNA_IsAntiVirus(V)
                                           and not DNA_HaveAdultModule(V, 46))
                                    if zzz and DNA_CheckAdultModule(V, 66):
                                        FLAGS_SetAttack(V, True)
                                        Bio.Life = Bio.Life - 5
                                        zzz = False
                                        Bio.Actions = pos + 20
                                        _wound(EnvO, EnvCO, EnvBI, V, xpos, ypos, 1)
                                    if zzz and DNA_CheckAdultModule(V, 34) and V.Energy > 10:
                                        V.Energy = V.Energy - 10
                                        FLAGS_SetAttack(V, True)
                                        Bio.Life = Bio.Life - 5
                                        zzz = False
                                        Bio.Actions = pos + 20
                                    if zzz:
                                        V.DNA[14] = 46
                                        Enrgy -= 50
                                        FLAGS_SetAttack(V, True)
                                        FLAGS_SetIsNew(V, True)
                                        Bio.Actions = pos + 20
                                        _wound(EnvO, EnvCO, EnvBI, V, xpos, ypos, 5)
                    # 47: newborn bonus
                    elif modn == 48:  # energy vampire
                        pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                        if pos > 0:
                            ypos = GetY(y, pos)
                            xpos = GetX(x, pos)
                            V = BioMass[xpos, ypos]
                            if (not FLAGS_GetIsNew(V)) and not DNA_IsKin(V, Bio.DNA[1]):
                                if DNA_IsPoison(V):  # (user decision, 2026-09-30)
                                    Bio.Life -= 3
                                Enrgy += pas_div(V.Energy, 4)
                                V.Energy = V.Energy - pas_div(V.Energy, 3)
                                FLAGS_SetAttack(V, True)
                                Bio.Actions = 10 + pos
                                V.Actions = 54
                    elif modn == 49:  # CO -> O
                        if EnvCO[x, y] > 1 and ESun >= 2:
                            EnvCO[x, y] -= 1
                            EnvO[x, y] += 1
                    elif modn == 50:  # O -> CO
                        if EnvO[x, y] > 1:
                            EnvO[x, y] -= 1
                            EnvCO[x, y] += 1
                    elif modn == 51:  # BIOD -> CO
                        if EnvBI[x, y] > 1:
                            EnvBI[x, y] -= 1
                            EnvCO[x, y] += 1
                    elif modn == 52:  # BIOD -> O
                        if EnvBI[x, y] > 1:
                            EnvBI[x, y] -= 1
                            EnvO[x, y] += 1
                    elif modn == 53:  # CO -> BIOD
                        if EnvCO[x, y] > 1 and ESun >= 2:
                            EnvCO[x, y] -= 1
                            EnvBI[x, y] += 1
                            Enrgy -= 3
                    elif modn == 54:  # O -> BIOD
                        if EnvO[x, y] > 1:
                            EnvO[x, y] -= 1
                            EnvBI[x, y] += 1
                            Enrgy -= 3
                    elif modn == 55:  # scavenger
                        pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                        if pos > 0:
                            ypos = GetY(y, pos)
                            xpos = GetX(x, pos)
                            V = BioMass[xpos, ypos]
                            # a weak one: Health under half its Mass (user decision,
                            # 2026-10-15; was Health under 4, whatever the Mass)
                            if ((not FLAGS_GetIsNew(V)) and not DNA_IsKin(V, Bio.DNA[1])
                                    and BIO_LifeIsLow(V) and not DNA_IsAntiPredator(V)):
                                if DNA_IsPoison(V):  # (user decision, 2026-09-30)
                                    Bio.Life -= V.Mass * 2
                                # a share of its Energy (user decision, 2026-10-15;
                                # was BIOEX * 2/3 per Mass)
                                Enrgy += _eaten_energy(V.Energy, Bio.DNA[3], 0)
                                Bio.Mass += V.Mass
                                FLAGS_SetAttack(V, True)
                                BIO_EraseCell(V)
                                Bio.Actions = 10 + pos
                                V.Actions = 55
                    elif modn == 56:  # scavenger -> BIOD
                        pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                        if pos > 0:
                            ypos = GetY(y, pos)
                            xpos = GetX(x, pos)
                            V = BioMass[xpos, ypos]
                            # a weak one: Health under half its Mass (user decision,
                            # 2026-10-15; was Health under 4, whatever the Mass)
                            if ((not FLAGS_GetIsNew(V)) and not DNA_IsKin(V, Bio.DNA[1])
                                    and BIO_LifeIsLow(V) and not DNA_IsAntiPredator(V)):
                                if DNA_IsPoison(V):  # (user decision, 2026-09-30)
                                    Bio.Life -= V.Mass * 2
                                # (user decision, 2026-10-15; was BIOEX / 2 per Mass)
                                Enrgy += _eaten_energy(V.Energy, Bio.DNA[3], 0)
                                FLAGS_SetAttack(V, True)
                                BIO_EraseCellMassToEnv(EnvO, EnvCO, EnvBI, V.Mass, xpos, ypos)
                                BIO_EraseCell(V)
                                Bio.Actions = 10 + pos
                                V.Actions = 55
                    elif modn == 57:  # parasite
                        pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                        if pos > 0:
                            ypos = GetY(y, pos)
                            xpos = GetX(x, pos)
                            V = BioMass[xpos, ypos]
                            zzz = ((not FLAGS_GetIsNew(V)) and not DNA_IsKin(V, Bio.DNA[1])
                                   and not DNA_IsAntiPredator(V) and V.Mass >= 2)
                            if zzz and DNA_IsPoison(V):
                                Bio.Life -= 3
                            if zzz:
                                # as the parasite (user decision, 2026-10-15; was BIOEX * 2/3)
                                bitten = _bitten_energy(V, 1)
                                V.Energy = V.Energy - bitten
                                _lose_mass(P, V, 1)
                                Bio.Mass = Bio.Mass + 1
                                Enrgy += _eaten_energy(bitten, Bio.DNA[3], 0)
                                FLAGS_SetAttack(V, True)
                                Bio.Actions = 10 + pos
                                V.Actions = 54
                    elif modn == 58:  # hell: kills all unprotected neighbours
                        if Memory:
                            Bio.Life -= 4
                            for k in range(1, 5):
                                ypos = GetY(y, k)
                                xpos = GetX(x, k)
                                if ypos > 0:
                                    V = BioMass[xpos, ypos]
                                    if ((not V.free) and (not FLAGS_GetIsNew(V))
                                            and not DNA_IsAntiPoison(V)):
                                        FLAGS_SetAttack(V, True)
                                        BIO_EraseCellMassToEnv(EnvO, EnvCO, EnvBI, V.Mass, xpos, ypos)
                                        BIO_EraseCell(V)
                                        V.Actions = 55
                                        Bio.Life -= 1
                    # 59..62: food choice on maturity
                    elif modn == 63:  # collective: give energy (messages)
                        if MsgRcvd > 4:
                            pos = LookForNearCollectiveWithNoEnergy(BioMass, x, y, Bio.DNA[1])
                            if pos > 0:
                                ypos = GetY(y, pos)
                                xpos = GetX(x, pos)
                                _give_energy(P, BioMass[xpos, ypos], P.BIOModEnergy * 4)
                                Enrgy -= P.BIOModEnergy
                    elif modn == 64:  # collective: give energy (memory)
                        if Memory:
                            pos = LookForNearCollectiveWithNoEnergy(BioMass, x, y, Bio.DNA[1])
                            if pos > 0:
                                ypos = GetY(y, pos)
                                xpos = GetX(x, pos)
                                _give_energy(P, BioMass[xpos, ypos], P.BIOModEnergy * 4)
                                Enrgy -= P.BIOModEnergy
                    elif modn == 65:
                        if NoFood:
                            Bio.Mass -= 1
                            Bio.Life -= 1
                            Enrgy += OWN_MASS_ENERGY_65 + P.BIOModEnergy
                            EnvBI[x, y] += 1
                    # 66: kills an attacking virus for health; 67: free sensors; 68: poisonous
                    # 69..71 (user decision, 2026-09-29)
                    elif modn == 69:  # loner breed: birth for half the energy when alone
                        pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                        if pos == 0:
                            EBorn = pas_div(EBorn, 2)
                    elif modn == 70:  # collective defence: -2 Shock per kin neighbour
                        pos = BioNearCountRelated(BioMass, x, y, Bio.DNA[1])
                        Shock -= pos * 2
                    elif modn == 71:  # collective active defence: bites a stranger
                        pos2 = BioNearCountRelated(BioMass, x, y, Bio.DNA[1])
                        if pos2 > 0:
                            pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                            if pos > 0:
                                ypos = GetY(y, pos)
                                xpos = GetX(x, pos)
                                V = BioMass[xpos, ypos]
                                if ((not FLAGS_GetIsNew(V)) and not DNA_IsKin(V, Bio.DNA[1])
                                        and not DNA_IsAntiPoison(V)):
                                    Shock += 4 - pos2
                                    FLAGS_SetAttack(V, True)
                                    Bio.Actions = 40 + pos
                                    V.Actions = 53
                                    _wound(EnvO, EnvCO, EnvBI, V, xpos, ypos, pos2)
                # 8: infinite lifetime for Energy. After the loop, so it extends the lifetime
                # the other gene has changed, whichever gene holds it (user decision,
                # 2026-10-01; before, 8 in gene 14 ran before the module in gene 15)
                if DNA_HaveAdultModule(Bio, 8) and Bio.LifeCount >= DAge and not NoFood:
                    if Bio.LifeCount < 120:
                        Enrgy -= P.BIOModEnergy * 3
                    else:
                        Enrgy = Enrgy - P.BIOModEnergy * 3 - Bio.LifeCount + 120
                    DAge = Bio.LifeCount + 1
            # Actions is only drawn: an attack of an adult module does not hide the food's
            # attack in the zoom (user decision, 2026-09-29)
            if 1 <= FoodAct <= 4 or 11 <= FoodAct <= 14:
                Bio.Actions = FoodAct

            # --- mandatory expenses ---
            Bio.LifeCount += 1  # ageing
            if Bio.LifeCount > DAge:
                Bio.Life = Bio.Life - 1 - (Bio.LifeCount - DAge)
                Shock += 1
            if BIO_LifeIsLow(Bio):
                Shock += 1

            # environment
            if ETemp < MinTemp:
                Shock += pas_round(MinTemp - ETemp)
            if ETemp > 50:
                Shock += 10
            if isAttacked:
                Shock += 1
            if EnvCO[x, y] > DefCO:
                Shock += pas_round(EnvCO[x, y] - DefCO)
            if EnvO[x, y] > DefO:
                Shock += pas_round(EnvO[x, y] - DefO)
            if EnvBI[x, y] > DefBioD:
                Shock += pas_round(EnvBI[x, y] - DefBioD)

            # 42..44: -2/-4/-6 Shock (Delphi -1/-2/-3); 45: -50 % for 8 Energy (Delphi 12);
            # 24: -6 (Delphi -25) (user decision, 2026-09-27)
            if ShockResist > 0:
                if ShockResist < 4:
                    Shock -= 2 * ShockResist
                if ShockResist == 4:
                    Shock = pas_div(Shock, 2)
            if DNA_HaveAdultModule(Bio, 24) and Mature:
                Shock -= 6
            if Shock < 0:
                Shock = 0

            Bio.Energy = Bio.Energy + Enrgy
            Bio.Life = Bio.Life - Shock

            # --- sensors 2.0 ---
            Sensor[1] = False
            Sensor[2] = False
            Sensor[3] = False
            Sensor[4] = False
            FreeSensors = DNA_HaveAlltimeModule(Bio, 63) or DNA_HaveAdultModule(Bio, 67)
            for j in range(1, 5):
                code = Bio.DNA[20 + j]
                if code > 0:
                    if code <= SENS_INNER_LAST:
                        Sensor[j] = _sensor_inner(code, Bio, P, NoFood, Shock, DAge, isAttacked, Mature,
                                                  MsgRcvd, Memory)
                    elif code <= SENS_ENV_LAST:
                        Sensor[j] = _sensor_env(code, EnvCO[x, y], EnvO[x, y], EnvBI[x, y], ESun, ETemp)
                    elif code <= SENS_LOOK_LAST:
                        Sensor[j] = _sensor_look(code, BioMass, EnvO, EnvCO, EnvBI, x, y, likemove)
                    else:
                        Sensor[j] = _sensor_vision(code, Bio, BioMass, x, y)
                    if not FreeSensors:
                        if 1 <= code <= SENS_INNER_LAST:
                            Bio.Energy -= 1
                        elif SENS_INNER_LAST < code <= SENS_LOOK_LAST:
                            Bio.Energy -= 2
                        elif SENS_LOOK_LAST < code <= SENS_LAST:
                            Bio.Energy -= 3
            # the decisions: never true when all the sensors they use are disabled
            # (user decision, 2026-10-26)
            Dec1 = DEC_Effective(Bio.DNA[10], Bio.DNA[21], Bio.DNA[22], Bio.DNA[23], Bio.DNA[24])
            Dec2 = DEC_Effective(Bio.DNA[11], Bio.DNA[21], Bio.DNA[22], Bio.DNA[23], Bio.DNA[24])

            # --- reproduction 2.0 ---
            # 0-3 gemmation (0 simple, 1 sexual, 2 extra mass, 3 extra energy)
            # 4-8 fission (4 50/50, 5 60/40, 6 70/30, 7 80/20, 8 extra mass)
            # 9 gemmation or fission, 10 virus, 11 conditional gemmation, 12 conditional fission,
            # 13 gemmation if Memory, 14 fission if Memory
            if Bio.Mass > 2:
                # --- virus (reproduction 10) ---
                # A virus does not divide: it infects a living neighbour and turns it into a
                # copy of itself, giving it 1 of its own Mass. It needs Mass > 2 (above), more
                # than 10 Energy and 2 Health, and viruses allowed in the world settings. The
                # infection itself costs it no Energy. Outcomes, in order of the checks:
                #   1. the victim is protected (26 / child 2) or is a virus: nothing happens;
                #   2. the victim kills the virus (adult 66 or 34);
                #   3. a healthy victim fights it off (1 of 2);
                #   4. the victim dies at once (BIOVirusVictimDeathChance %);
                #   5. otherwise the victim becomes a virus.
                if Bio.DNA[4] == 10 and P.isViruses and Bio.Energy > 10 and Bio.Life > 1:
                    # a living neighbour that is not new in this iteration (isUsed skips new
                    # ones), the preferred direction (gene 7's low half) first; 0: nobody around
                    pos = LookForNearLife(BioMass, x, y, liketarget, napr, q)
                    if pos > 0:
                        ypos = GetY(y, pos)
                        xpos = GetX(x, pos)
                        V = BioMass[xpos, ypos]  # the victim, changed in place
                        # zzz: the infection still goes on. Off for cells protected from
                        # viruses: adult module 26 when mature, child module 2 when young.
                        zzz = (not DNA_IsAntiVirus(V)) and not FLAGS_GetIsNew(V)
                        # Adult module 66 (mature victim): the virus dies (`dead`: erased at
                        # the end of its turn, its mass to the environment), the victim pays
                        # 3 Health and may die of it too (_wound).
                        if zzz and DNA_CheckAdultModule(V, 66):
                            zzz = False
                            dead = True
                            FLAGS_SetAttack(V, True)
                            Bio.Actions = pos + 20  # 21..24: an infection towards pos (zoom)
                            V.Actions = 51          # 51, 52: infected (zoom)
                            _wound(EnvO, EnvCO, EnvBI, V, xpos, ypos, 3)
                        # Adult module 34 (mature victim with more than 20 Energy): the virus
                        # dies, the victim pays 20 Energy. With less Energy 34 does not work.
                        if zzz and DNA_CheckAdultModule(V, 34) and V.Energy > 20:
                            V.Energy = V.Energy - 20
                            FLAGS_SetAttack(V, True)
                            dead = True
                            zzz = False
                            Bio.Actions = pos + 20
                            V.Actions = 51
                        # another virus is not infected again
                        if zzz:  # and not our own kind
                            zzz = V.DNA[4] != 10
                        # A victim with full Health (Life = Mass) fights back with chance 1 of
                        # 2: the virus loses 1 Health, the victim 1 Health (and may die of it),
                        # and the attack fails. Otherwise the infection goes on, nobody hurt.
                        if zzz and V.Life == V.Mass:  # attack may fail
                            zzz = pas_random(2) == 0
                            if not zzz:
                                Bio.Life -= 1
                                FLAGS_SetAttack(V, True)
                                Bio.Actions = pos + 20
                                V.Actions = 51
                                _wound(EnvO, EnvCO, EnvBI, V, xpos, ypos, 1)

                        # Delphi bug #8 (fixed): Delphi infected the victim even when zzz was
                        # False (protected, fought off or already a virus).
                        # The victim dies at once with chance BIOVirusVictimDeathChance % (20 by
                        # default): its whole mass goes to the environment, the virus gets
                        # nothing and stays as it was. A Doomsday virus always infects
                        # (user decision, 2026-10-27).
                        if (zzz and Bio.DNA[2] != 99
                                and pas_random(100) < P.BIOVirusVictimDeathChance):
                            FLAGS_SetAttack(V, True)  # the kill mark (World cruelty)
                            BIO_EraseCellMassToEnv(EnvO, EnvCO, EnvBI, V.Mass, xpos, ypos)
                            BIO_EraseCell(V)
                            V.Actions = 55            # killed (zoom)
                        # The infection: the victim stays where it is with its own Health, age
                        # (LifeCount), Mature flag, memory and food type, and gets the virus's
                        # genes, so it is a virus from now on.
                        elif zzz:
                            isBirth = True  # sensor 86 (Has given birth) of the virus
                            Bio.Actions = pos + 20
                            V.EvoTree = Bio.EvoTree  # evolution tree
                            # the virus itself moves over
                            Bio.Mass -= 1
                            V.Mass += 1
                            # New in this iteration: if its turn is still ahead, it skips it,
                            # and the other cells (hunters, viruses, neighbours' modules) leave
                            # it alone until the next iteration. The attack flag is cleared: an
                            # infection is not a kill.
                            FLAGS_SetIsNew(V, True)
                            FLAGS_SetAttack(V, False)
                            V.Actions = 52
                            V.Energy = pas_div(V.Energy, 2)  # half its Energy is lost
                            # write own DNA except food type
                            # Genes 3..DNAMax are copied, each but with chance 1 of 400: that one
                            # keeps the victim's value, which counts as a mutation (zzz now
                            # means "the copy differs from the virus").
                            zzz = False
                            for k in range(3, DNAMax + 1):
                                if pas_random(400) == 0:
                                    zzz = True
                                else:
                                    V.DNA[k] = Bio.DNA[k]
                            # gene 2 (food) stays the victim's, except the Doomsday virus's
                            if Bio.DNA[2] == 99:
                                V.DNA[2] = 99
                            # then a mutation with chance 1 of `mut`, as at birth
                            mut = _mutation_rate(P, Bio)
                            if pas_random(mut) == 1:  # accelerated mutations
                                if _mutate(P, V):
                                    zzz = True
                            # a copy that differs is one step further on the evolution tree
                            if zzz:
                                V.EvoTree += 1
                            V.DNA[1] = BIO_SetCommonDNA(V)  # the family mark from the new genes
                            # the infection costs the new virus BIOVirusVictimLifeDec Health (3
                            # by default); if that is all it had, it dies now (_wound)
                            _wound(EnvO, EnvCO, EnvBI, V, xpos, ypos, P.BIOVirusVictimLifeDec)

                if (Bio.DNA[4] != 10 and Mature and Bio.Energy >= EBorn
                        and _food_type_on(P, Bio.DNA[2]) and not BIO_LifeIsLow(Bio)):
                    d4 = Bio.DNA[4]
                    if d4 <= 3:
                        Childs = 1
                    elif d4 <= 8:
                        Childs = 2
                    elif d4 == 9:
                        Childs = 1 if Sensor[2] else 2
                    elif d4 == 11:
                        Childs = 1 if Sensor[2] else 0
                    elif d4 == 12:
                        Childs = 2 if Sensor[2] else 0
                    elif d4 == 13:
                        Childs = 1 if Memory else 0
                    else:  # 14, the largest value (DNAVar[4]); 10 is the virus above
                        Childs = 2 if Memory else 0

                    # with the first child the parent keeps 2/3 of its Energy; half of that
                    # is the base of the children's Energy and of its own
                    BaseEnrg = pas_div(pas_div(2 * Bio.Energy, 3), 2)
                    mut = _mutation_rate(P, Bio)
                    for j in range(1, Childs + 1):
                        pos = LookForNearFree(BioMass, x, y, likemove, napr, q)
                        if pos > 0:
                            if j == 1:
                                Bio.Energy = pas_div(2 * Bio.Energy, 3)

                            xpos = GetX(x, pos)
                            ypos = GetY(y, pos)
                            C = BioMass[xpos, ypos]
                            FLAGS_SetFree(C, False)
                            FLAGS_SetAttack(C, False)
                            C.LifeCount = 0
                            FLAGS_SetIsNew(C, True)
                            FLAGS_SetMature(C, False)
                            FLAGS_SetMemory(C, False)
                            C.Actions = 0
                            C.MoveCost = 0
                            if Childs == 2:
                                C.Actions = 60 + pos

                            # initial mass
                            if Childs == 1:
                                Bio.Mass -= 1
                                Bio.Life -= 1
                                C.Life = 1
                                C.Mass = 1
                            elif Bio.Mass > 2:
                                Bio.Mass -= 2
                                Bio.Life -= 2
                                C.Life = 2
                                C.Mass = 2
                            else:
                                Bio.Mass -= 1
                                Bio.Life -= 1
                                C.Life = 1
                                C.Mass = 1

                            # 2, 8: +1 Mass to the child for 20 of its Energy, paid only with
                            # the Mass (user decision, 2026-10-01; Delphi took the 20 always)
                            ExtraMass = (d4 == 2 or d4 == 8) and Bio.Mass > 1 and BaseEnrg > 20
                            if ExtraMass:
                                Bio.Mass -= 1
                                Bio.Life -= 1
                                C.Mass += 1
                                C.Life += 1

                            C.EvoTree = Bio.EvoTree

                            # initial energy. A parent that divides dies, so only gemmation
                            # sets the parent's own.
                            if d4 == 5:
                                C.Energy = pas_div(3 * Bio.Energy, 5) if j == 1 else pas_div(2 * Bio.Energy, 5)
                            elif d4 == 6:
                                C.Energy = pas_div(7 * Bio.Energy, 10) if j == 1 else pas_div(3 * Bio.Energy, 10)
                            elif d4 == 7:
                                C.Energy = pas_div(4 * Bio.Energy, 5) if j == 1 else pas_div(1 * Bio.Energy, 5)
                            elif d4 == 3 and BaseEnrg > 20:
                                C.Energy = BaseEnrg + 15
                                Bio.Energy = BaseEnrg - 20
                            else:
                                C.Energy = BaseEnrg - 20 if ExtraMass else BaseEnrg
                                if Childs == 1:
                                    Bio.Energy = BaseEnrg

                            if Childs == 1:
                                Bio.Actions = 30 + pos
                            else:
                                Bio.Actions = 50
                                dead = True

                            if DNA_HaveAdultModule(Bio, 47):
                                C.Energy = C.Energy + P.BIOModEnergy * 5 + 10

                            # replication
                            if d4 != 1:
                                for k in range(2, DNAMax + 1):
                                    C.DNA[k] = Bio.DNA[k]
                            else:  # sexual reproduction: look for a partner
                                pos = LookForNearPartner(BioMass, x, y, liketarget)
                                if pos > 0:
                                    xpos2 = GetX(x, pos)
                                    ypos2 = GetY(y, pos)
                                    for k in range(2, DNAMax + 1):
                                        if pas_random(3) == 0:
                                            C.DNA[k] = BioMass[xpos2, ypos2].DNA[k]
                                        else:
                                            C.DNA[k] = Bio.DNA[k]
                                else:
                                    for k in range(2, DNAMax + 1):
                                        C.DNA[k] = Bio.DNA[k]
                                C.DNA[4] = 1          # keep sexual reproduction
                                C.DNA[2] = Bio.DNA[2]  # and the food type

                            # mutation
                            if pas_random(mut) == 1:
                                if _mutate(P, C):
                                    C.EvoTree += 1

                            C.DNA[1] = BIO_SetCommonDNA(C)
                            isBirth = True
                            CurBio += 1

            if isBirth:
                for j in range(1, 5):
                    if Bio.DNA[20 + j] == 86:
                        Sensor[j] = True

            # --- maturation ---
            if (not Mature) and Bio.Energy >= P.BIOMatureEn and Bio.Life > 1 and not dead:
                MatCh = False
                if ModNum == 0:
                    MatCh = True
                elif ModNum == 1:
                    MatCh = Bio.Mass >= P.BIOMatureAge - AdultMinus + AdultPlus
                elif ModNum == 2:
                    MatCh = Bio.Mass >= P.BIOMatureAge + P.BIOMatureAge - AdultMinus + AdultPlus
                if MatCh:
                    Bio.Energy = Bio.Energy - P.BIOMatureEn
                    FLAGS_SetMature(Bio, True)
                    f = Bio.DNA[2]
                    on = P.DNAFoodTypeOn
                    if DNA_HaveAdultModule(Bio, 44):  # O or CO
                        if (f == 0 or f == 1) and on[0] and on[1] and Bio.Energy > AdultEnMod:
                            Bio.DNA[2] = 0 if Sensor[4] else 1
                            Bio.Energy = Bio.Energy - AdultEnMod
                    f = Bio.DNA[2]
                    if DNA_HaveAdultModule(Bio, 45):  # BIOD -> CO or BIOD -> O
                        if (f == 2 or f == 5) and on[2] and on[5]:
                            Bio.DNA[2] = 5 if Sensor[4] else 2
                            Bio.Energy = Bio.Energy - AdultEnMod
                    f = Bio.DNA[2]
                    if DNA_HaveAdultModule(Bio, 59):  # CO or BIOD
                        if (f == 0 or f == 2) and on[0] and on[2] and Bio.Energy > AdultEnMod:
                            Bio.DNA[2] = 2 if Sensor[4] else 0
                            Bio.Energy = Bio.Energy - AdultEnMod
                    f = Bio.DNA[2]
                    if DNA_HaveAdultModule(Bio, 60):  # O or BIOD
                        if (f == 1 or f == 5) and on[1] and on[5] and Bio.Energy > AdultEnMod:
                            Bio.DNA[2] = 5 if Sensor[4] else 1
                            Bio.Energy = Bio.Energy - AdultEnMod
                    f = Bio.DNA[2]
                    if DNA_HaveAdultModule(Bio, 61):  # predator or small predator
                        if (f == 3 or f == 6) and on[3] and on[6] and Bio.Energy > AdultEnMod:
                            Bio.DNA[2] = 3 if Sensor[4] else 6
                            Bio.Energy = Bio.Energy - AdultEnMod
                    f = Bio.DNA[2]
                    if DNA_HaveAdultModule(Bio, 62):  # predator or parasite
                        if (f == 3 or f == 4) and on[3] and on[4] and Bio.Energy > AdultEnMod:
                            Bio.DNA[2] = 3 if Sensor[4] else 4
                            Bio.Energy = Bio.Energy - AdultEnMod

            # --- movement ---
            # how its last move ended: the direction, 0xF0 if made (direction 10 goes on)
            last = np.int64(Bio.NextMovie)
            Bio.NextMovie = 0
            Bio.MoveCost = 0
            # the price of a move, by its Mass, free with adult 41; a move needs 10 Energy
            # more (user decision, 2026-10-16; 41 needed BIOMoveEn + 10, discounts above
            # BIOMoveEn less than 10)
            cost = _move_price(P, Bio)
            cost = cost - pas_div(cost * MovePct, 100) - MoveDiscount
            if cost < 0 or (DNA_HaveAdultModule(Bio, 41) and Mature):
                cost = 0
            if (MISC_Left4Bits(Bio.DNA[17]) > 0 and Bio.Life > 1 and not dead
                    and Bio.Energy > cost + 10):
                c = MISC_Left4Bits(Bio.DNA[17])
                zzz = _condition(1 if c >= 12 else c, Sensor, Memory, MsgRcvd,
                                 Dec1, Dec2, NoFood, isAttacked)
                if zzz:
                    # direction choice condition
                    c = MISC_Right4Bits(Bio.DNA[17])
                    zzz = _condition(1 if c >= 12 else c, Sensor, Memory, MsgRcvd,
                                     Dec1, Dec2, NoFood, isAttacked)
                    tmp4 = MISC_Left4Bits(Bio.DNA[18]) if zzz else MISC_Right4Bits(Bio.DNA[18])
                    look = tmp4 > 10              # it looks for a free place: 3 Energy
                    if tmp4 == 0:
                        pos = likemove
                    elif tmp4 <= 4:
                        pos = tmp4
                    elif tmp4 == 5:
                        pos = pas_random(4) + 1
                    elif tmp4 == 6:
                        pos = MISC_GetRandomFromThree(1, 2, 3)
                    elif tmp4 == 7:
                        pos = MISC_GetRandomFromThree(1, 2, 4)
                    elif tmp4 == 8:
                        pos = MISC_GetRandomFromThree(1, 3, 4)
                    elif tmp4 == 9:
                        pos = MISC_GetRandomFromThree(2, 3, 4)
                    elif tmp4 == 10:
                        # on as it went, while the way is free; else a free place, the
                        # favourite one first (user decision, 2026-10-16; was a new direction
                        # every 4 iterations of life, up, down, left, right: on the spot)
                        d = last & 0x0F
                        if last >= 0xF0 and isFree(BioMass, GetX(x, d), GetY(y, d)):
                            pos = d
                        else:
                            pos = LookForNearFree(BioMass, x, y, likemove, napr, q)
                            look = True
                    elif tmp4 <= 14:
                        pos = LookForNearFree(BioMass, x, y, tmp4 - 10, napr, q)
                    else:
                        pos = LookForNearFree(BioMass, x, y, likemove, napr, q)

                    if pos > 0:
                        # paid now; if the move fails, 3/4 comes back in LifeMove: the push
                        # costs 1/4 (user decision, 2026-10-16; before, all of it). MoveDiscount
                        # is the whole discount, Delphi took it twice (2026-09-30).
                        Bio.NextMovie = pos
                        Bio.Energy = Bio.Energy - cost
                        Bio.MoveCost = cost
                        if (not FreeSensors) and look:
                            Bio.Energy = Bio.Energy - 3

            # --- communication ---
            if (Bio.DNA[19] & 0xF) > 0 and Bio.Life > 1 and Bio.Energy > 10 and not dead:
                c = MISC_Right4Bits(Bio.DNA[19])
                zzz = _condition(1 if c >= 11 else c, Sensor, Memory, MsgRcvd,
                                 Dec1, Dec2, NoFood, isAttacked)
                if zzz:
                    MSG_SetMessageOut(Bio, MISC_Left4Bits(Bio.DNA[19]))
                    Bio.Energy -= 1
                elif MsgRcvd > 1:
                    MsgRcvd -= 1
                    MSG_SetMessageOut(Bio, MsgRcvd)
                    Bio.Energy -= 1

            # --- emergency module: keep alive or die ---
            e12 = Bio.DNA[12]
            if (not dead) and e12 > 0:
                # the condition of 1..3, 4..6 and 13..15 by the place in the group: Sensor 3,
                # Decision 1, Decision 2 (as 7, 11, 12 for death)
                if 1 <= e12 <= 3:  # shed mass
                    # above twice the mature mass (user decision, 2026-10-05; was above it)
                    if (_emergency_condition(e12 - 1, Sensor, Memory, MsgRcvd, Dec1, Dec2)
                            and Bio.Mass > P.BIOMatureAge * 2):
                        Bio.Mass -= 1
                        Bio.Life -= 1
                        Bio.Energy = Bio.Energy + OWN_MASS_ENERGY
                        EnvBI[x, y] += 1
                elif 4 <= e12 <= 6:  # energy for health
                    if _emergency_condition(e12 - 4, Sensor, Memory, MsgRcvd, Dec1, Dec2):
                        Bio.Life -= 1
                        Bio.Energy = Bio.Energy + 4
                elif e12 == 7:  # death
                    if Sensor[3]:
                        dead = True
                elif e12 == 8:
                    if NoFood:
                        dead = True
                elif e12 == 9:
                    if isAttacked:
                        dead = True
                elif e12 == 10:
                    if Memory:
                        dead = True
                elif e12 <= 12:  # 11, 12
                    if _emergency_condition(e12 - 10, Sensor, Memory, MsgRcvd, Dec1, Dec2):
                        dead = True
                else:  # 13..15: full recovery, if it has the Energy for it (user decision,
                    # 2026-10-01: before, the debt was paid in Health below)
                    if (_emergency_condition(e12 - 13, Sensor, Memory, MsgRcvd, Dec1, Dec2)
                            and Bio.Mass < 30 and Bio.Energy >= 25 + Bio.Mass):
                        Bio.Life = Bio.Mass
                        Bio.Energy = Bio.Energy - (25 + Bio.Mass)

            # --- memory ---
            m16 = MISC_Right4Bits(Bio.DNA[16])
            if (not dead) and m16 > 0:
                if m16 == 1 or m16 == 10:
                    Memory = Sensor[1]
                elif m16 == 2 or m16 == 11:
                    Memory = Sensor[2]
                elif m16 == 3 or m16 == 12:
                    Memory = Sensor[3]
                elif m16 == 4 or m16 == 13:
                    Memory = Sensor[4]
                elif m16 == 5 or m16 == 14:
                    Memory = BIO_DecisionA(Sensor[1], Sensor[2], Sensor[3], Sensor[4], Memory, MsgRcvd > 0, Dec1)
                elif m16 == 6 or m16 == 15:
                    Memory = BIO_DecisionB(Sensor[1], Sensor[2], Sensor[3], Sensor[4], Memory, MsgRcvd > 0, Dec2)
                elif m16 == 7:
                    Memory = NoFood
                elif m16 == 8:
                    Memory = isAttacked
                elif m16 == 9:
                    Memory = MsgRcvd > 0

                if FLAGS_GetMemory(Bio):  # keep the stored state unless the condition fires
                    keep = MISC_Left4Bits(Bio.DNA[16])
                    store = False
                    if keep == 0:
                        store = True
                    elif keep <= 9:
                        store = pas_random(keep + 1) == 0
                    elif keep <= 13:
                        store = Sensor[keep - 9]
                    elif keep == 14:
                        store = BIO_DecisionA(Sensor[1], Sensor[2], Sensor[3], Sensor[4], Memory, MsgRcvd > 0, Dec1)
                    else:
                        # Delphi bug #13 (fixed): Delphi passed DNA[10] to the B-decision here.
                        store = BIO_DecisionB(Sensor[1], Sensor[2], Sensor[3], Sensor[4], Memory, MsgRcvd > 0, Dec2)
                    if store:
                        FLAGS_SetMemory(Bio, Memory)
                else:
                    FLAGS_SetMemory(Bio, Memory)

                Bio.Energy -= 1

            # the limits below are for the living: a dead cell is erased with them unread
            if not dead:
                # --- negative energy ---
                if Mature and Bio.Energy < 0 and Bio.Energy > -20 and DNA_HaveAdultModule(Bio, 4):
                    Bio.Energy = 0
                if Bio.Energy < 0:
                    if Bio.Energy > -100:
                        Bio.Life = Bio.Life + pas_div(Bio.Energy, 3) - 1
                    else:
                        Bio.Life = Bio.Life + pas_div(Bio.Energy, 2) - 1
                    Bio.Energy = 0

                # energy storage limit
                if Bio.Energy > Bio.Mass * P.BIOStoreEn:
                    Bio.Energy = Bio.Mass * P.BIOStoreEn

                # health limit
                if Bio.Life > Bio.Mass:
                    Bio.Life = Bio.Mass
                if Bio.DNA[2] == 99:
                    Bio.Life = Bio.Life + 3

                # fatal limits
                if Bio.Mass > 100:
                    Bio.Life = Bio.Life - 4
                if Bio.LifeCount > 500:
                    Bio.Life = Bio.Life - 4

                if Hibernate and Bio.Life < 1:  # child 17 (user decision, 2026-09-30)
                    Bio.Life = 1
                if Bio.Life <= 0:
                    dead = True

            if dead:
                BIO_EraseCellMassToEnv(EnvO, EnvCO, EnvBI, Bio.Mass, x, y)
                BIO_EraseCell(Bio)

            FLAGS_SetAttack(Bio, False)

            BioMass[i, z] = buf[0]

            if not dead:
                CurBio += 1

    return CurBio


# --- LifeMove (Delphi: LifeThreads.pas:2493-2571) ------------------------------------

@njit(**_JIT)
def _pass_message(BioMass, i, z, nx, ny, msg):
    if 1 <= ny <= EnvY:
        N = BioMass[_wrap_x(nx), ny]  # Delphi bug #12 (fixed): messages did not wrap in X
        if (not N.free) and not FLAGS_GetIsNew(N):
            if N.DNA[20] == BioMass[i, z].DNA[20]:
                MSG_SetMessageIn(N, msg)


@njit(**_JIT)
def LifeMove(BioMass, envp, x1, y1, x2, y2, turn_m):
    """Deliver outgoing messages to neighbours on the same channel and perform moves."""
    P = envp[0]
    for ii in range(x1, x2 + 1):
        for zz in range(y1, y2 + 1):
            i = ii if turn_m < 3 else x2 - ii + x1
            z = zz if (turn_m == 2 or turn_m == 4) else y2 - zz + y1

            # The high nibble of NextMovie marks a cell that has moved this turn. Moved ahead
            # of the scan, it is met again here: it has sent its message and moved already.
            # Until 2026-10-01 it sent its message a second time (user decision).
            if BioMass[i, z].free or BioMass[i, z].NextMovie >= 0xF0:
                continue

            msg = MSG_GetMessageOut(BioMass[i, z])
            # "Disable messages": sent and paid for in Iteration, not delivered (2026-10-26)
            if msg > 0 and not P.NoMessages:
                _pass_message(BioMass, i, z, i, z - 1, msg)
                _pass_message(BioMass, i, z, i, z + 1, msg)
                _pass_message(BioMass, i, z, i - 1, z, msg)
                _pass_message(BioMass, i, z, i + 1, z, msg)

            pos = np.int64(BioMass[i, z].NextMovie)
            if P.Gravity > 0 and pas_random(P.Gravity) == 0:
                pos = 2
            moved = False
            if pos > 0:
                y = GetY(z, pos)
                x = GetX(i, pos)
                if y > 0 and BioMass[x, y].free and not FLAGS_GetIsNew(BioMass[x, y]):
                    moved = True
                    BioMass[x, y] = BioMass[i, z]
                    # moved, and where to: with Gravity that is down, whatever the cell
                    # wanted (user decision, 2026-10-27: it kept the wanted direction, so
                    # the zoom and movement 10 "on as it went" took the wrong one)
                    BioMass[x, y].NextMovie = pos | 0xF0
                    # MoveCost stays what the move took, for the Move price graph, until
                    # the cell's next turn (2026-10-17)
                    S = BioMass[i, z]
                    FLAGS_SetFree(S, True)
                    FLAGS_SetMemory(S, False)
                    FLAGS_SetIsNew(S, False)
                    # nothing of the cell stays behind (2026-10-16: its attack flag did)
                    FLAGS_SetAttack(S, False)
                    S.Actions = 0
                    S.Energy = 0
                    S.Mass = 0
                    S.Life = 0
                    S.Messages = 0
                    S.NextMovie = 0
                    S.MoveCost = 0
            # a move that did not happen (the place taken, the world's edge): 3/4 of its
            # price comes back, the push costs 1/4 (user decision, 2026-10-16)
            if not moved:
                B = BioMass[i, z]
                if B.MoveCost > 0:
                    _give_energy(P, B, np.int64(B.MoveCost) - pas_div(np.int64(B.MoveCost), 4))
                    B.MoveCost = 0
