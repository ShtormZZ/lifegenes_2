"""Current cell: the side panel and the detailed window.

Delphi: Unit1.pas — ShowBioInfo (panel GroupBox5), GetDNAName, GetTxt, GetSensorInfo,
GetDecision1Info, GetDecision2Info, CellInfoForm (window Form2, CellInfoForm.dfm) and
DoMouseAction (which cell a click selects).

The gene descriptions start from the author's help texts, corrected to say what the
simulation code (life.Iteration, ported from LifeThreads.pas) actually does: numbers,
conditions and targets that differed are fixed and missing amounts added
(docs/delphi-bugs.md, #27 and #28).
"""
import base64

from .constants import (OMNI_EXTRA, OMNI_EXTRA_PCT, OMNI_FIRST, OMNI_LAST, OMNI_MAIN, OMNI_MAIN_PCT,
                        EnvX, EnvY)
from .helpers import (BIO_MassUpkeep, DNA_CountAdultModules, DNA_HaveAdultModule,
                      DNA_HaveAlltimeModule, DNA_HaveAlltimeModuleLong, DNA_IsTheSameAllTime,
                      FLAGS_GetAttack, FLAGS_GetIsNew, FLAGS_GetMature, FLAGS_GetMemory,
                      MSG_GetMessageIn, MSG_GetMessageOut)
from .life import EAT_SHARE, EAT_SHARE_9, OWN_MASS_ENERGY, OWN_MASS_ENERGY_65
from .pascal import pas_div, pas_round
from .render import SCALE, ZOOM, cell_packet

# Delphi: TForm1.GetSensorInfo, corrected to what life._sensor tests: typos ("recieved",
# "Movment"); 42 is "<", not ">"; 154 is BIOD < O (Delphi: "BIOD < CO", like 153); 169
# (free preferred cell) matches the text again since Delphi bug #29 is fixed in the code;
# 86 (set after giving birth) had no text.
SENSOR_INFO = {
    1: "No Food",
    2: "Has Fed",
    3: "No Shock",
    4: "Shock>0",
    5: "Shock>1",
    6: "Shock>2",
    7: "Shock>3",
    8: "Age > Death Age",
    9: "Age > 1/2 Death Age",
    10: "Age > 1/3 Death Age",
    11: "Age > 1/4 Death Age",
    12: "Age < 2",
    13: "Age < 3",
    14: "Age < 4",
    15: "Age < 5",
    16: "Energy < 0",
    17: "Energy < 10",
    18: "Energy < 20",
    19: "Energy < 30",
    20: "Energy < 40",
    21: "Energy < 50",
    22: "Energy < 60",
    23: "Energy < 70",
    24: "Energy < 80",
    25: "Energy < 90",
    26: "Energy < 100",
    27: "Energy > 0",
    28: "Energy > 10",
    29: "Energy > 20",
    30: "Energy > 30",
    31: "Energy > 40",
    32: "Energy > 50",
    33: "Energy > 60",
    34: "Energy > 70",
    35: "Energy > 80",
    36: "Energy > 90",
    37: "Energy > 100",
    # its own move price, by its Mass (2026-10-16)
    38: "Energy > Move price",
    39: "Energy > 2 * Move price",
    40: "Energy > 3 * Move price",
    41: "Energy > 4 * Move price",
    42: "Energy < 5 * Move price",
    43: "Energy > 5 * Mod Energy",
    44: "Energy < 5 * Mod Energy",
    45: "Energy > Adulthood Energy",
    46: "Energy < Adulthood Energy",
    47: "Energy < 1/2 Adulthood Energy",
    48: "Energy > Birth Energy",
    49: "Energy > 2 * Birth Energy",
    50: "Energy < Birth Energy",
    51: "Energy < 1/2 Birth Energy",
    52: "Energy < 1/3 Birth Energy",
    53: "Energy < 1/4 Birth Energy",
    54: "Energy > Virus Energy Decrease",
    55: "Energy < Virus Energy Decrease",
    56: "Health < 50%",
    57: "Health > 50%",
    58: "Health > 1",
    59: "Health > 3",
    60: "Health > 5",
    61: "Health > 7",
    62: "Health > 9",
    63: "Health < 3",
    64: "Health < 5",
    65: "Health < 7",
    66: "Health < 9",
    67: "Has been Attacked",
    68: "Hasn't been Attacked",
    69: "Is Mature",
    70: "Not Mature",
    71: "Message not received",
    72: "Message received",
    73: "Message received (Strength>3)",
    74: "Message received (Strength>6)",
    75: "Message received (Strength>9)",
    76: "Message received (Strength>12)",
    77: "Message received (Strength<3)",
    78: "Message received (Strength<6)",
    79: "Message received (Strength<9)",
    80: "Message received (Strength<12)",
    81: "Can't perform movement",
    82: "Performed movement",
    83: "Not move",
    84: "Memory state",
    85: "NOT(Memory state)",
    86: "Has given birth",
    87: "Mass > 5",
    88: "Mass > 10",
    89: "Mass < 5",
    90: "Mass < 10",
    91: "Random (1 of 2)",
    92: "Random (1 of 3)",
    93: "Random (1 of 4)",
    94: "Random (1 of 5)",
    95: "Random (1 of 6)",
    96: "Random (1 of 7)",
    97: "Random (1 of 8)",
    98: "Random (1 of 9)",
    99: "Random (1 of 10)",
    100: "Random (1 of 11)",
    101: "CO > 5",
    102: "CO > 10",
    103: "CO > 15",
    104: "CO > 20",
    105: "CO > 25",
    106: "CO > 30",
    107: "CO > 35",
    108: "CO > 40",
    109: "CO < 5",
    110: "CO < 10",
    111: "CO < 15",
    112: "CO < 20",
    113: "CO < 25",
    114: "CO < 30",
    115: "CO < 35",
    116: "CO < 40",
    117: "O > 5",
    118: "O > 10",
    119: "O > 15",
    120: "O > 20",
    121: "O > 25",
    122: "O > 30",
    123: "O > 35",
    124: "O > 40",
    125: "O < 5",
    126: "O < 10",
    127: "O < 15",
    128: "O < 20",
    129: "O < 25",
    130: "O < 30",
    131: "O < 35",
    132: "O < 40",
    133: "BIOD > 5",
    134: "BIOD > 10",
    135: "BIOD > 15",
    136: "BIOD > 20",
    137: "BIOD > 25",
    138: "BIOD > 30",
    139: "BIOD > 35",
    140: "BIOD > 40",
    141: "BIOD < 5",
    142: "BIOD < 10",
    143: "BIOD < 15",
    144: "BIOD < 20",
    145: "BIOD < 25",
    146: "BIOD < 30",
    147: "BIOD < 35",
    148: "BIOD < 40",
    149: "O < CO",
    150: "O < BIOD",
    151: "CO < O",
    152: "CO < BIOD",
    153: "BIOD < CO",
    154: "BIOD < O",
    155: "Luminosity > 10",
    156: "Luminosity > 8",
    157: "Luminosity > 6",
    158: "Luminosity > 4",
    159: "Luminosity < 10",
    160: "Luminosity < 8",
    161: "Luminosity < 6",
    162: "Luminosity < 4",
    163: "Temperature > 25",
    164: "Temperature > 15",
    165: "Temperature > 10",
    166: "Temperature < 25",
    167: "Temperature < 15",
    168: "Temperature < 10",
    169: "If current preferred cell is free",
    170: "If current preferred cell has CO>10",
    171: "If current preferred cell has CO>20",
    172: "If current preferred cell has CO>30",
    173: "If current preferred cell has O>10",
    174: "If current preferred cell has O>20",
    175: "If current preferred cell has O>30",
    176: "If current preferred cell has BIOD>10",
    177: "If current preferred cell has BIOD>20",
    178: "If current preferred cell has BIOD>30",
    179: "If current preferred cell has CO<10",
    180: "If current preferred cell has CO<20",
    181: "If current preferred cell has CO<30",
    182: "If current preferred cell has O<10",
    183: "If current preferred cell has O<20",
    184: "If current preferred cell has O<30",
    185: "If current preferred cell has BIOD<10",
    186: "If current preferred cell has BIOD<20",
    187: "If current preferred cell has BIOD<30",
    191: "Biology around > 2",
    192: "Biology around < 2",
    193: "No Biology around",
    194: "Friendly Biology around > 2",
    195: "Friendly Biology around < 2",
    196: "No Friendly Biology around",
    197: "Collective Biology around < 2",
    198: "Collective Biology around > 2",
    199: "No Collective Biology around",
    200: "No Predators around",
    201: "One Predator around",
    202: "Predators around < 2",
    203: "Predators around > 2",
}


