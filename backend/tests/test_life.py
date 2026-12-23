"""Core simulation (life.py, environment.py, simulation.py).

Expected values in the scenario tests are worked out by hand from LifeThreads.pas.
"""
import numpy as np
import pytest
from numba import njit

from lifegenes import helpers as h
from lifegenes import life
from lifegenes.constants import EnvX, EnvY
from lifegenes.environment import DiffuseChem, ReCalcDNAConsts, ReCalcEnv, set_default_params
from lifegenes.pascal import seed_rng
from lifegenes.simulation import Simulation, quadrants
from lifegenes.state import World

WHOLE = (1, 1, EnvX, EnvY)
MID = EnvY // 2  # middle row: light 8.0, temperature 25.0 in the fixture's world


@pytest.fixture
def w():
    """Empty world with default parameters and 10 units of every substance everywhere.
    Light, temperature and seasons are Delphi's (FormShow): the scenarios below are
    written for this mild middle row, not for the harsher defaults of the port."""
    world = World()
    set_default_params(world.envp)
    P = world.envp[0]
    P["Temp_Down"] = 20
    P["Sun_Down"] = 6
    P["isSeason"] = False
    ReCalcDNAConsts(world.envp)
    ReCalcEnv(world.envp)
    for chem in (world.EnvO, world.EnvCO, world.EnvBI):
        chem[1:, 1:] = 10
    seed_rng(123)
    return world


def put(world, x, y, dna=None, mature=False, **fields):
    """Place a living cell. Defaults: mass/life 1, energy 100, DNA3=2 (Mbz 1), DNA5=25."""
    B = world.BioMass[x, y]
    B["free"] = False
    B["BioFlags"] = 0
    values = dict(LifeCount=0, Life=1, Mass=1, Energy=100, EvoTree=1, NextMovie=0, Messages=0, Actions=0)
    values.update(fields)
    for k, v in values.items():
        B[k] = v
    B["DNA"][:] = 0
    B["DNA"][3] = 2
    B["DNA"][5] = 25
    for k, v in (dna or {}).items():
        B["DNA"][k] = v
    h.FLAGS_SetMature(B, mature)
    return B


def run_iteration(world, turn=1):
    napr = np.ones(4, np.int64)
    life.IterationReset(world.BioMass, *WHOLE)
    return life.Iteration(world.BioMass, world.EnvO, world.EnvCO, world.EnvBI, world.envp,
                          *WHOLE, turn, napr, 0)


def cell(world, x, y):
    return world.BioMass[x, y]


# --- neighbour queries --------------------------------------------------------------

def test_is_free_wraps_x_but_not_y(w):
    put(w, EnvX, 5)
    assert life.isUsed(w.BioMass, 0, 5)            # x=0 wraps to EnvX
    assert not life.isFree(w.BioMass, 0, 5)
    assert life.isFree(w.BioMass, EnvX + 1, 5)     # wraps to 1, empty
    assert not life.isFree(w.BioMass, 5, 0)        # off the top
    assert life.isUsedDNA(w.BioMass, 0, 5, 0)      # bug #12 fixed: isUsedDNA wraps too


def test_free_but_new_cell_is_not_free(w):
    h.FLAGS_SetIsNew(cell(w, 5, 5), True)
    assert not life.isFree(w.BioMass, 5, 5)


def test_look_for_near_life_prefers_then_round_robin(w):
    napr = np.ones(4, np.int64)
    assert life.LookForNearLife(w.BioMass, 10, 10, 1, napr, 0) == 0
    put(w, 10, 11)   # below (2)
    put(w, 11, 10)   # right (4)
    assert life.LookForNearLife(w.BioMass, 10, 10, 4, napr, 0) == 4
    # pref 1 is empty: advance Napr from 1 -> 2 (occupied)
    assert life.LookForNearLife(w.BioMass, 10, 10, 1, napr, 0) == 2
    assert life.LookForNearLife(w.BioMass, 10, 10, 1, napr, 0) == 4
    assert life.LookForNearLife(w.BioMass, 10, 10, 1, napr, 0) == 2
    assert napr[0] == 2 and napr[1] == 1  # per-quadrant state


def test_look_for_near_free(w):
    napr = np.ones(4, np.int64)
    for x, y in ((10, 9), (10, 11), (9, 10)):
        put(w, x, y)
    assert life.LookForNearFree(w.BioMass, 10, 10, 1, napr, 0) == 4
    put(w, 11, 10)
    assert life.LookForNearFree(w.BioMass, 10, 10, 1, napr, 0) == 0


def test_look_for_near_partner_picks_healthiest(w):
    put(w, 10, 9, Life=3)
    put(w, 11, 10, Life=7)
    assert life.LookForNearPartner(w.BioMass, 10, 10, 1) == 4
    assert life.LookForNearPartner(w.BioMass, 10, 10, 4) == 4
    assert life.LookForNearPartner(w.BioMass, 30, 30, 1) == 0


def test_collect_module_count_ignores_dead_cells(w):  # bug #11 fixed
    put(w, 10, 9, dna={14: 37})
    B = put(w, 11, 10, dna={15: 63})
    h.BIO_EraseCell(B)  # free now, but its DNA stays
    assert life.BioCollectModuleCount(w.BioMass, 10, 10) == 1


def test_collect_module_count_wraps_x(w):  # bug #12 fixed
    put(w, EnvX, 10, dna={14: 42})
    assert life.BioCollectModuleCount(w.BioMass, 1, 10) == 1


def test_collect_count_is_the_family(w):
    # user decision, 2026-09-29: kin (DNA[1]) whatever their modules (Delphi: any cell with
    # a collective module)
    put(w, 10, 9, dna={1: 7})                          # kin, no module
    put(w, 10, 11, dna={1: 7, 14: 37})                 # kin with a module
    put(w, 9, 10, dna={1: 8, 14: 37})                  # a stranger with a module
    B = put(w, 11, 10, dna={1: 7})
    h.BIO_EraseCell(B)                                 # dead kin
    assert life.BioNearCountRelated(w.BioMass, 10, 10, 7) == 2
    put(w, EnvX, 20, dna={1: 7})                       # X wraps
    assert life.BioNearCountRelated(w.BioMass, 1, 20, 7) == 1


def test_collective_37_counts_kin_not_strangers(w):
    # user decision, 2026-09-29: +ModEnergy per neighbour of its own family
    me = int(w.envp[0]["BIOModEnergy"])
    put(w, 100, MID, dna={1: 7, 2: 1, 14: 37}, mature=True, Mass=5, Life=5, Energy=100)
    put(w, 100, MID - 1, dna={1: 7, 2: 1}, Mass=2, Life=2, Energy=100)             # kin
    put(w, 99, MID, dna={1: 8, 2: 1, 14: 37}, mature=True, Mass=2, Life=2, Energy=100)  # stranger
    put(w, 200, MID, dna={1: 7, 2: 1, 14: 37}, mature=True, Mass=5, Life=5, Energy=100)  # alone
    run_iteration(w)
    assert cell(w, 100, MID)["Energy"] - cell(w, 200, MID)["Energy"] == me


def test_cuckoo_is_kin_for_everyone_and_knows_its_own(w):
    # all-time 64 (user decision, 2026-09-29)
    put(w, 10, 9, dna={1: 8, 8: 64})                   # a cuckoo of family 8
    put(w, 10, 11, dna={1: 9})                         # a stranger
    assert life.BioNearCountRelated(w.BioMass, 10, 10, 7) == 1
    assert life.BioNearCountRelated(w.BioMass, 10, 10, 7) == 1
    put(w, 10, 8, dna={1: 8})                          # the cuckoo's real kin
    put(w, 11, 9, dna={1: 7})
    assert life.BioNearCountRelated(w.BioMass, 10, 9, 8) == 1      # sees only its own


def test_cuckoo_is_spared_and_still_attacks(w):
    w.envp[0]["BIOEO"] = 80                          # killer fed with more than 20 Energy
    free = lambda w: cell(w, 101, MID)["free"]
    assert not _hit(w, {1: 7, 14: 35}, {1: 8, 8: 64}, hit=free)
    assert _hit(w, {1: 7, 8: 64, 14: 35}, {1: 8}, hit=free)


def test_cuckoo_costs_2(w):
    put(w, 100, MID, dna={2: 1, 8: 64}, Mass=5, Life=5, Energy=100)
    put(w, 200, MID, dna={2: 1}, Mass=5, Life=5, Energy=100)
    run_iteration(w)
    assert cell(w, 200, MID)["Energy"] - cell(w, 100, MID)["Energy"] == 2


def test_free_sensors_alltime_63_costs_4(w):
    # user decision, 2026-10-06; was 8. Neither cell has sensors to pay for
    put(w, 100, MID, dna={2: 1, 8: 63}, Mass=5, Life=5, Energy=100)
    put(w, 200, MID, dna={2: 1}, Mass=5, Life=5, Energy=100)
    run_iteration(w)
    assert cell(w, 200, MID)["Energy"] - cell(w, 100, MID)["Energy"] == 4


def _kin_around(w, x, n, kin=7):
    """n living neighbours of family `kin` above and below (x, MID)."""
    for y in (MID - 1, MID + 1)[:n]:
        put(w, x, y, dna={1: kin, 2: 1}, Mass=2, Life=2, Energy=100)


@pytest.mark.parametrize("module, mature", [(15, False), (70, True)])
def test_collective_defence_absorbs_2_shock_per_kin(w, module, mature):
    # child 15 and adult 70 (user decision, 2026-09-29)
    w.envp[0]["BIOMatureEn"] = 255                   # the young stay young
    gene = {13: module} if module == 15 else {14: module}
    for x, genes, kin in ((100, gene, 7), (200, {}, 7), (300, gene, 8)):
        put(w, x, MID, dna={1: 7, 2: 1, **genes}, mature=mature, Mass=20, Life=20, Energy=100)
        w.EnvO[x, MID] = 35 + 14                      # 12 over BioDef: 12 Shock
        _kin_around(w, x, 2, kin)                     # at 300 the neighbours are strangers
    run_iteration(w)
    assert cell(w, 100, MID)["Life"] - cell(w, 200, MID)["Life"] == 2 * 2
    assert cell(w, 300, MID)["Life"] == cell(w, 200, MID)["Life"]


def test_child_16_moves_3_cheaper_per_kin(w):
    # user decision, 2026-09-29; 3, not 6, since 2026-09-30
    w.envp[0]["BIOMatureEn"] = 255
    for x, genes in ((100, {13: 16}), (200, {})):
        # DNA 17 = 0x11: always moves; DNA 18 = 0x40: to the right
        put(w, x, MID, dna={1: 7, 2: 1, 17: 0x11, 18: 0x40, **genes}, Mass=5, Life=5, Energy=100)
        _kin_around(w, x, 2)
    run_iteration(w)
    assert cell(w, 100, MID)["Energy"] - cell(w, 200, MID)["Energy"] == 2 * 3


