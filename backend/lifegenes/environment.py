"""World setup and environment dynamics from Unit1.pas and DiffuseThreads.pas.

FormShow defaults, RandomParams, ReCalcDNAConsts, PrepareEnv, PrepareBio, LifeGenesText,
ReCalcEnv (seasons), DiffuseChem, DiffuseLoop and FixMass. `envp` is the (1,)-shaped ENVP_DTYPE
array; jitted code works on its record view `envp[0]`.
"""
import math

import numpy as np
from numba import njit

from .constants import DNAVar, EnvX, EnvY, PIC1, PIC2, PIC3, PIC4, PIC5, PIC6, PIC7
from .helpers import (FLAGS_SetAttack, FLAGS_SetFree, FLAGS_SetIsNew, FLAGS_SetMature, FLAGS_SetMemory,
                      FoodTypeOn)
from .pascal import pas_random, pas_random_float, pas_round, pas_trunc

_JIT = dict(cache=True, nogil=True)


def set_default_params(envp):
    """World parameters set in TForm1.FormShow (used for the very first world). The world
    is harsher than Delphi's (user decisions, 2026-09-26 and 2026-09-29): Temp_Down 10
    (Delphi 20), Sun_Down 0 (6), seasons on (off) with SeasonTemp/SeasonSun 2 (1) and
    SeasonIts 2000 (1000). A new virus loses 3 Health, BIOVirusVictimLifeDec, as in Delphi
    (user decision, 2026-10-15; 2 from 2026-09-29)."""
    P = envp[0]
    P["Diff"] = 0.03
    P["StartCO"] = 30
    P["StartO"] = 30
    P["StartBIO"] = 0
    P["Temp_Up"] = 30
    P["Temp_Down"] = 10
    P["Sun_Up"] = 10
    P["Sun_Down"] = 0
    P["BioMut"] = 20
    P["BioDef"] = 35
    P["BIOECO"] = 5
    P["BIOEO"] = 35
    P["BIOEB"] = 25
    P["BIOLifeAdd"] = 0
    P["BIOStoreEn"] = 120
    P["BIOMatureAge"] = 6
    P["BIOModEnergy"] = 4
    P["isDev"] = True
    P["BIOMatureEn"] = 50
    P["isSeason"] = True
    P["SeasonTemp"] = 2
    P["SeasonSun"] = 2
    P["SeasonRad"] = 0
    P["SeasonIts"] = 2000
    P["BIOBirthEnergy"] = 250
    P["BIOMoveEn"] = 20
    P["BIOMoveEnForMass"] = 3
    P["EnvCreateType"] = 0
    P["EnvCreateMainChem"] = 0
    P["BIODevMax"] = 10
    P["DiffON"][1:4] = 1
    P["Gravity"] = 0
    P["DNAFoodTypeOn"][0:13] = 1
    P["isViruses"] = True
    P["NoMessages"] = False
    P["RestartAfter"] = 0
    P["AutoBalance"] = False
    P["AutoTarget"] = 80000
    P["isDiffusion"] = True
    P["StartRandomBio"] = True
    P["BIOVirusLifeDec"] = 2
    P["BIOVirusEnergyDec"] = 20
    P["BIOVirusVictimLifeDec"] = 3
    P["BIOVirusVictimDeathChance"] = 30
    P["BIOTempPenalty"] = 1
    P["BioDna"][:] = 0
    P["BioDna"][3] = 2
    P["BioDna"][5] = 25


@njit(**_JIT)
def _rnd_int(n):
    """Delphi `trunc(random*(n))`: uniform integer in [0, n)."""
    return pas_trunc(pas_random_float() * n)