def GetSensorInfo(code):
    return SENSOR_INFO.get(int(code), "[Sensor disabled]")


def _decision_info(dec_byte, join, pair):
    """GetDecision1Info (join AND, pair OR) and GetDecision2Info (join OR, pair AND)."""
    parts = []
    for bit, name in ((1, "SENSOR1"), (2, "SENSOR2"), (4, "SENSOR3"), (8, "SENSOR4"),
                      (16, "MEMORY"), (32, "MESSAGE RECEIVED")):
        if dec_byte & bit:
            parts.append(name)
    out = f" {join} ".join(parts)
    if dec_byte & 64:
        out = f"SENSOR1 {pair} SENSOR2" if not out else f"{out} {join} (SENSOR1 {pair} SENSOR2)"
    if dec_byte & 128:
        out = f"NOT({out})"
    return out or "DISABLED"


def GetDecision1Info(dec_byte):
    return _decision_info(int(dec_byte), "AND", "OR")


def GetDecision2Info(dec_byte):
    return _decision_info(int(dec_byte), "OR", "AND")


DNA_NAMES = {
    1: "Group ID", 2: "Food", 3: "Metabolism", 4: "Reproduction", 5: "Minimum temperature",
    6: "Chemical protection", 7: "Favorite direction", 8: "Alltime module 1",
    9: "Alltime module 2", 10: "Decision algorithm 1", 11: "Decision algorithm 2",
    12: "Emergency module", 13: "Child module", 14: "Adult module 1", 15: "Adult module 2",
    16: "Memory", 17: "Movement decision", 18: "Movement direction", 19: "Communication",
    20: "Communication channel", 21: "Sensor 1", 22: "Sensor 2", 23: "Sensor 3", 24: "Sensor 4",
}


def GetDNAName(n):
    return DNA_NAMES.get(n, "")


def _share(d3, extra=0):
    """The % of its victim's Energy an eater with metabolism gene d3 gets
    (life._eaten_energy)."""
    return min(100, int(EAT_SHARE[d3]) + extra)


