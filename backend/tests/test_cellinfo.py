"""Current cell panel and window (cellinfo.py). Expected texts follow Unit1.pas."""
import pytest

from lifegenes import cellinfo as ci
from lifegenes import render as R
from lifegenes.environment import ReCalcDNAConsts, ReCalcEnv, set_default_params
from lifegenes.life import EAT_SHARE
from lifegenes.state import World

from test_life import put


@pytest.fixture
def w():
    world = World()
    set_default_params(world.envp)
    ReCalcDNAConsts(world.envp)
    ReCalcEnv(world.envp)
    for chem in (world.EnvO, world.EnvCO, world.EnvBI):
        chem[1:, 1:] = 10
    return world


def P(world):
    return world.envp[0]


def txt(world, B, n):
    return ci.GetTxt(B, P(world), n)


def field(details, label):
    for tab in details["tabs"]:
        for group in tab["groups"]:
            for f in group["fields"]:
                if f["label"] == label:
                    return f["value"]
    raise KeyError(label)


# --- texts ------------------------------------------------------------------------------

def test_sensor_texts():
    assert ci.GetSensorInfo(1) == "No Food"
    assert ci.GetSensorInfo(72) == "Message received"      # typo fixed ("recieved")
    assert ci.GetSensorInfo(154) == "BIOD < O"              # Delphi: "BIOD < CO", like 153
    assert ci.GetSensorInfo(0) == ci.GetSensorInfo(188) == "[Sensor disabled]"


def test_decision_texts():
    assert ci.GetDecision1Info(0) == "DISABLED"
    assert ci.GetDecision1Info(1 | 4) == "SENSOR1 AND SENSOR3"
    assert ci.GetDecision2Info(1 | 32) == "SENSOR1 OR MESSAGE RECEIVED"
    assert ci.GetDecision1Info(64) == "SENSOR1 OR SENSOR2"
    assert ci.GetDecision2Info(2 | 64 | 128) == "NOT(SENSOR2 OR (SENSOR1 AND SENSOR2))"


def test_food_text(w):
    B = put(w, 5, 5, dna={2: 0, 3: 2})                     # metabolism x1
    eco = int(P(w)["BIOECO"])
    assert txt(w, B, 2) == f"2CO -> 1O + 1 Mass ( +{eco} Energy per 1 Light)"
    B = put(w, 5, 5, dna={2: 3, 3: 4})                     # x2: predator
    assert txt(w, B, 2).startswith(f"Predator ( +{EAT_SHARE[4]}% of the victim's Energy;")
    assert ci.GetTxt(B, P(w), 2, title=True).startswith("Food: Predator")
    B = put(w, 5, 5, dna={2: 4, 3: 4})                     # x2: parasite bites 2 Mass
    assert txt(w, B, 2) == ("Parasite (takes 2 Mass from a neighbor that is not a parasite, "
                            f"+{EAT_SHARE[4]}% of the Energy in that Mass)")
    B = put(w, 5, 5, dna={2: 4, 3: 0, 14: 9})              # x0.5: 1 Mass; 9: +30%
    assert txt(w, B, 2) == ("Parasite (takes 1 Mass from a neighbor that is not a parasite, "
                            f"+{EAT_SHARE[0]}% of the Energy in that Mass)")
    assert txt(w, B, 14).endswith(f"+30% of the victim's Energy, {EAT_SHARE[0] + 30}% in all)")


