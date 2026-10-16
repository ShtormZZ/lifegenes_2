"""World statistics: TForm1.DoStat, DoStatVis and the graph buffers (Unit1.pas).

DoStat runs every 50 iterations. It keeps the current and the previous sample (Delphi's
`[1]` and `[2]` array elements), adds it to the graph histories (`PERIODS`, scrolling)
and rebuilds the 21 Global Info pages. The graphs themselves are drawn by the frontend
from the numbers in `Stats.to_json()` (the first history) and `Stats.history_json(k)`.
"""
import numpy as np
from numba import njit

from .constants import EnvX, EnvY

STAT_EVERY = 50  # WorkFlow: `Its mod 50 = 0` -> DoStat

# Graph histories as (iterations per point, points): 20 000 iterations, a point per
# DoStat sample (Delphi: GraphMax = 369 points), and 100 000 and 1 000 000 iterations, each
# point the mean of the samples of its window (user decision, 2026-10-04).
PERIODS = ((STAT_EVERY, 400), (250, 400), (2500, 400))

# Counter layout of DoStatCounts (Stats record fields of Unit1.pas).
(F_CO, F_O, F_BIOD, F_BIOMASS, F_CELLS, F_EVO, F_EVO_MAX, F_BIRTH, F_DEATH, F_MATURE,
 F_PREDATORS, F_MASS, F_ENERGY, F_LIFE, F_AGE, F_AGE_DEATH, F_VIRUSES, F_ATTACKED,
 F_MOVE_CAN, F_MOVE_DO, F_DEATH_BY_ATTACK, F_SENSORS) = range(22)
F_FOOD = 22          # 7 counters: food types 0..6 (Delphi FB[1..7])
F_METAB = F_FOOD + 7  # 6 counters: metabolism (DNA 3) 0..5, x0.5 .. x2.5 (2026-10-05)
N_FIELDS = F_METAB + 6

# Graph kinds in Delphi's order (Stat.GrN 1..8 read StatGraph columns 1..8), then the web
# additions: average energy per cell, the share of adult cells, and (2026-10-04) average
# mass, energy per 1 mass, death age, births per death in the iteration, average health,
# the highest evolution tree and the cells that survived an attack.
# NaN where there is no value (death age and births per death when nobody died).
LINE_GRAPHS = ("cells", "evolution", "age", "predators", "viruses", "cruelty", "sensors", "movement",
               "energy", "adults", "mass_avg", "energy_mass", "death_age", "born_died", "health",
               "evo_max", "rescued")

# Graphs of shares, stacked: the substances (StatGraphM: CO, O, BIOD, biomass of all mass),
# the food types (StatGraphB) and (2026-10-05) the metabolism values, of the living cells.
SHARES = {"mass": 4, "food": 7, "metab": 6}