def _adult_module_text(v, P, mbz, d3):
    me = int(P["BIOModEnergy"])
    bio_def = pas_round(int(P["BioDef"]) / 2.5) & 0xFF  # DefBioAct in Iteration
    adult_en = me * 4 + 25
    eat_own = OWN_MASS_ENERGY + me            # module 25
    eat_own_hungry = OWN_MASS_ENERGY_65 + me  # module 65
    texts = {
        0: "No",
        1: f"Generates extra Energy by Light (+ {me} Energy per every Light more than 6)",
        2: f"Generates extra Energy by Light (+ {me * 2} Energy per every Light more than 9)",
        3: "Predator and poison resistance",
        4: "Sleep if no energy (an Energy deficit down to -20 costs no Health)",
        # 5, 17: less against BIOD (user decision, 2026-10-05)
        5: ("Extra chemical resistance (from birth +3 CO and O, +2 BIOD; adult also "
            f"+{int(P['BioDef'])} CO and O, +5 BIOD)"),
        6: f"Extra lifetime(+{me + 3} Lifetime)",
        7: f"Extra lifetime and energy (+3 Lifetime; +{me} Energy)",
        8: (f"Infinite lifetime for Energy (after Max. Age, when fed: -{me * 3} Energy per "
            "iteration, 1 more per iteration of age above 120)"),
        9: ("Extra Food Energy for predators (predator attacks every iteration; parasite "
            f"and small predator +{EAT_SHARE_9}% of the victim's Energy, "
            f"{_share(d3, EAT_SHARE_9)}% in all)"),
        10: "Min. temperature -10 (from birth); Shock if temperature greater than 15",
        11: (f"Extra Energy from primary food (+{pas_round(me * mbz * 3)} Energy; predators "
             f"and parasite +{me * 2} per 1 Mass eaten)"),
        12: "Reproduction energy discount -25% Childbirth energy",
        13: f"Generates extra Energy if CO greater than {bio_def} (+{me * 3} Energy)",
        14: f"Generates extra Energy if O greater than {bio_def} (+{me * 3} Energy)",
        15: f"Generates extra Energy if BIOD greater than {bio_def} (+{me * 3} Energy)",
        16: f"Generates extra Energy if CO,O,BIOD greater than {bio_def - 2} (+{me * 5} Energy)",
        17: ("Cold adaptation: Min. temperature -5 (from birth). Adult with Metabolism up to "
             "x1,5: +25 Lifetime, +10 CO and O, +5 BIOD chemical resistance, 2 Shock per "
             "degree above 10"),
        18: f"If temperature is 30 or greater, then +{me * 5} Energy, -5 Lifetime",
        # 19, 20: user decision, 2026-09-28 (Delphi: -3 ModEnergy and -1 Health; -6 ModEnergy
        # and -2 Health every iteration for +2 Shock; either poison protected from both)
        19: (f"Energy poison: with chance 1 of 2 takes {me * 4} Energy from a nearby cell "
             "(cells with this module and poison resistant cells are immune)"),
        20: ("Strong poison: with chance 1 of 2 takes 3 Health from a nearby cell, +3 Shock to "
             "itself (cells with this module and poison resistant cells are immune)"),
        21: f"Absorbs surplus of CO if CO is {bio_def} or greater (-1 CO, +1 Mass)",
        22: f"Absorbs surplus of O if O is {bio_def} or greater (-1 O, +1 Mass)",
        23: f"Absorbs surplus of BIOD if BIOD is {bio_def} or greater (-1 BIOD, +1 Mass)",
        24: "Shock resistant (+6 Shock absorption)",
        25: (f"If mass > {int(P['BIOMatureAge'])} - eats its own Mass (+{eat_own} Energy per 1 "
             "Mass, -1 Health)"),
        26: "Virus resistant",
        27: "Regeneration (+2 extra Health points every iteration)",
        28: "Extra Energy If Mass greater than 12 (+1 Energy per every Mass greater than 12, max +30)",
        29: "If Health is full then -33% Childbirth energy",
        30: "If Health is full then +25 Extra Lifetime",
        31: f"If Health is full then +{me * 3} Energy",
        32: (f"When fed, gives Energy to a nearby friendly cell (-{me} Energy, +{me * 5} Energy "
             "to nearby cell)"),
        33: "Heals a nearby friendly cell to full Health",
        34: "If attacked by virus, kills it (-20 Energy per kill)",
        # user decision, 2026-09-28 (Delphi: every iteration with more than 26 Energy, +2 Shock)
        35: ("Killer. When fed with more than 20 Energy this iteration, kills a nearby hostile "
             "cell with chance 1 of 2 (-20 Energy, -3 Energy per Health and per Mass of the "
             "victim, +2 Shock and +1 Shock per 2 Mass of the victim)"),
        36: f"Loner - extra Energy if no cells around (+{me * 10} Energy)",
        # 37, 38, 39, 42: the cluster is the cell's own family (DNA 1), whatever their
        # modules (user decision, 2026-09-29; Delphi: cells with a collective module)
        37: f"Collective cell - extra Energy in cluster (+{me} Energy per nearby friendly cell)",
        38: "Collective healing cell in cluster (+1 Health per nearby friendly cell)",
        39: ("Collective cell - rapid reproduction in cluster (-10% Childbirth energy per nearby "
             "friendly cell)"),
        40: "If no food - pulls 20% of CO from a random neighbor position",
        41: "Free movements",
        42: ("Collective universal cell. Bonus by nearby friendly cell count: 0 - "
             f"-{me} Energy, 1 - -30% Childbirth energy, 2 - +{me * 4} Energy, 3 - +1 Health, "
             f"4 - +{me} Lifetime"),
        43: "+40 Lifetime, if Metabolism x0,5. +20 Lifetime, if Metabolism x0,75.",  # 2026-10-06
        44: f"Food type choice (CO or O) at adulthood based on Sensor4 (Cost {adult_en} Energy)",
        45: ("Food type choice (BIOD -> CO or O) at adulthood based on Sensor4 "
             f"(Cost {adult_en} Energy)"),
        46: (f"Virus module: -3 Health, -{int(P['BIOVirusEnergyDec'])} Energy every iteration "
             "after adulthood; when fed, infects a nearby cell (-50 Energy, -5 Health to it). "
             "Virus resistant cells are immune, modules 34 and 66 fight back (-5 Health)"),
        47: f"Extra Energy for childs +{me * 5 + 10} Energy",
        48: "Vampire - takes 1/3 of the Energy of a hostile neighbor cell and gets 1/4 of it",
        49: "Converts 1CO -> 1O (needs some sunlight)",
        50: "Converts 1O -> 1CO",
        51: "Converts 1BIOD -> 1CO",
        52: "Converts 1BIOD -> 1O",
        53: "Converts 1CO -> 1BIOD (-3 Energy, needs some sunlight)",
        54: "Converts 1O -> 1BIOD (-3 Energy)",
        55: ("Scavenger: eats a hostile neighbor with Health under half its Mass "
             f"(+{_share(d3)}% of its Energy, takes its Mass)"),
        56: ("Scavenger: eats a hostile neighbor with Health under half its Mass "
             f"(+{_share(d3)}% of its Energy, its Mass -> BIOD)"),
        57: (f"Parasite: eats 1 mass from a hostile neighbor (+{_share(d3)}% of the Energy "
             "in that Mass, which it loses)"),
        58: ("If cell has something to remember then kills all cells around without poison "
             "resistance (-4 Health, -1 Health per kill)"),
        59: ("Food type choice (CO or BIOD->CO) at adulthood based on Sensor4 "
             f"(Cost {adult_en} Energy)"),
        60: ("Food type choice (O or BIOD->O) at adulthood based on Sensor4 "
             f"(Cost {adult_en} Energy)"),
        61: ("Food type choice (Predator or Small Predator) at adulthood based on Sensor4 "
             f"(Cost {adult_en} Energy)"),
        62: ("Food type choice (Predator or Parasite) at adulthood based on Sensor4 "
             f"(Cost {adult_en} Energy)"),
        63: ("Collective cell - shares Energy with a weak nearby friendly cell if a Message with "
             f"Strength greater than 4 is received (-{me} Energy, +{me * 4} Energy to it)"),
        64: ("Collective cell - shares Energy with a weak nearby friendly cell if it has "
             f"something to remember (-{me} Energy, +{me * 4} Energy to it)"),
        65: f"If no food - eats its own Mass (+{eat_own_hungry} Energy per 1 Mass, -1 Health)",
        66: "If attacked by virus, kills it (-3 Health)",
        67: "Free sensors",
        # every attacker is poisoned (user decision, 2026-09-30)
        68: ("Poisonous cell. Whoever attacks it is poisoned: a predator that eats it (by food "
             "type, modules 55 and 56) or kills it (module 35) loses 2 Health per 1 Mass of it, "
             "a parasite (by food type, module 57) and the vampire 48 lose 3 Health. Viruses "
             "are immune. Poison resistant: poisons 19, 20, 58 and the guard 71 leave it alone"),
        # 69..71: not in Delphi (user decision, 2026-09-29)
        69: "Loner breeder - -50% Childbirth energy if no cells around",
        70: "Collective defence (+2 Shock absorption per nearby friendly cell)",
        71: ("Collective guard. With nearby friendly cells, attacks a nearby hostile cell every "
             "iteration: -1 Health to it per nearby friendly cell, +3 Shock to itself, 1 less "
             "per nearby friendly cell (poison resistant cells are immune)"),
    }
    return texts.get(v, "")