def test_texts_match_the_simulation(w):
    """Texts corrected to what life.Iteration does (docs/delphi-bugs.md #28)."""
    me = int(P(w)["BIOModEnergy"])
    B = put(w, 5, 5, dna={4: 11, 8: 40, 12: 5, 13: 7, 14: 10, 15: 19, 22: 1})
    assert txt(w, B, 4) == "Gemmation if Sensor2 (No Food)"             # Delphi: "Fission"
    assert txt(w, B, 8) == "Mature mass reduction -2 Mature mass, -16 Energy"  # Delphi: -10
    assert txt(w, B, 12) == "If Decision1 then cell converts 1 Health into 4 Energy"
    assert txt(w, B, 13) == "+3 to Shock absorption (-4 Energy)"
    assert txt(w, B, 14).startswith("Min. temperature -10 (from birth)")
    assert txt(w, B, 15).startswith(f"Energy poison: with chance 1 of 2 takes {me * 4} Energy")
    B = put(w, 5, 5, dna={4: 14, 17: 0x01, 18: 0xA0})
    assert txt(w, B, 4) == "Fission if Memory=true"
    assert txt(w, B, 18) == ("go on as it went while the way is free, else to free position "
                             "(favorite) (-3 Energy)")
    # gene 7: where it goes, whom it picks (user decision, 2026-10-16)
    for v, text in ((0x13, "Goes: Up; picks: Left"), (0xF3, "Goes: Left, as it picks; picks: Left"),
                    (0x2F, "Goes: Down; picks: Down, as it goes"),
                    (0xFF, "Goes: Random, as it picks; picks: Random, as it goes")):
        assert txt(w, put(w, 5, 5, dna={7: v}), 7) == text
    assert ci.GetSensorInfo(42) == "Energy < 5 * Move price"     # its own (2026-10-16)
    assert ci.GetSensorInfo(86) == "Has given birth"
    assert ci.GetSensorInfo(169) == "If current preferred cell is free"


def test_family_module_texts(w):
    # child 15, 16 and adult 69..71 (user decision, 2026-09-29); 67, 68 keep their meaning
    B = put(w, 5, 5, dna={13: 15, 14: 69, 15: 71})
    assert txt(w, B, 13) == "Collective defence (+2 to Shock absorption per nearby friendly cell)"
    assert txt(w, B, 14) == "Loner breeder - -50% Childbirth energy if no cells around"
    assert txt(w, B, 15).startswith("Collective guard. With nearby friendly cells, attacks")
    B = put(w, 5, 5, dna={13: 16, 14: 67, 15: 70})
    assert txt(w, B, 13) == "Collective movement (-3 Movement Energy per nearby friendly cell)"
    assert txt(w, B, 14) == "Free sensors"
    assert txt(w, B, 15) == "Collective defence (+2 Shock absorption per nearby friendly cell)"


def test_child_module_texts_2026_09_30(w):
    # 11, 12 cheaper; 17 new (user decision, 2026-09-30)
    B = put(w, 5, 5, dna={13: 11})
    assert txt(w, B, 13) == "Movement Energy discount (-5 Movement Energy, -1 Energy)"
    B = put(w, 5, 5, dna={13: 12})
    assert txt(w, B, 13) == "Movement Energy discount (-10 Movement Energy, -2 Energy)"
    B = put(w, 5, 5, dna={13: 17})
    assert txt(w, B, 13).startswith("Hibernation. With no food")


def test_metabolism_text(w):
    B = put(w, 5, 5, dna={3: 1})
    age = int(P(w)["ConstDNAAge"][1])
    assert txt(w, B, 3) == f"X0.75 Max lifetime:{age}, -2 Min temperature"


def test_movement_texts(w):
    B = put(w, 5, 5, dna={17: (2 << 4) | 2, 18: (1 << 4) | 2, 21: 1})
    assert txt(w, B, 17) == "If No Food"
    assert txt(w, B, 18) == "If No Food then go up else go down"
    B = put(w, 5, 5, dna={17: 0, 18: 0x3F})
    assert txt(w, B, 17) == "No"
    assert txt(w, B, 18) == "go to free position (favorite) (-3 Energy)"


def test_memory_and_communication_texts(w):
    B = put(w, 5, 5, dna={16: (3 << 4) | 7, 19: (5 << 4) | 12})
    assert txt(w, B, 16) == "Remember If no food (Forget chance 1 of 4) (-1 Energy)"
    assert txt(w, B, 19) == "Always (Strength 5) (-1 Energy)"
    B = put(w, 5, 5, dna={16: (10 << 4) | 11, 21: 2, 22: 67})
    assert txt(w, B, 16) == "Remember If Has been Attacked (Forget if Has Fed) (-1 Energy)"