@pytest.mark.parametrize("module, mass, fed, saved", [
    (18, 2, False, 30), (18, 3, False, 0), (18, 2, True, 0),
    (19, 4, False, 20), (19, 5, False, 0), (19, 4, True, 0),
])
def test_child_18_19_small_hungry_cells_move_cheaper(w, module, mass, fed, saved):
    # user decision, 2026-10-06: 18 -30 below Mass 3, 19 -20 below Mass 5, with no food
    w.envp[0]["BIOMatureEn"] = 255
    w.envp[0]["BIOMoveEn"] = 30                       # a move dearer than the discounts
    w.envp[0]["BIOMoveEnForMass"] = 0
    for x, genes in ((100, {13: module}), (200, {})):
        w.EnvO[x, MID] = 10 if fed else 0             # food 1 eats O
        # DNA 17 = 0x11: always moves; DNA 18 = 0x40: to the right
        put(w, x, MID, dna={2: 1, 17: 0x11, 18: 0x40, **genes}, Mass=mass, Life=mass, Energy=100)
    run_iteration(w)
    a, b = cell(w, 100, MID), cell(w, 200, MID)
    assert a["NextMovie"] and b["NextMovie"]           # both moved
    assert a["Energy"] - b["Energy"] == saved


def test_child_module_gene_goes_up_to_19():
    from lifegenes.constants import DNAVar
    assert DNAVar[13] == 19


def _starve(w, x, **fields):
    """A young O-eater (food 1) with no O under it, no Energy and 1 Health: it starves."""
    w.EnvO[x, MID] = 0
    values = dict(Mass=3, Life=1, Energy=0)
    values.update(fields)
    return put(w, x, MID, **values)


def test_child_17_hibernates_without_food(w):
    # user decision, 2026-09-30: no food -> Health stays at least 1 for 5 Energy
    _starve(w, 100, dna={2: 1, 13: 17})
    _starve(w, 200, dna={2: 1})
    run_iteration(w)
    assert not cell(w, 100, MID)["free"] and cell(w, 100, MID)["Life"] == 1
    assert cell(w, 200, MID)["free"]                     # starved to death


def test_child_17_does_not_save_the_old_or_the_adult(w):
    age = int(w.envp[0]["ConstDNAAge"][2])               # DNA 3 = 2: lifetime 16
    _starve(w, 100, dna={2: 1, 13: 17}, LifeCount=age - 1)     # the last young iteration
    _starve(w, 200, dna={2: 1, 13: 17}, LifeCount=age)         # old
    _starve(w, 300, dna={2: 1, 13: 17}, mature=True)           # child modules are for the young
    run_iteration(w)
    assert not cell(w, 100, MID)["free"]
    assert cell(w, 200, MID)["free"] and cell(w, 300, MID)["free"]


def test_child_17_costs_5_only_without_food(w):
    for x, genes in ((100, {13: 17}), (200, {})):
        put(w, x, MID, dna={2: 1, **genes}, Mass=3, Life=3, Energy=100)          # fed
        _starve(w, x + 300, dna={2: 1, **genes}, Life=3, Energy=100)             # not fed
    run_iteration(w)
    assert cell(w, 100, MID)["Energy"] == cell(w, 200, MID)["Energy"]
    assert cell(w, 500, MID)["Energy"] - cell(w, 400, MID)["Energy"] == 5


@pytest.mark.parametrize("module, upkeep", [(11, 1), (12, 2)])
def test_child_11_12_move_discount_upkeep(w, module, upkeep):
    # cheaper than all-time 46..50 (user decision, 2026-09-30; Delphi 2 and 3)
    put(w, 100, MID, dna={2: 1, 13: module}, Mass=3, Life=3, Energy=100)
    put(w, 200, MID, dna={2: 1}, Mass=3, Life=3, Energy=100)
    run_iteration(w)
    assert cell(w, 200, MID)["Energy"] - cell(w, 100, MID)["Energy"] == upkeep


def test_adult_69_loner_breeds_for_half(w):
    # user decision, 2026-09-29: Childbirth energy 250 -> 125 when no cells around
    w.envp[0]["BioMut"] = 0
    for x, module, neighbour in ((100, 69, False), (200, 67, False), (300, 69, True)):
        put(w, x, MID, dna={2: 0, 7: 0x11, 14: module}, mature=True, Mass=5, Life=5, Energy=200)
        if neighbour:
            put(w, x, MID + 1, dna={1: 9, 2: 0}, Mass=2, Life=2, Energy=100)
    run_iteration(w)
    assert not cell(w, 100, MID - 1)["free"]          # alone: born for half
    assert cell(w, 200, MID - 1)["free"]              # 67 (free sensors): 250 needed
    assert cell(w, 300, MID - 1)["free"]              # not alone


@pytest.mark.parametrize("kin", [1, 2])
def test_adult_71_bites_strangers_with_the_family(w, kin):
    # user decision, 2026-09-29: -1 Health to a stranger per kin neighbour, 4 - kin Shock
    for x, genes in ((100, {14: 71}), (200, {})):
        put(w, x, MID, dna={1: 7, 2: 1, 7: 0x44, **genes}, mature=True, Mass=20, Life=12, Energy=100)
        put(w, x + 1, MID, dna={1: 8, 2: 1}, Mass=10, Life=8, Energy=100)   # stranger, right
        _kin_around(w, x, kin)
    run_iteration(w)
    assert cell(w, 101, MID)["Actions"] == 53
    # the attack flag may add 1 Shock if the victim acts after the bite
    assert cell(w, 201, MID)["Life"] - cell(w, 101, MID)["Life"] in (kin, kin + 1)
    assert cell(w, 200, MID)["Life"] - cell(w, 100, MID)["Life"] == 4 - kin


def test_adult_71_needs_the_family_and_spares_it(w):
    for x, right, kin in ((100, 8, 0), (200, 7, 1), (300, 8, 1)):
        put(w, x, MID, dna={1: 7, 2: 1, 7: 0x44, 14: 71}, mature=True, Mass=20, Life=12, Energy=100)
        young = {13: 1} if x == 300 else {}           # poison resistant child
        put(w, x + 1, MID, dna={1: right, 2: 1, **young}, Mass=10, Life=8, Energy=100)
        _kin_around(w, x, kin)
    run_iteration(w)
    for x in (100, 200, 300):
        assert cell(w, x + 1, MID)["Actions"] != 53, x


def test_partner_ignores_empty_and_sick(w):  # bug #10 fixed
    put(w, 10, 9, Life=-2)
    assert life.LookForNearPartner(w.BioMass, 10, 10, 1) == 0
    put(w, 11, 10, Life=2)
    assert life.LookForNearPartner(w.BioMass, 10, 10, 2) == 4


def test_messages_wrap_x(w):  # bug #12 fixed
    B = put(w, 1, 10, dna={20: 5})
    h.MSG_SetMessageOut(B, 4)
    put(w, EnvX, 10, dna={20: 5})
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 1)
    assert h.MSG_GetMessageIn(cell(w, EnvX, 10)) == 4


def test_predator_and_near_counts(w):
    put(w, 10, 9, dna={2: 3})
    put(w, 10, 11, dna={2: 6, 1: 7})
    put(w, 9, 10, dna={1: 7})
    assert life.BioPredatorCount(w.BioMass, 10, 10) == 2
    assert life.BioNearCount(w.BioMass, 10, 10) == 3
    assert life.BioNearCountRelated(w.BioMass, 10, 10, 7) == 2


# --- movement -----------------------------------------------------------------------

def test_life_move_moves_and_marks(w):
    put(w, 10, 10, NextMovie=4, Energy=55, Mass=3)
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 1)
    assert cell(w, 10, 10)["free"] and cell(w, 10, 10)["Mass"] == 0
    moved = cell(w, 11, 10)
    assert not moved["free"] and moved["Energy"] == 55 and moved["Mass"] == 3
    assert moved["NextMovie"] == 0xF4  # moved flag, won't move again this turn


def test_life_move_blocked(w):
    put(w, 10, 10, NextMovie=1)
    put(w, 10, 9)
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 1)
    assert not cell(w, 10, 10)["free"]


def test_life_move_not_off_the_top(w):
    put(w, 10, 1, NextMovie=1)
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 1)
    assert not cell(w, 10, 1)["free"]


def _moves(w, taken, mass=5):
    """A cell at (100, MID) that moves right (DNA 17 = 0x11: always; 18 = 0x40: right) and
    one at (200, MID) that does not move; with `taken`, a cell where the first one goes.
    Returns (moved, the Energy the first one has less after the life phase and the moves,
    the price of its move: BIOMoveEn + BIOMoveEnForMass per 1 Mass it had then)."""
    w.envp[0]["BIOBirthEnergy"] = 5000                   # adults that do not give birth
    if taken:
        put(w, 101, MID, dna={2: 1})
    for x, move in ((100, {17: 0x11, 18: 0x40}), (200, {})):
        put(w, x, MID, dna={2: 1, **move}, mature=True, Mass=mass, Life=mass, Energy=400)
    run_iteration(w)
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 1)
    moved = bool(cell(w, 100, MID)["free"])
    a = cell(w, 101 if moved else 100, MID)
    P = w.envp[0]
    price = int(P["BIOMoveEn"]) + int(a["Mass"]) * int(P["BIOMoveEnForMass"])   # fed: + 1
    return moved, int(cell(w, 200, MID)["Energy"]) - int(a["Energy"]), price


@pytest.mark.parametrize("taken", [False, True])
def test_a_move_costs_its_price_and_a_failed_one_a_quarter(w, taken):
    # the push costs 1/4: 3/4 comes back (user decision, 2026-10-16; before, all of it)
    moved, paid, price = _moves(w, taken)
    assert moved == (not taken) and paid == (price // 4 if taken else price)
    if taken:
        assert cell(w, 100, MID)["NextMovie"] == 4 and cell(w, 100, MID)["MoveCost"] == 0


@pytest.mark.parametrize("per_mass, mass", [(0, 5), (1, 5), (3, 5), (3, 20), (5, 60)])
def test_a_move_costs_more_per_mass(w, per_mass, mass):
    # BIOMoveEn + BIOMoveEnForMass per 1 Mass (user decision, 2026-10-16); 20 + 5 * 61 = 325
    # does not fit the byte MoveCost was
    w.envp[0]["BIOMoveEnForMass"] = per_mass
    moved, paid, price = _moves(w, False, mass)
    assert moved and paid == price == int(w.envp[0]["BIOMoveEn"]) + (mass + 1) * per_mass
    _, paid, price = _moves(w, True, mass)
    assert paid == price // 4


def test_a_move_off_the_world_costs_a_quarter(w):
    w.envp[0]["BIOMatureEn"] = 255
    for x, move in ((100, {17: 0x11, 18: 0x10}), (200, {})):   # up, from the top row
        put(w, x, 1, dna={2: 1, **move}, Mass=5, Life=5, Energy=200)
    run_iteration(w)
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 1)
    assert not cell(w, 100, 1)["free"]
    P = w.envp[0]
    price = int(P["BIOMoveEn"]) + int(cell(w, 100, 1)["Mass"]) * int(P["BIOMoveEnForMass"])
    assert cell(w, 200, 1)["Energy"] - cell(w, 100, 1)["Energy"] == price // 4