# All-time modules 54..57: (fixed part, fixed part of heavier cells, from which Mass),
# as helpers.BIO_MassUpkeep pays them
_MASS_UPKEEP_FIXED = {54: (0, 1, 12), 55: (1, 2, 10), 56: (2, 3, 8), 57: (4, 0, 0)}


def _alltime_module_text(v, P):
    if v == 0:
        return "No"
    if 1 <= v <= 20:
        # user decision, 2026-09-30 (Delphi: +{v} Lifetime, -{v * 2} Energy)
        return f"Extra Lifetime +{v * 2} Lifetime, -{v} Energy"
    if v == 21:
        return "Rapid healing +1 Health regeneration, -5 Energy"
    if v == 22:
        return "Rapid healing +2 Health regeneration, -10 Energy"
    if 23 <= v <= 32:
        return f"Energy accumulation before reproduction +{(v - 22) * 10} Childbirth energy"
    if 33 <= v <= 38:
        return f"Rapid reproduction +{v - 32} Mature mass, -{(v - 32) * 10}% Childbirth energy"
    if 39 <= v <= 41:
        k = v - 38
        return f"Mature mass reduction -{k} Mature mass, -{k * 8} Energy"
    if 42 <= v <= 44:
        return f"Shock resistance -{(v - 41) * 2} Shock, -{(v - 41) * 2} Energy"
    if v == 45:
        return "Shock resistance -50% Shock, -8 Energy"
    if 46 <= v <= 50:
        price = int(P["BIOMoveEn"]) - (v - 45)  # Delphi: (v - 45) * 2 (2026-09-30)
        per_mass = int(P["BIOMoveEnForMass"])   # 2026-10-16
        if per_mass:
            price = f"{price} + {per_mass} per 1 Mass"
        upkeep = "no upkeep" if v == 46 else f"-{v - 46} Energy per iteration"
        return f"Movement Energy discount. Movement price {price} Energy per movement, {upkeep}"
    if v == 51:
        return "Mutation resistance - Lowered (-5)"
    if v == 52:
        return "Mutation resistance - Increased (+5)"
    if v == 53:
        return "Mutation resistance - Increased (+10)"
    # helpers.BIO_MassUpkeep (user decisions, 2026-09-28 and 2026-09-29; Delphi: 54..58
    # paid 1..5 plus the share, 58 a flat 5)
    if 54 <= v <= 57:
        fixed, heavy, mass = _MASS_UPKEEP_FIXED[v]
        text = f"Mass maintenance discount -{(v - 53) * 20}% Energy per 1 Mass"
        if fixed:
            text += f", -{fixed} Energy"
        if heavy:
            text += f" (-{heavy} Energy from Mass {mass})"
        return text
    if v == 58:
        return "Fixed Mass maintenance: -12 Energy up to Mass 10, -8 up to 20, -6 above"
    if 59 <= v <= 62:
        return f"Energy accumulation before reproduction +{(v - 58) * 10} Childbirth energy (if Memory)"
    if v == 63:
        return "Free sensors (-4 Energy)"  # 2026-10-06; was 8
    if v == 64:  # not in Delphi (user decision, 2026-09-29)
        return ("Cuckoo - every cell takes it for a friendly cell, whatever its family; it "
                "still knows its own (-2 Energy)")
    return ""


_FOOD = {0: "CO", 1: "O", 2: "BIOD", 5: "BIOD"}
_FOOD_TO = {0: "O", 1: "CO", 2: "CO", 5: "O"}
_FOOD_ENERGY = {0: "BIOECO", 1: "BIOEO", 2: "BIOEB", 5: "BIOEB"}
FOOD_CYCLE = {0: "CO -> O", 1: "O -> CO", 2: "BIOD -> CO", 5: "BIOD -> O"}


def _meal(v, P, mbz, tmp, keep=100):
    """What food 0, 1, 2 or 5 takes and gives; `keep`: the % of the Energy an omnivore
    keeps (user decision, 2026-10-17)."""
    light = " per 1 Light" if v == 0 else ""
    gain = pas_round(int(P[_FOOD_ENERGY[v]]) * mbz)
    less = f", -{100 - keep}%" if keep < 100 else ""
    return f"{tmp}{_FOOD[v]} -> {tmp - 1}{_FOOD_TO[v]} + 1 Mass ( +{gain} Energy{light}{less})"


def omnivore_foods(v):
    """(main food, extra food, % of the Energy kept from each) of omnivore food type v."""
    k = v - OMNI_FIRST
    return int(OMNI_MAIN[k]), int(OMNI_EXTRA[k]), OMNI_MAIN_PCT, int(OMNI_EXTRA_PCT[k])


def food_now(B):
    """Which food an omnivore eats now: the extra one while its Memory flag is set."""
    v = int(B["DNA"][2])
    if not OMNI_FIRST <= v <= OMNI_LAST:
        return ""
    main, extra, _, _ = omnivore_foods(v)
    return f"Extra: {FOOD_CYCLE[extra]}" if FLAGS_GetMemory(B) else f"Main: {FOOD_CYCLE[main]}"

_REPRODUCTION = {
    # 2, 8: the 20 Energy only with the Mass (user decision, 2026-10-01)
    0: "Gemmation", 1: "Gemmation (syngenesis)",
    2: "Gemmation (the child gets +1 Mass for 20 of its Energy, if the parent can spare them)",
    3: "Gemmation (+15 Energy to childs)", 4: "Fission", 5: "Fission (60% energy to first child)",
    6: "Fission (70% energy to first child)", 7: "Fission (80% energy to first child)",
    8: "Fission (each child gets +1 Mass for 20 of its Energy, if the parent can spare them)",
    10: "Virus like",
    13: "Gemmation if Memory=true", 14: "Fission if Memory=true",
}

