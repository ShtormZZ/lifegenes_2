"""The Current Cell Info window (the Details button): five tabs about the selected cell, as
data for frontend/app.js (user decision, 2026-10-27; before, the tabs of Delphi's
CellInfoForm).

  Current condition   the cell now: a large picture, its state, what happened to it in the
                      last iteration, the place it is at;
  Global parameters   metabolism and food, lifetime with its modifiers, protections (each
                      with the colour the cell is drawn with), health, reproduction;
  Energy balance      where it gets Energy (above) and where it spends it (below);
  Modules             the picture with its parts labelled, every module with its text;
  Logic and movement  sensors, decisions, memory, movement, communication.

A tab is a list of blocks, {"type": ...}:
  picture  {view: {header, cells}, labels: {part: text} or None}: the cell drawn as in the
           zoom (cells2.js); with labels, upright and still, the parts labelled;
  fields   {title, fields: [{label, value, note, dim, swatch}]}; swatch: "#rrggbb" or a
           name of a colour the page draws the cell with (app.js SWATCH);
  flags    {title, flags: [{label, on}]};
  bars     {bars: [{label, value, max, kind}]};
  ledger   {income: [row], expenses: [row], total: {...}}, row: {label, gene, amount,
           value, kind, note};
  modules  {modules: [{gene, title, kind, id, short, text, active, note}]}.

The numbers follow life.Iteration: _decode goes through a turn of the cell as Iteration
does (the DNA decoding, feeding, the child and adult modules), at its place as it is now,
without what only happens now and then (attacks, moves, messages, births). An Energy row
is one of
  STEADY  paid or got every turn, and so this turn: counted in the total;
  OFF     every turn while its condition holds, which it does not now;
  EVENT   when something happens (a move, a message, a birth, an attack, a chance).
"""
import base64

import numpy as np

from .cellinfo import (FOOD_CYCLE, GetSensorInfo, GetTxt, _CHEMICAL, _light_color,
                       _temp_color, direction_halves, food_now)
from .constants import (DOOMSDAY_EVO_MAX, OMNI_EXTRA, OMNI_EXTRA_PCT, OMNI_FIRST, OMNI_LAST, OMNI_MAIN,
                        OMNI_MAIN_PCT, SENS_ENV_LAST, SENS_INNER_LAST, SENS_LAST,
                        SENS_LOOK_LAST, EnvX, EnvY)
from .helpers import (BIO_MassUpkeep, DNA_CountAdultModules, DNA_IsTheSameAllTime,
                      FLAGS_GetAttack, FLAGS_GetIsNew, FLAGS_GetMature, FLAGS_GetMemory,
                      MSG_GetMessageIn, MSG_GetMessageOut)
from .life import (EAT_SHARE, EAT_SHARE_9, OWN_MASS_ENERGY, OWN_MASS_ENERGY_65,
                   BioNearCountRelated, isUsed)
from .pascal import pas_div, pas_round, pas_trunc
from .render import cell_packet

STEADY, OFF, EVENT = "steady", "off", "event"

# Short names for the labels of the Modules picture and the module list
ADULT_SHORT = {
    1: "Energy from light (above 6)", 2: "Energy from light (above 9)",
    3: "Predator and poison resistance", 4: "Sleep without Energy",
    5: "Extra chemical resistance", 6: "Extra lifetime", 7: "Extra lifetime and Energy",
    8: "Infinite lifetime for Energy", 9: "Extra food for predators", 10: "Cold resistance",
    11: "Extra Energy from food", 12: "Cheaper childbirth", 13: "Energy from CO",
    14: "Energy from O", 15: "Energy from BIOD", 16: "Energy from CO, O and BIOD",
    17: "Cold adaptation", 18: "Energy from heat", 19: "Energy poison", 20: "Strong poison",
    21: "Absorbs CO", 22: "Absorbs O", 23: "Absorbs BIOD", 24: "Shock resistance",
    25: "Eats its own Mass", 26: "Virus resistance", 27: "Regeneration",
    28: "Energy from Mass", 29: "Cheap childbirth at full Health",
    30: "Long life at full Health", 31: "Energy at full Health", 32: "Feeds a friendly cell",
    33: "Heals a friendly cell", 34: "Kills viruses (Energy)", 35: "Killer", 36: "Loner",
    37: "Collective Energy", 38: "Collective healing", 39: "Collective breeding",
    40: "Pulls CO when hungry", 41: "Free movement", 42: "Collective universal",
    43: "Long life with slow metabolism", 44: "Food choice: CO or O",
    45: "Food choice: BIOD -> CO or O", 46: "Virus module", 47: "Energy for the children",
    48: "Energy vampire", 49: "Converts CO -> O", 50: "Converts O -> CO",
    51: "Converts BIOD -> CO", 52: "Converts BIOD -> O", 53: "Converts CO -> BIOD",
    54: "Converts O -> BIOD", 55: "Scavenger (takes the Mass)", 56: "Scavenger (Mass to BIOD)",
    57: "Parasite", 58: "Kills all around", 59: "Food choice: CO or BIOD -> CO",
    60: "Food choice: O or BIOD -> O", 61: "Food choice: predator or small predator",
    62: "Food choice: predator or parasite", 63: "Shares Energy (messages)",
    64: "Shares Energy (memory)", 65: "Eats its own Mass when hungry",
    66: "Kills viruses (Health)", 67: "Free sensors", 68: "Poisonous", 69: "Loner breeder",
    70: "Collective defence", 71: "Collective guard",
}
CHILD_SHORT = {
    1: "Predator and poison resistance", 2: "Virus resistance", 3: "CO resistance",
    4: "O resistance", 5: "BIOD resistance", 6: "Chemical resistance",
    7: "Shock absorption +3", 8: "Shock absorption +6", 9: "Full recovery", 10: "Self-healing",
    11: "Cheaper moves (-5)", 12: "Cheaper moves (-10)", 13: "Universal protection",
    14: "Free Mass upkeep", 15: "Collective defence", 16: "Collective movement",
    17: "Hibernation", 18: "Cheap moves when hungry and small", 19: "Cheaper moves when hungry",
}
EMERGENCY_SHORT = {1: "Eats its own Mass", 4: "Health into Energy", 7: "Death",
                   13: "Full recovery"}
# what the page draws for the weapons (cells2.js WEAPON, MOD_WEAPON)
FOOD_WEAPON = {3: "Mandibles: predator", 6: "Mandibles: small predator", 4: "Red spike: parasite"}
MODULE_WEAPON = {19: "Green spike: energy poison", 20: "Green spike: strong poison",
                 71: "Green spike: collective guard", 35: "Mandibles: killer",
                 55: "Small spikes: scavenger", 56: "Small spikes: scavenger",
                 48: "Red spike: energy vampire", 57: "Red spike: parasite"}
FOOD_NAME = {0: "CO -> O", 1: "O -> CO", 2: "BIOD -> CO", 5: "BIOD -> O", 3: "Predator",
             4: "Parasite", 6: "Small predator", 99: "Doomsday virus"}