def test_adult_41_moves_free_with_little_energy(w):
    # it needed BIOMoveEn + 10 Energy for a free move before (user decision, 2026-10-16)
    w.envp[0]["BIOMatureEn"] = 255
    put(w, 100, MID, dna={2: 1, 14: 41, 17: 0x11, 18: 0x40}, mature=True, Mass=5, Life=5, Energy=20)
    put(w, 200, MID, dna={2: 1, 14: 41}, mature=True, Mass=5, Life=5, Energy=20)
    put(w, 300, MID, dna={2: 1, 17: 0x11, 18: 0x40}, mature=True, Mass=5, Life=5, Energy=20)
    w.EnvO[100, MID] = w.EnvO[200, MID] = w.EnvO[300, MID] = 0     # no food: 15 Energy at the move
    run_iteration(w)
    assert cell(w, 100, MID)["NextMovie"] == 4 and cell(w, 300, MID)["NextMovie"] == 0
    assert cell(w, 100, MID)["Energy"] == cell(w, 200, MID)["Energy"]


def test_the_place_left_keeps_nothing_of_the_cell(w):
    B = put(w, 10, 10, NextMovie=4, Mass=3, Life=3, MoveCost=20, Actions=4)
    h.FLAGS_SetAttack(B, True)
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 1)
    old, new = cell(w, 10, 10), cell(w, 11, 10)
    assert old["free"] and not h.FLAGS_GetAttack(old) and old["Actions"] == 0
    # what the move took stays with the cell until its next turn (Move price graph, 2026-10-17)
    assert h.FLAGS_GetAttack(new) and new["Actions"] == 4 and new["MoveCost"] == 20


def test_gravity_pulls_down(w):
    w.envp[0]["Gravity"] = 1  # random(1) == 0 always
    put(w, 10, 10)
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 2)
    assert cell(w, 10, 10)["free"] and not cell(w, 10, 11)["free"]


def test_messages_reach_same_channel_only(w):
    B = put(w, 10, 10, dna={20: 5})
    h.MSG_SetMessageOut(B, 7)
    put(w, 10, 9, dna={20: 5})
    put(w, 10, 11, dna={20: 6})
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 1)
    assert h.MSG_GetMessageIn(cell(w, 10, 9)) == 7
    assert h.MSG_GetMessageIn(cell(w, 10, 11)) == 0


def test_disabled_messages_are_not_delivered(w):
    # "Disable messages" (user decision, 2026-10-26)
    w.envp[0]["NoMessages"] = True
    B = put(w, 10, 10, dna={20: 5})
    h.MSG_SetMessageOut(B, 7)
    put(w, 10, 9, dna={20: 5})
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 1)
    assert h.MSG_GetMessageIn(cell(w, 10, 9)) == 0


def test_disabled_messages_are_still_sent_and_paid_for(w):
    energy = []
    for off in (False, True):
        w.envp[0]["NoMessages"] = off
        for chem in (w.EnvO, w.EnvCO, w.EnvBI):
            chem[1:, 1:] = 10
        seed_rng(5)
        put(w, 10, 10, mature=True, Mass=5, Life=5, Energy=150, dna={19: (6 << 4) | 1, 20: 5})
        run_iteration(w)
        B = cell(w, 10, 10)
        assert h.MSG_GetMessageOut(B) == 6
        energy.append(int(B["Energy"]))
    assert energy[0] == energy[1]


# --- iteration scenarios ------------------------------------------------------------

def test_producer_feeds_and_matures(w):
    put(w, 100, MID, dna={2: 0})
    assert run_iteration(w) == 1
    B = cell(w, 100, MID)
    # CO->O: eats 2 CO, releases 1 O, +1 mass. Energy: -1 (mass upkeep) + round(5*8.0*1) = +39.
    assert w.EnvCO[100, MID] == 8 and w.EnvO[100, MID] == 11
    assert B["Mass"] == 2 and B["Life"] == 2 and B["LifeCount"] == 1
    # no adult modules -> matures at once for BIOMatureEn = 50
    assert h.FLAGS_GetMature(B) and B["Energy"] == 100 + 39 - 50


def test_look_in_dir_free(w):  # bug #29 fixed: sensor 169 is "preferred cell is free"
    put(w, 50, MID)
    assert life.LookInDir(w.BioMass, w.EnvO, w.EnvCO, w.EnvBI, 50, MID, 1, 0, 0)
    put(w, 50, MID - 1)                                 # the cell above (pos 1) is taken
    assert not life.LookInDir(w.BioMass, w.EnvO, w.EnvCO, w.EnvBI, 50, MID, 1, 0, 0)


def test_direction_10_goes_on_while_the_way_is_free(w):
    # user decision, 2026-10-16; before, a new direction every 4 iterations of life, which
    # went up, down, left, right: nowhere. DNA17 = 0x11: always move, take the high half of
    # DNA18 = 10. Gene 7 = 0x10: the favourite place to go is up.
    for x, last in ((100, 0xF4), (200, 0xF4), (300, 0x04), (400, 0)):
        put(w, x, MID, dna={7: 0x10, 17: 0x11, 18: 0xA0}, Mass=5, Life=5, Energy=200,
            NextMovie=last)
    put(w, 201, MID)                                   # the way on is taken
    run_iteration(w)
    nm = [int(cell(w, x, MID)["NextMovie"]) for x in (100, 200, 300, 400)]
    assert nm == [4, 1, 1, 1]          # on to the right; else a free place, up first
    e = [int(cell(w, x, MID)["Energy"]) for x in (100, 200, 300, 400)]
    assert e[0] - e[1] == e[0] - e[2] == e[0] - e[3] == 3   # looking costs 3, going on not


def test_old_cell_dies_and_returns_mass(w):
    put(w, 100, MID, dna={2: 1}, Mass=5, Life=5, LifeCount=100)
    before = w.EnvBI[100, MID] + w.EnvCO[100, MID] + w.EnvO[100, MID]
    assert run_iteration(w) == 0
    B = cell(w, 100, MID)
    assert B["free"] and B["Mass"] == 0
    # fed once (mass 6: O 2 -> CO 1), then all 6 mass back: 5 BIOD + 1 CO or O
    after = w.EnvBI[100, MID] + w.EnvCO[100, MID] + w.EnvO[100, MID]
    assert after == pytest.approx(before + 5)
    assert w.EnvBI[100, MID] == 10 + 5


def test_gemmation_creates_child(w):
    w.envp[0]["BioMut"] = 0  # EnvCurRad = 0: no mutations
    parent = put(w, 100, MID, dna={2: 0, 7: 0x11, 14: 0}, mature=True, Mass=5, Life=5, Energy=400)
    parent_dna = parent["DNA"].copy()
    assert run_iteration(w) == 2
    child = cell(w, 100, MID - 1)  # DNA7=0x11: favourite direction up
    assert not child["free"] and h.FLAGS_GetIsNew(child)
    assert child["Mass"] == 1 and child["Life"] == 1 and child["EvoTree"] == 1
    assert (child["DNA"][2:] == parent_dna[2:]).all()
    assert child["DNA"][1] == h.BIO_SetCommonDNA(child)
    assert cell(w, 100, MID)["Mass"] == 5  # 5 + 1 food - 1 to the child
    assert cell(w, 100, MID)["Actions"] == 31  # 30 + direction


# --- gene 7: where the cell goes (high half), whom it picks (low half) ----------------
# user decision, 2026-10-16; before, one favourite direction for both

@pytest.mark.parametrize("dna7, goes, picks", [
    (0x13, 1, 3), (0x42, 4, 2), (0x1F, 1, 1), (0xF3, 3, 3)])   # 15: as the other half
def test_gene_7_halves(dna7, goes, picks):
    assert life._likepos(dna7) == (goes, picks)


@pytest.mark.parametrize("dna7", [0xFF, 0xF0, 0x0F, 0xFB])
def test_gene_7_as_the_other_is_the_same_draw(dna7):
    for k in range(40):
        seed_rng(1 + (k * 2654435761) % 2147483647)
        goes, picks = life._likepos(dna7)
        assert goes == picks and 1 <= goes <= 4


def test_gene_7_low_half_picks_the_prey_high_half_places_the_child(w):
    w.envp[0]["BioMut"] = 0
    put(w, 100, MID, dna={2: 3, 7: 0x34, 14: 9}, mature=True, Mass=4, Life=4, Energy=50)
    put(w, 99, MID, dna={2: 0}, Mass=2, Life=2)       # left: where it would go
    put(w, 101, MID, dna={2: 0}, Mass=2, Life=2)      # right: whom it picks
    put(w, 200, MID, dna={2: 0, 7: 0x41, 14: 0}, mature=True, Mass=5, Life=5, Energy=400)
    run_iteration(w)
    assert cell(w, 101, MID)["free"] and not cell(w, 99, MID)["free"]
    assert h.FLAGS_GetIsNew(cell(w, 201, MID))        # the child goes right


def test_predator_eats_neighbour(w):
    put(w, 100, MID, dna={2: 3, 14: 9}, mature=True, Mass=4, Life=4, Energy=50)  # module 9: always hunts
    put(w, 101, MID, dna={2: 0}, Mass=3, Life=3)
    run_iteration(w)
    assert cell(w, 101, MID)["free"]
    assert cell(w, 100, MID)["Mass"] >= 7


def _predator_meals(w, prey_mass, prey_life, hunts_always=True, tries=200):
    """How many of `tries` fights (seeds) a predator wins against a neighbour. The predator
    has Mass 4 and Health 3: 4 when it attacks, as every cell heals 1 at its turn's start,
    and that 1 does not count in the fight."""
    saved = [a.copy() for a in (w.BioMass, w.EnvO, w.EnvCO, w.EnvBI)]
    meals = 0
    for k in range(tries):
        for a, s in zip((w.BioMass, w.EnvO, w.EnvCO, w.EnvBI), saved):
            a[...] = s
        # seeds spread out: the RNG's draws after seeds 1, 2, 3... are correlated
        seed_rng(1 + (k * 2654435761) % 2147483647)
        put(w, 100, MID, dna={2: 3, 14: 9 if hunts_always else 12}, mature=True, Mass=4, Life=3,
            Energy=50)
        put(w, 101, MID, dna={2: 0}, mature=True, Mass=prey_mass, Life=prey_life, Energy=50)
        run_iteration(w)
        meals += bool(cell(w, 101, MID)["free"])
    return meals


