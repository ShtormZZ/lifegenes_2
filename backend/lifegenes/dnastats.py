"""DNA statistics: how the living cells use every gene, for balance analysis (not in
Delphi). A static snapshot on request (/api/dna-stats, page /dna.html).

For every gene value: how many cells have it (a cell carrying a module in both genes of a
pair, or a sensor code in two slots, counts once) and the mean energy, mass, age and the
share of adults among them. Genes that pack two fields in a byte (7, 16..19) are split into
their 4-bit halves; the decision bytes (10, 11) are shown bit by bit; the group ID (1) as
the families it forms.
"""
import numpy as np

from .cellinfo import (DNA_NAMES, _CHEMICAL, _CHILD, _DIRECTION, _MOVE_TO, _REPRODUCTION,
                       GetSensorInfo, GetTxt, _adult_module_text, _alltime_module_text,
                       direction_halves)
from .constants import FOOD_VIRUS, DNAVar
from .state import BIO_DTYPE

FOOD_NAMES = {0: "CO", 1: "O", 2: "BIOD -> CO", 3: "Predator", 4: "Parasite",
              5: "BIOD -> O", 6: "Small predator",
              # omnivores: main / extra food (2026-10-17)
              7: "Omnivore CO / BIOD -> O", 8: "Omnivore O / BIOD -> CO",
              9: "Omnivore BIOD -> CO / O", 10: "Omnivore BIOD -> O / CO",
              11: "Omnivore BIOD / O -> CO", 12: "Omnivore BIOD / CO -> O",
              99: "Super virus"}
STAGES = ("all", "young", "adult")
MATURE = 2                                     # BioFlags bit (FLAGS_GetMature)


def snapshot(world):
    """What the statistics need from the living cells. Take it under the engine lock."""
    B = world.BioMass[1:, 1:]
    live = ~B["free"]
    return {"dna": B["DNA"][live].copy(), "mass": B["Mass"][live].astype(np.int64),
            "energy": B["Energy"][live].astype(np.int64),
            "age": B["LifeCount"][live].astype(np.int64),
            "adult": (B["BioFlags"][live] & MATURE) != 0,
            "its": int(world.Its), "P": world.envp[0].copy()}


# --- labels -----------------------------------------------------------------------------

def _template(P, n, v):
    """A cell with only gene n set, for GetTxt."""
    B = np.zeros((), BIO_DTYPE)
    B["DNA"][3] = 2                            # metabolism x1: the neutral one
    B["DNA"][n] = v
    return B


def _condition(c, always):
    """The 'If ...' table of genes 17 and 19, with the sensors by slot, not by code."""
    if c == 0:
        return "No"
    if c == 1 or c >= always:
        return "Always"
    if 2 <= c <= 5:
        return f"If Sensor{c - 1}"
    return {6: "If Decision1", 7: "If Decision2", 8: "If no food",
            9: "If cell has been attacked", 10: "If cell has something to remember",
            11: "If Message received"}[c]


def _memory_source(m):
    if m == 0:
        return "No memory"
    names = {1: "Sensor1", 2: "Sensor2", 3: "Sensor3", 4: "Sensor4", 5: "Decision1",
             6: "Decision2", 7: "No food", 8: "Attacked", 9: "Message received"}
    return "Remembers " + names[m if m <= 9 else m - 9]


def _memory_keep(k):
    if k == 0:
        return "Forget every next iteration"
    if k <= 9:
        return f"Forget chance 1 of {k + 1}"
    if k <= 13:
        return f"Forget if Sensor{k - 9}"
    return f"Forget if Decision{k - 13}"


def value_label(n, v, P):
    """Description of value v of gene n, as the cell info shows it, without the parts that
    depend on the cell's other genes."""
    if n in (14, 15):
        return _adult_module_text(v, P, 1.0, 2)   # metabolism x1 (gene 3 = 2)
    if n in (8, 9):
        return _alltime_module_text(v, P)
    if 21 <= n <= 24:
        return GetSensorInfo(v)
    if n == 2:
        return FOOD_NAMES.get(v, str(v))
    if n == 4:
        return {9: "If Sensor2 then Gemmation else Fission", 11: "Gemmation if Sensor2",
                12: "Fission if Sensor2"}.get(v, _REPRODUCTION.get(v, ""))
    if n == 6:
        return _CHEMICAL.get(v, "")
    if n == 7:
        goes, picks = direction_halves(v)
        return f"Goes: {goes}; picks: {picks}"
    if n == 13:
        return _CHILD.get(v, "")
    text = GetTxt(_template(P, n, v), P, n)
    if n == 12:
        text = text.replace(GetSensorInfo(0), "Sensor3")
    return text


