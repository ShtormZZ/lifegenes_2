"""Expected values are derived by hand from LifeGlobals.pas."""
import numpy as np
import pytest

from lifegenes import helpers as h
from lifegenes.constants import EnvX, EnvY
from lifegenes.pascal import seed_rng
from lifegenes.state import BIO_DTYPE


def cell(**dna):
    """A record view with the given genes, e.g. cell(g14=3, g15=7)."""
    a = np.zeros(1, BIO_DTYPE)
    for key, value in dna.items():
        a[0]["DNA"][int(key[1:])] = value
    return a[0]


def mature(b, status=True):
    h.FLAGS_SetMature(b, status)
    return b


# --- flags --------------------------------------------------------------------------

def test_flags_are_independent_bits():
    b = cell()
    h.FLAGS_SetIsNew(b, True)
    h.FLAGS_SetMature(b, True)
    h.FLAGS_SetAttack(b, True)
    h.FLAGS_SetMemory(b, True)
    assert b["BioFlags"] == 0b1111
    h.FLAGS_SetMature(b, False)
    assert b["BioFlags"] == 0b1101
    assert h.FLAGS_GetIsNew(b) and not h.FLAGS_GetMature(b)
    assert h.FLAGS_GetAttack(b) and h.FLAGS_GetMemory(b)


def test_free_flag_is_separate_field():
    b = cell()
    h.FLAGS_SetFree(b, True)
    assert h.FLAGS_GetFree(b) and b["BioFlags"] == 0


def test_mutation_through_grid_view():
    grid = np.zeros((3, 3), BIO_DTYPE)
    h.FLAGS_SetMature(grid[1, 2], True)
    assert grid["BioFlags"][1, 2] == 2 and grid["BioFlags"].sum() == 2


# --- coordinates --------------------------------------------------------------------

@pytest.mark.parametrize("x,pos,expected", [
    (1, 3, EnvX), (EnvX, 4, 1), (10, 3, 9), (10, 4, 11), (10, 1, 10), (10, 2, 10),
])
def test_getx_wraps(x, pos, expected):
    assert h.GetX(x, pos) == expected


@pytest.mark.parametrize("y,pos,expected", [
    (1, 1, 0),        # off the top -> sentinel 0
    (EnvY, 2, 0),     # off the bottom -> sentinel 0
    (10, 1, 9), (10, 2, 11), (10, 3, 10), (10, 4, 10),
])
def test_gety_does_not_wrap(y, pos, expected):
    assert h.GetY(y, pos) == expected


# --- messages -----------------------------------------------------------------------

def test_message_nibbles():
    b = cell()
    h.MSG_SetMessageOut(b, 9)
    assert h.MSG_GetMessageOut(b) == 9 and h.MSG_GetMessageIn(b) == 0
    h.MSG_ResetMessages(b)
    assert b["Messages"] == 0


def test_set_message_in_keeps_message_out():  # Delphi bug #1 fixed
    b = cell()
    h.MSG_SetMessageOut(b, 9)
    h.FLAGS_SetMature(b, True)  # BioFlags must not leak into Messages
    h.MSG_SetMessageIn(b, 5)
    assert h.MSG_GetMessageIn(b) == 5 and h.MSG_GetMessageOut(b) == 9
    h.MSG_SetMessageIn(b, 3)  # weaker message is ignored
    assert h.MSG_GetMessageIn(b) == 5


# --- DNA ----------------------------------------------------------------------------

def test_module_lookup():
    b = cell(g8=5, g9=30, g13=1, g14=3, g15=68)
    assert h.DNA_HaveAlltimeModule(b, 30) and not h.DNA_HaveAlltimeModule(b, 3)
    assert h.DNA_HaveAdultModule(b, 68) and h.DNA_HaveChildModule(b, 1)
    assert h.DNA_HaveAlltimeModuleNum(b, 5) == 8
    assert h.DNA_HaveAlltimeModuleNum(b, 30) == 9
    assert h.DNA_HaveAlltimeModuleNum(b, 1) == 0
    assert h.DNA_HaveAlltimeModuleLong(b, 1, 20) == 5
    assert h.DNA_HaveAlltimeModuleLong(b, 23, 32) == 8
    assert h.DNA_HaveAlltimeModuleLong(b, 54, 58) == 0


