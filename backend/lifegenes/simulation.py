"""One world and its iteration loop body. Delphi: Unit1.pas, TForm1.WorkFlow / ResetBoard.

The Delphi threads are replaced by running the four quadrants in sequence:
  1. all quadrants clear isNew/Actions, then run Iteration (life phase, shared `turn`);
  2. LifeMove on all quadrants (shared `turn_m`);
  3. diffusion of the enabled substances, then diffusion across the X edge;
  4. seasons.
After the iteration, as in WorkFlow: every 50 iterations the substance totals are
recounted (DoStat) and checked for the "Warning! Errors!" indicator; every MaxErrorFix
iterations FixMass pulls the total mass back to its first measurement. The AutoBalancer
calls of WorkFlow are not ported (optional feature, left out by decision).

Delphi overlaps 2-4 in threads and only waits for the first diffusion thread to finish;
running them to completion in order removes those races (see docs/delphi-bugs.md).
"""
import secrets

import numpy as np
from numba import njit

from .constants import EnvX, EnvY, MaxErrorFix
from .environment import (
    DiffuseChem, DiffuseLoop, FixMass, LifeGenesText, PrepareBio, PrepareEnv, RandomParams,
    ReCalcDNAConsts, ReCalcEnv, set_default_params,
)
from .life import Iteration, IterationReset, LifeMove
from .pascal import pas_random, pas_round, seed_rng
from .state import World
from .stats import Stats

STAT_EVERY = 50  # WorkFlow: `Its mod 50 = 0` -> DoStat


def quadrants():
    """Thread regions (x1, y1, x2, y2) from TForm1.FormShow."""
    sx = int(pas_round(EnvX / 2))
    sy = int(pas_round(EnvY / 2))
    return np.array([
        [1, 1, sx, sy],
        [sx + 1, 1, EnvX, sy],
        [1, sy + 1, sx, EnvY],
        [sx + 1, sy + 1, EnvX, EnvY],
    ], dtype=np.int64)


@njit(cache=True, nogil=True)
def _iterate(BioMass, EnvO, EnvCO, EnvBI, envp, napr, quads, EE):
    P = envp[0]

    turn = pas_random(4) + 1
    for q in range(4):
        IterationReset(BioMass, quads[q, 0], quads[q, 1], quads[q, 2], quads[q, 3])
    cur_bio = 0
    for q in range(4):
        cur_bio += Iteration(BioMass, EnvO, EnvCO, EnvBI, envp,
                             quads[q, 0], quads[q, 1], quads[q, 2], quads[q, 3], turn, napr, q)

    turn_m = pas_random(4) + 1
    for q in range(4):
        LifeMove(BioMass, envp, quads[q, 0], quads[q, 1], quads[q, 2], quads[q, 3], turn_m)

    if P.isDiffusion:
        diffuse = P.Diff
        is_flow = P.Flow
        if P.DiffON[1]:
            DiffuseChem(EnvCO, EE, diffuse, is_flow)
        if P.DiffON[2]:
            DiffuseChem(EnvO, EE, diffuse, is_flow)
        if P.DiffON[3]:
            DiffuseChem(EnvBI, EE, diffuse, is_flow)
        DiffuseLoop(envp, EnvO, EnvCO, EnvBI, is_flow)

    if P.isSeason:
        ReCalcEnv(envp)

    return cur_bio


@njit(cache=True, nogil=True)
def _doomsday(BioMass):
    """5000 random picks; living cells become Doomsday viruses. Delphi: MCoPShadowButton11Click."""
    for _ in range(5000):
        x = pas_random(EnvX) + 1
        y = pas_random(EnvY) + 1
        if not BioMass[x, y].free:
            BioMass[x, y].DNA[2] = 99
            BioMass[x, y].DNA[4] = 10
            BioMass[x, y].Energy = 400
            BioMass[x, y].EvoTree = 1


class Simulation:
    """A world plus the state the Delphi main form keeps around it.

    `seed` makes runs reproducible; without it the RNG is reseeded on every reset, like
    Delphi's `Randomize` in ResetBoard. The jitted RNG is process-wide: two Simulations
    advanced alternately share one random stream.
    """

    def __init__(self, seed=None):
        self.seed = seed
        self.world = World()
        self.napr = np.ones(4, dtype=np.int64)  # LifeThread.Napr, one per quadrant
        self.quads = quadrants()
        self._ee = np.zeros_like(self.world.EnvCO)  # diffusion scratch
        self.first_start = True
        self.random_par_do = False  # the first world uses the FormShow defaults
        self.CurBio = 0
        self.stats = Stats()
        self.MassOld = 0.0              # Stat.MassOld: FixMass reference
        self.errors_warning = False     # Image14 "Warning! Errors!"
        seed_rng(seed if seed is not None else secrets.randbits(31))
        set_default_params(self.world.envp)
        self.reset_board()

    def reset_board(self):
        """New world: optional random parameters, then environment and cells."""
        w = self.world
        if self.random_par_do:
            RandomParams(w.envp)
        PrepareEnv(w.envp, w.EnvO, w.EnvCO, w.EnvBI, self._ee)
        PrepareBio(w.envp, w.BioMass)
        ReCalcDNAConsts(w.envp)
        if self.first_start:
            LifeGenesText(w.BioMass)
            self.first_start = False
        if self.seed is None:
            seed_rng(secrets.randbits(31))  # Delphi: Randomize
        w.Its = 0
        w.envp[0]["SeasonCurr"] = 0
        self.MassOld = 0.0
        self.stats.reset()
        self.CurBio = int((~w.BioMass["free"][1:, 1:]).sum())
        self.random_par_do = True

    def iterate(self, n=1):
        """Run n iterations; returns the cell count after the last one."""
        w = self.world
        for _ in range(n):
            self.CurBio = _iterate(w.BioMass, w.EnvO, w.EnvCO, w.EnvBI, w.envp,
                                   self.napr, self.quads, self._ee)
            w.Its += 1
            if w.Its % STAT_EVERY == 0:
                self._do_stat()
            if w.Its % MaxErrorFix == 0:
                self.fix_mass()
        return self.CurBio

    @property
    def AllChemCount(self):
        """Total substance + biomass: [current, previous] DoStat sample."""
        return self.stats.AllChemCount

    def _do_stat(self):
        """TForm1.DoStat plus the Image14 check from WorkFlow."""
        w = self.world
        self.stats.update(w)
        if w.Its > 1000:
            self.errors_warning = abs(self.AllChemCount[1] - self.AllChemCount[0]) > 20

    def fix_mass(self):
        """Delphi: TForm1.FixMass. The first call only records the reference mass."""
        if self.MassOld == 0:
            self.MassOld = self.AllChemCount[0]
            return
        d = self.AllChemCount[0] - self.MassOld
        if -5 < d < 5 or d > 1000:
            return
        w = self.world
        FixMass(w.EnvO, w.EnvCO, w.EnvBI, d / 5000)

    def doomsday(self):
        _doomsday(self.world.BioMass)