def test_gene_names_without_text(w):
    B = put(w, 5, 5, dna={1: 7})
    assert ci.GetTxt(B, P(w), 1, title=True) == "Group ID"


# --- panel ------------------------------------------------------------------------------

def test_panel_for_an_empty_point(w):
    w.EnvCO[3, 4] = 12.345
    info = ci.show_bio_info(w, 3, 4)
    assert info["cell"] is None and info["env"]["co"] == "12.35" and info["env"]["o"] == "10.00"


def test_panel_for_a_cell(w):
    put(w, 5, 5, dna={2: 1, 8: 34, 9: 40}, Mass=4, Life=3, Energy=77, LifeCount=9, EvoTree=12)
    cell = ci.show_bio_info(w, 5, 5)["cell"]
    assert (cell["mass"], cell["energy"], cell["age"], cell["evo"]) == (4, 77, 9, 12)
    # adulthood: BIOMatureAge - AdultMinus (40 -> 2) + AdultPlus (34 -> 2)
    assert cell["adulthood"] == {"value": 4, "max": int(P(w)["BIOMatureAge"]) - 2 + 2}
    assert cell["health"] == {"value": 3, "max": 4}
    assert [g["n"] for g in cell["dna"]] == list(range(1, 25))
    assert cell["dna"][1]["name"] == "Food" and cell["dna"][1]["group"] == "red"


def test_panel_view_is_the_cell_with_its_neighbours(w):
    import base64
    import numpy as np
    from lifegenes.zoom2 import CELL_DTYPE, F_ALIVE
    put(w, 5, 1, dna={2: 3, 8: 34}, Mass=7, Life=5)       # the top row: no row 0 above
    put(w, 6, 1, dna={2: 1}, Mass=2, Life=2)
    view = ci.show_bio_info(w, 5, 1)["cell"]["view"]
    h = view["header"]
    assert (h["x0"], h["y0"], h["w"], h["h"], h["stride"]) == (4, 0, 3, 3, CELL_DTYPE.itemsize)
    assert h["sun"] == [0, round(float(P(w)["EnvSun"][1]), 1), round(float(P(w)["EnvSun"][2]), 1)]
    recs = np.frombuffer(base64.b64decode(view["cells"]), CELL_DTYPE).reshape(3, 3)
    assert (recs[1, 1]["mass"], recs[1, 1]["food"], recs[1, 1]["at1"]) == (7, 3, 34)
    assert recs[1, 2]["mass"] == 2 and recs[1, 2]["flags"] & F_ALIVE   # the right neighbour
    assert not (recs[0]["flags"] & F_ALIVE).any()           # above the world: empty


def test_temperature_colour_is_clamped():
    # Delphi bug #25 (fixed): cd = round(45 - 20) * 3 + 200 = 275 overflowed the byte
    assert ci._temp_color(45.0) == "#ffffc8"
    assert ci._temp_color(25.0) == "#d7d7c8"                # 5 * 3 + 200 = 215
    assert ci._temp_color(10.0) == "#c8c8e6"                # 10 * 3 + 200 = 230


# --- window -----------------------------------------------------------------------------

def test_window_needs_a_live_cell(w):
    assert ci.cell_info_form(w, 5, 5) is None


def test_window_fields(w):
    put(w, 5, 5, dna={3: 2, 5: 10, 13: 3, 21: 50, 22: 150, 23: 195}, Mass=6, Energy=50)
    d = ci.cell_info_form(w, 5, 5)
    assert [t["title"] for t in d["tabs"]] == ["Global Stats", "Additional modules", "Other", "Sensors"]
    assert field(d, "Mass") == "6"
    assert field(d, "Current Mass Energy consumption") == "-6"
    adult = -int(P(w)["ConstDNATemp"][10]) - 1 - 2 - 3      # temperature, sensors 1+2+3
    assert field(d, "Unconditional Energy consumption - adult") == str(adult)
    assert field(d, "Unconditional Energy consumption - child") == str(adult - 2)  # child module 3
    assert field(d, "Sensor Energy consumption") == "-6"
    assert field(d, "Channel") == ""                        # no communication


