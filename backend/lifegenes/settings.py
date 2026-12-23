"""World settings: the Settings window (it began as Delphi's ParamsForm).

`SCHEMA` describes the window tab by tab: captions, the range of every slider and the
items of every combo box, so the frontend builds the form from it.

Values use the EnvP field names and meanings (`isDiffusion` is True when diffusion is on).
A field with `invert` is shown as a checkbox with the opposite meaning, like Delphi's
"Disable all diffusion". Fields that are not a single EnvP field:
  DiffON_1..3       EnvP.DiffON[1..3]
  DNAFoodTypeOn_N   EnvP.DNAFoodTypeOn[N]; "Predators" (DNAFoodTypeOn_3) sets 3, 4 and 6,
                    "Omnivores" (DNAFoodTypeOn_7) 7..12
  Gravity           on/off; switching it on sets EnvP.Gravity to 30
`when` enables a field only while another field has one of the listed values. With
`hide`, the field is hidden instead (the season sliders, as in CheckBox2Click).

Left out: Autobalancing (AutoBalancer is not ported) and the hidden cell constructor tab
(TabSheet6, TabVisible = False; its BitBtn3 only redraws a text grid).
"""
from .pascal import pas_round


def _range(key, label, lo, hi, **kw):
    return dict(key=key, label=label, type="range", min=lo, max=hi, step=1, **kw)


def _check(key, label, **kw):
    return dict(key=key, label=label, type="check", **kw)


def _choice(key, label, options, **kw):
    opts = [{"value": v, "label": str(v)} if not isinstance(v, tuple) else
            {"value": v[0], "label": v[1]} for v in options]
    return dict(key=key, label=label, type="choice", options=opts, **kw)


def _group(title, *fields):
    return {"title": title, "fields": list(fields)}


# TrackBar4 positions 0..5: 0 means 0.001, otherwise Position * 0.01 (TrackBar4Change).
DIFF_VALUES = [0.001, 0.01, 0.02, 0.03, 0.04, 0.05]

# Restart the world with random parameters after this many iterations (user decision,
# 2026-10-27)
RESTART_AFTER = [(0, "Never"), (100_000, "100 000"), (500_000, "500 000"),
                 (1_000_000, "1 000 000")]

_ON = [True]
_SEASON = dict(when={"key": "isSeason", "values": _ON}, hide=True)
_DIFFUSION = dict(when={"key": "isDiffusion", "values": _ON})