def alltime_short(v):
    """Short name of all-time module v (cellinfo._alltime_module_text)."""
    if 1 <= v <= 20:
        return f"Extra lifetime +{v * 2}"
    if 46 <= v <= 50:
        return f"Movement discount -{(v - 45) * 10}%"
    for lo, hi, name in ((21, 22, "Rapid healing"), (23, 32, "Energy before childbirth"),
                         (33, 38, "Rapid reproduction"), (39, 41, "Lower mature Mass"),
                         (42, 45, "Shock resistance"),
                         (51, 53, "Mutation resistance"), (54, 58, "Mass upkeep discount"),
                         (59, 62, "Energy before childbirth (Memory)"),
                         (63, 63, "Free sensors"), (64, 64, "Cuckoo")):
        if lo <= v <= hi:
            return name
    return ""


def emergency_short(v):
    for k in (13, 7, 4, 1):
        if v >= k:
            return EMERGENCY_SHORT[k]
    return ""


def _signed(v):
    return f"{int(v):+d}" if v else "0"


def _food_name(v):
    if OMNI_FIRST <= v <= OMNI_LAST:
        main, extra = int(OMNI_MAIN[v - OMNI_FIRST]), int(OMNI_EXTRA[v - OMNI_FIRST])
        return f"Omnivore: {FOOD_CYCLE[main]}, extra {FOOD_CYCLE[extra]}"
    return FOOD_NAME.get(v, str(v))


class _Rows(list):
    """Energy rows (a ledger section) or the steps of a value (lifetime, birth energy)."""

    def add(self, label, value=0, kind=STEADY, note="", gene=None, amount=None):
        self.append({"label": label, "gene": gene, "value": int(value) if kind == STEADY else None,
                     "amount": amount if amount is not None else _signed(value),
                     "kind": kind, "note": note})


def _alltime(dna, lo, hi):
    """(position in lo..hi, gene) of the all-time module in that range, as
    DNA_HaveAlltimeModuleLong: gene 8 first; (0, None) if none."""
    for g in (8, 9):
        if lo <= dna[g] <= hi:
            return dna[g] - lo + 1, g
    return 0, None


def _alltime_gene(dna, m):
    """The gene (8 or 9) with all-time module m, None if neither (DNA_HaveAlltimeModule)."""
    return 8 if dna[8] == m else 9 if dna[9] == m else None


