"""Where the time of an iteration goes: per-phase timings for the admin page (/api/perf).

The simulation (Simulation.timings) and the engine add the seconds of each phase; every
SAMPLE_ITS iterations the means per iteration become one point of the history, GraphMax
points like the Global Info graphs. The phases of an iteration add up to the engine loop's
time per iteration, so their sum is 1000 / (iterations per second). The render thread
draws the world views in parallel with the iterations: its time per drawing is a series of
its own, as is the share of the iterations it drew.

The history is the server's, not the world's: it goes on across world restarts.
"""
import threading

import numpy as np

from .constants import GraphMax

# Simulation.iterate: IterationReset, Iteration, LifeMove, diffusion and seasons, DoStat
# and FixMass. Engine: the events of the open v2 zoom windows, the world handed over to the
# render thread (frames.submit), the wait for the simulation lock, and the rest of its loop
# (listeners, commands).
SIM_PHASES = ("reset", "life", "move", "environment", "stats")
PHASES = SIM_PHASES + ("zoom", "handover", "lock", "other")
SAMPLE_ITS = 50


class Perf:
    def __init__(self):
        self._lock = threading.Lock()
        self._sum = np.zeros(len(PHASES))       # seconds of each phase since the last sample
        self._loop = 0.0                        # seconds of the loop passes with an iteration
        self._its = 0
        self._draw_s = 0.0                      # render thread: seconds and drawings
        self._draws = 0
        self.ms = np.zeros((GraphMax, len(PHASES)), np.float32)  # ms per iteration
        self.render_ms = np.zeros(GraphMax, np.float32)          # ms per drawing
        self.drawn = np.zeros(GraphMax, np.float32)              # drawings per iteration
        self.n = 0
        self.version = 0

    def add(self, phase, seconds):
        """Engine phases: `phase` is one of PHASES."""
        with self._lock:
            self._sum[PHASES.index(phase)] += seconds

    def add_draw(self, seconds):
        """The render thread drew all world views once."""
        with self._lock:
            self._draw_s += seconds
            self._draws += 1

    def iterations(self, its, sim_timings, loop_seconds):
        """A pass of the engine loop ran `its` iterations: the simulation's phase seconds
        (in SIM_PHASES order, taken and cleared by the caller) and the pass's wall time.
        Every SAMPLE_ITS iterations the means become a point of the history."""
        with self._lock:
            self._sum[:len(SIM_PHASES)] += sim_timings
            self._loop += loop_seconds
            self._its += its
            if self._its >= SAMPLE_ITS:
                self._sample()

    def _sample(self):
        its = self._its
        row = self._sum / its * 1000
        row[PHASES.index("other")] = max(self._loop / its * 1000 - row.sum(), 0.0)
        if self.n < GraphMax:
            self.n += 1
        else:  # scroll left by one point
            self.ms[:-1] = self.ms[1:]
            self.render_ms[:-1] = self.render_ms[1:]
            self.drawn[:-1] = self.drawn[1:]
        k = self.n - 1
        self.ms[k] = row
        self.render_ms[k] = self._draw_s / self._draws * 1000 if self._draws else 0.0
        self.drawn[k] = self._draws / its
        self._sum[:] = 0
        self._loop = 0.0
        self._its = 0
        self._draw_s = 0.0
        self._draws = 0
        self.version += 1

    def to_json(self, since=None):
        """The history; only {"version"} if the caller has this version already."""
        with self._lock:
            if since == self.version:
                return {"version": self.version}
            n = self.n
            return {
                "version": self.version,
                "capacity": GraphMax,
                "every": SAMPLE_ITS,
                "phases": list(PHASES),
                "ms": self.ms[:n].round(3).tolist(),
                "render_ms": self.render_ms[:n].round(3).tolist(),
                "drawn": self.drawn[:n].round(3).tolist(),
            }