SCHEMA = [
    {"title": "Substance", "groups": [
        _group(None,
               _range("StartCO", "Carbon dioxide (CO)", 0, 50),
               _range("StartO", "Oxygen (O)", 0, 50),
               _range("StartBIO", "Detritus (BIOD)", 0, 50),
               _check("isDev", "Random filling"),
               # Delphi bug #31 (fixed): enabled by the checkbox, not by its visibility
               _range("BIODevMax", "Dispersion", 1, 10,
                      when={"key": "isDev", "values": _ON}),
               _choice("EnvCreateType", "Pattern",
                       list(enumerate(("Simple", "Planet", "Points", "Noise", "Cell16", "Cell32")))),
               # Delphi bug #32 (fixed): enabled state also follows the pattern on opening
               _choice("EnvCreateMainChem", "Pattern settings",
                       list(enumerate(("No", "CO", "O", "BIOD"))),
                       when={"key": "EnvCreateType", "values": [1, 2]})),
    ]},
    {"title": "Environment", "groups": [
        _group(None,
               dict(_range("Diff", "Diffusion ratio", 0, 5, **_DIFFUSION),
                    values=DIFF_VALUES)),
        _group("Luminosity",
               _range("Sun_Up", "Top", 0, 20),
               _range("Sun_Down", "Bottom", 0, 20)),
        _group("Temperature",
               _range("Temp_Up", "Top", 0, 40),
               _range("Temp_Down", "Bottom", 0, 40)),
        _group(None,
               _check("Flow", "Substance flow", **_DIFFUSION),
               _check("isDiffusion", "Disable all diffusion (faster)", invert=True),
               _check("Gravity", "Gravity"),
               _check("DiffON_1", "Disable CO diffusion", invert=True),
               _check("DiffON_2", "Disable O diffusion", invert=True),
               _check("DiffON_3", "Disable BIOD diffusion", invert=True)),
    ]},
    {"title": "Seasons", "groups": [
        _group(None,
               _check("isSeason", "Seasons"),
               _range("SeasonSun", "Luminosity variation", 0, 10, **_SEASON),
               _range("SeasonTemp", "Temperature variation", 0, 10, **_SEASON),
               _range("SeasonRad", "Radiation variation", 0, 10, **_SEASON),
               _choice("SeasonIts", "Season duration",
                       [100, 200, 300, 400, 500, 1000, 2000, 3000, 4000, 5000],
                       **_SEASON)),
    ]},
    {"title": "Biology", "groups": [
        _group(None,
               _range("BioMut", "Births per 1 mutation", 5, 100),
               _range("BioDef", "Chemical resistance", 5, 50)),
        _group("Food Energy",
               _range("BIOECO", "CO->O (for 1 Light)", 1, 9),
               _range("BIOEO", "O->CO", 5, 50),
               _range("BIOEB", "BIOD->O+CO", 5, 50)),
        _group(None,
               _range("BIOLifeAdd", "Extra Lifetime", 0, 10),
               _range("BIOStoreEn", "Maximum Energy per 1 Mass", 50, 200)),
    ]},
    {"title": "Biology (2)", "groups": [
        _group("Growing",
               _range("BIOMatureAge", "Mature mass", 4, 15),
               _range("BIOMatureEn", "Energy consumption on adulthood", 50, 200)),
        _group("Birth",
               _range("BIOBirthEnergy", "Energy consumption on childbirth", 50, 350)),
        _group("Additional modules",
               _range("BIOModEnergy", "Global energy profit", 0, 6)),
        _group("Movement",
               _range("BIOMoveEn", "Energy consumption for 1 turn", 10, 50),
               _range("BIOMoveEnForMass", "Energy consumption for 1 turn per 1 Mass", 0, 5)),
    ]},
    {"title": "Biology (3)", "groups": [
        _group(None, _check("isViruses", "Allow Viruses"),
               _check("NoMessages", "Disable messages"),
               _choice("RestartAfter", "Restart the world after, iterations", RESTART_AFTER)),
        _group("Food types",
               _check("DNAFoodTypeOn_0", "CO -> O", readonly=True),
               _check("DNAFoodTypeOn_1", "O -> CO"),
               _check("DNAFoodTypeOn_2", "BIOD -> CO"),
               _check("DNAFoodTypeOn_5", "BIOD -> O"),
               _check("DNAFoodTypeOn_3", "Predators"),
               _check("DNAFoodTypeOn_7", "Omnivores")),
        _group("Virus adjust",
               _choice("BIOVirusLifeDec", "Life decrease per turn", [0, 1, 2, 3]),
               _choice("BIOVirusEnergyDec", "Energy decrease per turn", [5, 10, 15, 20, 25]),
               _choice("BIOVirusVictimLifeDec", "Victim life decrease", [0, 1, 2, 3]),
               _choice("BIOVirusVictimDeathChance", "Victim instant death chance, %",
                       [0, 10, 20, 30, 40, 50])),
        _group("Environment penalty",
               _choice("BIOTempPenalty", "Temperature penalty",
                       list(enumerate(("Low", "Medium", "High", "Exponent"))))),
    ]},
]

FIELDS = {f["key"]: f for tab in SCHEMA for g in tab["groups"] for f in g["fields"]}
SEASON_KEYS = ("SeasonSun", "SeasonTemp", "SeasonRad", "SeasonIts")