@njit(**_JIT)
def RandomParams(envp):
    """Random world parameters for a restarted world. Delphi: Unit1.pas, TForm1.RandomParams."""
    P = envp[0]
    tmp = _rnd_int(6) + 1
    P.Diff = 0.001 if tmp == 1 else 0.01 * (tmp - 1)

    P.EnvCreateType = pas_random(5)
    P.EnvCreateMainChem = pas_random(4)

    P.StartCO = pas_random(64)
    P.StartO = pas_random(64)
    P.StartBIO = pas_random(64)

    P.Temp_Up = pas_random(15) + 20
    P.Temp_Down = pas_random(20)

    P.Sun_Up = pas_random(6) + 7
    P.Sun_Down = pas_random(8)

    P.BioMut = _rnd_int(90) + 10
    P.BioDef = _rnd_int(40) + 10

    P.BIOECO = _rnd_int(5) + 2
    P.BIOEO = _rnd_int(30) + 10
    P.BIOEB = _rnd_int(30) + 10

    P.BIOLifeAdd = _rnd_int(9)
    P.BIOStoreEn = 60 + _rnd_int(90)
    P.BIOMatureAge = 4 + _rnd_int(7)
    P.BIOModEnergy = 1 + _rnd_int(4)
    P.BIOMatureEn = 50 + _rnd_int(150)

    P.BIODevMax = _rnd_int(9) + 1
    P.BIOBirthEnergy = _rnd_int(300) + 50
    P.isDev = True
    P.BIOMoveEn = 15 + _rnd_int(15)
    P.isDiffusion = True

    if _rnd_int(4) > 0:
        P.isSeason = False
    else:
        P.isSeason = True
        P.SeasonTemp = pas_random(3) + 1
        P.SeasonSun = pas_random(3) + 1
        P.SeasonRad = pas_random(9) + 1
        tmp = pas_random(6)
        if tmp == 0:
            P.SeasonIts = 100
        elif tmp == 1:
            P.SeasonIts = 200
        elif tmp == 2:
            P.SeasonIts = 300
        elif tmp == 3:
            P.SeasonIts = 400
        elif tmp == 4:
            P.SeasonIts = 500
        else:
            P.SeasonIts = 1000

    P.Flow = _rnd_int(4) == 0
    P.isViruses = not (_rnd_int(4) == 0)
    P.NoMessages = False  # random worlds keep messages (user decision, 2026-10-26)

    P.Gravity = 30 if pas_random(5) == 0 else 0

    predators = 0 if pas_random(5) == 0 else 1
    P.DNAFoodTypeOn[3] = predators
    P.DNAFoodTypeOn[4] = predators
    P.DNAFoodTypeOn[6] = predators
    for f in range(7, 13):            # the omnivores: always (user decision, 2026-10-17)
        P.DNAFoodTypeOn[f] = 1

    P.DiffON[1] = 1
    P.DiffON[2] = 1
    P.DiffON[3] = 1
    if pas_random(10) == 0:
        P.DiffON[pas_random(3) + 1] = 0

    P.StartRandomBio = True
    # drawn last, so the draws above stay as they were (user decision, 2026-10-16)
    P.BIOMoveEnForMass = pas_random(6)


