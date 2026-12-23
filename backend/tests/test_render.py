"""World picture (render.py). Expected colours are worked out from Unit1.pas / LifeGlobals.pas."""
import numpy as np
import pytest

from lifegenes import helpers as h
from lifegenes import render as R
from lifegenes.constants import EnvX, EnvY
from lifegenes.engine import hint_message
from lifegenes.environment import ReCalcDNAConsts, ReCalcEnv, set_default_params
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


def age(world):
    return world.envp[0]["ConstDNAAge"]


def rng():
    return np.array([1], np.int64)


def pic():
    return np.zeros((R.PicH, R.PicW, 3), np.uint8)


def wpic():
    """The full-size world view buffer (one pixel per cell, x-major)."""
    return np.zeros((EnvX, EnvY, 3), np.uint8)


def snapshot(world):
    snap = np.zeros((EnvX + 1, EnvY + 1), R.SNAP_DTYPE)
    R.ExtractSnapshot(snap, world.BioMass, world.EnvO, world.EnvCO, world.EnvBI)
    return snap


def rows(world):
    r = np.zeros((EnvY + 1, 2), np.float32)
    R.ExtractRows(r, world.envp)
    return r


def world_view(world, subtype, p=None):
    p = wpic() if p is None else p
    R.VisualizeSmall(p, snapshot(world), rows(world), subtype)
    return p


def settled(world, subtype):
    """The world view of the world as it is (it has no trails since 2026-10-16)."""
    return world_view(world, subtype)


def light(world, sun, temp):
    world.envp[0]["EnvSun"][:] = sun
    world.envp[0]["EnvTemp"][:] = temp


def px(p, x, y):
    """Picture pixel of world cell (x, y) in the world view."""
    return tuple(int(v) for v in p[x - 1, y - 1])


# --- RNG --------------------------------------------------------------------------------

def test_vis_random_is_the_delphi_lcg():
    s = np.array([0], np.int64)
    assert R._vis_random(s, 100) == 0          # RandSeed 1
    assert s[0] == 1
    assert R._vis_random(s, 100) == (134775814 * 100) >> 32  # RandSeed $08088405 + 1


# --- Vis_DrawCell_Mov -------------------------------------------------------------------

def draw(world, B):
    cell = np.zeros((11, 11, 3), np.uint8)
    R.Vis_DrawCell_Mov(B, age(world), rng(), cell)
    return cell


def test_mass1_cell_without_wobble(w):
    # Actions <> 0 turns the random wobble off; mature, so the full food colour
    B = put(w, 10, 10, dna={2: 0}, mature=True, Actions=1)
    cell = draw(w, B)
    assert tuple(cell[5, 5]) == (20, 200, 20)          # BIOCOLOR[0]
    for x, y in ((5, 4), (6, 5), (5, 6), (4, 5)):
        assert tuple(cell[x, y]) == (10, 100, 10)      # BIOCOLOR_*S1[0]
    for x, y in ((4, 4), (6, 4), (4, 6), (6, 6)):
        assert tuple(cell[x, y]) == (5, 50, 5)         # BIOCOLOR_*S2[0]
    assert cell.sum() == 20 + 200 + 20 + 4 * 120 + 4 * 60


def test_memory_marks_the_centre(w):
    B = put(w, 10, 10, mature=True, Mass=3, Life=3, Actions=1)
    h.FLAGS_SetMemory(B, True)
    assert tuple(draw(w, B)[5, 5]) == (250, 50, 250)


def test_dead_virus_splash_uses_the_last_colour(w):
    # Delphi bug #22 (fixed): BIOCOLOR_*[99] read past the tables
    B = put(w, 10, 10, dna={2: 99}, Actions=50)
    B["free"] = True
    h.FLAGS_SetIsNew(B, True)
    cell = draw(w, B)
    colours = {tuple(int(v) for v in cell[x, y]) for x in range(11) for y in range(11)} - {(0, 0, 0)}
    assert colours == {(0, 20, 10)}                    # BIOCOLOR[7] div 2