def _raw(P, key):
    """The EnvP value behind a field."""
    if key.startswith("DiffON_"):
        return bool(P["DiffON"][int(key[7:])])
    if key.startswith("DNAFoodTypeOn_"):
        return bool(P["DNAFoodTypeOn"][int(key[14:])])
    if key == "Gravity":
        return bool(P["Gravity"] > 0)
    v = P[key]
    return bool(v) if FIELDS[key]["type"] == "check" else v


def _form_value(field, raw):
    """What the control shows for an EnvP value (TForm3.FormShow). A slider cannot show a
    value outside its range, so the value is clamped to it (RandomParams gives e.g. StartCO
    up to 63, the slider stops at 50); a combo box value snaps to the nearest item."""
    kind = field["type"]
    if kind == "check":
        return bool(raw)
    if kind == "choice":
        values = [o["value"] for o in field["options"]]
        return min(values, key=lambda v: (abs(v - int(raw)), v))
    if "values" in field:  # Diff: `if Diff < 0.01 then Position := 0 else round(Diff / 0.01)`
        pos = 0 if raw < 0.01 else int(pas_round(float(raw) / 0.01))
        return field["values"][min(max(pos, field["min"]), field["max"])]
    return min(max(int(raw), field["min"]), field["max"])


def read_settings(envp):
    """Values of all fields as the Settings window shows them on opening."""
    P = envp[0]
    return {key: _form_value(f, _raw(P, key)) for key, f in FIELDS.items()}


def validate(changes):
    """Check a {key: value} dict of changed fields; raises ValueError on the first problem.
    Read-only fields are dropped (the "CO -> O" food type cannot be switched off)."""
    out = {}
    for key, value in changes.items():
        f = FIELDS.get(key)
        if f is None:
            raise ValueError(f"unknown setting: {key}")
        kind = f["type"]
        if kind == "check":
            if not isinstance(value, bool):
                raise ValueError(f"{key}: expected true or false")
        elif isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key}: expected a number")
        elif kind == "choice":
            if value not in [o["value"] for o in f["options"]]:
                raise ValueError(f"{key}: must be one of {[o['value'] for o in f['options']]}")
        elif "values" in f:
            match = [v for v in f["values"] if abs(v - value) < 1e-9]
            if not match:
                raise ValueError(f"{key}: must be one of {f['values']}")
            value = match[0]
        else:
            if value != int(value) or not f["min"] <= value <= f["max"]:
                raise ValueError(f"{key}: must be an integer from {f['min']} to {f['max']}")
            value = int(value)
        if not f.get("readonly"):
            out[key] = value
    return out


def apply_settings(envp, changes):
    """Write the form into EnvP, as TForm3.CollectData does. `changes` (validated) replaces
    the fields it names; the others keep what the window shows, so an out-of-range value
    is clamped by any Apply, as in Delphi where the slider rewrites its text field."""
    P = envp[0]
    form = read_settings(envp)
    form.update(changes)
    for key, value in form.items():
        f = FIELDS[key]
        if f.get("readonly") or key in SEASON_KEYS or key == "Gravity":
            continue
        if key.startswith("DiffON_"):
            P["DiffON"][int(key[7:])] = value
        elif key == "DNAFoodTypeOn_3":
            for n in (3, 4, 6):
                P["DNAFoodTypeOn"][n] = value
        elif key == "DNAFoodTypeOn_7":
            for n in range(7, 13):
                P["DNAFoodTypeOn"][n] = value
        elif key.startswith("DNAFoodTypeOn_"):
            P["DNAFoodTypeOn"][int(key[14:])] = value
        else:
            P[key] = value
    if form["isSeason"]:  # hidden season fields are not read
        for key in SEASON_KEYS:
            P[key] = form[key]
    if form["Gravity"] and P["Gravity"] == 0:
        P["Gravity"] = 30
    if not form["Gravity"]:
        P["Gravity"] = 0