# Delphi: Unit1.pas, TForm1.ReCalcDNAConsts - energy cost of the minimum-temperature gene
# (DNA 5 = 0..25) for each "Temperature penalty" setting.
_DNA_TEMP_PENALTY = np.array([
    [12, 12, 11, 11, 10, 10, 9, 9, 8, 8, 7, 7, 6, 6, 5, 5, 4, 4, 3, 3, 2, 2, 1, 1, 0, 0],
    [15, 15, 15, 15, 14, 14, 14, 13, 13, 13, 12, 12, 11, 11, 10, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
    [30, 29, 28, 27, 26, 25, 24, 23, 22, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 8, 6, 4, 2, 0],
    [42, 39, 36, 33, 30, 28, 25, 23, 20, 18, 16, 14, 12, 11, 9, 8, 6, 5, 4, 3, 2, 2, 1, 1, 0, 0],
], dtype=np.uint8)


def ReCalcDNAConsts(envp):
    """Lifetime, metabolism and temperature tables derived from the settings (the mass
    upkeep shares are constants.MASS_UPKEEP_SHARE)."""
    P = envp[0]
    for k, base in enumerate((40, 24, 16, 12, 8, 4)):
        P["ConstDNAAge"][k] = (base + int(P["BIOLifeAdd"])) & 0xFF
    P["ConstDNAMbz"][0:6] = (0.5, 0.75, 1, 1.5, 2, 2.5)
    penalty = int(P["BIOTempPenalty"])
    if penalty < len(_DNA_TEMP_PENALTY):  # Delphi leaves the table unchanged otherwise
        P["ConstDNATemp"][:] = _DNA_TEMP_PENALTY[penalty]


@njit(**_JIT)
def ReCalcEnv(envp, advance=True):
    """Light, temperature and radiation per row, with seasonal variation. `advance`: the
    season moves on by one iteration (False: only recompute the rows)."""
    P = envp[0]
    tadd = 0.0
    sadd = 0.0
    radd = 0.0
    if P.isSeason:
        if advance:
            P.SeasonCurr += 1
            if P.SeasonCurr >= P.SeasonIts:
                P.SeasonCurr = 0
                P.SeasonType = not P.SeasonType
        p = P.SeasonCurr / P.SeasonIts
        sadd = P.SeasonSun - 2 * P.SeasonSun * p
        tadd = P.SeasonTemp - 2 * P.SeasonTemp * p
        radd = P.SeasonRad - 2 * P.SeasonRad * p
        if P.SeasonType:
            sadd = -sadd
            tadd = -tadd
            radd = -radd

    for j in range(1, EnvY + 1):
        P.EnvSun[j] = P.Sun_Down + (1 - j / EnvY) * (P.Sun_Up - P.Sun_Down) + sadd
        if P.EnvSun[j] < 0:
            P.EnvSun[j] = 0
        P.EnvTemp[j] = P.Temp_Down + (1 - j / EnvY) * (P.Temp_Up - P.Temp_Down) + tadd

    P.EnvCurRad = pas_round(P.BioMut + radd)
    if P.EnvCurRad < 5:
        P.EnvCurRad = 5


@njit(**_JIT)
def CoolDown(envp):
    """Light and temperature at the top and the bottom one lower, not below 0; the rows
    follow at once. Before Restart the world after (user decision, 2026-10-27)."""
    P = envp[0]
    if P.Sun_Up > 0:
        P.Sun_Up -= 1
    if P.Sun_Down > 0:
        P.Sun_Down -= 1
    if P.Temp_Up > 0:
        P.Temp_Up -= 1
    if P.Temp_Down > 0:
        P.Temp_Down -= 1
    ReCalcEnv(envp, False)


@njit(**_JIT)
def _diffuse_edge_cell(Env, i, j, d, f):
    """The change of an edge cell (i or j at the border): as inside, with only the
    neighbours that exist, so it loses 3 shares (2 in a corner) instead of 4."""
    e = Env[i, j]
    s = np.float32(0.0)
    k = np.float32(0.0)
    flow = np.float32(0.0)
    if i > 1:
        s += Env[i - 1, j]
        k += np.float32(1.0)
        flow += Env[i - 1, j]      # the flow brings substance from the left ...
    if i < EnvX:
        s += Env[i + 1, j]
        k += np.float32(1.0)
        flow -= e                  # ... and takes it to the right
    if j > 1:
        s += Env[i, j - 1]
        k += np.float32(1.0)
    if j < EnvY:
        s += Env[i, j + 1]
        k += np.float32(1.0)
    return d * (s - k * e) + f * flow


@njit(**_JIT)
def DiffuseChem(Env, EE, diffuse, is_flow):
    """One diffusion step of one substance; EE is a scratch array of Env's shape.

    Delphi: DiffuseThreads.pas (the version the simulation uses; Unit1.pas has an
    older unused copy). Flow pushes an extra 0.05 of the substance to the right.

    Each cell gathers its change from its neighbours in float32, the interior apart from
    the edges, so the inner loop has no branches and vectorizes (2026-09-30, ~7x faster).
    Delphi scattered each cell's shares to them in float64, rounding each share to
    float32; the result differs from it in the last digits only.
    """
    d = np.float32(diffuse)
    f = np.float32(0.05) if is_flow else np.float32(0.0)
    four = np.float32(4.0)
    for i in range(2, EnvX):
        L = Env[i - 1]
        C = Env[i]
        R = Env[i + 1]
        O = EE[i]
        for j in range(2, EnvY):
            e = C[j]
            O[j] = d * (L[j] + C[j - 1] + C[j + 1] + R[j] - four * e) + f * (L[j] - e)
    for j in range(1, EnvY + 1):
        EE[1, j] = _diffuse_edge_cell(Env, 1, j, d, f)
        EE[EnvX, j] = _diffuse_edge_cell(Env, EnvX, j, d, f)
    for i in range(2, EnvX):
        EE[i, 1] = _diffuse_edge_cell(Env, i, 1, d, f)
        EE[i, EnvY] = _diffuse_edge_cell(Env, i, EnvY, d, f)
    for i in range(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            Env[i, j] += EE[i, j]


@njit(**_JIT)
def _loop_chem(Env, diff, is_flow):
    for j in range(1, EnvY + 1):
        t1 = Env[1, j] * diff
        t2 = Env[EnvX, j] * (diff + 0.05 if is_flow else diff)
        Env[1, j] = Env[1, j] + t2 - t1
        Env[EnvX, j] = Env[EnvX, j] + t1 - t2


@njit(**_JIT)
def DiffuseLoop(envp, EnvO, EnvCO, EnvBI, is_flow):
    """Diffusion across the left/right edge, which makes the world a cylinder."""
    diff = envp[0].Diff
    _loop_chem(EnvCO, diff, is_flow)
    _loop_chem(EnvO, diff, is_flow)
    _loop_chem(EnvBI, diff, is_flow)


@njit(**_JIT)
def _fill_blocks(EnvO, EnvCO, EnvBI, P, r):
    """Add r x r blocks of random substance (Perlin-like octave / cube patterns)."""
    for i in range(0, pas_trunc(EnvX / r) + 1):
        for j in range(0, pas_trunc(EnvY / r) + 1):
            curCO = P.StartCO * pas_random_float() * (r / 32)
            curO = P.StartO * pas_random_float() * (r / 32)
            curBI = P.StartBIO * pas_random_float() * (r / 32)
            for k in range(pas_trunc(i * r) + 1, pas_trunc(i * r + r) + 1):
                for l in range(pas_trunc(j * r) + 1, pas_trunc(j * r + r) + 1):
                    if 0 < k <= EnvX and 0 < l <= EnvY:
                        EnvCO[k, l] += curCO
                        EnvO[k, l] += curO
                        EnvBI[k, l] += curBI


@njit(**_JIT)
def PrepareEnv(envp, EnvO, EnvCO, EnvBI, EE):
    """Initial substance distribution by pattern (EnvP.EnvCreateType)."""
    P = envp[0]
    t = P.EnvCreateType
    if t == 3 or t == 4 or t == 5:
        EnvCO[:, :] = 0
        EnvO[:, :] = 0
        EnvBI[:, :] = 0
    if t == 3:  # Perlin noise: octaves of blocks, each smoothed by diffusion
        r = 16.0
        while True:
            _fill_blocks(EnvO, EnvCO, EnvBI, P, r)
            for m in range(1, pas_trunc(r) + 1):
                DiffuseChem(EnvCO, EE, 0.2, False)
                DiffuseChem(EnvO, EE, 0.2, False)
                DiffuseChem(EnvBI, EE, 0.2, False)
            r = r / 2
            if r < 1:
                break
    elif t == 4:  # cubes 16
        _fill_blocks(EnvO, EnvCO, EnvBI, P, 16.0)
    elif t == 5:  # cubes 32
        _fill_blocks(EnvO, EnvCO, EnvBI, P, 32.0)
    else:
        # 0 uniform, 1 sphere, 2 islands. Type 6 (load D:\123.bmp) is not supported and
        # falls back to uniform.
        BallX = np.zeros(101, np.int64)
        BallY = np.zeros(101, np.int64)
        BallR = np.zeros(101, np.int64)
        if t == 2:
            for i in range(1, 101):
                BallX[i] = pas_random(EnvX) + 1
                BallY[i] = pas_random(EnvY) + 1
                BallR[i] = pas_random(20) + 30
        mc = P.EnvCreateMainChem
        for i in range(1, EnvX + 1):
            for j in range(1, EnvY + 1):
                curCO = float(P.StartCO)
                curO = float(P.StartO)
                curBI = float(P.StartBIO)
                if t == 1:
                    r = math.sqrt((i - EnvX / 2) ** 2 + (j - EnvY / 2) ** 2)
                    r = 1 - (2 * r) / EnvY
                    if r < 0:
                        r = 0.0
                    if mc == 1 or mc == 0:
                        curCO = r * P.StartCO
                    if mc == 2 or mc == 0:
                        curO = r * P.StartO
                    if mc == 3 or mc == 0:
                        curBI = r * P.StartBIO
                if t == 2:
                    for k in range(1, 101):
                        r = math.sqrt((i - BallX[k]) ** 2 + (j - BallY[k]) ** 2)
                        r = 1 - (2 * r) / BallR[k]
                        if r > 0:
                            if mc == 1 or mc == 0:
                                curCO += r * 30
                            if mc == 2 or mc == 0:
                                curO += r * 30
                            if mc == 3 or mc == 0:
                                curBI += r * 30
                if P.isDev:
                    dev = P.BIODevMax
                    EnvCO[i, j] = curCO + (pas_random_float() * dev * 2) - dev
                    if EnvCO[i, j] < 0:
                        EnvCO[i, j] = 0
                    EnvO[i, j] = curO + (pas_random_float() * dev * 2) - dev
                    if EnvO[i, j] < 0:
                        EnvO[i, j] = 0
                    EnvBI[i, j] = curBI + (pas_random_float() * dev * 2) - dev
                    if EnvBI[i, j] < 0:
                        EnvBI[i, j] = 0
                else:
                    EnvCO[i, j] = curCO
                    EnvO[i, j] = curO
                    EnvBI[i, j] = curBI
    ReCalcEnv(envp)


@njit(**_JIT)
def _new_cell(B, energy):
    FLAGS_SetFree(B, False)
    FLAGS_SetIsNew(B, False)
    FLAGS_SetMature(B, False)
    FLAGS_SetAttack(B, False)
    FLAGS_SetMemory(B, False)
    B.LifeCount = 0
    B.Energy = energy
    B.Mass = 1
    B.EvoTree = 1
    B.Life = 1
    B.NextMovie = 0


@njit(**_JIT)
def PrepareBio(envp, BioMass):
    """Seed about one cell in five (Delphi: seven; user decision, 2026-09-30), with random
    genes (or the DNA constructor's genes)."""
    P = envp[0]
    for i in range(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            BioMass[i, j].free = True

    for i in range(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            if pas_random(5) != 0:
                continue
            B = BioMass[i, j]
            _new_cell(B, P.BIOStoreEn)
            if not P.StartRandomBio:
                for k in range(1, 25):  # all genes; Delphi copied 1..21 only (2026-09-30)
                    B.DNA[k] = P.BioDna[k]
            else:
                B.DNA[1] = _rnd_int(DNAVar[1] + 1)
                while True:
                    B.DNA[2] = _rnd_int(DNAVar[2] + 1)
                    if FoodTypeOn(P, B.DNA[2]):
                        break
                B.DNA[3] = _rnd_int(DNAVar[3] + 1)
                B.DNA[4] = _rnd_int(DNAVar[4] + 1)
                t = pas_trunc(P.EnvTemp[j])
                B.DNA[5] = t if 0 <= t <= 24 else 25
                B.DNA[6] = _rnd_int(DNAVar[6] + 1)
                B.DNA[7] = _rnd_int(DNAVar[7] + 1)
                # 8..11 and 16..24 random too, Delphi took them from BioDna (all 0), so
                # evolution starts with modules, decisions, memory, movement, messages and
                # sensors; each sensor is empty with chance 1/2, as sensors cost Energy
                # (user decision, 2026-09-30)
                for k in range(8, 12):
                    B.DNA[k] = _rnd_int(DNAVar[k] + 1)
                B.DNA[12] = _rnd_int(DNAVar[12] + 1)
                B.DNA[13] = _rnd_int(DNAVar[13] + 1)
                B.DNA[14] = _rnd_int(DNAVar[14] + 1)
                if pas_random(3) == 0:
                    B.DNA[15] = _rnd_int(DNAVar[15] + 1)
                else:
                    B.DNA[15] = 0
                for k in range(21, 25):
                    if pas_random(3) == 0:
                        B.DNA[k] = _rnd_int(DNAVar[k] + 1)
                    else:
                        B.DNA[k] = 0
                for k in range(16, 21):
                    B.DNA[k] = _rnd_int(DNAVar[k] + 1)
    P.StartRandomBio = True


# Letters of "LifeGenes" (PIC1..7 rows): food type and DNA[18] per letter code 1..9.
_TEXT_FOOD = np.array([0, 0, 1, 2, 5, 0, 3, 4, 6, 0], dtype=np.uint8)
_TEXT_DNA18 = np.array([0, 5, 6, 7, 8, 9, 3, 3, 3, 9], dtype=np.uint8)


@njit(**_JIT)
def LifeGenesText(BioMass):
    """Write "LifeGenes" in mature cells on the first world. Delphi: TForm1.LifeGenesText."""
    x0 = 13
    y0 = 15
    for i in range(1, 44):
        for j in range(1, 8):
            if j == 1:
                curp = PIC1[i]
            elif j == 2:
                curp = PIC2[i]
            elif j == 3:
                curp = PIC3[i]
            elif j == 4:
                curp = PIC4[i]
            elif j == 5:
                curp = PIC5[i]
            elif j == 6:
                curp = PIC6[i]
            else:
                curp = PIC7[i]
            if curp > 0:
                B = BioMass[x0 + i, y0 + j]
                FLAGS_SetFree(B, False)
                FLAGS_SetIsNew(B, False)
                FLAGS_SetMature(B, True)
                FLAGS_SetAttack(B, False)
                FLAGS_SetMemory(B, False)
                B.LifeCount = 1
                B.Energy = 180
                B.Mass = 15
                B.EvoTree = 1
                B.Life = 15
                B.NextMovie = 0
                for k in range(1, 25):
                    B.DNA[k] = 0
                B.DNA[1] = 10
                B.DNA[3] = 2
                B.DNA[5] = 2
                B.DNA[6] = 3
                B.DNA[8] = 57
                B.DNA[17] = 16
                B.DNA[2] = _TEXT_FOOD[curp]
                B.DNA[18] = _TEXT_DNA18[curp]


@njit(**_JIT)
def FixMass(EnvO, EnvCO, EnvBI, popr):
    """Spread a mass correction of 5000*popr over random cells. Delphi: TForm1.FixMass."""
    for _ in range(5000):
        x = pas_random(EnvX) + 1
        y = pas_random(EnvY) + 1
        k = pas_random(3)
        if k == 0:
            if EnvCO[x, y] - popr > 0:
                EnvCO[x, y] -= popr
        elif k == 1:
            if EnvO[x, y] - popr > 0:
                EnvO[x, y] -= popr
        else:
            if EnvBI[x, y] - popr > 0:
                EnvBI[x, y] -= popr