def _upkeep(g8, mass, mature_=True, g13=0):
    b = cell(g8=g8, g13=g13)
    h.FLAGS_SetMature(b, mature_)
    b["Mass"] = mass
    return h.BIO_MassUpkeep(b, mature_)


@pytest.mark.parametrize("g8, upkeep", [
    (0, (3, 10, 11, 20, 21)),
    (54, (2, 8, 9, 17, 18)),       # 0.8 * Mass, from Mass 12 plus 1
    (55, (3, 8, 9, 14, 15)),       # 1 + 0.6 * Mass, from Mass 10 plus 2
    (56, (3, 7, 7, 11, 11)),       # 2 + 0.4 * Mass, from Mass 8 plus 3
    (57, (5, 6, 6, 8, 8)),         # 4 + 0.2 * Mass
    (58, (12, 12, 8, 8, 6)),       # 12 up to Mass 10, 8 up to 20, 6 above
])
def test_mass_upkeep(g8, upkeep):
    # user decisions, 2026-09-28 and 2026-09-29
    for mass, want in zip((3, 10, 11, 20, 21), upkeep):
        assert _upkeep(g8, mass) == want


@pytest.mark.parametrize("g8, below, at", [
    (54, (11, 9), (12, 11)),       # round(8.8) = 9; 1 + round(9.6) = 11
    (55, (9, 6), (10, 8)),         # 1 + round(5.4) = 6; 2 + 6 = 8
    (56, (7, 5), (8, 6)),          # 2 + round(2.8) = 5; 3 + round(3.2) = 6
])
def test_mass_upkeep_fixed_part_grows_at_a_mass(g8, below, at):
    for mass, want in (below, at):
        assert _upkeep(g8, mass) == want


@pytest.mark.parametrize("g8, adult", [(0, 10), (54, 8), (58, 12)])
def test_child_14_mass_upkeep_is_free_then_three_until_adult(g8, adult):
    # not in Delphi (user decisions, 2026-09-28; free up to Mass 3, then 3: 2026-10-18)
    b = cell(g8=g8, g13=14)
    b["Mass"] = 3
    assert h.BIO_MassUpkeep(b, False) == 0
    b["Mass"] = 10
    assert h.BIO_MassUpkeep(b, False) == 3
    b["LifeCount"] = 30
    assert h.BIO_MassUpkeep(b, False) == 3
    assert h.BIO_MassUpkeep(b, True) == adult
    b = cell(g8=g8, g13=1)
    b["Mass"] = 10
    assert h.BIO_MassUpkeep(b, False) == adult


def test_adult_module_needs_maturity():
    b = cell(g14=26)
    assert not h.DNA_CheckAdultModule(b, 26)
    assert h.DNA_CheckAdultModule(mature(b), 26)


def test_protections_child_vs_adult():
    child = cell(g13=1, g14=26)
    assert h.DNA_IsAntiPredator(child) and h.DNA_IsAntiPoison(child)
    assert not h.DNA_IsAntiVirus(child) and not h.DNA_IsPoison(child)

    adult = mature(cell(g13=1, g14=26, g15=68))
    assert not h.DNA_IsAntiPredator(adult)
    assert h.DNA_IsAntiPoison(adult) and h.DNA_IsPoison(adult) and h.DNA_IsAntiVirus(adult)


@pytest.mark.parametrize("g14,g15,expected", [(0, 0, 0), (4, 0, 1), (4, 9, 2), (0, 9, 1)])  # bug #4 fixed
def test_count_adult_modules(g14, g15, expected):
    assert h.DNA_CountAdultModules(cell(g14=g14, g15=g15)) == expected