def test_cells_stay_inside_their_11x11_box(w):
    """Draw every mass/direction into a padded buffer: nothing may land in the padding."""
    padded = np.zeros((21, 21, 3), np.uint8)
    view = padded[0:11, 0:11]
    s = rng()
    for mass in range(1, 21):
        for nm in (0, 1, 2, 3, 4, 241, 242, 243, 244):
            for actions in (0, 0, 0, 1, 51, 53, 54):
                for mature in (False, True):
                    B = put(w, 10, 10, dna={2: 3, 14: 5, 15: 7, 21: 150, 22: 195, 23: 150, 24: 195},
                            mature=mature, Mass=mass, Life=mass, NextMovie=nm, Actions=actions,
                            Energy=30, LifeCount=mass)
                    R.Vis_DrawCell_Mov(B, age(w), s, view)
                    assert not padded[11:].any() and not padded[:, 11:].any(), (mass, nm, actions)


# --- world view -------------------------------------------------------------------------

def test_environment_view_is_relative_to_the_chemicals_now(w):
    # not Delphi's Trunc(v)*4: one scale for R = BIOD, G = CO, B = O, the amount that
    # 90 % of all three together do not exceed; more is 255
    w.EnvBI[1:, 1:] = 2
    w.EnvCO[1:, 1:] = 4
    w.EnvO[1:, 1:] = 8                                 # a third of the values: 90 % is 8
    w.EnvO[3, 4] = 100.0                               # a peak does not change the scale
    w.EnvBI[3, 4] = 6.0
    assert R.WorldNorm(snapshot(w))[0] == 8
    p = world_view(w, 0)
    assert px(p, 6, 6) == (63, 127, 255)               # the same scale: the balance stays
    assert px(p, 3, 4) == (191, 127, 255)


def test_environment_view_does_not_stretch_traces(w):
    for chem in (w.EnvO, w.EnvCO, w.EnvBI):
        chem[1:, 1:] = 0.2
    w.EnvO[3, 4] = 0.0
    p = world_view(w, 0)
    assert px(p, 5, 5) == (51, 51, 51)                 # below 1: as if the most were 1
    assert px(p, 3, 4) == (51, 51, 0)


def test_biology_view_leaves_no_trails(w):
    # an empty place is the background at once: nothing of the last picture is kept
    # (user decision, 2026-10-16; was 80 % of it, fading)
    light(w, 0, 0)                                     # background: chemicals only, 25
    p = wpic()
    p[:] = 100
    p[7, 7] = 0
    put(w, 5, 5, dna={2: 2}, Mass=2)
    world_view(w, 1, p)
    assert px(p, 6, 6) == px(p, 8, 8) == (25, 25, 25)
    assert px(p, 5, 5) == (20, 160, 250)               # the heaviest cell: full colour
    for m in range(R.N_WORLD_MODES):
        old = wpic()
        old[:] = 200
        assert np.array_equal(world_view(w, m, old), world_view(w, m)), R.WORLD_MODES[m]


def test_background_is_chemicals_light_and_temperature(w):
    # 10 % of the Environment view colour, + up to 10 % yellow for the light (full at 20),
    # + up to 10 % white for the temperature (full at 40) (user decision, 2026-10-06)
    w.EnvBI[1:, 1:] = 0
    w.EnvCO[1:, 1:] = 5                                # 90 % of the values: 10, so 127
    light(w, 0, 0)
    for m in range(1, R.N_WORLD_MODES):
        assert px(settled(w, m), 6, 6) == (0, 12, 25), R.WORLD_MODES[m]
    light(w, 10, 0)
    assert px(settled(w, 3), 6, 6) == (12, 24, 25)
    light(w, 0, 20)
    assert px(settled(w, 3), 6, 6) == (12, 24, 37)
    light(w, 30, 50)                                   # fixed scales: past them, full
    assert px(settled(w, 3), 6, 6) == (50, 62, 50)
    light(w, 0, -5)                                    # a winter below 0: no white
    assert px(settled(w, 3), 6, 6) == (0, 12, 25)


def test_background_follows_the_rows(w):
    w.envp[0]["EnvSun"][:] = 0
    w.envp[0]["EnvTemp"][:] = 0
    w.envp[0]["EnvSun"][7] = 20
    p = settled(w, 2)
    assert px(p, 3, 7) == (50, 50, 25)
    assert px(p, 3, 8) == (25, 25, 25)
    assert (world_view(w, 0) == 255).all()             # no background in the Environment view