def test_omnivore_texts(w):
    # the main food for less Energy, the extra one with Memory (user decision, 2026-10-17)
    from lifegenes import helpers as h
    from lifegenes.constants import OMNI_EXTRA_PCT, OMNI_MAIN_PCT
    B = put(w, 5, 5, dna={2: 8})
    eo, eb = int(P(w)["BIOEO"]), int(P(w)["BIOEB"])
    assert txt(w, B, 2) == (f"Omnivore: 2O -> 1CO + 1 Mass ( +{eo} Energy, -{100 - OMNI_MAIN_PCT}%); "
                            "if it has something to remember: 2BIOD -> 1CO + 1 Mass "
                            f"( +{eb} Energy, -{100 - OMNI_EXTRA_PCT[1]}%)")
    assert txt(w, put(w, 6, 6, dna={2: 12}), 2).endswith(
        f"2CO -> 1O + 1 Mass ( +{int(P(w)['BIOECO'])} Energy per 1 Light, -{100 - OMNI_EXTRA_PCT[5]}%)")
    assert field(ci.cell_info_form(w, 5, 5), "Omnivore eats now") == "Main: O -> CO"
    h.FLAGS_SetMemory(B, True)
    assert field(ci.cell_info_form(w, 5, 5), "Omnivore eats now") == "Extra: BIOD -> CO"
    put(w, 5, 5, dna={2: 1})
    assert field(ci.cell_info_form(w, 5, 5), "Omnivore eats now") == ""


def test_move_price_by_mass(w):
    # BIOMoveEn + BIOMoveEnForMass per 1 Mass, before the discounts (2026-10-16)
    P(w)["BIOMoveEn"] = 30
    P(w)["BIOMoveEnForMass"] = 2
    B = put(w, 5, 5, dna={8: 47, 17: 0x11}, Mass=10)
    assert field(ci.cell_info_form(w, 5, 5), "Move price") == "50"
    assert txt(w, B, 8).startswith("Movement Energy discount. Movement price 28 + 2 per 1 Mass")
    put(w, 5, 5, Mass=10)                                    # does not move: no price
    assert field(ci.cell_info_form(w, 5, 5), "Move price") == ""


def test_window_costs_match_the_simulation(w):
    # not Delphi: 58 pays 8 and child module 14 makes the mass free up to Mass 3, then 3,
    # until adulthood (2026-09-28, 2026-10-18);
    # 45, 46..50 and child modules 1, 2 cost what Iteration takes since 0.2.0
    def mass_cost(**kw):
        put(w, 5, 5, dna={8: 58, 13: 14}, **kw)
        return field(ci.cell_info_form(w, 5, 5), "Current Mass Energy consumption")
    assert mass_cost(Mass=3) == "0"
    assert mass_cost(Mass=6) == "-3"
    assert mass_cost(Mass=6, mature=True) == "-12"           # 58 up to Mass 10
    put(w, 5, 5, dna={8: 45, 9: 47, 13: 1}, Mass=6)
    d = ci.cell_info_form(w, 5, 5)
    adult = -int(P(w)["ConstDNATemp"][25]) - 8 - 1
    assert field(d, "Unconditional Energy consumption - adult") == str(adult)
    assert field(d, "Unconditional Energy consumption - child") == str(adult - 6)
    assert field(d, "Current Mass Energy consumption") == "-6"


def test_extra_lifetime_text_and_cost(w):
    # 2 lifetime per 1 Energy (user decision, 2026-09-30; Delphi: 1 per 2 Energy)
    B = put(w, 5, 5, dna={8: 12, 13: 3})
    assert txt(w, B, 8) == "Extra Lifetime +24 Lifetime, -12 Energy"
    d = ci.cell_info_form(w, 5, 5)
    assert field(d, "Max. Age") == str(int(P(w)["ConstDNAAge"][B["DNA"][3]]) + 24)
    temp = -int(P(w)["ConstDNATemp"][25])
    assert field(d, "Unconditional Energy consumption - adult") == str(temp - 12)