def test_complex_mark():
    assert h.DNA_GetComplexMark(cell()) == 0
    # 2*30 + 20 (DNA4=1) + 7 (DNA5) + 5 + 10*5 + 15 + 20 (DNA17) + 10 + 10 + 10 + 15 (DNA17=7)
    b = cell(g4=1, g5=7, g6=1, g8=1, g9=1, g10=1, g11=1, g12=1, g13=1,
             g14=1, g15=1, g16=2, g17=7, g18=0xBB)
    assert h.DNA_GetComplexMark(b) == (60 + 20 + 7 + 5 + 50 + 15 + 20 + 30 + 15) & 0xFF


def test_complex_mark_communication_bonus():
    assert h.DNA_GetComplexMark(cell(g19=1, g17=21)) == 20 + 20
    assert h.DNA_GetComplexMark(cell(g19=1, g16=18)) == 10 + 20  # DNA16>1 (+10); bug #3 fixed: +20 reachable


def test_complex_mark_saturates():  # bug #3 fixed: no byte wrap-around
    b = cell(g4=1, g5=25, g6=1, g8=1, g9=1, g10=1, g11=1, g12=1, g13=1, g14=1, g15=1,
             g16=18, g17=7, g18=0xBB, g19=1)  # 60+20+25+5+50+15+20+30+15+20 = 260
    assert h.DNA_GetComplexMark(b) == 255


@pytest.mark.parametrize("g8,g9,expected", [
    (5, 12, True),     # both in 1..20
    (5, 23, False),
    (23, 32, True),
    (21, 22, True),    # bug #2 fixed: 21 and 22 form one group
    (60, 60, False),   # out of every range
    (0, 5, False),
])
def test_is_same_alltime(g8, g9, expected):
    assert h.DNA_IsTheSameAllTime(cell(g8=g8, g9=g9), 9) == expected


def test_is_same_alltime_ignores_gene_8():
    assert not h.DNA_IsTheSameAllTime(cell(g8=5), 8)


def test_common_dna():
    assert h.BIO_SetCommonDNA(cell(g3=1, g4=2, g14=4, g15=8)) == 15


# --- lifecycle ----------------------------------------------------------------------

def test_erase_cell():
    b = cell(g2=3)
    b["Energy"], b["Mass"], b["Life"], b["NextMovie"], b["Messages"] = 50, 4, 3, 2, 0x55
    h.FLAGS_SetMemory(b, True)
    h.FLAGS_SetMature(b, True)
    h.BIO_EraseCell(b)
    assert (b["Energy"], b["Mass"], b["Life"], b["NextMovie"], b["Messages"]) == (0, 0, 0, 0, 0)
    assert b["free"] and h.FLAGS_GetIsNew(b) and not h.FLAGS_GetMemory(b)
    assert h.FLAGS_GetMature(b)      # Delphi leaves maturity and DNA untouched
    assert b["DNA"][2] == 3


def test_erase_mass_to_env():
    shape = (4, 4)
    o, co, bi = (np.zeros(shape, np.float32) for _ in range(3))
    h.BIO_EraseCellMassToEnv(o, co, bi, 0, 1, 1)
    h.BIO_EraseCellMassToEnv(o, co, bi, 1, 1, 1)
    assert bi[1, 1] == 1 and o.sum() + co.sum() == 0
    seed_rng(1)
    h.BIO_EraseCellMassToEnv(o, co, bi, 5, 2, 2)
    assert bi[2, 2] == 4 and o[2, 2] + co[2, 2] == 1


@pytest.mark.parametrize("life,mass,expected", [(1, 4, True), (2, 4, False), (0, 1, False), (1, 3, False)])
def test_life_is_low(life, mass, expected):
    b = cell()
    b["Life"], b["Mass"] = life, mass
    assert h.BIO_LifeIsLow(b) == expected


# --- decisions ----------------------------------------------------------------------

def test_decision_zero_byte_is_false():
    assert not h.BIO_DecisionA(True, True, True, True, True, True, 0)
    assert not h.BIO_DecisionB(True, True, True, True, True, True, 0)