@njit(cache=True, nogil=True)
def DoStatCounts(BioMass, EnvO, EnvCO, EnvBI):
    """One pass over the world collecting every DoStat counter."""
    c = np.zeros(N_FIELDS, np.float64)
    for i in range(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            c[F_CO] += EnvCO[i, j]
            c[F_O] += EnvO[i, j]
            c[F_BIOD] += EnvBI[i, j]
            B = BioMass[i, j]
            flags = B.BioFlags
            if B.free:
                if flags & 1:  # isNew on a free cell: died during the last iteration
                    c[F_DEATH] += 1
                    c[F_AGE_DEATH] += B.LifeCount
                    if flags & 4:
                        c[F_DEATH_BY_ATTACK] += 1
                continue
            c[F_CELLS] += 1
            c[F_BIOMASS] += B.Mass
            c[F_EVO] += B.EvoTree
            c[F_MASS] += B.Mass
            c[F_ENERGY] += B.Energy
            c[F_LIFE] += B.Life
            c[F_AGE] += B.LifeCount
            if c[F_EVO_MAX] < B.EvoTree:
                c[F_EVO_MAX] = B.EvoTree
            if B.LifeCount == 0:
                c[F_BIRTH] += 1
            if flags & 2:
                c[F_MATURE] += 1
            food = B.DNA[2]
            if food == 3 or food == 4 or food == 6:
                c[F_PREDATORS] += 1
            if B.DNA[4] == 10:
                c[F_VIRUSES] += 1
            if flags & 4:
                c[F_ATTACKED] += 1
            # Delphi counts Doomsday viruses (99) with the first food type.
            c[F_FOOD + (food if food < 99 else 0)] += 1
            c[F_METAB + B.DNA[3]] += 1
            if B.NextMovie > 0:
                c[F_MOVE_DO] += 1
            if (B.DNA[17] >> 4) > 0:
                c[F_MOVE_CAN] += 1
            for k in range(21, 25):
                s = B.DNA[k]
                if 1 <= s <= 100:
                    c[F_SENSORS] += 1
                elif 101 <= s <= 190:
                    c[F_SENSORS] += 2
                elif 191 <= s <= 203:
                    c[F_SENSORS] += 3
    return c


def _ratio(a, b):
    return a / b if b else None


def _change(new, old):
    """GetDifferenceR / GetDifferenceI: relative change in percent, None if old is 0."""
    if new is None or not old:
        return None
    return (new - old) / old * 100


# Graph values are sent with this many significant digits: a graph is ~150 px high, and
# the digits past these were noise that compression could not shrink (2026-10-07).
SIG_DIGITS = 4


def _sig(v):
    """`v` rounded to SIG_DIGITS significant digits, None for NaN."""
    return None if v != v else float(f"{v:.{SIG_DIGITS}g}")


def _series(values):
    """A JSON list of graph values: rounded, None for NaN."""
    return [_sig(v) for v in values.tolist()]


class History:
    """One scrolling graph history: a point per `every` iterations, up to `capacity`.

    StatGraph (the lines) and the shares (SHARES).
    Each point is the mean of the samples since the previous one; a line's NaN samples
    are left out of the mean (NaN if all of them are)."""

    def __init__(self, every, capacity):
        self.every = every
        self.capacity = capacity
        self.lines = np.zeros((capacity, len(LINE_GRAPHS)), np.float32)
        self.shares = {name: np.zeros((capacity, k), np.float32) for name, k in SHARES.items()}
        self.n = 0
        self.its = 0       # the iteration of the last point
        self.version = 0   # bumps on every change: each new point, and a reset
        self.reset_version = 0   # `version` right after the last reset
        self._lines_sum = np.zeros(len(LINE_GRAPHS))
        self._shares_sum = {name: np.zeros(k) for name, k in SHARES.items()}
        self._lines_n = np.zeros(len(LINE_GRAPHS))  # samples with a value, per line
        self._samples = 0

    def reset(self):
        self.n = 0
        self._clear_window()
        self.version += 1
        self.reset_version = self.version

    def _clear_window(self):
        self._samples = 0
        self._lines_n[:] = 0
        self._lines_sum[:] = 0
        for s in self._shares_sum.values():
            s[:] = 0

    def add(self, its, lines, shares):
        """One DoStat sample (`shares`: {name: values} of SHARES); a point when `its`
        ends a window."""
        has = ~np.isnan(lines)
        self._lines_sum[has] += lines[has]
        self._lines_n += has
        for name, values in shares.items():
            self._shares_sum[name] += values
        self._samples += 1
        if its % self.every:
            return
        if self.n < self.capacity:
            self.n += 1
        else:  # scroll left by one point
            for a in (self.lines, *self.shares.values()):
                a[:-1] = a[1:]
        k = self.n - 1
        with np.errstate(invalid="ignore", divide="ignore"):
            self.lines[k] = np.where(self._lines_n > 0, self._lines_sum / self._lines_n, np.nan)
        for name, a in self.shares.items():
            a[k] = self._shares_sum[name] / self._samples
        self.its = its
        self._clear_window()
        self.version += 1

    def graphs(self, last=None):
        """The points as JSON lists, {graph: values}; only the `last` ones if given."""
        a = self.n - (self.n if last is None else last)
        n = self.n
        graphs = {name: _series(self.lines[a:n, k]) for k, name in enumerate(LINE_GRAPHS)}
        for name, sh in self.shares.items():
            graphs[name] = [_series(row) for row in sh[a:n]]
        return graphs

    def points_since(self, version):
        """How many points were added after `version` of this history, None if a page that
        had that version cannot just add them: a reset since, or more points than kept."""
        if version is None or not self.reset_version <= version <= self.version:
            return None
        k = self.version - version     # every change since a reset adds a point
        return k if k <= self.n else None

    def head(self):
        return {"every": self.every, "capacity": self.capacity, "its": self.its,
                "version": self.version}


class Stats:
    def __init__(self):
        self.cur = np.zeros(N_FIELDS)
        self.prev = np.zeros(N_FIELDS)
        self.AllChemCount = [0.0, 0.0]   # Stat.AllChemCount[1], [2]
        self.histories = [History(every, cap) for every, cap in PERIODS]
        self.pages = []
        self.its = 0
        self.version = 0  # bumps on every change so clients know when to refetch

    def reset(self):
        """ResetBoard: the graphs start over and the old world's pages go away."""
        for hist in self.histories:
            hist.reset()
        self.cur[:] = 0
        self.pages = []
        self.version += 1

    def update(self, world):
        """Delphi: TForm1.DoStat, then DoStatVis for the pages."""
        self.prev = self.cur
        c = self.cur = DoStatCounts(world.BioMass, world.EnvO, world.EnvCO, world.EnvBI)
        self.AllChemCount[1] = self.AllChemCount[0]
        self.AllChemCount[0] = c[F_CO] + c[F_O] + c[F_BIOD] + c[F_BIOMASS]
        self.its = int(world.Its)
        self._push_graph()
        pages = self._pages()
        if pages is not None:  # DoStatVis keeps the old text when it can't compute
            self.pages = pages
        self.version += 1

    def _push_graph(self):
        c = self.cur
        cells = c[F_CELLS]
        total = self.AllChemCount[0]
        row = np.zeros(len(LINE_GRAPHS))
        row[0] = cells
        row[5] = c[F_DEATH_BY_ATTACK] + c[F_ATTACKED]   # "world cruelty"
        row[15] = c[F_EVO_MAX]
        row[16] = c[F_ATTACKED]                          # rescued attacks
        food = np.zeros(7)
        metab = np.zeros(6)
        if cells > 0:
            row[1] = max(c[F_EVO] / cells, 0)
            row[2] = c[F_AGE] / cells
            row[3] = c[F_PREDATORS] / cells
            row[4] = c[F_VIRUSES] / cells
            row[6] = c[F_SENSORS] / cells
            row[7] = c[F_MOVE_DO] / cells
            row[8] = c[F_ENERGY] / cells
            row[9] = c[F_MATURE] / cells
            row[10] = c[F_MASS] / cells
            row[11] = c[F_ENERGY] / c[F_MASS] if c[F_MASS] > 0 else 0
            row[14] = c[F_LIFE] / cells
            food = c[F_FOOD:F_FOOD + 7] / cells
            metab = c[F_METAB:F_METAB + 6] / cells
        # the deaths of the last iteration: their mean age, and the births per death
        if c[F_DEATH] > 0:
            row[12] = c[F_AGE_DEATH] / c[F_DEATH]
            row[13] = c[F_BIRTH] / c[F_DEATH]
        else:
            row[12] = row[13] = np.nan
        mass = np.zeros(4)
        if total > 0:
            mass = np.array([c[F_CO], c[F_O], c[F_BIOD], c[F_BIOMASS]]) / total
        shares = {"mass": mass, "food": food, "metab": metab}
        for hist in self.histories:
            hist.add(self.its, row, shares)

    def _pages(self):
        """The 21 Global Info lines of TForm1.DoStatVis as {label, value, change}.

        Delphi bug #16 (fixed): Delphi divided by zero (exception) when the previous
        sample had no cells or the last iteration had no deaths; such values are None here.
        """
        c, p = self.cur, self.prev
        cells, cells_old = c[F_CELLS], p[F_CELLS]
        summ = c[F_CO] + c[F_O] + c[F_BIOD] + c[F_BIOMASS]
        summo = p[F_CO] + p[F_O] + p[F_BIOD] + p[F_BIOMASS]
        if cells == 0 or summo == 0:
            return None

        pages = []

        def add(label, value, change=None):
            pages.append({"id": len(pages) + 1, "label": label, "value": value, "change": change})

        def pct(field, label):
            va = c[field] / summ * 100
            add(label, f"{va:.2f} %", _change(va, p[field] / summo * 100))

        def avg(field, label, per=F_CELLS, fmt="{:.2f}", scale=1.0, suffix=""):
            va = _ratio(c[field], c[per])
            vb = _ratio(p[field], p[per])
            value = "n/a" if va is None else fmt.format(va * scale) + suffix
            add(label, value, _change(va, vb))

        pct(F_CO, "Content of CO")
        pct(F_O, "Content of O")
        pct(F_BIOD, "Content of biological waste")
        pct(F_BIOMASS, "Content of biomass")
        add("Died", f"{int(c[F_DEATH])} cells", _change(c[F_DEATH], p[F_DEATH]))
        add("Born", f"{int(c[F_BIRTH])} cells", _change(c[F_BIRTH], p[F_BIRTH]))
        avg(F_MATURE, "Adult cells", scale=100, suffix=" %")
        va, vb = c[F_EVO] / cells, _ratio(p[F_EVO], cells_old)
        add("Average height of evo. tree", f"{va:.0f}, max {int(c[F_EVO_MAX])}", _change(va, vb))
        # GetDifferenceIS: births relative to deaths, as a plain ratio
        balance = _ratio(c[F_BIRTH] - c[F_DEATH], c[F_DEATH])
        add("Balance Life/Death", "n/a" if balance is None else ("+" if balance > 0 else "") + f"{balance:.2f}")
        avg(F_MASS, "Average Mass")
        avg(F_ENERGY, "Average Energy")
        avg(F_ENERGY, "Average Energy per 1 Mass", per=F_MASS)
        avg(F_AGE, "Average Age")
        avg(F_AGE_DEATH, "Average Death Age", per=F_DEATH)
        avg(F_PREDATORS, "Predators", scale=100, suffix=" %")
        avg(F_VIRUSES, "Viruses", scale=100, suffix=" %")
        add("Number of rescued attacks", str(int(c[F_ATTACKED])))
        avg(F_MOVE_CAN, "Cells can move", scale=100, suffix=" %")
        avg(F_MOVE_DO, "Cells perform movement", scale=100, suffix=" %")
        avg(F_SENSORS, "Sensor usage index")
        add("All mass", f"{self.AllChemCount[0]:.2f}", _change(self.AllChemCount[0], self.AllChemCount[1]))
        return pages

    def to_json(self, since=None, graphs=True):
        """The pages and the first graph history; `periods` tells the version of each
        history, the others are fetched with `history_json` when shown.

        `since`: the version of the first history a page has. If it can, it gets only the
        points added after it, as `append` (with `since`) instead of `graphs`: one point
        (~1 KB) instead of all 400 (~100 KB) every 50 iterations (2026-10-07).
        `graphs` False: the pages only, for a page whose graphs are folded."""
        first = self.histories[0]
        js = {
            "version": self.version,
            "its": self.its,
            "capacity": first.capacity,
            "pages": [dict(pg, change=None if pg["change"] is None else round(pg["change"], 2))
                      for pg in self.pages],
            "periods": [hist.head() for hist in self.histories],
        }
        if not graphs:
            return js
        k = first.points_since(since)
        if k is None:
            js["graphs"] = first.graphs()
        else:
            js["since"] = since
            js["append"] = first.graphs(k)
        return js

    def history_json(self, k):
        hist = self.histories[k]
        return dict(hist.head(), period=k, graphs=hist.graphs())