# resistance above BioDef; 3, 4, 5: user decision, 2026-10-05
_CHEMICAL = {
    0: "No", 1: "Partially CO (+5, -3 Energy)", 2: "Partially O (+5, -3 Energy)",
    3: "Partially O,CO (+3 each, -3 Energy)", 4: "Partially BIOD (+3, -3 Energy)",
    5: "Partially O,CO,BIOD (+2 O and CO, +1 BIOD, -3 Energy)",
    6: "Full CO (-6 Energy)", 7: "Full O (-6 Energy)",
    8: "Full O,CO (-12 Energy)", 9: "Full BIOD (-12 Energy)", 10: "Full O,CO,BIOD (-20 Energy)",
}

# A half of gene 7 (life._like_one); 15 takes the other half's (user decision, 2026-10-16)
_DIRECTION = {
    0: "Random", 1: "Up", 2: "Down", 3: "Left", 4: "Right", 5: "Up or down", 6: "Up or left",
    7: "Up or right", 8: "Down or left", 9: "Down or right", 10: "Left or right",
    11: "Random (except right)", 12: "Random (except left)", 13: "Random (except down)",
    14: "Random (except up)", 15: "As the other",
}


def direction_halves(v):
    """Gene 7: (where the cell goes, whom it picks), each a _DIRECTION text."""
    hi, lo = v >> 4, v & 0x0F
    if hi == 15 and lo == 15:
        return "Random, as it picks", "Random, as it goes"
    if hi == 15:
        return f"{_DIRECTION[lo]}, as it picks", _DIRECTION[lo]
    if lo == 15:
        return _DIRECTION[hi], f"{_DIRECTION[hi]}, as it goes"
    return _DIRECTION[hi], _DIRECTION[lo]

_CHILD = {
    0: "No", 1: "Predator and poison resistance (-1 Energy per 1 Mass)",
    2: "Virus resistance (-1 Energy per 1 Mass)",
    # 3, 4, 6, 13: user decision, 2026-10-05
    3: "+8 CO chemical resistance (-2 Energy)", 4: "+8 O chemical resistance (-2 Energy)",
    5: "+5 BIOD chemical resistance (-3 Energy)",
    6: "+10 CO,O, +5 BIOD chemical resistance (-8 Energy)",
    7: "+3 to Shock absorption (-4 Energy)", 8: "+6 to Shock absorption (-6 Energy)",
    9: "If poor health then cell restores full health (-20 Energy, if it has more)",  # 2026-10-01
    10: "If poor health then heals itself (+1 Health, -5 Energy)",
    # 11, 12: cheaper than all-time 46..50 (user decision, 2026-09-30; Delphi -2, -3 Energy)
    11: "Movement Energy discount (-5 Movement Energy, -1 Energy)",
    12: "Movement Energy discount (-10 Movement Energy, -2 Energy)",
    13: ("+5 CO,O, +3 BIOD chemical resistance, -3 Movement Energy, +2 to Shock absorption "
         "(-10 Energy)"),
    # not in Delphi; free up to Mass 3, then 3 (user decision, 2026-10-18; was 1, then 2)
    14: ("Mass maintenance free up to Mass 3, then 3 Energy until adult, all-time "
         "modules 54-58 included"),
    # 15, 16: not in Delphi (user decision, 2026-09-29)
    15: "Collective defence (+2 to Shock absorption per nearby friendly cell)",
    16: "Collective movement (-3 Movement Energy per nearby friendly cell)",
    # user decision, 2026-09-30
    17: ("Hibernation. With no food, until its Max. Age, the cell does not die: Health does "
         "not fall below 1 (-5 Energy)"),
    # 18, 19: user decision, 2026-10-06
    18: "If no food and Mass<3 then Movement Energy discount (-30 Movement Energy)",
    19: "If no food and Mass<5 then Movement Energy discount (-20 Movement Energy)",
}

_MOVE_TO = {
    0: "go to favorite position", 1: "go up", 2: "go down", 3: "go left", 4: "go right",
    5: "go to random position", 6: "go to random position (except right)",
    7: "go to random position (except left)", 8: "go to random position (except down)",
    9: "go to random position (except up)",
    10: "go on as it went while the way is free, else to free position (favorite) (-3 Energy)",
    11: "go to free position (up) (-3 Energy)", 12: "go to free position (down) (-3 Energy)",
    13: "go to free position (left) (-3 Energy)", 14: "go to free position (right) (-3 Energy)",
    15: "go to free position (favorite) (-3 Energy)",
}


def _condition_text(c, dna, always):
    """The shared 'If ...' table of movement (DNA 17) and communication (DNA 19)."""
    if c == 0:
        return "No"
    if c == 1 or c >= always:
        return "Always"
    if 2 <= c <= 5:
        return "If " + GetSensorInfo(dna[19 + c])
    return {6: "If Decision1", 7: "If Decision2", 8: "If no food",
            9: "If cell has been attacked", 10: "If cell has something to remember",
            11: "If Message received"}[c]