def test_healthier_prey_fights_the_predator_off(w):
    # 10 Health more: always (user decision, 2026-10-15); the predator takes +1 Shock, seen
    # below full Health (every cell heals 1 an iteration, up to its Mass)
    put(w, 100, MID, dna={2: 3, 14: 9}, mature=True, Mass=4, Life=3, Energy=50)  # 4 at its turn
    put(w, 101, MID, dna={2: 0}, mature=True, Mass=14, Life=14, Energy=50)
    put(w, 200, MID, dna={2: 3, 14: 9}, mature=True, Mass=4, Life=3, Energy=50)  # alone
    run_iteration(w)
    prey = cell(w, 101, MID)
    assert not prey["free"] and prey["Mass"] >= 14
    assert cell(w, 100, MID)["Actions"] == 4                       # attacked to the right
    assert cell(w, 200, MID)["Life"] - cell(w, 100, MID)["Life"] == 1


def test_weak_prey_does_not_fight_back(w):
    assert _predator_meals(w, 14, 6, tries=20) == 20                # Health under half its Mass


def test_prey_5_healthier_fights_back_half_the_time(w):
    assert 80 <= _predator_meals(w, 8, 8) <= 120                    # 1 of 10 per 1 Health more
    assert _predator_meals(w, 3, 3, tries=20) == 20                 # as healthy: no fight
    assert 165 <= _predator_meals(w, 4, 4) <= 195                   # 1 more: 1 of 10


def test_small_healthy_predator_eats_a_large_sick_cell(w):
    # Health, not Mass: Mass 20 is 16 more than the predator's, Health 10 only 7 more
    assert 45 <= _predator_meals(w, 20, 10) <= 75                   # 3 of 10


def test_predator_attacks_with_chance_1_of_2(w):
    assert 80 <= _predator_meals(w, 3, 3, hunts_always=False) <= 120  # was 1 of 3


# --- eaters get a share of the victim's Energy (user decision, 2026-10-15) -----------

@pytest.mark.parametrize("energy, d3, extra, got", [   # d3: metabolism x0.5 .. x2.5
    (200, 0, 0, 80), (200, 1, 0, 100), (200, 2, 0, 120), (200, 3, 0, 140), (200, 4, 0, 170),
    (200, 5, 0, 200), (200, 0, 30, 140), (200, 4, 30, 200), (0, 4, 0, 0), (-5, 4, 0, 0)])
def test_eaten_energy_is_a_share_by_metabolism(energy, d3, extra, got):
    assert life._eaten_energy(energy, d3, extra) == got


def _two_meals(w, eater, victim, x_victim=1, **fields):
    """Two copies of `eater` at x 100 and 200, each next to a `victim`: fields hold the
    victims' differences as (first, second) pairs. Returns both eaters and both victims."""
    w.envp[0]["BIOBirthEnergy"] = 5000                   # fed, they would give birth
    for k, x in enumerate((100, 200)):
        put(w, x, MID, **eater)
        put(w, x + x_victim, MID, **{**victim, **{f: v[k] for f, v in fields.items()}})
    run_iteration(w)
    return [cell(w, x, MID) for x in (100, 200)], [cell(w, x + x_victim, MID) for x in (100, 200)]


@pytest.mark.parametrize("metabolism", [0, 2, 4, 5])
def test_predator_gets_a_share_of_the_prey_energy(w, metabolism):
    share = int(life.EAT_SHARE[metabolism])
    (a, b), (va, vb) = _two_meals(
        w, dict(dna={2: 3, 3: metabolism, 14: 9}, mature=True, Mass=4, Life=4, Energy=50),
        dict(dna={2: 0}, mature=True, Mass=3, Life=3), Energy=(300, 100))
    assert va["free"] and vb["free"]
    assert a["Energy"] - b["Energy"] == 200 * share // 100


def test_predator_11_gets_2_mod_energy_per_mass(w):
    me = int(w.envp[0]["BIOModEnergy"])
    (a, b), _ = _two_meals(
        w, dict(dna={2: 3, 14: 9, 15: 11}, mature=True, Mass=4, Life=4, Energy=50),
        dict(dna={2: 0}, mature=True, Energy=0), Mass=(6, 3), Life=(3, 3))
    assert a["Energy"] - b["Energy"] == me * 2 * 3


def test_small_predator_9_gets_30_percent_more(w):
    (a, b), (va, vb) = _two_meals(
        w, dict(dna={2: 6, 3: 0, 14: 9}, mature=True, Mass=8, Life=8, Energy=50),
        dict(dna={2: 0}, Mass=3, Life=2), Energy=(300, 100))    # not at full Health: eaten
    assert va["free"] and vb["free"]
    assert a["Energy"] - b["Energy"] == 200 * (life.EAT_SHARE[0] + 30) // 100   # x0.5, +30 %