@pytest.mark.parametrize("args,dec,expected", [
    ((True, False, True, False, False, False), 1, True),
    ((True, False, True, False, False, False), 1 | 2, False),
    ((True, False, True, False, False, False), 1 | 4, True),
    ((True, False, True, False, False, False), 1 | 4 | 128, False),
    ((False, False, True, False, False, False), 4, True),   # no S1 bit: starts from True
    ((False, False, True, False, False, False), 4 | 64, False),
    ((False, False, False, False, True, True), 16 | 32, True),
])
def test_decision_a_is_and(args, dec, expected):
    assert h.BIO_DecisionA(*args, dec) == expected


@pytest.mark.parametrize("args,dec,expected", [
    ((False, False, True, False, False, False), 1, False),
    ((False, False, True, False, False, False), 1 | 4, True),
    ((False, False, False, False, False, False), 128, True),  # nothing selected, inverted
    ((True, True, False, False, False, False), 64, True),
    ((True, False, False, False, False, False), 64, False),
    ((False, False, False, False, False, True), 32 | 128, False),
])
def test_decision_b_is_or(args, dec, expected):
    assert h.BIO_DecisionB(*args, dec) == expected


# --- misc ---------------------------------------------------------------------------

def test_nibbles():
    assert h.MISC_Left4Bits(0xA7) == 0xA and h.MISC_Right4Bits(0xA7) == 0x7


def test_random_choice():
    seed_rng(3)
    assert {h.MISC_GetRandomFromTwo(4, 9) for _ in range(100)} == {4, 9}
    assert {h.MISC_GetRandomFromThree(1, 2, 3) for _ in range(100)} == {1, 2, 3}


@pytest.mark.parametrize("a,expected", [(3, 3), (12, 2), (24, 4), (31, 1), (44, 4), (0, 0), (5, 0), (40, 0)])
def test_decoded_action(a, expected):
    assert h.DecodedAction(a) == expected


def test_decoded_color():
    assert h.DecodedColor(2) == (240, 0, 0)
    assert h.DecodedColor(44) == (20, 200, 50)
    assert h.DecodedColor(40) == (0, 0, 0)  # bug #5 fixed: same ranges as DecodedAction
    assert h.DecodedColor(99) == (0, 0, 0)


def test_action_pixels():
    # Action 1 (up) draws the column above the centre.
    assert h.GetActionPixOut(5, 2, 1) and not h.GetActionPixOut(5, 7, 1)
    assert h.GetActionPixOut(8, 5, 14) and not h.GetActionPixOut(2, 5, 14)
    # The neighbour above acting downward (2) lights the upper ray of this cell.
    assert h.GetActionPixIn(5, 1, 2, 0, 0, 0)
    assert not h.GetActionPixIn(5, 1, 1, 0, 0, 0)
    assert h.GetActionPixIn(9, 5, 0, 0, 0, 33)
    assert h.GetActionPixIn2(5, 9, 21) and h.GetActionPixIn3(1, 5, 4)


@pytest.mark.parametrize("dec, sensors, kept", [
    (0b0001, (0, 5, 5, 5), False),          # SENSOR1, disabled
    (0b0001 | 128, (0, 5, 5, 5), False),    # NOT(SENSOR1): still never true
    (0b0101 | 16, (0, 5, 0, 5), False),     # SENSOR1, SENSOR3 and MEMORY: both off
    (0b0101, (0, 5, 7, 5), True),           # one of them on: as before
    (64, (0, 0, 5, 5), False),              # SENSOR1 with SENSOR2, both off
    (64, (5, 0, 0, 0), True),
    (16 | 32 | 128, (0, 0, 0, 0), True),    # no sensors: Memory, Message
    (0, (5, 5, 5, 5), True),                # 0 stays 0
])
def test_decision_on_disabled_sensors_is_never_true(dec, sensors, kept):
    # user decision, 2026-10-26
    assert h.DEC_Effective(dec, *sensors) == (dec if kept else 0)