def GetTxt(B, P, n, title=False):
    """Description of gene n of cell B. Delphi: TForm1.GetTxt."""
    dna = [int(v) for v in B["DNA"]]
    v = dna[n]
    mbz = float(P["ConstDNAMbz"][dna[3]])
    tmp = 2 if mbz <= 1 else int(mbz * 2)
    out = ""
    if n in (14, 15):
        out = _adult_module_text(v, P, mbz, dna[3])
    elif n == 2:
        if v in _FOOD:
            out = _meal(v, P, mbz, tmp)
        elif OMNI_FIRST <= v <= OMNI_LAST:
            main, extra, keep_main, keep_extra = omnivore_foods(v)
            out = (f"Omnivore: {_meal(main, P, mbz, tmp, keep_main)}; if it has something to "
                   f"remember: {_meal(extra, P, mbz, tmp, keep_extra)}")
        elif v in (3, 6):
            # a share of the victim's Energy; the prey fights back (user decision, 2026-10-15)
            gain = f"+{_share(dna[3])}% of the victim's Energy"
            out = {3: f"Predator ( {gain}; eats a whole neighbor that is not a "
                      "predator, attacks with chance 1 of 2; a neighbor with more Health fights "
                      "back, 1 of 10 per 1 Health more, unless its Health is under half its "
                      "Mass; beaten off: +1 Shock)",
                   6: f"Small predator ( {gain}; eats a neighbor that is weak, "
                      "smaller or not mature)"}[v]
        elif v == 4:
            # it bites a little and gets a share of the Energy in the bitten Mass, which the
            # neighbor loses (user decision, 2026-10-15)
            bite = 1 if mbz <= 1 else tmp - 2
            out = (f"Parasite (takes {bite} Mass from a neighbor that is not a parasite, "
                   f"+{_share(dna[3])}% of the Energy in that Mass)")
        elif v == 99:
            out = "Super Virus"
    elif n == 3:
        out = f"X{mbz:g} Max lifetime:{int(P['ConstDNAAge'][v])}"
        # 0: -6, 5: +4 (user decision, 2026-10-01; was -5, +3)
        out += {0: ", -6 Min temperature", 1: ", -2 Min temperature", 3: ", +1 Min temperature",
                4: ", +2 Min temperature", 5: ", +4 Min temperature"}.get(v, "")
    elif n == 4:
        s2 = GetSensorInfo(dna[22])
        # Delphi had 11/12 and 13/14 swapped: 11 and 13 give one child (gemmation)
        out = {9: f"If {s2} then Gemmation else Fission", 11: f"Gemmation if Sensor2 ({s2})",
               12: f"Fission if Sensor2 ({s2})"}.get(v, _REPRODUCTION.get(v, ""))
    elif n == 5:
        out = f" +{v} ( -{int(P['ConstDNATemp'][v])} Energy)" if v < 26 else f" +{v}"
    elif n == 6:
        out = _CHEMICAL.get(v, "")
    elif n == 7:
        goes, picks = direction_halves(v)
        out = f"Goes: {goes}; picks: {picks}"
    elif n in (8, 9):
        out = _alltime_module_text(v, P)
    elif n == 10:
        out = GetDecision1Info(v)
    elif n == 11:
        out = GetDecision2Info(v)
    elif n == 12:
        shed_from = int(P["BIOMatureAge"]) * 2  # 2026-10-05
        eat = OWN_MASS_ENERGY
        s3 = GetSensorInfo(dna[23])
        cond = {1: f"If {s3}", 4: f"If {s3}", 7: f"If {s3}", 13: f"If {s3}"}
        for k in (2, 5, 11, 14):
            cond[k] = "If Decision1"
        for k in (3, 6, 12, 15):
            cond[k] = "If Decision2"
        if v == 0:
            out = "No"
        elif v <= 3:
            out = f"{cond[v]} and Mass>{shed_from} then cell eats its own Mass (+{eat} Energy)"
        elif v <= 6:
            out = f"{cond[v]} then cell converts 1 Health into 4 Energy"
        elif v == 7:
            out = f"{cond[v]} then cell dies"
        elif v <= 10:
            out = {8: "If no food then cell dies", 9: "If cell has been attacked then cell dies",
                   10: "If cell has something to remember then cell dies"}[v]
        elif v <= 12:
            out = f"{cond[v]} then cell dies"
        elif v <= 15:
            out = (f"{cond[v]} and Mass<30 then restores full health (-25 Energy, additional -1 "
                   "Energy per 1 Mass; only if it has that Energy)")  # 2026-10-01
    elif n == 13:
        out = _CHILD.get(v, "")
    elif n == 17:
        out = _condition_text(v >> 4, dna, 12)
    elif n == 18:
        then, other = _MOVE_TO[v >> 4], _MOVE_TO[v & 0x0F]
        c = dna[17] & 0x0F
        if c == 0:
            out = other
        elif c == 1 or c >= 12:
            out = then
        else:
            out = f"{_condition_text(c, dna, 12)} then {then} else {other}"
    elif n == 19:
        out = _condition_text(v & 0x0F, dna, 11)
        out += f" (Strength {v >> 4}) (-1 Energy)"
    elif n == 16:
        keep = v >> 4
        if keep <= 9:
            forget = "Forget every next iteration)" if keep == 0 else f"Forget chance 1 of {keep + 1})"
        elif keep <= 13:
            forget = f"Forget if {GetSensorInfo(dna[11 + keep])})"
        else:
            forget = f"Forget if Decision{keep - 13})"
        forget += " (-1 Energy)"
        m = v & 0x0F
        if m == 0:
            out = "No memory"
        elif m <= 4 or 10 <= m <= 13:
            out = f"Remember If {GetSensorInfo(dna[20 + (m if m <= 4 else m - 9)])} ({forget}"
        elif m in (5, 14):
            out = f"Remember If Decision1 ({forget}"
        elif m in (6, 15):
            out = f"Remember If Decision2 ({forget}"
        else:
            what = {7: "no food", 8: "cell has been attacked", 9: "message received"}[m]
            out = f"Remember If {what} ({forget}"
    elif 21 <= n <= 24:
        out = GetSensorInfo(v)
    if title:
        name = GetDNAName(n)
        return f"{name}: {out}" if out else name
    return out


# --- panel (ShowBioInfo) ----------------------------------------------------------------

# Delphi colours of the DNA fields; the web UI maps these groups to theme colours.
DNA_GROUPS = {2: "red", 3: "red", 14: "red", 15: "red", 4: "blue", 5: "blue", 6: "blue",
              13: "fuchsia", 16: "yellow", 17: "yellow", 18: "yellow", 19: "lime", 20: "lime",
              21: "green", 22: "green", 23: "green", 24: "green"}


def _rgb(r, g, b):
    return f"#{r:02x}{g:02x}{b:02x}"


def _light_color(sun):
    cd = min(pas_round(sun * 4 + 200), 255)
    return _rgb(cd, cd, 200)


def _temp_color(temp):
    # Delphi bug #25 (fixed): cd went past 255 when the temperature is more than 18
    # degrees away from 20 ("RangeError!" in the Delphi comment); it is limited to 255.
    cd = pas_round(temp - 20) * 3 + 200 if temp > 20 else pas_round(20 - temp) * 3 + 200
    cd = max(0, min(cd, 255))
    return _rgb(cd, cd, 200) if temp > 20 else _rgb(200, 200, cd)