def test_parasite_takes_the_energy_of_the_bitten_mass(w):
    # x2 bites 2 of 4 Mass: half the Energy goes, the parasite gets its share. The victims
    # (at x - 1) have had their turn
    w.envp[0]["BIOBirthEnergy"] = 5000
    for x, energy in ((100, 300), (200, 100), (300, 300)):
        w.EnvO[x - 1, MID] = 0
        put(w, x - 1, MID, dna={1: 8, 2: 1}, mature=True, Mass=4, Life=4, Energy=energy)
    for x in (100, 200):                                 # none at 300: that victim is alone
        put(w, x, MID, dna={1: 7, 2: 4, 3: 4}, mature=True, Mass=10, Life=10, Energy=50)
    run_iteration(w)
    alone = int(cell(w, 299, MID)["Energy"])                # as the first one had when bitten
    second = 100 - (300 - alone)                            # its turn cost the same
    assert alone - cell(w, 99, MID)["Energy"] == alone // 2
    share = int(life.EAT_SHARE[4])
    assert (cell(w, 100, MID)["Energy"] - cell(w, 200, MID)["Energy"]
            == alone // 2 * share // 100 - second // 2 * share // 100)


def test_scavenger_gets_a_share_of_the_energy(w):
    for x in (100, 200):
        w.EnvO[x, MID] = 0
    (a, b), (va, vb) = _two_meals(
        w, dict(dna={1: 7, 2: 1, 14: 55}, mature=True, Mass=5, Life=5, Energy=50),
        dict(dna={1: 8, 2: 0}, mature=True, Mass=6, Life=2), Energy=(300, 100))
    assert va["free"] and vb["free"]
    assert a["Energy"] - b["Energy"] == 200 * life.EAT_SHARE[2] // 100       # x1


@pytest.mark.parametrize("mass, life, eaten", [(20, 9, True), (20, 10, False), (6, 2, True),
                                               (6, 3, False), (3, 1, False)])
def test_scavengers_eat_a_cell_with_health_under_half_its_mass(w, mass, life, eaten):
    # not Health under 4, whatever the Mass (user decision, 2026-10-15)
    for x, module in ((100, 55), (200, 56)):
        w.EnvO[x, MID] = 0
        put(w, x, MID, dna={1: 7, 2: 1, 14: module}, mature=True, Mass=5, Life=5, Energy=50)
        put(w, x + 1, MID, dna={1: 8, 2: 1}, mature=True, Mass=mass, Life=life, Energy=100)
    run_iteration(w)
    assert cell(w, 101, MID)["free"] == eaten and cell(w, 201, MID)["free"] == eaten


def test_virus_infects_neighbour(w):
    w.envp[0]["BIOVirusVictimDeathChance"] = 0
    w.envp[0]["BioMut"] = 0
    put(w, 100, MID, dna={2: 0, 4: 10, 7: 0x44}, Mass=5, Life=5, Energy=100)
    put(w, 101, MID, dna={2: 1, 4: 0}, Mass=4, Life=4)   # survives the 3 Health it costs
    run_iteration(w)
    victim = cell(w, 101, MID)
    assert victim["DNA"][4] == 10          # genome rewritten ...
    assert victim["DNA"][2] == 1           # ... except the food type
    assert victim["Actions"] == 52


def test_doomsday_virus_always_infects(w):
    # its victim never dies at once (user decision, 2026-10-27); an ordinary virus kills it
    w.envp[0]["BIOVirusVictimDeathChance"] = 100
    for x, food in ((100, 99), (200, 0)):
        put(w, x, MID, dna={2: food, 4: 10, 7: 0x44}, Mass=5, Life=5, Energy=100)
        put(w, x + 1, MID, dna={2: 1, 4: 0}, Mass=5, Life=4)   # not full Health: no fight
    run_iteration(w)
    victim = cell(w, 101, MID)
    assert not victim["free"] and victim["DNA"][4] == 10 and victim["DNA"][2] == 99
    assert cell(w, 201, MID)["free"]


def test_virus_spares_protected_cell(w):  # bug #8 fixed
    w.envp[0]["BIOVirusVictimDeathChance"] = 0
    put(w, 100, MID, dna={2: 0, 4: 10, 7: 0x44}, Mass=5, Life=5, Energy=100)
    put(w, 101, MID, dna={2: 1, 4: 0, 13: 2}, Mass=3, Life=3)  # child module 2: anti-virus
    run_iteration(w)
    assert cell(w, 101, MID)["DNA"][4] == 0


@pytest.mark.parametrize("mass, sheds", [(12, False), (13, True)])
def test_emergency_eats_own_mass_above_twice_the_mature_mass(w, mass, sheds):
    # emergency 1 (if Sensor 3: here no food): -1 Mass for Energy, only above
    # 2 * BIOMatureAge = 12 (user decision, 2026-10-05; was above 6)
    w.envp[0]["BIOMatureEn"] = 255                   # young: no childbirth to lose Mass on
    for x, e12 in ((100, 1), (200, 0)):
        w.EnvO[x, MID] = 0
        put(w, x, MID, dna={2: 1, 12: e12, 23: 1}, Mass=mass, Life=mass, Energy=200)
    run_iteration(w)
    a, b = cell(w, 100, MID), cell(w, 200, MID)
    assert (b["Mass"] - a["Mass"], w.EnvBI[100, MID] - w.EnvBI[200, MID]) == ((1, 1) if sheds else (0, 0))


@pytest.mark.parametrize("module", [1, 2])
def test_child_protection_costs_one_energy_per_mass(w, module):
    # not Delphi's flat -10: small children pay little (user decision, 2026-09-27)
    for x, mass in ((100, 2), (200, 9)):
        put(w, x, MID, dna={2: 1, 13: module}, Mass=mass, Life=mass, Energy=40)
        put(w, x + 50, MID, dna={2: 1}, Mass=mass, Life=mass, Energy=40)   # no child module
    run_iteration(w)
    for x in (100, 200):
        fed_mass = cell(w, x, MID)["Mass"]           # the cost counts this iteration's meal
        assert cell(w, x + 50, MID)["Energy"] - cell(w, x, MID)["Energy"] == fed_mass


@pytest.mark.parametrize("metab, age, past", [(0, 79, False), (0, 80, True),
                                              (1, 43, False), (1, 44, True)])
def test_adult_43_extends_the_lifetime_of_slow_metabolism(w, metab, age, past):
    # +40 with x0.5 (user decision, 2026-10-06; was +100) and +20 with x0.75 on top of
    # 40 and 24; sensor 8 (Age > Death Age, kept in Memory by gene 16) sees the age after
    # this iteration's +1
    put(w, 100, MID, dna={2: 1, 3: metab, 14: 43, 16: 1, 21: 8}, mature=True, Mass=20,
        Life=20, Energy=200, LifeCount=age)
    run_iteration(w)
    assert h.FLAGS_GetMemory(cell(w, 100, MID)) == past


@pytest.mark.parametrize("alltime, cost", [(0, 9), (54, 7), (58, 12)])
@pytest.mark.parametrize("mass, upkeep", [(3, 0), (9, 3)])
def test_child_14_mass_upkeep_until_adult(w, alltime, cost, mass, upkeep):
    # not in Delphi (user decision, 2026-09-28): free up to Mass 3, then 3 (2026-10-18;
    # was 1, then 2) instead of 9 (no module), round(0.8 * 9) = 7 (54) or 12 (58 up to
    # Mass 10); at Mass 3: 3, round(0.8 * 3) = 2 or 12
    if mass == 3:
        cost = {9: 3, 7: 2, 12: 12}[cost]
    w.envp[0]["BIOMatureEn"] = 255                   # the young stay young
    at = {8: alltime} if alltime else {}
    for x, mature in ((100, False), (300, True)):
        put(w, x, MID, dna={2: 1, 13: 14, **at}, mature=mature, Mass=mass, Life=mass, Energy=40,
            LifeCount=5)
        put(w, x + 100, MID, dna={2: 1, **at}, mature=mature, Mass=mass, Life=mass, Energy=40,
            LifeCount=5)
    run_iteration(w)
    assert cell(w, 100, MID)["Energy"] - cell(w, 200, MID)["Energy"] == cost - upkeep
    assert cell(w, 300, MID)["Energy"] == cell(w, 400, MID)["Energy"]   # adults pay


@pytest.mark.parametrize("module", [1, 7, 20])
def test_extra_lifetime_costs_one_energy_per_point(w, module):
    # all-time 1..20: +2N lifetime for N Energy per iteration (user decision, 2026-09-30;
    # Delphi: +N for 2N)
    put(w, 100, MID, dna={2: 1, 8: module}, Mass=5, Life=5, Energy=100)
    put(w, 200, MID, dna={2: 1}, Mass=5, Life=5, Energy=100)
    run_iteration(w)
    assert cell(w, 200, MID)["Energy"] - cell(w, 100, MID)["Energy"] == module


@pytest.mark.parametrize("module", [1, 7, 20])
def test_extra_lifetime_adds_two_per_point(w, module):
    # user decision, 2026-09-30; DNA 3 = 2 (x1): lifetime 16 without the module
    limit = int(w.envp[0]["ConstDNAAge"][2]) + 2 * module
    put(w, 100, MID, dna={2: 1, 8: module}, Mass=5, Life=5, Energy=100, LifeCount=limit - 1)
    put(w, 200, MID, dna={2: 1, 8: module}, Mass=5, Life=5, Energy=100, LifeCount=limit)
    run_iteration(w)
    # the first reaches the limit and does not age yet; the second is 1 past it:
    # -1 -1 Health, +1 Shock
    assert cell(w, 100, MID)["Life"] - cell(w, 200, MID)["Life"] == 3


def _hit(w, attacker, victim=None, victim_mature=False, hit=lambda w: cell(w, 101, MID)["Actions"] == 53):
    """The attacker (adult modules `attacker`) at x = 100 next to a victim at 101, and at
    200/201 the same pair with no module, for comparison. Modules 19, 20 and 35 act with
    chance 1 of 2: seeds are tried until the victim is hit; False if it never is."""
    for seed in range(1, 40):
        seed_rng(seed)
        for chem in (w.EnvO, w.EnvCO, w.EnvBI):      # the last attempt ate the food
            chem[1:, 1:] = 10
        for x, genes in ((100, attacker), (200, {})):
            put(w, x, MID, dna={2: 1, **genes}, mature=True, Mass=20, Life=12, Energy=100)
            put(w, x + 1, MID, dna={2: 1, **(victim or {})}, mature=victim_mature,
                Mass=10, Life=8, Energy=100)
        run_iteration(w)
        if hit(w):
            return True
    return False


def test_energy_poison_19(w):
    # user decision, 2026-09-28: 4 ModEnergy, no Health (Delphi: 3 ModEnergy and 1 Health)
    assert _hit(w, {14: 19})
    me = int(w.envp[0]["BIOModEnergy"])
    assert cell(w, 201, MID)["Energy"] - cell(w, 101, MID)["Energy"] == 4 * me
    # no Health taken; the attack flag may add 1 Shock if the victim acts after the hit
    assert cell(w, 201, MID)["Life"] - cell(w, 101, MID)["Life"] in (0, 1)
    assert cell(w, 100, MID)["Life"] == cell(w, 200, MID)["Life"]     # free for the poisoner


def test_strong_poison_20(w):
    # user decision, 2026-09-28: -3 Health to the victim, +3 Shock to itself
    assert _hit(w, {14: 20})
    assert cell(w, 201, MID)["Life"] - cell(w, 101, MID)["Life"] >= 3
    assert cell(w, 101, MID)["Energy"] == cell(w, 201, MID)["Energy"]  # no Energy taken
    assert cell(w, 200, MID)["Life"] - cell(w, 100, MID)["Life"] == 3


def test_poisons_protect_only_from_themselves(w):
    # user decision, 2026-09-28 (Delphi: either poison protected from both)
    assert not _hit(w, {14: 20}, {14: 20}, victim_mature=True)
    assert not _hit(w, {14: 19}, {14: 19}, victim_mature=True)
    assert _hit(w, {14: 20}, {14: 19}, victim_mature=True)
    assert _hit(w, {14: 19}, {14: 20}, victim_mature=True)


def test_killer_35_spares_kin_and_pays_shock_by_victim_mass(w):
    # user decision, 2026-09-28: +2 Shock and +1 per 2 Mass of the victim (Delphi: +2)
    w.envp[0]["BIOEO"] = 80                          # fed with more than 20 Energy
    assert not _hit(w, {14: 35}, hit=lambda w: cell(w, 101, MID)["free"])   # kin (DNA[1])
    assert _hit(w, {14: 35}, {1: 7}, hit=lambda w: cell(w, 101, MID)["free"])
    assert not cell(w, 201, MID)["free"]
    assert cell(w, 200, MID)["Life"] - cell(w, 100, MID)["Life"] == 2 + 10 // 2


def _poison_toll(w, attacker, life=3):
    """Health the attacker (a mature cell with DNA `attacker`) loses to the poison of adult
    module 68: the same fight (same seed) against a stranger without and with 68. Seeds are
    tried until the victim is attacked; None if it never is."""
    saved = [a.copy() for a in (w.BioMass, w.EnvO, w.EnvCO, w.EnvBI)]
    for seed in range(1, 40):
        lives = []
        for poison in (False, True):
            for a, s in zip((w.BioMass, w.EnvO, w.EnvCO, w.EnvBI), saved):
                a[...] = s
            seed_rng(seed)
            put(w, 100, MID, dna={2: 1, **attacker}, mature=True, Mass=30, Life=24, Energy=200)
            put(w, 101, MID, dna={1: 7, 2: 1, 15: 68 if poison else 0}, mature=True,
                Mass=3, Life=life, Energy=100)
            run_iteration(w)
            victim = cell(w, 101, MID)
            lives.append(int(cell(w, 100, MID)["Life"]))
        if 51 <= victim["Actions"] <= 55 or victim["DNA"][14] == 46:
            return lives[0] - lives[1]
    return None


@pytest.mark.parametrize("attacker, toll", [
    ({2: 3, 14: 9}, 6),       # predator (by food type) eats it: 2 per Mass
    ({2: 6}, 6),              # small predator
    ({14: 55}, 6),            # scavengers
    ({14: 56}, 6),
    ({14: 35}, 6),            # killer
    ({2: 4}, 3),              # parasite (by food type): 3
    ({14: 57}, 3),            # parasite module
    ({14: 48}, 3),            # vampire
    ({4: 10, 7: 4}, 0),       # viruses are immune
    ({14: 46}, 0),            # prion
])
def test_poison_68_hurts_every_attacker_but_viruses(w, attacker, toll):
    # Delphi poisoned only predators and parasites by food type (user decision, 2026-09-30)
    w.envp[0]["BIOEO"] = 80                          # the killer is fed with more than 20 Energy
    w.envp[0]["BIOVirusVictimDeathChance"] = 0
    weak = attacker.get(14) in (55, 56)              # scavengers eat Health under half the Mass
    assert _poison_toll(w, attacker, 0 if weak else 3) == toll


def test_food_attack_keeps_its_actions_after_a_module_attack(w):
    # Actions is only drawn: the zoom shows the food's attack first (user decision, 2026-09-29)
    for seed in range(1, 40):
        seed_rng(seed)
        # a predator that always hunts (9), and kills (35); DNA 7 = 0x22: prefers down
        put(w, 100, MID, dna={1: 7, 2: 3, 7: 0x22, 14: 9, 15: 35}, mature=True, Mass=10, Life=10, Energy=100)
        put(w, 100, MID + 1, dna={1: 8, 2: 0}, Mass=6, Life=6, Energy=200)  # eaten: 35 needs its Energy
        put(w, 100, MID - 1, dna={1: 9, 2: 3}, Mass=4, Life=4, Energy=50)   # killed
        run_iteration(w)
        if cell(w, 100, MID - 1)["free"]:
            break
    else:
        pytest.fail("the killer never killed")
    assert cell(w, 100, MID + 1)["free"]                 # both happened in one iteration
    assert cell(w, 100, MID)["Actions"] == 2             # the meal below, not 41 (the kill)


@pytest.mark.parametrize("module, upkeep", [(46, 0), (47, 1), (50, 4)])
def test_movement_discount_upkeep(w, module, upkeep):
    # 1 Energy per iteration less than Delphi's 1..5: module 46 is free (user decision, 2026-09-27)
    put(w, 100, MID, dna={2: 1, 8: module}, Mass=5, Life=5, Energy=100)
    put(w, 200, MID, dna={2: 1}, Mass=5, Life=5, Energy=100)
    run_iteration(w)
    assert cell(w, 200, MID)["Energy"] - cell(w, 100, MID)["Energy"] == upkeep


@pytest.mark.parametrize("module", [46, 47, 48, 49, 50])
def test_movement_discount_is_a_share_of_the_price(w, module):
    # 46..50: 10..50 % off the move price, rounded down (user decision, 2026-10-27; was 1..5)
    _, paid, price = _moves(w, False, mass=9)
    for x in (100, 101, 200):
        w.BioMass[x, MID]["free"] = True
    w.envp[0]["BIOBirthEnergy"] = 5000
    for x, genes in ((100, {8: module, 17: 0x11, 18: 0x40}), (200, {8: module})):
        put(w, x, MID, dna={2: 1, **genes}, mature=True, Mass=9, Life=9, Energy=400)
    run_iteration(w)
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 1)
    pct = (module - 45) * 10
    assert int(cell(w, 200, MID)["Energy"]) - int(cell(w, 101, MID)["Energy"]) == price - price * pct // 100