def test_dark_cells_are_lifted_above_the_background(w):
    put(w, 5, 5, dna={2: 99}, Mass=1)                  # a Doomsday virus: (0, 40, 20)
    put(w, 9, 9, dna={2: 2}, Mass=50)
    assert px(world_view(w, 1), 5, 5) == (0, 100, 50)  # hue kept, brightest channel 100
    put(w, 6, 6, dna={14: 36})                         # MODCOLOR[36] = (60, 60, 60)
    assert px(world_view(w, 3), 6, 6) == (100, 100, 100)


def test_biology_view_mass_is_relative_to_the_heavy_cells(w):
    # not Delphi's min(20 + Mass*5, 100): 20 % to 100 % of the mass that 99 % of the
    # cells do not exceed; a few giants do not darken the rest
    for k in range(99):
        put(w, 10 + k, 20, dna={2: 2}, Mass=10)
    put(w, 5, 5, dna={2: 2}, Mass=4)                   # 100 cells of mass <= 10
    put(w, 7, 7, dna={2: 2}, Mass=300)                 # a giant: the 1 % above
    assert R.WorldNorm(snapshot(w))[1] == 10
    p = world_view(w, 1)
    tt = 40 + 60 * 4 // 10                             # 40 % over the background
    assert px(p, 5, 5) == (tt * 20 // 100, tt * 160 // 100, tt * 250 // 100)
    assert px(p, 10, 20) == px(p, 7, 7) == (20, 160, 250)


def test_all_modes_at_once_match_one_by_one():
    from lifegenes.simulation import Simulation
    sim = Simulation(seed=3)
    sim.iterate(5)
    snap = snapshot(sim.world)
    pics = np.zeros(R.FRAMES_SHAPE, np.uint8)
    rnd = np.random.default_rng(1)
    pics[:] = rnd.integers(0, 256, pics.shape, np.uint8)   # old pictures, drawn over
    expected = pics.copy()
    r = rows(sim.world)
    R.VisualizeAll(pics, snap, r)
    for m in range(R.N_WORLD_MODES):
        R.VisualizeSmall(expected[m], snap, r, m)
        assert np.array_equal(pics[m], expected[m]), R.WORLD_MODES[m]


def test_snapshot_keeps_what_the_world_view_reads(w):
    put(w, 5, 6, dna={2: 3, 3: 4, 4: 10, 8: 14, 9: 15, 13: 16, 14: 7, 15: 8,
                      21: 1, 22: 2, 23: 3, 24: 4},
        Mass=9, EvoTree=13)
    S = snapshot(w)[5, 6]
    assert not S["free"]
    assert (S["Food"], S["Birth"], S["Mod1"], S["Mod2"]) == (3, 10, 7, 8)
    assert S["Metab"] == 4
    assert (S["All1"], S["All2"], S["Child"]) == (14, 15, 16)
    assert (S["Sens1"], S["Sens2"], S["Sens3"], S["Sens4"]) == (1, 2, 3, 4)
    assert (S["Mass"], S["EvoTree"]) == (9, 13)
    assert (S["EnvBI"], S["EnvCO"], S["EnvO"]) == (10, 10, 10)


def test_evolution_view_scale_spans_the_living_cells(w):
    # a colour scale from the 1st to the 99th percentile of EvoTree (user decision,
    # 2026-10-26; was one blue relative to the largest)
    for k in range(100):
        put(w, 10 + k, 20, EvoTree=10 + k % 21)        # 10..30
    put(w, 5, 5, EvoTree=10)
    put(w, 7, 7, EvoTree=30)
    put(w, 9, 9, EvoTree=20)
    put(w, 11, 11, EvoTree=500)                        # a far branch: no darker rest
    put(w, 13, 13, EvoTree=1)
    assert R.WorldNorm(snapshot(w))[2:] == (10, 30)
    p = world_view(w, 6)
    lut = [tuple(int(c) for c in R.EVO_LUT[k]) for k in (0, 127, 255)]
    assert px(p, 5, 5) == px(p, 13, 13) == lut[0]     # the oldest end, and below it
    assert px(p, 9, 9) == lut[1]
    assert px(p, 7, 7) == px(p, 11, 11) == lut[2]     # the newest end, and above it
    assert len(set(lut)) == 3 and min(max(c) for c in R.EVO_LUT) >= R.CELL_MIN_BRIGHT


def test_evolution_view_of_alike_cells(w):
    # Delphi bug #20 (fixed): a division by zero; here all the heights are one
    put(w, 5, 5, EvoTree=3)
    assert R.WorldNorm(snapshot(w))[2:] == (3, 3)
    assert px(world_view(w, 6), 5, 5) == tuple(int(c) for c in R.EVO_LUT[128])


def test_sensor_view_does_not_wrap(w):
    # Delphi bug #21 (fixed): tt = 50 + 4*120 = 530 gave R = G = 265 and 0xFF = 9
    put(w, 5, 5, dna={21: 195, 22: 195, 23: 195, 24: 195})
    assert px(world_view(w, 7), 5, 5) == (255, 255, 255)
    put(w, 5, 5, dna={21: 50, 22: 150})
    tt = 100 + 30 + 60                                 # base 100 over the background
    assert px(world_view(w, 7), 5, 5) == (tt // 2, tt // 2, tt)


# --- genome view (user decision, 2026-10-16) ------------------------------------------

GENOME = {2: 1, 3: 2, 4: 3, 5: 20, 6: 4, 7: 5, 8: 6, 9: 7, 13: 8, 14: 9, 15: 10}


def test_genome_view_colours_the_same_genome_alike(w):
    put(w, 5, 5, dna=GENOME, Mass=3, Energy=50, LifeCount=1)
    put(w, 9, 9, dna=GENOME, Mass=20, Energy=900, LifeCount=99)    # not by mass, energy, age
    put(w, 12, 12, dna={**GENOME, 8: 7, 9: 6, 14: 10, 15: 9})       # pairs the other way round
    put(w, 15, 15, dna={**GENOME, 1: 77, 5: 3, 6: 9, 7: 20, 10: 3, 21: 5})  # genes it does not read
    p = world_view(w, 2)
    assert px(p, 5, 5) == px(p, 9, 9) == px(p, 12, 12) == px(p, 15, 15)


@pytest.mark.parametrize("gene", [2, 3, 4, 8, 9, 13, 14, 15])
def test_genome_view_tells_each_gene(w, gene):
    put(w, 5, 5, dna=GENOME)
    put(w, 9, 9, dna={**GENOME, gene: GENOME[gene] + 30})
    p = world_view(w, 2)
    assert px(p, 5, 5) != px(p, 9, 9)


def test_genome_colours_are_bright_and_not_grey():
    for k in range(20000):
        h = (k * 2654435761) & 0xFFFFFFFF
        r, g, b = R._genome_col(h)
        hi, lo = max(r, g, b), min(r, g, b)
        assert 191 <= hi <= 255 and hi - lo >= hi * 55 // 100 - 1, (h, r, g, b)


def test_genome_colours_rarely_repeat():
    S = np.zeros(1, R.SNAP_DTYPE)[0]
    colours = set()
    for k in range(2000):                              # 2000 different genomes
        S["Food"], S["Metab"], S["Birth"], S["Mod1"] = k % 7, k // 7 % 6, k // 42 % 14, k // 588
        colours.add(R._genome_col(R._genome_hash(S)))
    assert len(colours) > 1900


def test_messages_memory_and_wars_views_are_gone():
    # removed to save drawing time (user decision, 2026-10-05)
    assert R.WORLD_MODES == ("Environment view", "Biology view (food type+mass)",
                             "Biology view (genome)", "Biology view (adult module 1)",
                             "Biology view (adult module 2)", "Reproduction", "Evolution tree",
                             "Sensor usage")
    assert R.FRAMES_SHAPE == (8, EnvX, EnvY, 3)


# --- zoom ---------------------------------------------------------------------------------

def zpic():
    return np.zeros((R.ZoomPicH, R.ZoomPicW, 3), np.uint8)


def zoom_move(world, p, xwin, ywin, shift=5):
    W, EO, ECO, EBI = R.zoom_slice(world, xwin, ywin)
    R.VisualizeZoomMove(p, W, EO, ECO, EBI, age(world), rng(), xwin, ywin, shift, False, 0, 0)


def zoom(world, p, xwin, ywin, step, blur=False, cell=(False, 0, 0)):
    W, EO, ECO, EBI = R.zoom_slice(world, xwin, ywin)
    R.VisualizeZoom(p, W, EO, ECO, EBI, age(world), rng(), xwin, ywin, step, 1, blur, *cell)


def test_zoom_background_is_the_dim_environment(w):
    p = zpic()
    zoom(w, p, 0, 0, 0)
    assert (p == 10).all()                             # O, CO, BIOD = 10, below the 40 cap


def test_zoom_selected_cell_is_grey(w):
    p = zpic()
    zoom(w, p, 10, 20, 0, cell=(True, 12, 23))         # window cell (2, 3)
    assert tuple(p[2 * R.ZOOM + 5, 1 * R.ZOOM + 5]) == (128, 128, 128)


def test_zoom_slice_wraps_x_and_is_a_copy(w):
    put(w, EnvX, 5)
    put(w, 1, 6)
    W, EO, ECO, EBI = R.zoom_slice(w, 0, 0)
    assert W.shape == (R.ZoomW + 2, R.ZoomH + 2) and EO.shape == W.shape
    assert not W[0, 5]["free"]                         # left of column 1: column EnvX
    W2 = R.zoom_slice(w, EnvX - R.ZoomW, 0)[0]
    assert not W2[R.ZoomW + 1, 6]["free"]              # right of column EnvX: column 1
    w.BioMass[EnvX, 5]["Mass"] = 9
    assert W[0, 5]["Mass"] == 1                        # not a view


def test_zoom_ray_across_the_world_edge(w):
    put(w, EnvX, 5, mature=True, Mass=1, Actions=4)    # acts right: onto (1, 5)
    put(w, 1, 5, mature=True, Mass=1, Actions=1)
    p = zpic()
    zoom(w, p, 0, 0, 3)                                # incoming rays only
    assert tuple(p[4 * R.ZOOM + 5, 1]) == (240, 0, 0)  # from the left, on window cell (1, 5)


def test_zoom_move_shows_the_bottom_row(w):
    # Delphi bug #19 (fixed): row EnvY was treated as off-world in VisualizeZoomMove
    ywin = EnvY - R.ZoomH
    put(w, 1, EnvY, mature=True, Mass=13, Life=13, Actions=1)
    p = zpic()
    zoom_move(w, p, 0, ywin)
    top = (R.ZoomH - 1) * R.ZOOM                       # first picture row of world row EnvY
    assert (p[top:, :11] != 7).any()                   # 7 = env 10 blended 70% over black
    assert (p[:top] == 7).all()


def test_zoom_ray_from_the_bottom_row(w):
    # Delphi bug #19 (fixed): the neighbour below was ignored on row EnvY - 1
    ywin = EnvY - R.ZoomH
    put(w, 1, EnvY - 1, mature=True, Mass=1, Actions=1)
    put(w, 1, EnvY, mature=True, Mass=1, Actions=1)    # acts up, onto the cell above
    p = zpic()
    zoom(w, p, 0, ywin, 2)
    top = (R.ZoomH - 2) * R.ZOOM                       # world row EnvY - 1
    assert tuple(p[top + 8, 5]) == (240, 0, 0)         # incoming ray, below the centre


def test_zoom_move_slides_a_moving_cell(w):
    put(w, 5, 5, mature=True, Mass=1, NextMovie=244)   # moved right: drawn shifted left
    p = zpic()
    zoom_move(w, p, 0, 0, shift=5)
    # the sprite centre sits at x = CENTR + 1 (moving right), then the frame shifts it -5
    col = 4 * R.ZOOM + 6 - 5
    assert tuple(p[4 * R.ZOOM + 5, col]) == (20 * 7 // 10, 200 * 7 // 10, 20 * 7 // 10)


@pytest.mark.parametrize("subtype,count", [(0, 2), (1, 8), (2, 10)])
def test_zoom_series_frame_counts(w, subtype, count):
    v = R.View()
    v.set_zoom(mode=subtype)
    frames = v.zoom_frames(v.zoom_slice(w))
    assert frames.shape == (count, R.ZoomPicH, R.ZoomPicW, 3) and v.frame_count == count


# --- clicks and view state -------------------------------------------------------------

def test_starts_with_the_zoom_on_the_logo():
    v = R.View()
    st = v.state()
    assert st["world"] == {"mode": 0, "name": "Environment view"}
    assert st["zoom"] == {"open": True, "mode": 0, "name": "Fast motion", "vis": "v2", "x0": 23, "y0": 5,
                          "w": 24, "h": 28, "scale": 1, "frames": 2, "follow": False}


def test_right_click_centres_the_zoom_window():
    v = R.View()
    v.set_zoom(open=False)
    assert v.click(100, 50, "right") == "Zoom"
    # a picture pixel covers 2 x 2 cells: cell (201, 101) lands in window column 13, row 15
    assert v.zoom_on and (v.V_XWin, v.V_YWin) == (201 - 12, 101 - 14)
    v.click(0, 0, "right")
    assert (v.V_XWin, v.V_YWin) == (0, 0)
    v.click(728, 421, "right")
    assert (v.V_XWin, v.V_YWin) == (EnvX - R.ZoomW, EnvY - R.ZoomH)


def test_left_click_cycles_world_modes():
    v = R.View()
    names = [v.click(0, 0, "left") for _ in range(len(R.WORLD_MODES))]
    assert names == list(R.WORLD_MODES[1:]) + [R.WORLD_MODES[0]]
    assert v.zoom_mode == 0


def test_set_mode_and_zoom():
    v = R.View()
    assert v.set_mode("world", 7) == "Sensor usage"
    v.set_zoom(open=False)
    assert v.set_mode("zoom", 1) == "Slow motion" and v.zoom_on and v.frame_count == 8
    with pytest.raises(ValueError):
        v.set_mode("world", 8)
    with pytest.raises(ValueError):
        v.set_zoom(mode=3)
    v.set_zoom(x0=-5, y0=10**6)
    assert (v.V_XWin, v.V_YWin) == (0, EnvY - R.ZoomH)


def test_zoom_rows_are_the_pages_choice_for_v2():
    v = R.View()
    assert v.rows == R.ZoomH
    v.set_zoom(rows=31)
    assert v.rows == 31 and v.state()["zoom"]["h"] == 31
    v.set_zoom(rows=1000)
    assert v.rows == R.ZOOM_ROWS[1]
    v.set_zoom(rows=0)
    assert v.rows == R.ZOOM_ROWS[0]
    v.set_zoom(y0=EnvY, rows=40)                       # the bottom row stays in the world
    assert v.V_YWin == EnvY - 40
    v.set_zoom(rows=20)
    assert v.V_YWin == EnvY - 40                       # fewer rows: it may stay
    v.set_zoom(vis="v1")                               # Delphi's frames: always ZoomH
    assert v.rows == R.ZoomH and v.state()["zoom"]["h"] == R.ZoomH


def test_zoom_columns_are_the_pages_choice_for_v2(w):
    # the full screen zoom: as many cells as fill the screen, within ZOOM_MAX_CELLS
    from lifegenes.cellinfo import zoom_cell_at
    v = R.View()
    v.set_zoom(cols=80, rows=45, x0=EnvX, y0=300)
    z = v.state()["zoom"]
    assert (z["w"], z["h"]) == (80, 45) and v.V_XWin == EnvX - 80   # wider: still inside
    W = v.zoom_slice(w)[0][0]
    assert W.shape == (80 + 2, 45 + 2)
    assert zoom_cell_at(v, 79 * R.ZOOM + 5, 44 * R.ZOOM + 5) == (EnvX, 300 + 45)
    v.set_zoom(cols=150, rows=90)                      # 13500 cells: the rows are cut
    assert (v.cols, v.rows) == (150, R.ZOOM_MAX_CELLS // 150)
    v.set_zoom(cols=1000)
    assert v.cols == R.ZOOM_COLS[1] and v.cols * v.rows <= R.ZOOM_MAX_CELLS
    v.set_zoom(cols=1, rows=1)
    assert (v.cols, v.rows) == (R.ZOOM_COLS[0], R.ZOOM_ROWS[0])
    v.set_zoom(cols=40, rows=30)
    v.set_zoom(vis="v1")                               # Delphi's frames: always ZoomW x ZoomH
    assert (v.cols, v.rows) == (R.ZoomW, R.ZoomH)


def test_zoom_scale_2_shows_half_the_cells_each_way(w):
    from lifegenes.cellinfo import zoom_cell_at
    v = R.View()
    v.set_zoom(x0=100, y0=50, scale=2)                 # rows follow: the same page size
    z = v.state()["zoom"]
    assert (z["w"], z["h"], z["scale"]) == (R.ZoomW // 2, R.ZoomH // 2, 2) and v.cols == 12
    W = v.zoom_slice(w)[0][0]
    assert W.shape == (12 + 2, R.ZoomH // 2 + 2)
    assert zoom_cell_at(v, 100 * R.ZOOM, 0) == (100 + 12, 51)     # past the last column
    v.set_zoom(x0=EnvX)                                # clamped by the narrower window
    assert v.V_XWin == EnvX - 12
    v.set_zoom(open=False)
    v.click(100, 50, "right")                          # centred with 12 columns, 14 rows
    assert (v.V_XWin, v.V_YWin) == (201 - 6, 101 - 7)
    v.set_zoom(scale=2, rows=20)                       # rows given: taken as they are
    assert v.rows == 20
    v.set_zoom(scale=1)
    assert (v.cols, v.rows) == (R.ZoomW, 40)
    v.set_zoom(x0=EnvX, scale=2)
    v.set_zoom(scale=1)                                # wider again: back inside the world
    assert v.V_XWin == EnvX - R.ZoomW
    with pytest.raises(ValueError):
        v.set_zoom(scale=3)
    v.set_zoom(scale=2)
    v.set_zoom(vis="v1")                               # Delphi's frames: always ZoomW
    assert v.cols == R.ZoomW and v.state()["zoom"]["w"] == R.ZoomW


def test_only_zoom_changes_redraw_the_zoom():
    v = R.View()
    z = v.zoom_serial
    v.set_world_mode(3)
    assert v.zoom_serial == z
    v.select(5, 5)                                     # grey background in the zoom
    assert v.zoom_serial == z + 1


def test_world_is_twice_the_picture():
    assert (EnvX, EnvY) == (2 * R.PicW, 2 * R.PicH) and R.SCALE == 2
    assert (R.ZoomPicW, R.ZoomPicH) == (24 * 11, 28 * 11)


def test_downsample_averages_2x2():
    src = wpic()                                          # [x, y]
    src[0, 0] = (100, 0, 3)
    src[1, 1] = (100, 8, 2)
    src[2:4, 2:4] = 255
    src[4:6, 0:2] = 9                                     # x 4..5, y 0..1: picture row 0, col 2
    dst = pic()                                           # [row, col]
    R.Downsample(src, dst)
    assert tuple(dst[0, 0]) == (50, 2, 1)                 # (0 + 100 + 0 + 100 + 2) // 4 ...
    assert tuple(dst[1, 1]) == (255, 255, 255) and not dst[2:].any()
    assert tuple(dst[0, 2]) == (9, 9, 9) and not dst[2, 0].any()


def test_png_stacks_frames():
    from io import BytesIO
    from PIL import Image
    img = Image.open(BytesIO(R.to_png(np.zeros((3, R.PicH, R.PicW, 3), np.uint8))))
    assert img.size == (R.PicW, 3 * R.PicH)


def test_webp_quality_levels():
    # the page's Quality: medium q80 (as before), high q95, best lossless (2026-10-16)
    from io import BytesIO
    from PIL import Image
    img = np.random.default_rng(1).integers(0, 256, (R.PicH, R.PicW, 3), np.uint8)
    medium, high, best = (R.to_webp(img, q) for q in ("medium", "high", "best"))
    assert R.to_webp(img) == medium
    assert medium[12:16] == high[12:16] == b"VP8 " and best[12:16] == b"VP8L"   # lossy, lossless
    assert len(medium) < len(high) < len(best)
    assert np.array_equal(np.asarray(Image.open(BytesIO(best)).convert("RGB")), img)


def test_hints():
    assert hint_message(10, "Run") == "Run"
    assert hint_message(100, "Run") == "Right click on image - zoom"
    assert hint_message(200, "x") == "Left click - change visualization"
    assert hint_message(1000, "x") == ""