def show_bio_info(world, x, y):
    """Data of the Current Cell panel for world cell (x, y). Delphi: TForm1.ShowBioInfo."""
    if not (0 < x <= EnvX and 0 < y <= EnvY):
        return None
    P = world.envp[0]
    sun = float(P["EnvSun"][y])
    temp = float(P["EnvTemp"][y])
    info = {
        "x": x, "y": y,
        "env": {
            "co": f"{float(world.EnvCO[x, y]):.2f}", "o": f"{float(world.EnvO[x, y]):.2f}",
            "biod": f"{float(world.EnvBI[x, y]):.2f}",
            "light": f"{sun:.2f}", "light_color": _light_color(sun),
            "temp": f"{temp:.2f}", "temp_color": _temp_color(temp),
        },
        "cell": None,
    }
    if world.BioMass[x, y]["free"]:
        return info
    B = world.BioMass[x, y].copy()
    adult_plus = DNA_HaveAlltimeModuleLong(B, 33, 38)
    adult_minus = DNA_HaveAlltimeModuleLong(B, 39, 41)
    # the cell as the zoom window draws it (cells2.js), with its neighbours as the border
    header, records = cell_packet(world, x, y)
    info["cell"] = {
        "view": {"header": header, "cells": base64.b64encode(records).decode("ascii")},
        "mass": int(B["Mass"]), "energy": int(B["Energy"]), "age": int(B["LifeCount"]),
        "evo": int(B["EvoTree"]),
        "adulthood": {"value": int(B["Mass"]),
                      "max": int(P["BIOMatureAge"]) - adult_minus + adult_plus},
        "health": {"value": int(B["Life"]), "max": int(B["Mass"])},
        "dna": [{"n": n, "value": int(B["DNA"][n]), "name": GetDNAName(n),
                 "text": GetTxt(B, P, n), "group": DNA_GROUPS.get(n, "gray"),
                 "dim": n == 9 and bool(DNA_IsTheSameAllTime(B, 9))}
                for n in range(1, 25)],
    }
    return info


# --- window (CellInfoForm) --------------------------------------------------------------