def test_adult_25_eats_own_mass_for_12(w):
    # OWN_MASS_ENERGY + ModEnergy = 8 + 4 (Delphi: BIOEX div 2 + ModEnergy = 16); user decision,
    # 2026-09-27 (BIOEX div 3 until 2026-10-16)
    a = put(w, 100, MID, dna={2: 1, 14: 25}, mature=True, Mass=8, Life=8, Energy=100)
    b = put(w, 200, MID, dna={2: 1, 14: 49}, mature=True, Mass=8, Life=8, Energy=100)
    w.EnvCO[200, MID] = 0                            # 49 (CO -> O) has nothing to convert
    run_iteration(w)
    A, B = cell(w, 100, MID), cell(w, 200, MID)
    assert A["Mass"] == B["Mass"] - 1                 # one unit of mass eaten
    # its upkeep is 1 less next iteration, not in this one: the difference is the 12 alone
    assert A["Energy"] - B["Energy"] == 12


def test_adult_65_eats_own_mass_for_16_without_food(w):
    # OWN_MASS_ENERGY_65 + ModEnergy = 12 + 4 (BIOEX div 2 until 2026-10-16)
    for x, module in ((100, 65), (200, 49)):
        w.EnvO[x, MID] = 0                           # no food for an O -> CO cell
        w.EnvCO[x, MID] = 0                          # and nothing for 49 (CO -> O)
        put(w, x, MID, dna={2: 1, 14: module}, mature=True, Mass=8, Life=8, Energy=100)
    run_iteration(w)
    A, B = cell(w, 100, MID), cell(w, 200, MID)
    assert A["Mass"] == B["Mass"] - 1
    assert A["Energy"] - B["Energy"] == life.OWN_MASS_ENERGY_65 + int(w.envp[0]["BIOModEnergy"]) == 16


@pytest.mark.parametrize("dna, absorbed", [({8: 42}, 2), ({8: 43}, 4), ({8: 44}, 6),
                                           ({8: 45}, 6), ({14: 24}, 6)])
def test_shock_absorption(w, dna, absorbed):
    # all-time 42..44: -2/-4/-6 (Delphi -1/-2/-3); 45: half; adult 24: -6 (Delphi -25); 2026-09-27
    for x, genes in ((100, dna), (200, {})):
        put(w, x, MID, dna={2: 1, **genes}, mature=True, Mass=20, Life=20, Energy=200)
        w.EnvO[x, MID] = 35 + 14                      # it eats 2 O first: 12 over BioDef, 12 Shock
    run_iteration(w)
    assert cell(w, 100, MID)["Life"] - cell(w, 200, MID)["Life"] == absorbed


def test_shock_resistance_45_costs_8(w):
    # Delphi: 12 Energy per iteration (user decision, 2026-09-27)
    put(w, 100, MID, dna={2: 1, 8: 45}, Mass=5, Life=5, Energy=100)
    put(w, 200, MID, dna={2: 1}, Mass=5, Life=5, Energy=100)
    run_iteration(w)
    assert cell(w, 200, MID)["Energy"] - cell(w, 100, MID)["Energy"] == 8


def test_second_adult_module_runs_alone(w):  # bug #4 fixed
    # Module 36 (loner): +10*BIOModEnergy energy when no neighbours, in gene 15 only.
    a = put(w, 100, MID, dna={2: 0, 15: 36}, mature=True, Mass=5, Life=5, Energy=100)
    b = put(w, 200, MID, dna={2: 0}, mature=True, Mass=5, Life=5, Energy=100)
    run_iteration(w)
    assert cell(w, 100, MID)["Energy"] - cell(w, 200, MID)["Energy"] == 10 * 4


def test_iteration_reset_clears_new_flag(w):
    B = put(w, 5, 5, Actions=33)
    h.FLAGS_SetIsNew(B, True)
    life.IterationReset(w.BioMass, *WHOLE)
    assert not h.FLAGS_GetIsNew(cell(w, 5, 5)) and cell(w, 5, 5)["Actions"] == 0


# --- rules changed by the review of life.py (user decisions, 2026-10-01) ---------------
# With turn 1 the scan runs left to right, so a cell at x = 99 has had its turn when the
# cell at x = 100 acts on it.

def test_family_0_counts_only_its_own(w):
    # sensor 193 (no friendly cell around; 196 until 2026-10-26) of a cell of family 0: kin
    # 0 meant "any family"
    for x, neighbour in ((100, 7), (200, 0)):
        # gene 16 = 1: Memory keeps the value of Sensor 1
        put(w, x, MID, dna={1: 0, 2: 1, 16: 1, 21: 193}, Mass=5, Life=5, Energy=100)
        put(w, x, MID - 1, dna={1: neighbour, 2: 1}, Mass=2, Life=2, Energy=100)
    run_iteration(w)
    assert h.FLAGS_GetMemory(cell(w, 100, MID))          # a stranger is not a friend
    assert not h.FLAGS_GetMemory(cell(w, 200, MID))
    assert life.BioNearCountRelated(w.BioMass, 200, MID, 0) == 1


def test_prion_spares_a_cell_with_46_in_either_gene(w):
    # Delphi looked at gene 14 only
    for x, victim in ((100, {15: 46}), (200, {})):
        put(w, x, MID, dna={1: 7, 2: 1, 7: 0x44, 14: 46}, mature=True, Mass=10, Life=10, Energy=200)
        # young: its own 46 is asleep
        put(w, x + 1, MID, dna={1: 8, 2: 1, **victim}, Mass=10, Life=10, Energy=100)
    run_iteration(w)
    assert cell(w, 101, MID)["DNA"][14] == 0
    assert cell(w, 201, MID)["DNA"][14] == 46


def test_child_11_adds_to_the_alltime_discount(w):
    # Delphi replaced the discount of all-time 46..50 with the child module's
    w.envp[0]["BIOMatureEn"] = 255
    for x, genes in ((100, {8: 50, 13: 11}), (200, {8: 50})):
        # DNA 17 = 0x11: always moves; DNA 18 = 0x40: to the right
        put(w, x, MID, dna={2: 1, 17: 0x11, 18: 0x40, **genes}, Mass=5, Life=5, Energy=100)
    run_iteration(w)
    # the move is 5 cheaper, the module costs 1
    assert cell(w, 100, MID)["Energy"] - cell(w, 200, MID)["Energy"] == 5 - 1


@pytest.mark.parametrize("energy, child_mass", [(60, 1), (300, 2)])
def test_gemmation_2_takes_20_only_with_the_mass(w, energy, child_mass):
    # Delphi took the 20 Energy from the child even when it got no extra Mass
    w.envp[0]["BioMut"] = 0
    w.envp[0]["BIOBirthEnergy"] = 50
    w.EnvO[100, MID] = 0                                 # not fed: 5 upkeep only
    put(w, 100, MID, dna={2: 1, 4: 2, 7: 0x11}, mature=True, Mass=5, Life=5, Energy=energy)
    run_iteration(w)
    child, parent = cell(w, 100, MID - 1), cell(w, 100, MID)
    # 60 - 5: the base Energy is 55 * 2 // 3 // 2 = 18, too little for the extra Mass
    assert not child["free"] and child["Mass"] == child_mass
    assert child["Energy"] == parent["Energy"] - (20 if child_mass == 2 else 0)


@pytest.mark.parametrize("energy, recovers", [(20, False), (100, True)])
def test_full_recovery_needs_the_energy(w, energy, recovers):
    # emergency 13: if Sensor 3 (here: no food) and Mass < 30, full Health for 25 + Mass
    # Energy; before, a cell short of it paid the debt in Health
    w.envp[0]["BIOMatureEn"] = 255
    for x, e12 in ((100, 13), (200, 0)):
        w.EnvO[x, MID] = 0
        put(w, x, MID, dna={2: 1, 12: e12, 23: 1}, Mass=10, Life=4, Energy=energy)
    run_iteration(w)
    a, b = cell(w, 100, MID), cell(w, 200, MID)
    if recovers:
        assert a["Life"] == 10 and b["Energy"] - a["Energy"] == 25 + 10
    else:
        assert (a["Life"], a["Energy"]) == (b["Life"], b["Energy"])


@pytest.mark.parametrize("next_movie, value", [(0, False), (2, True), (0xF2, False)])
def test_sensor_81_is_a_blocked_move(w, next_movie, value):
    # "Can't perform movement": it wanted to move (1..4) and did not (no 0xF0 mark); a cell
    # that did not try counted too
    put(w, 100, MID, dna={2: 1, 16: 1, 21: 81}, Mass=5, Life=5, Energy=100, NextMovie=next_movie)
    run_iteration(w)
    assert h.FLAGS_GetMemory(cell(w, 100, MID)) == value


@pytest.mark.parametrize("attacker", [{14: 55}, {14: 56}, {14: 58}, {4: 10}])
def test_every_kill_leaves_the_attack_flag(w, attacker):
    # the statistics count it on the free place (World cruelty); the scavengers, hell and the
    # virus left none
    w.envp[0]["BIOVirusVictimDeathChance"] = 100
    A = put(w, 100, MID, dna={2: 1, 7: 0x44, **attacker}, mature=True, Mass=10, Life=10, Energy=100)
    h.FLAGS_SetMemory(A, True)                           # hell (58) kills when it remembers
    put(w, 101, MID, dna={1: 7, 2: 1}, Mass=6, Life=2, Energy=50)   # weak: Health under half
    run_iteration(w)
    V = cell(w, 101, MID)
    assert V["free"] and h.FLAGS_GetAttack(V) and V["Actions"] == 55


def test_mutation_leaves_the_family_gene(w):
    # gene 1 is recomputed right after a mutation, so it is not drawn
    B = put(w, 5, 5, dna={1: 123})
    changed = set()
    for _ in range(3000):
        before = B["DNA"].copy()
        life._mutate(w.envp[0], B)
        changed |= set(np.flatnonzero(B["DNA"] != before).tolist())
    assert B["DNA"][1] == 123 and 1 not in changed and len(changed) > 15