# --- counting -----------------------------------------------------------------------------

def _rows(codes, weights, size):
    """Per value: count and sums of the weights (codes: 1-D, one entry per counted cell)."""
    out = {"n": np.bincount(codes, minlength=size)[:size]}
    for k, w in weights.items():
        out[k] = np.bincount(codes, weights=w, minlength=size)[:size]
    return out


def _values(rows, labels, total, first=0):
    """The value list of a chart: share of the cells and the means of the metrics."""
    out = []
    for v in range(first, len(rows["n"])):
        n = int(rows["n"][v])
        item = {"v": v, "label": labels(v).strip(), "n": n, "share": n / total if total else 0.0}
        if n:
            item.update({k: float(rows[k][v]) / n for k in ("energy", "mass", "age", "adult")})
        out.append(item)
    return out


def _unique_per_cell(cols):
    """Codes in several gene slots, each code once per cell (0 = empty slot dropped).
    Returns (codes, index of the cell) for all kept entries."""
    s = np.sort(cols, axis=1)
    keep = s != 0
    keep[:, 1:] &= s[:, 1:] != s[:, :-1]
    cell = np.nonzero(keep)[0]
    return s[keep], cell


def compute(snap, food="all", stage="all", top_sensors=40):
    """The statistics page data for the cells of one food type (or all) and stage."""
    dna = snap["dna"].astype(np.int64)
    sel = np.ones(len(dna), bool)
    if food != "all":
        sel &= dna[:, 2] == int(food)
    if stage == "young":
        sel &= ~snap["adult"]
    elif stage == "adult":
        sel &= snap["adult"]
    dna = dna[sel]
    w = {"energy": snap["energy"][sel].astype(float), "mass": snap["mass"][sel].astype(float),
         "age": snap["age"][sel].astype(float), "adult": snap["adult"][sel].astype(float)}
    total = len(dna)
    P = snap["P"]
    charts = []

    def gene_chart(n, title=None, note=""):
        size = int(DNAVar[n]) + 1
        codes = np.minimum(dna[:, n], size - 1) if n != 2 else _food_code(dna[:, 2])
        rows = _rows(codes, w, size if n != 2 else FOOD_VIRUS + 1)
        labels = (lambda v: FOOD_NAMES[99 if v == FOOD_VIRUS else v]) if n == 2 else (lambda v: value_label(n, v, P))
        charts.append({"id": f"g{n}", "genes": [n], "title": title or DNA_NAMES[n], "note": note,
                       "values": _values(rows, labels, total)})

    def pair_chart(cid, genes, title, note, first=1):
        size = int(DNAVar[genes[0]]) + 1
        codes, cell = _unique_per_cell(dna[:, genes])
        rows = _rows(codes, {k: v[cell] for k, v in w.items()}, size)
        none = np.all(dna[:, genes] == 0, axis=1)
        rows["n"][0] = int(none.sum())
        for k, v in w.items():
            rows[k][0] = v[none].sum()
        charts.append({"id": cid, "genes": list(genes), "title": title, "note": note,
                       "values": _values(rows, lambda v: "None" if v == 0 else value_label(genes[0], v, P),
                                         total, first=0)})

    def nibble_chart(n, high, title, labels):
        codes = (dna[:, n] >> 4) if high else (dna[:, n] & 0x0F)
        rows = _rows(codes, w, 16)
        charts.append({"id": f"g{n}{'h' if high else 'l'}", "genes": [n], "title": title,
                       "note": f"Gene {n}, {'high' if high else 'low'} 4 bits",
                       "values": _values(rows, labels, total)})

    gene_chart(2)
    gene_chart(3)
    gene_chart(4)
    gene_chart(5, note="Minimum temperature the cell stands without shock (before modules)")
    gene_chart(6)
    nibble_chart(7, True, "Favorite direction: where it goes", lambda c: _DIRECTION[c])
    nibble_chart(7, False, "Favorite direction: whom it picks", lambda c: _DIRECTION[c])
    pair_chart("g8_9", (8, 9), "All-time modules",
               "Genes 8 and 9 together: share of cells carrying the module")
    gene_chart(12)
    gene_chart(13, note="Works while the cell is young")
    pair_chart("g14_15", (14, 15), "Adult modules",
               "Genes 14 and 15 together: share of cells carrying the module; they work once adult")
    nibble_chart(16, False, "Memory: what is remembered", _memory_source)
    nibble_chart(16, True, "Memory: when it is forgotten", _memory_keep)
    nibble_chart(17, True, "Movement: when to move", lambda c: _condition(c, 12))
    nibble_chart(17, False, "Movement: which direction rule", lambda c: _condition(c, 12))
    nibble_chart(18, True, "Movement: direction if the rule holds", lambda c: _MOVE_TO[c])
    nibble_chart(18, False, "Movement: direction otherwise", lambda c: _MOVE_TO[c])
    nibble_chart(19, False, "Communication: when to send", lambda c: _condition(c, 11))
    nibble_chart(19, True, "Communication: message strength", lambda c: f"Strength {c}")
    gene_chart(20, note="Cells hear messages only on their own channel")
    charts[-1]["values"] = [dict(r, label=f"Channel {r['v']}") for r in charts[-1]["values"]]

    # sensors: the codes in genes 21..24, each once per cell; the most used ones
    codes, cell = _unique_per_cell(dna[:, 21:25])
    rows = _rows(codes, {k: v[cell] for k, v in w.items()}, 256)
    enabled = [v for v in _values(rows, GetSensorInfo, total, first=1) if v["n"]]
    enabled.sort(key=lambda r: -r["n"])
    charts.append({"id": "g21_24", "genes": [21, 22, 23, 24], "title": "Sensors",
                   "note": f"Genes 21..24 together: share of cells using the sensor "
                           f"(the {top_sensors} most used of {len(enabled)})",
                   "values": enabled[:top_sensors], "sorted": True})
    count = np.zeros(total, np.int64)
    np.add.at(count, cell, 1)
    rows = _rows(count, w, 5)
    charts.append({"id": "nsens", "genes": [21, 22, 23, 24], "title": "Sensors per cell",
                   "note": "Different sensors a cell has (the eyes of the zoom window)",
                   "values": _values(rows, lambda v: f"{v} sensor{'' if v == 1 else 's'}", total)})

    # decision bytes: which parts of the rule are used
    bits = ("Sensor1", "Sensor2", "Sensor3", "Sensor4", "Memory", "Message received",
            "Sensor1 OR/AND Sensor2", "NOT (inverted)")
    for n in (10, 11):
        vals = []
        for b, name in enumerate(bits):
            m = (dna[:, n] >> b) & 1 == 1
            item = {"v": b, "label": name, "n": int(m.sum()),
                    "share": float(m.sum()) / total if total else 0.0}
            if m.any():
                item.update({k: float(v[m].mean()) for k, v in w.items()})
            vals.append(item)
        off = dna[:, n] == 0
        vals.append({"v": 8, "label": "Disabled (0)", "n": int(off.sum()),
                     "share": float(off.sum()) / total if total else 0.0,
                     **({k: float(v[off].mean()) for k, v in w.items()} if off.any() else {})})
        charts.append({"id": f"g{n}", "genes": [n], "title": DNA_NAMES[n],
                       "note": f"Gene {n}: share of cells whose rule uses each part",
                       "values": vals})

    # group ID: families of cells with the same gene 1
    fam = np.bincount(dna[:, 1], minlength=256)
    order = np.argsort(fam)[::-1][:10]
    charts.append({"id": "g1", "genes": [1], "title": "Largest families",
                   "note": "Gene 1 (Group ID): cells with the same value count each other as kin",
                   "values": [{"v": int(v), "label": f"Group {int(v)}", "n": int(fam[v]),
                               "share": float(fam[v]) / total if total else 0.0}
                              for v in order if fam[v]],
                   "sorted": True})

    summary = {"its": snap["its"], "cells": len(snap["dna"]), "selected": total,
               "families": int((fam > 0).sum()),
               "energy": float(w["energy"].mean()) if total else 0.0,
               "mass": float(w["mass"].mean()) if total else 0.0,
               "age": float(w["age"].mean()) if total else 0.0,
               "adult": float(w["adult"].mean()) if total else 0.0}
    return {"summary": summary, "food": food, "stage": stage, "charts": charts,
            "foods": [{"v": k, "label": v} for k, v in FOOD_NAMES.items()]}


def _food_code(f):
    """Food type as a chart index: 0..12, 13 for the Super virus (99)."""
    return np.where(f == 99, FOOD_VIRUS, np.minimum(f, FOOD_VIRUS))