class _Decoded:
    """A turn of the cell as life.Iteration goes through it, now (see the module doc)."""

    def __init__(self, world, x, y):
        P = world.envp[0]
        B = world.BioMass[x, y].copy()
        self.P, self.B, self.x, self.y = P, B, x, y
        dna = self.dna = [int(v) for v in B["DNA"]]
        me = self.me = int(P["BIOModEnergy"])
        mature = self.mature = bool(FLAGS_GetMature(B))
        memory = self.memory = bool(FLAGS_GetMemory(B))
        self.mass0 = int(B["Mass"])
        self.life0 = int(B["Life"])
        self.age = int(B["LifeCount"])
        self.energy = int(B["Energy"])
        self.sun = float(P["EnvSun"][y])
        self.temp = float(P["EnvTemp"][y])
        # the substances as Iteration sees them, float32 like the world's
        env = self.env0 = {"co": np.float32(world.EnvCO[x, y]), "o": np.float32(world.EnvO[x, y]),
                           "bi": np.float32(world.EnvBI[x, y])}
        self.env = dict(env)
        self.around = any(isUsed(world.BioMass, xx, yy)
                           for xx, yy in ((x, y - 1), (x, y + 1), (x - 1, y), (x + 1, y)))
        self.kin = int(BioNearCountRelated(world.BioMass, x, y, dna[1]))
        self.bio_def = int(P["BioDef"])
        self.def_act = pas_round(self.bio_def / 2.5) & 0xFF          # DefBioAct
        self.adult_en = me * 4 + 25                                   # AdultEnMod
        self.income = _Rows()
        self.expenses = _Rows()
        self.lifetime = _Rows()      # the steps of the Max. Age
        self.birth = _Rows()         # ... of the childbirth Energy
        self.shock = _Rows()         # Shock absorption and extra Shock
        self.healing = _Rows()       # Health per turn
        self.moves = _Rows()         # the move discounts
        self.defs = {"co": _Rows(), "o": _Rows(), "bi": _Rows()}
        self._decode()

    # --- the turn -----------------------------------------------------------------------

    def _decode(self):
        P, B, dna, me = self.P, self.B, self.dna, self.me
        mature, inc, exp = self.mature, self.income, self.expenses

        upkeep = int(BIO_MassUpkeep(B, mature))
        if dna[13] == 14 and not mature:
            src, gene = "child module 14", 13
        else:
            t, gene = _alltime(dna, 54, 58)
            src = f"all-time module {dna[gene]}" if t else "1 per 1 Mass"
        exp.add("Mass upkeep", -upkeep, note=f"Mass {self.mass0}: {src}", gene=gene)

        # lifetime
        self.dage = int(P["ConstDNAAge"][dna[3]])
        self.lifetime.add("Metabolism", self.dage, gene=3, amount=str(self.dage))
        t, g = _alltime(dna, 1, 20)
        if t:
            self.dage += t * 2
            self.lifetime.add("Extra lifetime", t * 2, gene=g)
            exp.add("Extra lifetime", -t, gene=g)

        # temperature
        cost = int(P["ConstDNATemp"][dna[5]])
        if cost:
            exp.add("Minimum temperature", -cost, gene=5, note=f"Min. temperature +{dna[5]}")
        self.min_temp = _Rows()
        self.min_temp.add("Gene 5", dna[5], gene=5, amount=str(dna[5]))
        for m, d in ((10, -10), (17, -5)):
            for g in (14, 15):
                if dna[g] == m:
                    self.min_temp.add(f"Adult module {m} (from birth)", d, gene=g)
                    break
        d = {0: -6, 1: -2, 3: 1, 4: 2, 5: 4}.get(dna[3], 0)
        if d:
            self.min_temp.add("Metabolism", d, gene=3)
        self.min_t = sum(int(r["value"]) for r in self.min_temp)

        # health
        self.life = self.life0 + 1
        self.healing.add("Every turn", 1)
        for m, h, e in ((21, 1, 5), (22, 2, 10)):
            g = _alltime_gene(dna, m)
            if g:
                self.life += h
                self.healing.add("Rapid healing", h, gene=g)
                exp.add("Rapid healing", -e, gene=g)

        # chemical protection: gene 6, then adult module 5 from birth
        base = self.bio_def
        d6 = dna[6]
        add = {1: (5, 0, 0), 2: (0, 5, 0), 3: (3, 3, 0), 4: (0, 0, 3), 5: (2, 2, 1)}.get(d6)
        full = {6: (1, 0, 0), 7: (0, 1, 0), 8: (1, 1, 0), 9: (0, 0, 1), 10: (1, 1, 1)}.get(d6)
        self.def_now = {}
        for k, (chem, rows) in enumerate(self.defs.items()):
            rows.add("World (Chemical resistance)", base, amount=str(base))
            v = base
            if add and add[k]:
                v += add[k]
                rows.add("Chemical protection", add[k], gene=6)
            if full and full[k]:
                v = 200
                rows.add("Chemical protection: full", 0, gene=6, amount="200")
            self.def_now[chem] = v
        cost = {1: 3, 2: 3, 3: 3, 4: 3, 5: 3, 6: 6, 7: 6, 8: 12, 9: 12, 10: 20}.get(d6, 0)
        if cost:
            exp.add("Chemical protection", -cost, gene=6, note=_CHEMICAL.get(d6, ""))
        for g in (14, 15):
            if dna[g] == 5:
                self._def_add((3, 3, 2), "Adult module 5 (from birth)", g)
                break

        # childbirth Energy
        birth = int(P["BIOBirthEnergy"])
        mod_num = self.mod_num = int(DNA_CountAdultModules(B))
        self.birth.add("World (Childbirth energy)", birth, amount=str(birth))
        t, gt = _alltime(dna, 23, 32)
        if t:
            self.birth.add("Energy accumulation", t * 10, gene=gt)
        t2, gt2 = _alltime(dna, 59, 62)
        if t2:
            self.birth.add("Energy accumulation", t2 * 10, STEADY if self.memory else OFF,
                           gene=gt2, note="with Memory")
            if self.memory:
                t = (t + t2) & 0xFF
        plus, gp = _alltime(dna, 33, 38)
        self.adult_plus = plus
        eborn = birth + t * 10
        if mod_num and plus:
            d = pas_div(plus * birth, 10)
            eborn -= d
            self.birth.add("Rapid reproduction", -d, gene=gp)
        self.eborn = eborn

        minus, gm = _alltime(dna, 39, 41)
        self.adult_minus = minus
        if minus:
            exp.add("Lower mature Mass", -minus * 8, gene=gm)

        if dna[4] == 10:  # virus
            self.life -= int(P["BIOVirusLifeDec"])
            self.healing.add("Virus", -int(P["BIOVirusLifeDec"]), gene=4)
            exp.add("Virus", -int(P["BIOVirusEnergyDec"]), gene=4)

        shock_res, gs = _alltime(dna, 42, 45)
        self.shock_res = shock_res
        if shock_res:
            exp.add("Shock resistance", -(8 if shock_res == 4 else 2 * shock_res), gene=gs)
            self.shock.add("Shock resistance", -2 * shock_res if shock_res < 4 else 0, gene=gs,
                           amount="-50%" if shock_res == 4 else None)

        self.move_disc = 0        # the child modules' discount, Energy
        t, g = _alltime(dna, 46, 50)
        self.move_pct = t * 10    # all-time 46..50: a share of the price (2026-10-27)
        if t:
            self.moves.add("Movement discount", 0, gene=g, amount=f"-{t * 10}%")
            if t > 1:
                exp.add("Movement discount", -(t - 1), gene=g)
        for m, e, name in ((63, 4, "Free sensors"), (64, 2, "Cuckoo")):
            g = _alltime_gene(dna, m)
            if g:
                exp.add(name, -e, gene=g)

        self._feed()
        self._child_module()
        self._adult_modules()
        self._sensors()
        self._events()

    def _def_add(self, add, label, gene):
        for k, chem in enumerate(("co", "o", "bi")):
            if add[k]:
                self.def_now[chem] = (self.def_now[chem] + add[k]) & 0xFF
                self.defs[chem].add(label, add[k], gene=gene)

    def _feed(self):
        """The food of this turn: fed (True), not (False), or None for an attack (predators,
        parasites), which is an event."""
        P, dna, env = self.P, self.dna, self.env
        mbz = self.mbz = float(P["ConstDNAMbz"][dna[3]])
        tmp = self.tmp = 2 if mbz <= 1 else pas_trunc(mbz * 2)
        adult11 = self.mature and 11 in (dna[14], dna[15])
        adult9 = self.mature and 9 in (dna[14], dna[15])
        food = dna[2]
        pct = 100
        label = "Food: " + _food_name(food)
        if OMNI_FIRST <= food <= OMNI_LAST:
            k = food - OMNI_FIRST
            if self.memory:
                pct, food = int(OMNI_EXTRA_PCT[k]), int(OMNI_EXTRA[k])
                label = f"Food: {FOOD_CYCLE[food]} (extra food, Memory)"
            else:
                pct, food = OMNI_MAIN_PCT, int(OMNI_MAIN[k])
                label = f"Food: {FOOD_CYCLE[food]} (main food)"
        self.food = food
        self.mass = self.mass0
        bonus = pas_round(self.me * mbz * 3) if adult11 else 0
        note11 = f" (adult module 11: +{bonus})" if bonus else ""
        less = f", {pct}% of it" if pct < 100 else ""
        if food in (0, 1, 2, 5):
            have = {0: "co", 1: "o", 2: "bi", 5: "bi"}[food]
            to = {0: "o", 1: "co", 2: "co", 5: "o"}[food]
            e = pas_round({0: int(P["BIOECO"]) * self.sun, 1: int(P["BIOEO"]),
                           2: int(P["BIOEB"]), 5: int(P["BIOEB"])}[food] * mbz) + bonus
            gain = pas_div(e * pct, 100)
            ok = env[have] >= tmp and (food != 0 or self.sun > 0)
            need = f"{tmp} {have.upper().replace('BI', 'BIOD')}" + (" and light" if food == 0 else "")
            if ok:
                self.fed = True
                env[have] -= tmp
                env[to] += tmp - 1
                self.mass += 1
                self.income.add(label, gain, gene=2, note=f"+1 Mass{note11}{less}")
            else:
                self.fed = False
                self.income.add(label, gain, OFF, gene=2, note=f"no food here now: needs {need}")
        elif food in (3, 4, 6):
            self.fed = None
            share = min(100, int(EAT_SHARE[dna[3]]) + (EAT_SHARE_9 if adult9 and food != 3 else 0))
            what = {3: "a whole neighbour", 6: "a weak, smaller or young neighbour",
                    4: "a bite of a neighbour's Mass"}[food]
            extra = f", +{self.me * 2} per 1 Mass eaten (adult module 11)" if adult11 else ""
            self.income.add(label, kind=EVENT, gene=2, amount=f"+{share}%",
                            note=f"of the Energy of {what}{extra}")
        elif food == 99:
            ok = self.age < 200 and int(self.B["EvoTree"]) < DOOMSDAY_EVO_MAX and dna[4] == 10
            self.fed = ok
            if ok:
                self.dage += 100
                self.lifetime.add("Doomsday virus", 100, gene=2)
            self.income.add(label, 200, STEADY if ok else OFF, gene=2,
                            note="" if ok else "only while young (age under 200)")
        else:
            self.fed = False

    def _child_module(self):
        """DNA 13, while the cell is young; the rows of an adult cell are OFF."""
        c, me, young = self.dna[13], self.me, not self.mature
        if c == 0:
            return
        exp, label = self.expenses, f"Child module {c}"
        kind = STEADY if young else OFF
        note = "" if young else "until adulthood"
        costs = {1: self.mass, 2: self.mass, 3: 2, 4: 2, 5: 3, 6: 8, 7: 4, 8: 6, 11: 1, 12: 2, 13: 10}
        if c in costs:
            exp.add(label, -costs[c], kind, gene=13,
                    note=note or ("1 per 1 Mass" if c in (1, 2) else ""))
        if c in (9, 10):
            exp.add(label, -(20 if c == 9 else 5), EVENT if young else OFF, gene=13,
                    note=note or "when Health is under half the Mass")
        if c == 17:
            k = OFF if not young or self.fed is True else EVENT if self.fed is None else STEADY
            if k == STEADY and self.age >= self.dage:
                k = OFF
            exp.add(label, -5, k, gene=13, note=note or "hibernation when there is no food")
        if not young:
            return
        defs = {3: (8, 0, 0), 4: (0, 8, 0), 5: (0, 0, 5), 6: (10, 10, 5), 13: (5, 5, 3)}
        if c in defs:
            self._def_add(defs[c], f"Child module {c}", 13)
        shock = {7: -3, 8: -6, 13: -2}
        if c in shock:
            self.shock.add(label, shock[c], gene=13)
        if c == 15:
            self.shock.add(label, -2 * self.kin, gene=13, note=f"{self.kin} friendly cells around")
        if c == 10:
            self.healing.add(label, 1, EVENT, gene=13, note="when Health is low, for 5 Energy")
        moves = {11: 5, 12: 10, 13: 3}
        if c in moves:
            self.move_disc += moves[c]
            self.moves.add(label, -moves[c], gene=13)
        if c == 16:
            self.move_disc += 3 * self.kin
            self.moves.add(label, -3 * self.kin, gene=13, note=f"{self.kin} friendly cells around")
        if c in (18, 19):
            d = 30 if c == 18 else 20
            if self.fed is False and self.mass < (3 if c == 18 else 5):
                self.move_disc += d
                self.moves.add(label, -d, gene=13, note="hungry and small")
            else:
                self.moves.add(label, -d, OFF, gene=13,
                               note=f"when hungry and Mass under {3 if c == 18 else 5}")

    def _adult_modules(self):
        """DNA 14 and 15 in turn, once the cell is adult (Iteration's loop); for a young
        cell the rows are OFF, the values stay as they are."""
        if self.mod_num == 0:
            return
        saved = None
        if not self.mature:
            saved = (self.dage, self.eborn, dict(self.def_now), self.life, self.mass,
                     dict(self.env), self.move_disc)
        for g in (14, 15):
            if self.dna[g]:
                self._adult_module(g, self.dna[g])
        dna, me = self.dna, self.me
        if 24 in (dna[14], dna[15]):   # once, whichever gene (Iteration: after the loop)
            self.shock.add("Adult module 24", -6, self._k(STEADY), gene=14 if dna[14] == 24 else 15,
                           note=self._n(""))
        if 8 in (dna[14], dna[15]):
            g = 14 if dna[14] == 8 else 15
            cost = me * 3 if self.age < 120 else me * 3 + self.age - 120
            old = self.age >= self.dage
            k = self._k(STEADY if old and self.fed else EVENT if old and self.fed is None else OFF)
            self.expenses.add("Infinite lifetime", -cost, k, gene=g,
                              note=self._n("after the Max. Age, when fed"))
            if k == STEADY:
                self.dage = self.age + 1
                self.lifetime.add("Infinite lifetime", 0, gene=g, amount="age + 1")
            else:
                self.lifetime.add("Infinite lifetime", 0, OFF, gene=g, amount="infinite",
                                  note=self._n("after the Max. Age, when fed, for Energy"))
        if saved:
            (self.dage, self.eborn, self.def_now, self.life, self.mass, self.env,
             self.move_disc) = saved

    def _k(self, kind):
        return kind if self.mature else OFF

    def _n(self, note):
        return note if self.mature else "from adulthood"

    def _adult_module(self, g, m):
        me, inc, exp, env, P = self.me, self.income, self.expenses, self.env, self.P
        label = f"Adult module {m}"
        k, n = self._k, self._n

        def when(cond, value, note, rows=inc, now=""):
            rows.add(label, value, k(STEADY if cond else OFF), gene=g,
                     note=n(now if cond and now else note))

        if m == 1:
            when(self.sun > 6, pas_round((self.sun - 6) * me) if self.sun > 6 else me,
                 "per 1 Light above 6", now=f"Light {self.sun:.1f}")
        elif m == 2:
            when(self.sun > 9, pas_round((self.sun - 9) * me * 2) if self.sun > 9 else me * 2,
                 "per 1 Light above 9", now=f"Light {self.sun:.1f}")
        elif m == 5:
            if self.mature:
                add = tuple(0 if self.def_now[c] >= 200 else (self.bio_def if c != "bi" else 5)
                            for c in ("co", "o", "bi"))
                self._def_add(add, "Adult module 5", g)
        elif m == 6:
            self.dage += me + 3
            self.lifetime.add(label, me + 3, k(STEADY), gene=g, note=n(""))
        elif m == 7:
            self.dage += 3
            self.lifetime.add(label, 3, k(STEADY), gene=g, note=n(""))
            when(True, me, "")
        elif m == 10:
            if self.temp > 15:
                self.shock.add(label, pas_round(self.temp - 15), k(STEADY), gene=g,
                               note=n("1 per degree above 15"))
        elif m == 12:
            d = self.eborn - pas_div(3 * self.eborn, 4)
            self.eborn -= d
            self.birth.add(label, -d, k(STEADY), gene=g, note=n(""))
        elif m in (13, 14, 15):
            chem = {13: "co", 14: "o", 15: "bi"}[m]
            when(env[chem] > self.def_act, me * 3,
                 f"when {chem.upper().replace('BI', 'BIOD')} is over {self.def_act}")
        elif m == 16:
            lim = self.def_act - 2
            when(all(env[c] > lim for c in ("co", "o", "bi")), me * 5,
                 f"when CO, O and BIOD are over {lim}")
        elif m == 17:
            if self.dna[3] < 4:
                if self.mature:
                    self._def_add((10, 10, 5), label, g)
                self.dage += 25
                self.lifetime.add(label, 25, k(STEADY), gene=g, note=n(""))
                if self.temp > 10:
                    self.shock.add(label, pas_round(self.temp - 10) * 2, k(STEADY), gene=g,
                                   note=n("2 per degree above 10"))
        elif m == 18:
            hot = self.temp >= 30
            when(hot, me * 5, "when the temperature is 30 or more")
            if hot:
                self.dage -= 5
            self.lifetime.add(label, -5, k(STEADY if hot else OFF), gene=g,
                              note=n("when the temperature is 30 or more"))
        elif m == 20:
            self.shock.add(label, 3, k(EVENT), gene=g, note=n("per poison attack"))
        elif m in (21, 22, 23):
            chem = {21: "co", 22: "o", 23: "bi"}[m]
            if env[chem] >= self.def_act:
                env[chem] -= 1
                self.mass += 1
        elif m == 25:
            big = self.mass > int(P["BIOMatureAge"])
            when(big, OWN_MASS_ENERGY + me, f"when Mass is over {int(P['BIOMatureAge'])}",
                 now="-1 Mass, -1 Health")
            if big:
                self.mass -= 1
                self.life -= 1
                env["bi"] += 1
        elif m == 27:
            if self.life < self.mass:
                self.life += 2
            self.healing.add(label, 2, k(STEADY), gene=g, note=n("while Health is not full"))
        elif m == 28:
            when(self.mass > 12, min(self.mass - 12, 30) if self.mass > 12 else 1,
                 "+1 per 1 Mass above 12, up to 30")
        elif m in (29, 30, 31):
            full = self.life == self.mass
            if m == 29:
                d = self.eborn - pas_div(2 * self.eborn, 3) if full else 0
                self.eborn -= d
                self.birth.add(label, -d, k(STEADY if full else OFF), gene=g,
                               note=n("at full Health"), amount=None if full else "-33%")
            elif m == 30:
                if full:
                    self.dage += 25
                self.lifetime.add(label, 25, k(STEADY if full else OFF), gene=g,
                                  note=n("at full Health"))
            else:
                when(full, me * 3, "at full Health")
        elif m == 32:
            kind = STEADY if self.fed and self.around else EVENT if self.fed is None else OFF
            exp.add(label, -me, k(kind), gene=g,
                    note=n(f"when fed, with a cell around (+{me * 5} to a friendly one)"))
        elif m == 35:
            exp.add(label, kind=k(EVENT), gene=g, amount=f"-20 - 3 x (Health + Mass)",
                    note=n("of a hostile neighbour it kills, when fed with more than 20 Energy"))
            self.shock.add(label, 2, k(EVENT), gene=g, amount="+2 + Mass/2",
                           note=n("of the cell it kills"))
        elif m == 36:
            when(not self.around, me * 10, "when no cells are around")
        elif m in (37, 38, 39):
            near = f"{self.kin} friendly cells around"
            if m == 37:
                when(self.kin > 0, me * max(self.kin, 1), f"+{me} per friendly cell around",
                     now=near)
            elif m == 38:
                if self.kin:
                    self.life += self.kin
                self.healing.add(label, self.kin, k(STEADY if self.kin else OFF), gene=g,
                                 note=n(near if self.kin else "+1 per friendly cell around"))
            else:
                d = pas_div(self.eborn, 10) * self.kin
                self.eborn -= d
                self.birth.add(label, -d, k(STEADY if self.kin else OFF), gene=g,
                               note=n("-10% per friendly cell around"), amount=None if d else "-10% each")
        elif m == 41:
            self.moves.add(label, 0, k(STEADY), gene=g, amount="free", note=n(""))
        elif m == 42:
            kin = self.kin
            if kin == 0:
                exp.add(label, -me, k(STEADY), gene=g, note=n("no friendly cells around"))
            else:
                inc.add(label, me * 4, k(STEADY if kin == 2 else OFF), gene=g,
                        note=n("2 friendly cells around" if kin == 2 else
                               f"with 2 friendly cells around ({kin} now)"))
            if kin == 1:
                d = self.eborn - pas_div(7 * self.eborn, 10)
                self.eborn -= d
                self.birth.add(label, -d, k(STEADY), gene=g, note=n("1 friendly cell around"))
            if kin == 3:
                self.life += 1
                self.healing.add(label, 1, k(STEADY), gene=g, note=n("3 friendly cells around"))
            if kin == 4:
                self.dage += me
                self.lifetime.add(label, me, k(STEADY), gene=g, note=n("4 friendly cells around"))
        elif m == 43:
            d = {0: 40, 1: 20}.get(self.dna[3], 0)
            if d:
                self.dage += d
                self.lifetime.add(label, d, k(STEADY), gene=g, note=n(""))
        elif m == 46:
            on = bool(P["isViruses"])
            if on:
                self.life -= 3
                self.healing.add(label, -3, k(STEADY), gene=g, note=n(""))
            exp.add(label, -int(P["BIOVirusEnergyDec"]), k(STEADY if on else OFF), gene=g,
                    note=n("" if on else "viruses are off in this world"))
            exp.add(f"{label}: infection", -50, k(EVENT if on else OFF), gene=g,
                    note=n("when fed, per infected neighbour"))
        elif m == 48:
            inc.add(label, kind=k(EVENT), gene=g, amount="+1/4",
                    note=n("of a hostile neighbour's Energy (it loses 1/3)"))
        elif m in (49, 50, 51, 52, 53, 54):
            src, dst = {49: ("co", "o"), 50: ("o", "co"), 51: ("bi", "co"), 52: ("bi", "o"),
                        53: ("co", "bi"), 54: ("o", "bi")}[m]
            ok = env[src] > 1 and (self.sun >= 2 if m in (49, 53) else True)
            if ok:
                env[src] -= 1
                env[dst] += 1
            if m in (53, 54):
                exp.add(label, -3, k(STEADY if ok else OFF), gene=g,
                        note=n(f"needs {src.upper()}" + (" and light" if m == 53 else "")))
        elif m in (55, 56):
            share = min(100, int(EAT_SHARE[self.dna[3]]))
            inc.add(label, kind=k(EVENT), gene=g, amount=f"+{share}%",
                    note=n("of the Energy of a weak hostile neighbour it eats"))
        elif m == 57:
            share = min(100, int(EAT_SHARE[self.dna[3]]))
            inc.add(label, kind=k(EVENT), gene=g, amount=f"+{share}%",
                    note=n("of the Energy in 1 Mass of a hostile neighbour"))
        elif m == 63:
            exp.add(label, -me, k(EVENT), gene=g,
                    note=n("when a message stronger than 4 comes and a friendly cell is around"))
        elif m == 64:
            kind = STEADY if self.memory and self.kin else OFF
            exp.add(label, -me, k(kind), gene=g,
                    note=n(f"with Memory and a friendly cell around (+{me * 4} to it)"))
        elif m == 65:
            kind = STEADY if self.fed is False else EVENT if self.fed is None else OFF
            inc.add(label, OWN_MASS_ENERGY_65 + me, k(kind), gene=g,
                    note=n("when there is no food: -1 Mass, -1 Health"))
            if self.mature and kind == STEADY:
                self.mass -= 1
                self.life -= 1
                env["bi"] += 1
        elif m == 69:
            d = self.eborn - pas_div(self.eborn, 2) if not self.around else 0
            self.eborn -= d
            self.birth.add(label, -d, k(STEADY if d else OFF), gene=g,
                           note=n("when no cells are around"), amount=None if d else "-50%")
        elif m == 70:
            self.shock.add(label, -2 * self.kin, k(STEADY), gene=g,
                           note=n(f"-2 per friendly cell around ({self.kin} now)"))
        elif m == 71:
            self.shock.add(label, 4 - self.kin, k(EVENT if self.kin else OFF), gene=g,
                           note=n("per attack, 1 less per friendly cell around"))
        elif m == 58:
            if self.memory:
                self.life -= 4

    def _sensors(self):
        dna, P = self.dna, self.P
        self.free_sensors = 63 in (dna[8], dna[9]) or 67 in (dna[14], dna[15])
        self.sensor_cost = []
        for j in range(1, 5):
            code = dna[20 + j]
            cost = (1 if 1 <= code <= SENS_INNER_LAST else 2 if code <= SENS_LOOK_LAST
                    else 3 if code <= SENS_LAST else 0) if code else 0
            self.sensor_cost.append(cost)
            if cost:
                free = self.free_sensors
                self.expenses.add(f"Sensor {j}", 0 if free else -cost, gene=20 + j,
                                  note=GetSensorInfo(code) + (" (free sensors)" if free else ""))
        m16 = dna[16] & 0x0F
        if m16:
            self.expenses.add("Memory", -1, gene=16)

    def _events(self):
        """What happens now and then: moves, messages, the emergency module, births."""
        P, dna, exp, inc = self.P, self.dna, self.expenses, self.income
        # by the Mass after this turn's food and modules, as Iteration moves then
        price = int(P["BIOMoveEn"]) + max(self.mass, 0) * int(P["BIOMoveEnForMass"])
        self.move_price = price
        cost = price - pas_div(price * self.move_pct, 100) - self.move_disc
        if cost < 0 or (self.mature and 41 in (dna[14], dna[15])):
            cost = 0
        self.move_cost = cost
        if dna[17] >> 4:
            exp.add("Move", -cost, EVENT, gene=17,
                    note=f"needs {cost + 10} Energy; a blocked move gives 3/4 back")
            looks = (dna[18] >> 4) > 9 or (dna[18] & 0x0F) > 9
            if looks and not self.free_sensors:
                exp.add("Looking for a free place", -3, EVENT, gene=18)
        if dna[19] & 0x0F:
            exp.add("Message", -1, EVENT, gene=19)
        e12 = dna[12]
        if 1 <= e12 <= 3:
            inc.add(f"Emergency module {e12}", OWN_MASS_ENERGY, EVENT, gene=12,
                    note=f"-1 Mass, when Mass is over {int(P['BIOMatureAge']) * 2}")
        elif 4 <= e12 <= 6:
            inc.add(f"Emergency module {e12}", 4, EVENT, gene=12, note="-1 Health")
        elif 13 <= e12 <= 15:
            exp.add(f"Emergency module {e12}", -(25 + self.mass), EVENT, gene=12,
                    note="full Health, when Mass is under 30")
        if dna[4] != 10:
            exp.add("Childbirth", kind=EVENT, gene=4, amount=f"-{self.birth_cost()}",
                    note=f"when adult with {self.eborn} Energy or more")
        if not self.mature:
            exp.add("Adulthood", -int(P["BIOMatureEn"]), EVENT,
                    note="once, when it grows up")
            for m in (44, 45, 59, 60, 61, 62):
                for g in (14, 15):
                    if dna[g] == m:
                        exp.add(f"Adult module {m}", -self.adult_en, EVENT, gene=g,
                                note="once, the food choice at adulthood")

    # --- reproduction ---------------------------------------------------------------------

    def children(self):
        """(children, Energy the parent gives, first child's, second child's or None) for a
        parent with the childbirth Energy (Iteration's reproduction)."""
        r, e_born, me = self.dna[4], self.eborn, self.me
        two_thirds = pas_div(2 * e_born, 3)
        base = pas_div(two_thirds, 2)
        if r in (0, 1, 2, 3, 11, 13):
            childs = 1
        elif r in (4, 5, 6, 7, 8, 9, 12, 14):
            childs = 2
        else:
            return 0, None, None, None
        e_cons = pas_div(e_born, 3) + base if childs == 1 else e_born
        child1 = child2 = base
        if r in (2, 8):
            child1 = child2 = base - 20
        elif r == 3:
            if base > 20:
                child1 = base + 15
                e_cons += 20
        elif r == 5:
            child1, child2 = pas_div(3 * two_thirds, 5), pas_div(2 * two_thirds, 5)
        elif r == 6:
            child1, child2 = pas_div(7 * two_thirds, 10), pas_div(3 * two_thirds, 10)
        elif r == 7:
            child1, child2 = pas_div(4 * two_thirds, 5), pas_div(1 * two_thirds, 5)
        if 47 in (self.dna[14], self.dna[15]):
            child1 += me * 5 + 10
            child2 += me * 5 + 10
        return childs, e_cons, child1, child2 if childs == 2 else None

    def birth_cost(self):
        return self.children()[1] or 0

    def mature_mass(self):
        """The Mass a young cell grows up at (None: any, without adult modules)."""
        if self.mod_num == 0:
            return None
        return (int(self.P["BIOMatureAge"]) * self.mod_num - self.adult_minus
                + self.adult_plus)

    def totals(self):
        inc = sum(r["value"] for r in self.income if r["kind"] == STEADY)
        exp = sum(r["value"] for r in self.expenses if r["kind"] == STEADY)
        return inc, exp

    def cold(self):
        """The Shock of the cold this turn (below the minimum temperature)."""
        return pas_round(self.min_t - self.temp) if self.temp < self.min_t else 0

    def shock_now(self):
        """The Shock of this turn from what is known now, in Iteration's order: (total,
        [(cause, value)])."""
        parts = []
        life = self.life
        if self.age + 1 > self.dage:
            parts.append(("old age", 1))
            life -= 1 + (self.age + 1 - self.dage)
        if life < pas_div(self.mass, 2):
            parts.append(("low Health", 1))
        if self.cold() > 0:
            parts.append(("cold", self.cold()))
        if self.temp > 50:
            parts.append(("heat", 10))
        if FLAGS_GetAttack(self.B):
            parts.append(("attacked", 1))
        for chem, name in (("co", "CO"), ("o", "O"), ("bi", "BIOD")):
            if self.env[chem] > self.def_now[chem]:
                v = pas_round(float(self.env[chem]) - self.def_now[chem])
                if v:
                    parts.append((name, v))
        for r in self.shock:
            if r["kind"] == STEADY and r["value"] > 0:
                parts.append((r["label"], r["value"]))
        late = ("Shock resistance", "Adult module 24")
        total = sum(v for _, v in parts) + sum(
            r["value"] for r in self.shock
            if r["kind"] == STEADY and r["value"] < 0 and r["label"] not in late)
        if self.shock_res == 4:
            total = pas_div(total, 2)
        total += sum(r["value"] for r in self.shock
                     if r["kind"] == STEADY and r["value"] < 0 and r["label"] in late)
        return max(total, 0), parts