def test_poisoned_neighbour_dies_at_once(w):
    # strong poison 20 on a neighbour that has had its turn: before, it lived on with no
    # Health until its next turn
    for seed in range(1, 40):
        seed_rng(seed)
        for chem in (w.EnvO, w.EnvCO, w.EnvBI):
            chem[1:, 1:] = 10
        put(w, 100, MID, dna={1: 7, 2: 1, 7: 0x33, 14: 20}, mature=True, Mass=20, Life=12, Energy=100)
        put(w, 99, MID, dna={1: 8, 2: 1}, Mass=10, Life=2, Energy=100)
        run_iteration(w)
        if cell(w, 100, MID)["Actions"] == 43:          # 40 + 3: it struck to the left
            break
    else:
        pytest.fail("the poisoner never struck")
    V = cell(w, 99, MID)
    assert V["free"] and V["Actions"] == 55 and h.FLAGS_GetAttack(V)


def test_gift_stops_at_the_energy_cap(w):
    # 64 gives 4 ModEnergy to the weakest kin around, here one that has had its turn:
    # before, its Energy stayed over its cap until its next turn
    cap = int(w.envp[0]["BIOStoreEn"])                   # for Mass 1
    w.EnvO[99, MID] = 0                                  # it does not eat: Mass stays 1
    G = put(w, 100, MID, dna={1: 7, 2: 1, 14: 64}, mature=True, Mass=10, Life=10, Energy=100)
    h.FLAGS_SetMemory(G, True)                           # 64 gives when it remembers
    put(w, 99, MID, dna={1: 7, 2: 1}, mature=True, Mass=1, Life=1, Energy=cap)
    run_iteration(w)
    assert cell(w, 99, MID)["Energy"] == cap


@pytest.mark.parametrize("metabolism, bite", [(0, 1), (2, 1), (3, 1), (4, 2), (5, 3)])
def test_parasite_bites_a_little(w, metabolism, bite):
    # 1 Mass up to x1, 1 less than the food amount above (user decision, 2026-10-15; was
    # 1, 1, 1, 2, 3, 4)
    w.EnvO[99, MID] = 0
    put(w, 100, MID, dna={1: 7, 2: 4, 3: metabolism}, mature=True, Mass=10, Life=10, Energy=100)
    put(w, 99, MID, dna={1: 8, 2: 1}, mature=True, Mass=5, Life=5, Energy=100)
    run_iteration(w)
    assert cell(w, 99, MID)["Mass"] == 5 - bite


def test_parasite_bites_a_cell_as_small_as_its_bite(w):
    # x2 bites 2: a cell of Mass 2 is eaten up (before, it needed 3)
    w.EnvO[99, MID] = 0
    put(w, 100, MID, dna={1: 7, 2: 4, 3: 4}, mature=True, Mass=10, Life=10, Energy=100)
    put(w, 99, MID, dna={1: 8, 2: 1}, mature=True, Mass=2, Life=2, Energy=100)
    run_iteration(w)
    assert cell(w, 99, MID)["free"]


def test_parasite_takes_health_with_the_mass(w):
    # 57 takes 1 Mass from a neighbour that has had its turn: its Health follows at once
    w.EnvO[99, MID] = 0
    put(w, 100, MID, dna={1: 7, 2: 1, 7: 0x33, 14: 57}, mature=True, Mass=10, Life=10, Energy=100)
    put(w, 99, MID, dna={1: 8, 2: 1}, mature=True, Mass=3, Life=3, Energy=100)
    run_iteration(w)
    V = cell(w, 99, MID)
    assert V["Mass"] == 2 and V["Life"] == 2


def test_moved_cell_sends_its_message_once(w):
    # moving down in a downward scan (turn_m 2), it is met again below: before, it sent its
    # message from there too
    A = put(w, 10, 10, dna={20: 5}, NextMovie=2)
    h.MSG_SetMessageOut(A, 7)
    put(w, 11, 10, dna={20: 5})                          # next to where it was
    put(w, 10, 12, dna={20: 5})                          # next to where it went
    life.LifeMove(w.BioMass, w.envp, *WHOLE, 2)
    assert not cell(w, 10, 11)["free"]
    assert h.MSG_GetMessageIn(cell(w, 11, 10)) == 7
    assert h.MSG_GetMessageIn(cell(w, 10, 12)) == 0


def test_adult_8_whichever_gene(w):
    # 8 runs after the other adult module, so the +7 lifetime of 6 counts in both orders:
    # before, 8 in gene 14 paid for a lifetime that 6 in gene 15 extended afterwards
    age = int(w.envp[0]["ConstDNAAge"][2]) + 2           # past the lifetime, within +7
    for x, genes in ((100, {14: 8, 15: 6}), (200, {14: 6, 15: 8}), (300, {14: 6})):
        put(w, x, MID, dna={2: 1, **genes}, mature=True, Mass=5, Life=5, Energy=100, LifeCount=age)
    run_iteration(w)
    a, b, c = (cell(w, x, MID) for x in (100, 200, 300))
    assert a["Energy"] == b["Energy"] == c["Energy"]     # 8 had nothing to pay
    assert a["Life"] == b["Life"] == c["Life"]


def test_child_9_heals_with_the_energy_it_has(w):
    # before, it needed more than 20 Energy of this iteration's income
    w.envp[0]["BIOMatureEn"] = 255
    for x, genes in ((100, {13: 9}), (200, {})):
        w.EnvO[x, MID] = 0                               # not fed: no income at all
        put(w, x, MID, dna={2: 1, **genes}, Mass=10, Life=2, Energy=100)
    run_iteration(w)
    a, b = cell(w, 100, MID), cell(w, 200, MID)
    assert a["Life"] == 10 and b["Life"] < 5
    assert b["Energy"] - a["Energy"] == 20


# --- chemical resistance (user decision, 2026-10-05) -----------------------------------

@pytest.mark.parametrize("dna, mature, co, o, biod", [
    ({6: 3}, False, 3, 3, 0),
    ({6: 4}, False, 0, 0, 3),
    ({6: 5}, False, 2, 2, 1),
    ({14: 5}, False, 3, 3, 2),                       # adult 5, from birth
    ({14: 5}, True, 3 + 35, 3 + 35, 2 + 5),          # and when adult (BioDef 35)
    ({14: 17}, True, 10 - 30, 10 - 30, 5 - 30),      # 30: Shock of 25 degrees, above 10
    ({13: 3}, False, 8, 0, 0),
    ({13: 4}, False, 0, 8, 0),
    ({13: 6}, False, 10, 10, 5),
    ({13: 13}, False, 5 + 2, 5 + 2, 3 + 2),          # 2: its Shock absorption
])
def test_chemical_resistance(w, dna, mature, co, o, biod):
    w.envp[0]["BIOMatureEn"] = 255                   # the young stay young
    for k, env in enumerate((w.EnvCO, w.EnvO, w.EnvBI)):
        for x, genes in ((100 + 100 * k, {}), (150 + 100 * k, dna)):
            put(w, x, MID, dna={2: 1, **genes}, mature=mature, Mass=200, Life=200, Energy=5000)
            env[x, MID] = 35 + 50                     # 50 over BioDef, more than any resistance
    run_iteration(w)
    got = [int(cell(w, 150 + 100 * k, MID)["Life"]) - int(cell(w, 100 + 100 * k, MID)["Life"])
           for k in range(3)]
    assert got == [co, o, biod]


# --- whole simulation ---------------------------------------------------------------

def test_quadrants_match_formshow():
    q = quadrants()
    # sx = Round(EnvX / 2), sy = Round(EnvY / 2)
    assert q.tolist() == [[1, 1, 729, 422], [730, 1, 1458, 422], [1, 423, 729, 844], [730, 423, 1458, 844]]


def _total_substance(world):
    m = world.BioMass
    alive = ~m["free"][1:, 1:]
    chem = sum(float(c[1:, 1:].sum(dtype=np.float64)) for c in (world.EnvO, world.EnvCO, world.EnvBI))
    return chem + float(m["Mass"][1:, 1:][alive].sum())


def test_first_world_writes_lifegenes_text():
    sim = Simulation(seed=5)
    B = sim.world.BioMass[14, 16]  # first pixel of "L"
    assert not B["free"] and B["Mass"] == 15 and B["DNA"][8] == 57


def test_simulation_conserves_substance_and_lives():
    sim = Simulation(seed=11)
    before = _total_substance(sim.world)
    sim.iterate(60)
    assert sim.CurBio > 1000
    assert _total_substance(sim.world) == pytest.approx(before, rel=1e-4)


def test_same_seed_same_world():
    # The jitted RNG is process-wide, so the two runs must not interleave.
    a = Simulation(seed=3)
    a.iterate(15)
    b = Simulation(seed=3)
    b.iterate(15)
    assert np.array_equal(a.world.BioMass, b.world.BioMass)
    assert np.array_equal(a.world.EnvCO, b.world.EnvCO)


