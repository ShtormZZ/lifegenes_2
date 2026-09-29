"""World statistics: TForm1.DoStat, DoStatVis and the graph buffers (Unit1.pas).

DoStat runs every 50 iterations. It keeps the current and the previous sample (Delphi's
`[1]` and `[2]` array elements), appends one point to the graph history (GraphMax points,
scrolling) and rebuilds the 21 Global Info pages. The graphs themselves are drawn by the
frontend from the numbers in `Stats.to_json()`.
"""
import numpy as np
from numba import njit

from .constants import EnvX, EnvY, GraphMax

# Counter layout of DoStatCounts (Stats record fields of Unit1.pas).
(F_CO, F_O, F_BIOD, F_BIOMASS, F_CELLS, F_EVO, F_EVO_MAX, F_BIRTH, F_DEATH, F_MATURE,
 F_PREDATORS, F_MASS, F_ENERGY, F_LIFE, F_AGE, F_AGE_DEATH, F_VIRUSES, F_ATTACKED,
 F_MOVE_CAN, F_MOVE_DO, F_DEATH_BY_ATTACK, F_SENSORS) = range(22)
F_FOOD = 22          # 7 counters: food types 0..6 (Delphi FB[1..7])
N_FIELDS = F_FOOD + 7

# Graph kinds in Delphi's order (Stat.GrN 1..8 read StatGraph columns 1..8), then the web
# additions: average energy per cell and the share of adult cells ("Energy and adults").
LINE_GRAPHS = ("cells", "evolution", "age", "predators", "viruses", "cruelty", "sensors", "movement",
               "energy", "adults")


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


class Stats:
    def __init__(self):
        self.cur = np.zeros(N_FIELDS)
        self.prev = np.zeros(N_FIELDS)
        self.AllChemCount = [0.0, 0.0]   # Stat.AllChemCount[1], [2]
        # StatGraph (8 lines), StatGraphM (substance shares), StatGraphB (food shares)
        self.graph_lines = np.zeros((GraphMax, len(LINE_GRAPHS)), np.float32)
        self.graph_mass = np.zeros((GraphMax, 4), np.float32)
        self.graph_food = np.zeros((GraphMax, 7), np.float32)
        self.GrPos = 0
        self.pages = []
        self.its = 0
        self.version = 0  # bumps on every change so clients know when to refetch

    def reset(self):
        """ResetBoard: the graph starts over and the old world's pages go away."""
        self.GrPos = 0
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
        if self.GrPos < GraphMax:
            self.GrPos += 1
        else:  # scroll left by one point
            self.graph_lines[:-1] = self.graph_lines[1:]
            self.graph_mass[:-1] = self.graph_mass[1:]
            self.graph_food[:-1] = self.graph_food[1:]
        k = self.GrPos - 1
        cells = c[F_CELLS]
        total = self.AllChemCount[0]
        row = self.graph_lines[k]
        row[:] = 0
        row[0] = cells
        row[5] = c[F_DEATH_BY_ATTACK] + c[F_ATTACKED]   # "world cruelty"
        if cells > 0:
            row[1] = max(c[F_EVO] / cells, 0)
            row[2] = c[F_AGE] / cells
            row[3] = c[F_PREDATORS] / cells
            row[4] = c[F_VIRUSES] / cells
            row[6] = c[F_SENSORS] / cells
            row[7] = c[F_MOVE_DO] / cells
            row[8] = c[F_ENERGY] / cells
            row[9] = c[F_MATURE] / cells
            self.graph_food[k] = c[F_FOOD:F_FOOD + 7] / cells
        else:
            self.graph_food[k] = 0
        if total > 0:
            self.graph_mass[k] = np.array([c[F_CO], c[F_O], c[F_BIOD], c[F_BIOMASS]]) / total
        else:
            self.graph_mass[k] = 0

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

    def to_json(self):
        n = self.GrPos
        graphs = {name: self.graph_lines[:n, k].round(4).tolist() for k, name in enumerate(LINE_GRAPHS)}
        graphs["mass"] = self.graph_mass[:n].round(4).tolist()
        graphs["food"] = self.graph_food[:n].round(4).tolist()
        return {
            "version": self.version,
            "its": self.its,
            "capacity": GraphMax,
            "pages": [dict(pg, change=None if pg["change"] is None else round(pg["change"], 2))
                      for pg in self.pages],
            "graphs": graphs,
        }