# --- the window ------------------------------------------------------------------------------

def _field(label, value, note="", dim=False, swatch=None):
    return {"label": label, "value": "" if value is None else str(value), "note": note,
            "dim": bool(dim), "swatch": swatch}


def _fields(title, fields):
    return {"type": "fields", "title": title, "fields": fields}


def _steps(rows, total_label, total):
    """A value with its steps (lifetime, childbirth Energy) as fields."""
    out = [_field(r["label"] + (f" (gene {r['gene']})" if r["gene"] else ""), r["amount"],
                  r["note"], dim=r["kind"] != STEADY) for r in rows]
    out.append(_field(total_label, total))
    return out


def _view(world, x, y):
    header, records = cell_packet(world, x, y)
    return {"header": header, "cells": base64.b64encode(records).decode("ascii")}


def _condition_tab(world, d):
    P, B, dna = d.P, d.B, d.dna
    nm = int(B["NextMovie"])
    msg_out, msg_in = int(MSG_GetMessageOut(B)), int(MSG_GetMessageIn(B))
    cap = d.mass0 * int(P["BIOStoreEn"])
    grow = d.mature_mass()
    bars = [{"label": "Health", "value": d.life0, "max": d.mass0, "kind": "health"},
            {"label": "Energy", "value": d.energy, "max": cap, "kind": "energy"},
            {"label": "Age", "value": d.age, "max": d.dage, "kind": "age"}]
    if not d.mature:
        bars.append({"label": "Adulthood", "value": d.mass0, "max": grow or d.mass0,
                     "kind": "adult"})
    state = [_field("Age", d.age, f"Max. Age {d.dage}"), _field("Mass", d.mass0),
             _field("Energy", d.energy, f"stores up to {cap}"),
             _field("Health", d.life0, f"up to its Mass, {d.mass0}"),
             _field("Evolution", int(B["EvoTree"]), "mutated generations of its line"),
             _field("Family", dna[1]),
             _field("Stage", "adult" if d.mature else "young",
                    "" if d.mature else (f"grows up at Mass {grow}" if grow else
                                         "grows up at any Mass") + f" and {int(P['BIOMatureEn'])} Energy")]
    if OMNI_FIRST <= dna[2] <= OMNI_LAST:
        state.append(_field("Omnivore eats now", food_now(B)))
    flags = [{"label": label, "on": bool(on)} for label, on in (
        ("Moved", nm >= 0xF0),                     # 2026-10-16: not when it failed
        ("Move blocked", 0 < nm < 5),
        (f"Message sent{f' ({msg_out})' if msg_out else ''}", msg_out > 0),
        (f"Message received{f' ({msg_in})' if msg_in else ''}", msg_in > 0),
        ("Attacked", FLAGS_GetAttack(B)),
        ("Infected", FLAGS_GetIsNew(B) and d.age > 0 and dna[4] == 10),
        ("Memory", d.memory),
        ("Old", d.age > d.dage),
        ("Health low", d.life0 < d.mass0 // 2),
    )]
    here = []
    for chem, name, v in (("co", "CO", world.EnvCO), ("o", "O", world.EnvO), ("bi", "BIOD", world.EnvBI)):
        val = float(v[d.x, d.y])
        lim = d.def_now[chem]
        over = val > lim
        here.append(_field(name, f"{val:.2f}",
                           f"over its resistance {lim}: Shock" if over else
                           ("" if lim >= 200 else f"resists up to {lim}"),
                           swatch=chem if chem != "bi" else "biod"))
    here.append(_field("Light", f"{d.sun:.2f}", swatch=_light_color(d.sun)))
    tnote = (f"below its minimum {d.min_t}: Shock +{d.cold()}" if d.cold() > 0 else
             f"its minimum is {d.min_t}")
    here.append(_field("Temperature", f"{d.temp:.2f}", tnote, swatch=_temp_color(d.temp)))
    return {"title": "Current condition", "blocks": [
        {"type": "picture", "view": _view(world, d.x, d.y), "labels": None},
        {"type": "bars", "bars": bars},
        _fields("State", state),
        {"type": "flags", "title": "Last iteration", "flags": flags},
        _fields("Here", here),
    ]}


def _global_tab(d):
    P, dna = d.P, d.dna
    food = [_field("Metabolism", GetTxt(d.B, P, 3)), _field("Food", GetTxt(d.B, P, 2))]
    life = _steps(d.lifetime, "Max. Age now", d.dage)
    prot = []
    names = {"co": "CO", "o": "O", "bi": "BIOD"}
    for chem, rows in d.defs.items():
        v = d.def_now[chem]
        steps = ", ".join(f"{r['label']} {r['amount']}" for r in rows[1:]) or "the world's"
        prot.append(_field(f"{names[chem]} resistance", "full" if v >= 200 else v, steps,
                           swatch=chem if chem != "bi" else "biod"))
    temp_steps = ", ".join(f"{r['label']} {r['amount']}" for r in d.min_temp)
    prot.append(_field("Min. temperature", d.min_t, temp_steps, swatch="temp"))
    young_child = not d.mature
    pred = (d.mature and 3 in (dna[14], dna[15])) or (young_child and dna[13] == 1)
    virus = (d.mature and 26 in (dna[14], dna[15])) or (young_child and dna[13] == 2)
    poison = pred or (d.mature and 68 in (dna[14], dna[15]))
    src = []
    if 3 in (dna[14], dna[15]):
        src.append("adult module 3" + ("" if d.mature else " (from adulthood)"))
    if dna[13] == 1:
        src.append("child module 1" + ("" if young_child else " (worked until adulthood)"))
    prot.append(_field("Predators and parasites", "protected" if pred else "no",
                       "; ".join(src), dim=not pred, swatch="predator"))
    vsrc = []
    if 26 in (dna[14], dna[15]):
        vsrc.append("adult module 26" + ("" if d.mature else " (from adulthood)"))
    if dna[13] == 2:
        vsrc.append("child module 2" + ("" if young_child else " (worked until adulthood)"))
    for m, what in ((34, "kills an attacking virus for 20 Energy"),
                    (66, "kills an attacking virus for 3 Health")):
        if m in (dna[14], dna[15]):
            vsrc.append(f"adult module {m} {what}")
    prot.append(_field("Viruses", "protected" if virus else "no", "; ".join(vsrc),
                       dim=not virus and not vsrc, swatch="virus"))
    psrc = "adult module 68: poisons whoever attacks it" if 68 in (dna[14], dna[15]) else ""
    prot.append(_field("Poison", "resistant" if poison else "no", psrc, dim=not poison and not psrc,
                       swatch="poison"))
    absorb = [r for r in d.shock if (r["value"] or 0) < 0 or r["amount"] == "-50%"]
    prot.append(_field("Shock absorption",
                       ", ".join(f"{r['label']} {r['amount']}" for r in absorb) or "none",
                       dim=not absorb, swatch="shock"))
    shock, parts = d.shock_now()
    why = ", ".join(f"{c} {v}" for c, v in parts) or "nothing hurts it here"
    if parts and absorb:
        why += "; absorbed: " + ", ".join(f"{r['label']} {r['amount']}" for r in absorb)
    prot.append(_field("Shock this turn", shock, why, swatch="shock"))
    heal = [_field(r["label"] + (f" (gene {r['gene']})" if r["gene"] else ""), r["amount"],
                   r["note"], dim=r["kind"] != STEADY) for r in d.healing]
    heal.append(_field("Health now", f"{d.life0} of {d.mass0}"))
    childs, e_cons, c1, c2 = d.children()
    grow = d.mature_mass()
    rep = [_field("Type", GetTxt(d.B, P, 4)),
           _field("Grows up at", f"Mass {grow}" if grow else "any Mass",
                  f"and {int(P['BIOMatureEn'])} Energy" + ("" if d.mature else ", not yet"),
                  dim=d.mature)]
    rep += _steps(d.birth, "Childbirth Energy now", d.eborn)
    if childs:
        rep.append(_field("Energy cost", e_cons, "the parent divides" if childs == 2 else ""))
        rep.append(_field("Children's Energy", c1 if c2 is None else f"{c1} / {c2}"))
    return {"title": "Global parameters", "blocks": [
        _fields("Metabolism and food", food),
        _fields("Lifetime", life),
        _fields("Protection", prot),
        _fields("Health per turn", heal),
        _fields("Reproduction", rep),
    ]}


def _energy_tab(d):
    inc, exp = d.totals()
    return {"title": "Energy balance", "blocks": [{
        "type": "ledger", "income": list(d.income), "expenses": list(d.expenses),
        "total": {"income": inc, "expenses": exp, "net": inc + exp, "energy": d.energy,
                  "cap": d.mass0 * int(d.P["BIOStoreEn"])},
    }]}


def _labels(d):
    """Texts of the parts of the Modules picture, by the parts cells2.js draws
    (CellsView.anatomyParts): the page shows those it draws."""
    dna = d.dna
    out = {}
    if dna[4] == 10:
        out["body"] = "Virus (reproduction 10)"
    elif OMNI_FIRST <= dna[2] <= OMNI_LAST:
        main, extra = int(OMNI_MAIN[dna[2] - OMNI_FIRST]), int(OMNI_EXTRA[dna[2] - OMNI_FIRST])
        out["body"] = f"Body: main food {FOOD_CYCLE[main]}"
        out["extra"] = f"Extra food: {FOOD_CYCLE[extra]}"
    else:
        out["body"] = f"Body: food {_food_name(dna[2])}"
    if dna[6] in _CHEMICAL and dna[6]:
        out["membrane"] = f"Membrane: {_CHEMICAL[dna[6]].split(' (')[0]}"
    kinds = []
    if (d.mature and 3 in (dna[14], dna[15])) or (not d.mature and dna[13] == 1):
        kinds.append("predators")
    if (d.mature and 26 in (dna[14], dna[15])) or (not d.mature and dna[13] == 2):
        kinds.append("viruses")
    if kinds:
        out["armor"] = "Spikes: protection from " + " and ".join(kinds)
    out["tentacles"] = "Tentacles: collective module"
    if dna[13]:
        out["child"] = f"Child module {dna[13]}: {CHILD_SHORT.get(dna[13], '')}"
    for g, key in ((14, "mod1"), (15, "mod2")):
        if dna[g]:
            out[key] = f"Adult module {dna[g]}: {ADULT_SHORT.get(dna[g], '')}"
    for g, key in ((8, "at1"), (9, "at2")):
        if dna[g]:
            out[key] = f"All-time {dna[g]}: {alltime_short(dna[g])}"
    out["memory"] = "Nucleus: something to remember (Memory)"
    n = sum(1 for j in range(21, 25) if 1 <= dna[j] <= SENS_LAST)
    out["eyes"] = f"Eyes: {n} sensor{'s' if n != 1 else ''}"
    if dna[2] in FOOD_WEAPON:
        out["weapon0"] = FOOD_WEAPON[dna[2]]
    for g, key in ((14, "weapon1"), (15, "weapon2")):
        if dna[g] in MODULE_WEAPON:
            out[key] = f"{MODULE_WEAPON[dna[g]]} ({dna[g]})"
    return out


def _modules_tab(world, d):
    P, dna, B = d.P, d.dna, d.B
    items = []

    def item(gene, title, kind, short, active, note=""):
        v = dna[gene]
        items.append({"gene": gene, "title": title, "kind": kind, "id": v,
                      "short": short if v else "No", "text": GetTxt(B, P, gene) if v else "",
                      "active": bool(v) and active, "note": note if v else ""})

    item(13, "Child module", "child", CHILD_SHORT.get(dna[13], ""), not d.mature,
         "worked until adulthood" if d.mature else "")
    for g, n in ((14, 1), (15, 2)):
        item(g, f"Adult module {n}", "adult", ADULT_SHORT.get(dna[g], ""), d.mature,
             "" if d.mature else "works from adulthood")
    same = bool(DNA_IsTheSameAllTime(B, 9))
    item(8, "All-time module 1", "alltime", alltime_short(dna[8]), True)
    item(9, "All-time module 2", "alltime", alltime_short(dna[9]), not same,
         "the same kind as all-time module 1: no effect" if same else "")
    item(12, "Emergency module", "emergency", emergency_short(dna[12]), True)
    return {"title": "Modules", "blocks": [
        {"type": "picture", "view": _view(world, d.x, d.y), "labels": _labels(d)},
        {"type": "modules", "modules": items},
    ]}


def _logic_tab(d):
    P, dna, B = d.P, d.dna, d.B
    kinds = {1: "the cell itself", 2: "its place", 3: "a look ahead", 4: "its neighbours"}
    sensors = []
    for j in range(1, 5):
        code = dna[20 + j]
        on = 1 <= code <= SENS_LAST
        kind = (1 if code <= SENS_INNER_LAST else 2 if code <= SENS_ENV_LAST else
                3 if code <= SENS_LOOK_LAST else 4)
        cost = d.sensor_cost[j - 1]
        note = (f"{kinds[kind]}; " + ("free" if d.free_sensors else f"-{cost} Energy")) if on else ""
        sensors.append(_field(f"Sensor {j}", f"{code}: {GetSensorInfo(code)}", note, dim=not on))
    decisions = [_field("Decision 1", GetTxt(B, P, 10), dim=not dna[10]),
                 _field("Decision 2", GetTxt(B, P, 11), dim=not dna[11])]
    memory = [_field("Memory", GetTxt(B, P, 16), dim=not dna[16] & 0x0F),
              _field("Remembers now", "yes" if d.memory else "no")]
    move = GetTxt(B, P, 17)
    moves = move != "No"
    nm = int(B["NextMovie"])
    goes, picks = direction_halves(dna[7])
    disc = ", ".join(f"{r['label']} {r['amount']}" for r in d.moves if r["kind"] == STEADY)
    movement = [
        _field("Condition", move, dim=not moves),
        _field("Direction", GetTxt(B, P, 18) if moves else "", dim=not moves),
        _field("Favourite direction: goes", goes, "moves, its children, the look sensors"),
        _field("Favourite direction: picks", picks, "whom it eats, attacks or infects"),
        _field("Move price", d.move_price,
               f"{int(P['BIOMoveEn'])} + {int(P['BIOMoveEnForMass'])} per 1 Mass"),
        _field("Price now", d.move_cost, disc, dim=not moves),
        _field("Last move", "made" if nm >= 0xF0 else "blocked" if 0 < nm < 5 else "none"),
    ]
    talk = dna[19] & 0x0F
    comm = [_field("Channel", dna[20] if talk else "", "only cells on this channel hear it",
                   dim=not talk),
            _field("Condition and strength", GetTxt(B, P, 19), dim=not talk),
            _field("Sent last", MSG_GetMessageOut(B) or "nothing"),
            _field("Received", MSG_GetMessageIn(B) or "nothing")]
    return {"title": "Logic and movement", "blocks": [
        _fields("Sensors", sensors), _fields("Decisions", decisions), _fields("Memory", memory),
        _fields("Movement", movement), _fields("Communication", comm),
    ]}


def cell_info_form(world, x, y):
    """Snapshot for one opening of Details, or None if the position is empty.

    Record the iteration here so a saved snapshot keeps the time of death even
    when the user opens Details much later (user decision, 2026-12-23).
    """
    if not (0 < x <= EnvX and 0 < y <= EnvY) or world.BioMass[x, y]["free"]:
        return None
    d = _Decoded(world, x, y)
    return {"x": x, "y": y, "its": int(world.Its), "title": "Current Cell Info", "tabs": [
        _condition_tab(world, d), _global_tab(d), _energy_tab(d), _modules_tab(world, d),
        _logic_tab(d),
    ]}