@njit(cache=False)
def _diffuse_scatter(Env, EE, diffuse, is_flow):
    """DiffuseChem as ported from Delphi (up to 2026-09-30): each cell scatters its shares,
    in float64 rounded to float32 per share."""
    EE[:, :] = 0
    right = diffuse + 0.05 if is_flow else diffuse
    for i in range(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            e = Env[i, j]
            if i > 1:
                EE[i - 1, j] += e * diffuse
            if i < EnvX:
                EE[i + 1, j] += e * right
            if j > 1:
                EE[i, j - 1] += e * diffuse
            if j < EnvY:
                EE[i, j + 1] += e * diffuse
            if i > 1 and j > 1 and i < EnvX and j < EnvY:
                EE[i, j] -= 4 * e * diffuse
            elif ((i == 1 and 1 < j < EnvY) or (i == EnvX and 1 < j < EnvY)
                  or (j == 1 and 1 < i < EnvX) or (j == EnvY and 1 < i < EnvX)):
                EE[i, j] -= 3 * e * diffuse
            else:
                EE[i, j] -= 2 * e * diffuse
            if i < EnvX and is_flow:
                EE[i, j] -= 0.05 * e
    for i in range(1, EnvX + 1):
        for j in range(1, EnvY + 1):
            Env[i, j] += EE[i, j]


@pytest.mark.parametrize("diffuse", [0.0, 0.03, 0.2, 0.25])
@pytest.mark.parametrize("is_flow", [False, True])
def test_diffuse_float32_matches_the_scatter_loop(diffuse, is_flow):
    # the float32 gathering DiffuseChem (2026-09-30) differs from Delphi's loop in the
    # last digits only, and keeps the total
    rng = np.random.default_rng(7)
    env = np.zeros((EnvX + 1, EnvY + 1), np.float32)
    env[1:, 1:] = rng.random((EnvX, EnvY), np.float32) * 100
    env[1, :] = env[EnvX, :] = 500                # spikes on the edges and in the corners
    env[1:, 1] = env[1:, EnvY] = 0
    env[1, 1] = env[EnvX, EnvY] = 1000
    ref = env.copy()
    ee = np.zeros_like(env)
    for _ in range(3):
        DiffuseChem(env, ee, diffuse, is_flow)
        _diffuse_scatter(ref, ee, diffuse, is_flow)
    assert np.allclose(env, ref, rtol=1e-5, atol=1e-4)
    assert env.sum(dtype=np.float64) == pytest.approx(ref.sum(dtype=np.float64), rel=1e-6)


@pytest.mark.parametrize("per_mass, energy, code, on", [
    (2, 51, 38, True), (2, 50, 38, False), (0, 31, 38, True), (2, 101, 39, True),
    (2, 249, 42, True), (2, 250, 42, False)])
def test_move_energy_sensors_use_the_cells_own_price(w, per_mass, energy, code, on):
    # 38..41: Energy > N moves, 42: Energy < 5 moves, at BIOMoveEn + per_mass * Mass (10)
    # (user decision, 2026-10-16; was BIOMoveEn for all)
    w.envp[0]["BIOMoveEn"] = 30
    w.envp[0]["BIOMoveEnForMass"] = per_mass
    B = put(w, 5, 5, Mass=10, Energy=energy)
    assert life._sensor_inner(code, B, w.envp[0], False, 0, 50, False, False, 0, False) == on


def test_random_params_draw_the_move_price_per_mass():
    # 0..5, drawn last: the other random parameters stay as they were (2026-10-16)
    from lifegenes.environment import RandomParams
    w = World()
    seen = set()
    for k in range(60):
        seed_rng(1 + (k * 2654435761) % 2147483647)
        RandomParams(w.envp)
        seen.add(int(w.envp[0]["BIOMoveEnForMass"]))
    assert seen == {0, 1, 2, 3, 4, 5}


def test_random_restart_runs():
    sim = Simulation(seed=21)
    sim.reset_board()  # second world: random parameters
    sim.iterate(20)
    assert sim.world.Its == 20


# --- stage 3: substance totals, FixMass, "Warning! Errors!" -------------------------

from lifegenes.stats import F_BIOD, F_BIOMASS, F_CO, F_O, DoStatCounts  # noqa: E402


def test_stat_counts_match_numpy():
    sim = Simulation(seed=31)
    w = sim.world
    c = DoStatCounts(w.BioMass, w.EnvO, w.EnvCO, w.EnvBI)
    alive = ~w.BioMass["free"][1:, 1:]
    assert c[F_CO] == pytest.approx(float(w.EnvCO[1:, 1:].sum(dtype=np.float64)))
    assert c[F_O] == pytest.approx(float(w.EnvO[1:, 1:].sum(dtype=np.float64)))
    assert c[F_BIOD] == pytest.approx(float(w.EnvBI[1:, 1:].sum(dtype=np.float64)))
    assert c[F_BIOMASS] == w.BioMass["Mass"][1:, 1:][alive].sum()


def _measured_total(sim):
    sim._do_stat()
    return sim.AllChemCount[0]


def test_fix_mass_first_call_only_records():
    sim = Simulation(seed=32)
    total = _measured_total(sim)
    sim.fix_mass()
    assert sim.MassOld == total


def test_fix_mass_pulls_total_back():
    sim = Simulation(seed=33)
    reference = _measured_total(sim)
    sim.fix_mass()
    sim.world.EnvCO[1:101, 5] += 1.0  # +100 units of drift
    assert _measured_total(sim) == pytest.approx(reference + 100, abs=0.01)
    sim.fix_mass()
    # Most of the drift is removed; picks that land on (near-)empty cells are skipped,
    # e.g. the default world has little detritus, so roughly 1/6 of the 5000 picks miss.
    assert reference < _measured_total(sim) < reference + 30


@pytest.mark.parametrize("drift", [3.0, 2000.0])
def test_fix_mass_ignores_tiny_and_huge_drift(drift):
    sim = Simulation(seed=34)
    reference = _measured_total(sim)
    sim.fix_mass()
    sim.world.EnvCO[1, 1:101] += drift / 100
    drifted = _measured_total(sim)
    sim.fix_mass()
    assert _measured_total(sim) == pytest.approx(drifted, abs=1e-3)
    assert drifted == pytest.approx(reference + drift, abs=0.01)


def test_errors_warning_after_1000_iterations():
    sim = Simulation(seed=35)
    sim.world.Its = 1049
    sim.AllChemCount[0] = _measured_total(sim) - 100  # pretend the last count was 100 lower
    sim.iterate(1)  # iteration 1050 -> DoStat
    assert sim.errors_warning
    sim.world.Its = 49
    sim.errors_warning = False
    sim.AllChemCount[0] = -1e9
    sim.iterate(1)  # iteration 50: too early for the check
    assert not sim.errors_warning


def test_reset_forgets_mass_reference():
    sim = Simulation(seed=36)
    _measured_total(sim)
    sim.fix_mass()
    sim.reset_board()
    assert sim.MassOld == 0


# --- omnivores, food 7..12 (user decision, 2026-10-17) ---------------------------------------

def _omnivore_and_pure(w, omni, pure, memory):
    """An omnivore at (100, MID) and a cell of food `pure` at (200, MID), the same otherwise,
    with the same chemicals and Memory flag. Returns both after one iteration."""
    for x, food in ((100, omni), (200, pure)):
        w.EnvO[x, MID] = w.EnvCO[x, MID] = w.EnvBI[x, MID] = 10
        B = put(w, x, MID, dna={2: food}, Mass=3, Life=3, Energy=100)
        h.FLAGS_SetMemory(B, memory)
    run_iteration(w)
    return cell(w, 100, MID), cell(w, 200, MID)


@pytest.mark.parametrize("omni, memory, pure", [
    (7, False, 0), (7, True, 5),      # CO -> O, extra BIOD -> O
    (8, False, 1), (8, True, 2),      # O -> CO, extra BIOD -> CO
    (9, False, 2), (9, True, 5),      # BIOD -> CO, extra BIOD -> O
    (10, False, 5), (10, True, 2),    # BIOD -> O, extra BIOD -> CO
    (11, False, 2), (11, True, 1),    # BIOD -> CO, extra O -> CO
    (12, False, 5), (12, True, 0),    # BIOD -> O, extra CO -> O
])
def test_an_omnivore_eats_its_main_food_or_with_memory_its_extra_food(w, omni, memory, pure):
    # as the cell of that food would, for OMNI_MAIN_PCT % of the Energy, or OMNI_EXTRA_PCT
    from lifegenes.constants import OMNI_EXTRA_PCT, OMNI_MAIN_PCT
    keep = int(OMNI_EXTRA_PCT[omni - 7]) if memory else OMNI_MAIN_PCT
    a, b = _omnivore_and_pure(w, omni, pure, memory)
    P = w.envp[0]
    gain = {0: P["BIOECO"] * P["EnvSun"][MID], 1: P["BIOEO"], 2: P["BIOEB"], 5: P["BIOEB"]}[pure]
    e = int(life.pas_round(gain))                                     # metabolism x1
    assert int(b["Energy"]) - int(a["Energy"]) == e - e * keep // 100
    assert a["Mass"] == b["Mass"] == 4
    for chem in (w.EnvO, w.EnvCO, w.EnvBI):                           # the same chemistry
        assert chem[100, MID] == chem[200, MID]


def test_an_omnivore_does_not_try_its_other_food(w):
    # its main food (O) is gone: no food, though its extra food (BIOD) is there
    w.EnvO[100, MID] = 0
    w.EnvBI[100, MID] = 10
    put(w, 100, MID, dna={2: 8}, Mass=3, Life=3)
    run_iteration(w)
    assert cell(w, 100, MID)["Mass"] == 3 and w.EnvBI[100, MID] == 10


def test_an_omnivore_needs_both_its_foods_allowed(w):
    P = w.envp[0]
    assert all(h.FoodTypeOn(P, f) for f in range(13))
    assert not h.FoodTypeOn(P, 13) and not h.FoodTypeOn(P, 99)
    P["DNAFoodTypeOn"][5] = 0                          # BIOD -> O off: 7, 9, 10 and 12 too
    assert [f for f in range(7, 13) if h.FoodTypeOn(P, f)] == [8, 11]
    P["DNAFoodTypeOn"][5] = 1
    P["DNAFoodTypeOn"][7:13] = 0                       # Settings: Omnivores off
    assert not any(h.FoodTypeOn(P, f) for f in range(7, 13))


def test_food_gene_goes_up_to_the_omnivores():
    from lifegenes.constants import DNAVar
    assert DNAVar[2] == 12


def test_random_params_keep_the_omnivores_on():
    # Settings can switch them off; a random restart switches them on (2026-10-17)
    from lifegenes.environment import RandomParams
    w = World()
    w.envp[0]["DNAFoodTypeOn"][7:13] = 0
    seed_rng(5)
    RandomParams(w.envp)
    assert list(w.envp[0]["DNAFoodTypeOn"][7:13]) == [1] * 6


def test_a_decision_on_disabled_sensors_does_not_fire(w):
    # Memory (gene 16 = 5) keeps Decision 1, NOT(SENSOR3): true before with sensor 3
    # disabled, never now (user decision, 2026-10-26); with sensor 3 on (no food): false
    # when the cell has food, so the NOT is true
    for x, s3 in ((100, 0), (200, 2)):                  # 2: Has Fed
        w.EnvO[x, MID] = 10
        put(w, x, MID, dna={2: 1, 10: 4 | 128, 16: 5, 23: s3}, Mass=5, Life=5, Energy=100)
    run_iteration(w)
    assert not h.FLAGS_GetMemory(cell(w, 100, MID))
    assert not h.FLAGS_GetMemory(cell(w, 200, MID))    # it has fed: NOT(true)
    w.EnvO[200, MID] = 0                                 # no food now: NOT(false)
    put(w, 200, MID, dna={2: 1, 10: 4 | 128, 16: 5, 23: 2}, Mass=5, Life=5, Energy=100)
    run_iteration(w)
    assert h.FLAGS_GetMemory(cell(w, 200, MID))


def test_sensor_86_is_true_after_giving_birth(w):
    # set by the reproduction for the rest of the turn: Memory (gene 16 = 1) keeps it
    w.envp[0]["BIOBirthEnergy"] = 50
    for x, energy in ((100, 400), (200, 20)):            # gives birth, cannot
        put(w, x, MID, dna={2: 1, 4: 0, 16: 1, 21: 86}, mature=True, Mass=8, Life=8,
            Energy=energy)
    run_iteration(w)
    assert h.FLAGS_GetMemory(cell(w, 100, MID))
    assert not h.FLAGS_GetMemory(cell(w, 200, MID))