def cell_info_form(world, x, y):
    """The detailed "Current Cell Info" window. Delphi: TForm1.CellInfoForm, laid out as in
    CellInfoForm.dfm (tabs, groups, labelled fields and check boxes). None if no cell."""
    if not (0 < x <= EnvX and 0 < y <= EnvY) or world.BioMass[x, y]["free"]:
        return None
    P = world.envp[0]
    B = world.BioMass[x, y].copy()
    dna = [int(v) for v in B["DNA"]]
    mass = int(B["Mass"])
    me = int(P["BIOModEnergy"])

    def txt(n):
        return GetTxt(B, P, n)

    # current mass energy consumption
    e_mass = -int(BIO_MassUpkeep(B, FLAGS_GetMature(B)))

    enrgy = 0
    d_age = int(P["ConstDNAAge"][dna[3]])
    t = DNA_HaveAlltimeModuleLong(B, 1, 20)
    if t > 0:
        d_age += t * 2
        enrgy -= t
    enrgy -= int(P["ConstDNATemp"][dna[5]])
    min_temp = dna[5]
    if DNA_HaveAdultModule(B, 10):
        min_temp -= 10
    if DNA_HaveAdultModule(B, 17):
        min_temp -= 5
    min_temp += {0: -6, 1: -2, 3: 1, 4: 2, 5: 4}.get(dna[3], 0)
    if DNA_HaveAlltimeModule(B, 21):
        enrgy -= 5
    if DNA_HaveAlltimeModule(B, 22):
        enrgy -= 10
    if DNA_HaveAlltimeModule(B, 63):
        enrgy -= 4
    if DNA_HaveAlltimeModule(B, 64):
        enrgy -= 2
    if 1 <= dna[6] <= 5:
        enrgy -= 3
    elif dna[6] in (6, 7):
        enrgy -= 6
    elif dna[6] in (8, 9):
        enrgy -= 12
    elif dna[6] == 10:
        enrgy -= 20
    sens_e = 0
    if not (DNA_HaveAlltimeModule(B, 63) or DNA_HaveAdultModule(B, 67)):
        for j in range(1, 5):
            s = dna[20 + j]
            if 1 <= s <= 100:
                sens_e -= 1
            elif 101 <= s <= 190:
                sens_e -= 2
            elif 191 <= s <= 203:
                sens_e -= 3
    enrgy += sens_e

    # birth energy
    birth = int(P["BIOBirthEnergy"])
    mod_num = DNA_CountAdultModules(B)
    t = DNA_HaveAlltimeModuleLong(B, 23, 32)
    adult_plus = DNA_HaveAlltimeModuleLong(B, 33, 38)
    if t == 0:
        e_born = birth if mod_num == 0 or adult_plus == 0 else birth - pas_div(adult_plus * birth, 10)
    else:
        # Delphi bug #26 (fixed): the window added t instead of t*10 here, unlike
        # Iteration, so it showed a wrong birth energy for cells with modules.
        e_born = (birth + t * 10 if mod_num == 0 or adult_plus == 0
                  else birth + t * 10 - pas_div(adult_plus * birth, 10))
    adult_minus = DNA_HaveAlltimeModuleLong(B, 39, 41)
    enrgy -= adult_minus * 8
    # the costs of 45, 46..50 and child modules 1, 2 as in Iteration since 0.2.0 (not Delphi)
    t = DNA_HaveAlltimeModuleLong(B, 42, 45)
    if 0 < t < 4:
        enrgy -= 2 * t
    elif t == 4:
        enrgy -= 8
    enrgy -= max(DNA_HaveAlltimeModuleLong(B, 46, 50) - 1, 0)
    e_adult = enrgy
    enrgy -= {1: mass, 2: mass, 3: 2, 4: 2, 5: 3, 6: 8, 7: 4, 8: 6, 11: 2, 12: 3, 13: 10}.get(dna[13], 0)
    e_child = enrgy

    if DNA_HaveAdultModule(B, 6):
        d_age += me + 3
    if DNA_HaveAdultModule(B, 7):
        d_age += 3
    if DNA_HaveAdultModule(B, 43) and dna[3] == 0:
        d_age += 100
    if DNA_HaveAdultModule(B, 43) and dna[3] == 1:
        d_age += 20
    if DNA_HaveAdultModule(B, 12):
        e_born = pas_div(3 * e_born, 4)

    two_thirds = pas_div(2 * e_born, 3)
    base = pas_div(two_thirds, 2)
    r = dna[4]
    if r in (0, 1, 2, 3, 11, 13):
        childs = 1
    elif r in (4, 5, 6, 7, 8, 9, 12, 14):
        childs = 2
    else:
        # Delphi bug #24 (fixed): viruses (reproduction 10) left Childs, child1 and child2
        # undefined; they don't give birth, so no cost and no children are shown.
        childs = 0
    e_cons = None
    child1 = child2 = None
    if childs:
        e_cons = pas_div(e_born, 3) + base if childs == 1 else e_born
        if r in (0, 1, 4, 9, 11, 12, 13, 14):
            child1 = child2 = base
        elif r in (2, 8):
            child1 = child2 = base - 20
        elif r == 3:
            child1 = base
            if base > 20:
                child1 = base + 15
                e_cons += 20
        elif r == 5:
            child1, child2 = pas_div(3 * two_thirds, 5), pas_div(2 * two_thirds, 5)
        elif r == 6:
            child1, child2 = pas_div(7 * two_thirds, 10), pas_div(3 * two_thirds, 10)
        elif r == 7:
            child1, child2 = pas_div(4 * two_thirds, 5), pas_div(1 * two_thirds, 5)
        if DNA_HaveAdultModule(B, 47):
            child1 += me * 5 + 10
            if child2 is not None:
                child2 += me * 5 + 10
        if childs == 1:
            child2 = None

    def field(label, value, dim=False):
        return {"label": label, "value": "" if value is None else str(value), "dim": dim}

    def flag(label, on):
        return {"label": label, "on": bool(on)}

    nm = int(B["NextMovie"])
    move = txt(17)
    move_price = int(P["BIOMoveEn"]) + max(int(B["Mass"]), 0) * int(P["BIOMoveEnForMass"])
    comm_on = (dna[19] & 0x0F) > 0
    return {
        "x": x, "y": y, "title": "Current Cell Info",
        "tabs": [
            {"title": "Global Stats", "groups": [
                {"title": "Current Stats", "fields": [
                    field("Age", int(B["LifeCount"])), field("Mass", mass),
                    field("Energy", int(B["Energy"])), field("Evolution", int(B["EvoTree"])),
                    field("Health", int(B["Life"])),
                ], "flags": [
                    flag("Movement performed", nm >= 0xF0),   # 2026-10-16: not when it failed
                    flag("Target cell is not free", 0 < nm < 5),
                    flag("Message sent", MSG_GetMessageOut(B) > 0),
                    flag("Message received", MSG_GetMessageIn(B) > 0),
                    flag("Has been attacked", FLAGS_GetAttack(B)),
                    flag("Has been infected", FLAGS_GetIsNew(B) and B["LifeCount"] > 0 and dna[4] == 10),
                    flag("Memory", FLAGS_GetMemory(B)),
                ]},
                {"title": "Global Cell Stats", "fields": [
                    field("Metabolism", txt(3)), field("Max. Age", d_age),
                    field("Min. Temp.", min_temp), field("Primary food type", txt(2)),
                    field("Omnivore eats now", food_now(B)),
                    field("Unconditional Energy consumption - child", e_child),
                    field("Unconditional Energy consumption - adult", e_adult),
                    field("Current Mass Energy consumption", e_mass),
                ]},
                {"title": "Favorite direction", "fields": [
                    field("Where it goes", direction_halves(dna[7])[0]),
                    field("Whom it picks", direction_halves(dna[7])[1]),
                ]},
            ]},
            {"title": "Additional modules", "groups": [
                {"title": "Additional modules", "fields": [
                    field("Chemical protection", txt(6)), field("Min. temperature", txt(5)),
                    field("Alltime 1", txt(8)),
                    # Delphi bug #26 (fixed): Delphi dimmed this by CurBio, the cell last
                    # shown in the panel, not the cell of this window.
                    field("Alltime 2", txt(9), dim=bool(DNA_IsTheSameAllTime(B, 9))),
                    field("Child", txt(13)), field("Adult 1", txt(14)), field("Adult 2", txt(15)),
                    field("Emergency", txt(12)),
                ]},
            ]},
            {"title": "Other", "groups": [
                {"title": "Reproduction", "fields": [
                    field("Type", txt(4)), field("Energy accumulation", e_born),
                    field("Energy cost", e_cons),
                    field("Childs Energy", child1 if child2 is None else f"{child1} / {child2}"),
                ]},
                {"title": "Movement", "fields": [
                    field("Condition", move),
                    field("Direction choice", txt(18) if move != "No" else None),
                    # before the discounts (2026-10-16)
                    field("Move price", move_price if move != "No" else None),
                ]},
                {"title": "Communications", "fields": [
                    # Delphi bug #26 (fixed): the channel was shown even without
                    # communication (the text it tested never equals "No").
                    field("Channel", dna[20] if comm_on else None),
                    field("Condition and strength", txt(19)),
                ]},
                {"title": "Memory", "fields": [field("Memory", txt(16))]},
            ]},
            {"title": "Sensors", "groups": [
                {"title": "Sensors", "fields": [
                    field("Sensor1", txt(21)), field("Sensor2", txt(22)),
                    field("Sensor3", txt(23)), field("Sensor4", txt(24)),
                    field("Decision1", txt(10)), field("Decision2", txt(11)),
                    field("Sensor Energy consumption", sens_e),
                ]},
            ]},
        ],
    }


# --- selection (DoMouseAction) ------------------------------------------------------------

def cell_at(view, px, py, BioMass=None):
    """World cell under pixel (px, py) of the world picture. Delphi: TForm1.DoMouseAction.

    A pixel covers SCALE x SCALE cells: the first living one is picked (row by row), or the
    top left cell if none lives there."""
    # Delphi bug #23 (fixed): Delphi used V_XWin + x, but picture column x shows world
    # cell x + 1, so a click picked the cell up and to the left of the pointer.
    x0 = px * SCALE + 1
    y0 = py * SCALE + 1
    if BioMass is not None:
        for y in range(y0, y0 + SCALE):
            for x in range(x0, x0 + SCALE):
                if not BioMass[x, y]["free"]:
                    return x, y
    return x0, y0


def zoom_cell_at(view, px, py):
    """World cell under pixel (px, py) of the zoom window (11 x 11 pixels per cell).
    Delphi: TForm1.DoMouseAction with V_Type = 0."""
    return (view.V_XWin + min(px // ZOOM, view.cols - 1) + 1,
            view.V_YWin + min(py // ZOOM, view.rows - 1) + 1)