def test_cuckoo_text_and_cost(w):
    # all-time 64 (user decision, 2026-09-29)
    B = put(w, 5, 5, dna={8: 64, 13: 3})
    assert txt(w, B, 8).startswith("Cuckoo - every cell takes it for a friendly cell")
    d = ci.cell_info_form(w, 5, 5)
    temp = -int(P(w)["ConstDNATemp"][25])
    assert field(d, "Unconditional Energy consumption - adult") == str(temp - 2)


def test_free_sensors_alltime_63_text_and_cost(w):
    # -4 Energy (user decision, 2026-10-06; was 8)
    B = put(w, 5, 5, dna={8: 63, 13: 3})
    assert txt(w, B, 8) == "Free sensors (-4 Energy)"
    d = ci.cell_info_form(w, 5, 5)
    temp = -int(P(w)["ConstDNATemp"][25])
    assert field(d, "Unconditional Energy consumption - adult") == str(temp - 4)


def test_mass_module_texts(w):
    B = put(w, 5, 5, dna={8: 54, 9: 58, 13: 14})
    assert txt(w, B, 8) == "Mass maintenance discount -20% Energy per 1 Mass (-1 Energy from Mass 12)"
    assert txt(w, B, 9) == "Fixed Mass maintenance: -12 Energy up to Mass 10, -8 up to 20, -6 above"
    assert txt(w, B, 13) == ("Mass maintenance free up to Mass 3, then 3 Energy until adult, "
                             "all-time modules 54-58 included")
    B = put(w, 5, 5, dna={8: 56, 9: 57})
    assert txt(w, B, 8) == ("Mass maintenance discount -60% Energy per 1 Mass, -2 Energy "
                            "(-3 Energy from Mass 8)")
    assert txt(w, B, 9) == "Mass maintenance discount -80% Energy per 1 Mass, -4 Energy"


def test_window_virus_has_no_children(w):
    # Delphi bug #24 (fixed): Childs/child1/child2 were undefined for reproduction 10
    put(w, 5, 5, dna={4: 10})
    d = ci.cell_info_form(w, 5, 5)
    assert field(d, "Energy cost") == "" and field(d, "Childs Energy") == ""


def test_window_birth_energy_matches_iteration(w):
    # Delphi bug #26 (fixed): the window added t instead of t*10 (Iteration adds t*10)
    put(w, 5, 5, dna={4: 4, 8: 24, 9: 34, 14: 5})           # t = 2, AdultPlus = 2, one module
    birth = int(P(w)["BIOBirthEnergy"])
    e_born = birth + 20 - (2 * birth) // 10
    d = ci.cell_info_form(w, 5, 5)
    assert field(d, "Energy accumulation") == str(e_born)
    assert field(d, "Energy cost") == str(e_born)            # fission: two children
    base = (2 * e_born // 3) // 2
    assert field(d, "Childs Energy") == f"{base} / {base}"


# --- selection --------------------------------------------------------------------------

def test_click_in_world_view_selects_the_cell_under_the_pointer():
    # Delphi bug #23 (fixed): Delphi picked the cell up and to the left
    r = R.View()
    r.set_mode("world", 1)
    assert ci.cell_at(r, 0, 0) == (1, 1)
    assert ci.cell_at(r, 728, 421) == (1457, 843)        # a pixel covers 2 x 2 cells


def test_click_in_world_view_prefers_a_living_cell():
    r = R.View()
    r.set_mode("world", 1)
    w = World()
    assert ci.cell_at(r, 10, 20, w.BioMass) == (21, 41)   # nobody there: top left
    w.BioMass[22, 42]["free"] = False
    assert ci.cell_at(r, 10, 20, w.BioMass) == (22, 42)


def test_click_in_zoom_selects_by_11_pixel_cells():
    r = R.View()
    r.set_zoom(x0=100, y0=50)
    assert ci.zoom_cell_at(r, 0, 0) == (101, 51)
    assert ci.zoom_cell_at(r, 23, 10) == (103, 51)
