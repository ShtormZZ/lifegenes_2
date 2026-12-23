"""World constants and byte tables.

The tables were first taken from the Delphi original (Globals.pas, LifeGlobals.pas,
Unit1.pas); the project owns them now and changes them like any other code. Tables that
were 1-based keep a padding element at index 0.
"""
import numpy as np

# Delphi: Globals.pas has 729 x 422; the compiled Project1.exe runs a world 4 times larger.
# The port uses 2 x 2 times the source size (decision of 2026-09-24); the picture stays
# 729 x 422 (render.PicW, PicH), each pixel averaging 2 x 2 cells.
EnvX = 1458
EnvY = 844

# Mass upkeep with the all-time modules 54..57 (index 1..4): the share of its mass a cell
# pays each iteration (helpers.BIO_MassUpkeep). Index 0 (no module: the full mass) and 5
# (58: its own price) are not read. Until 2026-09-29 this was the world parameter
# EnvP.ConstDNA13, Delphi's name (it has nothing to do with gene 13).
MASS_UPKEEP_SHARE = np.array([1, 0.8, 0.6, 0.4, 0.2, 0], dtype=np.float32)

# Delphi: LifeGlobals.pas
DNAMax = 24
FoodGene = 2
ProgVersion = 100
CENTR = 5

# Delphi: Unit1.pas
StatTextMax = 21
GraphMax = 369
LogMax = 5000
MaxErrorFix = 1000

# --- tables ---
# Omnivores, food 7..12 (user decision, 2026-10-17): a main food and an extra one, which the
# cell eats while its Memory flag is set, both for less Energy: the % of it they keep (of
# all the Energy of the meal, adult module 11 too; the Mass is the same).
#   7: CO -> O,    extra BIOD -> O    8: O -> CO,    extra BIOD -> CO
#   9: BIOD -> CO, extra BIOD -> O   10: BIOD -> O,  extra BIOD -> CO
#  11: BIOD -> CO, extra O -> CO     12: BIOD -> O,  extra CO -> O
OMNI_FIRST = 7
OMNI_LAST = 12
OMNI_MAIN = np.array([0, 1, 2, 5, 2, 5], dtype=np.int64)       # food 7..12
OMNI_EXTRA = np.array([5, 2, 5, 2, 1, 0], dtype=np.int64)
OMNI_MAIN_PCT = 70
OMNI_EXTRA_PCT = np.array([50, 50, 80, 80, 50, 50], dtype=np.int64)
# The colour index of a Doomsday virus (DNA[2] = 99) in the BIOCOLOR tables (Delphi: 7).
FOOD_VIRUS = 13
# A Doomsday virus feeds while its evolution tree is below this (user decision, 2026-10-27;
# was 3).
DOOMSDAY_EVO_MAX = 5

# Delphi: Globals.pas, [0..6]; then the omnivores (7..12, 2026-10-17: the colour of the
# main food, its hue turned by 20 degrees, the other way for 11 and 12) and the Doomsday
# virus, Delphi's 7, at 13
BIOCOLOR_R = np.array([20, 180, 20, 220, 150, 160, 220, 20, 120, 20, 233, 20, 87, 0], dtype=np.uint8)
BIOCOLOR_G = np.array([200, 200, 160, 20, 20, 30, 90, 200, 200, 83, 30, 237, 30, 40], dtype=np.uint8)
BIOCOLOR_B = np.array([20, 20, 250, 20, 20, 250, 20, 80, 20, 250, 250, 250, 250, 20], dtype=np.uint8)
# the shades: Delphi's halves and quarters of the colour, for 7..12 the same
BIOCOLOR_RS1 = np.array([10, 90, 10, 110, 75, 80, 110, 10, 60, 10, 116, 10, 43, 0], dtype=np.uint8)
BIOCOLOR_GS1 = np.array([100, 100, 80, 10, 10, 15, 45, 100, 100, 41, 15, 118, 15, 20], dtype=np.uint8)
BIOCOLOR_BS1 = np.array([10, 10, 125, 10, 10, 125, 10, 40, 10, 125, 125, 125, 125, 10], dtype=np.uint8)
BIOCOLOR_RS2 = np.array([5, 45, 5, 55, 38, 40, 55, 5, 30, 5, 58, 5, 22, 0], dtype=np.uint8)
BIOCOLOR_GS2 = np.array([50, 50, 40, 5, 5, 8, 23, 50, 50, 21, 8, 59, 8, 10], dtype=np.uint8)
BIOCOLOR_BS2 = np.array([5, 5, 62, 5, 5, 63, 5, 20, 5, 63, 63, 63, 63, 5], dtype=np.uint8)
# [0..71]: Delphi's Globals.pas up to 68, then 69..71 (added 2026-09-29)
MODCOLOR_R = np.array([80, 240, 250, 200, 0, 100, 0, 0, 150, 250, 0, 250, 200, 230, 250, 200, 250, 0, 0, 150, 200, 100, 150, 150, 180, 150, 0, 200, 125, 125, 70, 70, 250, 250, 50, 250, 60, 240, 220, 240, 210, 230, 240, 0, 180, 180, 250, 240, 160, 0, 180, 0, 100, 0, 180, 220, 220, 140, 100, 20, 10, 140, 140, 250, 250, 170, 80, 150, 0, 90, 170, 230], dtype=np.uint8)
# [0..71]: Delphi's Globals.pas up to 68, then 69..71 (added 2026-09-29)
MODCOLOR_G = np.array([80, 240, 250, 0, 100, 100, 250, 250, 250, 0, 0, 0, 250, 200, 250, 100, 200, 150, 200, 0, 0, 100, 50, 0, 0, 220, 250, 200, 20, 250, 250, 250, 250, 250, 250, 0, 60, 240, 240, 220, 240, 220, 240, 150, 240, 240, 220, 240, 50, 200, 200, 100, 0, 200, 200, 130, 130, 0, 10, 130, 120, 50, 30, 250, 210, 220, 250, 160, 250, 60, 210, 120], dtype=np.uint8)
# [0..71]: Delphi's Globals.pas up to 68, then 69..71 (added 2026-09-29)
MODCOLOR_B = np.array([80, 0, 100, 250, 250, 250, 100, 200, 150, 0, 250, 250, 200, 230, 150, 250, 250, 240, 240, 0, 0, 100, 100, 150, 130, 0, 180, 250, 20, 125, 70, 0, 230, 250, 180, 0, 60, 250, 250, 250, 120, 100, 200, 200, 50, 120, 200, 230, 20, 0, 0, 200, 200, 100, 100, 0, 50, 0, 10, 130, 140, 10, 20, 210, 250, 0, 200, 170, 120, 110, 250, 170], dtype=np.uint8)
# Delphi: Globals.pas, [0..65]
MOVCOLOR_R = np.array([20, 250, 250, 200, 150, 200, 200, 220, 180, 210, 210, 0, 240, 60, 150, 190, 210, 0, 0, 0, 250, 250, 250, 250, 50, 50, 150, 50, 50, 160, 50, 50, 170, 90, 90, 200, 90, 90, 190, 90, 90, 180, 250, 240, 230, 220, 250, 240, 230, 220, 240, 120, 250, 125, 230, 250, 250, 240, 200, 100, 50, 250, 125, 100, 100, 100], dtype=np.uint8)
# Delphi: Globals.pas, [0..65]
MOVCOLOR_G = np.array([20, 250, 250, 200, 150, 200, 200, 220, 180, 100, 150, 240, 240, 0, 50, 50, 140, 0, 0, 20, 50, 0, 0, 0, 150, 50, 50, 160, 50, 50, 170, 50, 50, 200, 90, 90, 190, 90, 90, 180, 90, 90, 250, 240, 230, 220, 250, 240, 230, 220, 240, 120, 50, 25, 60, 40, 100, 120, 60, 100, 50, 0, 0, 130, 150, 180], dtype=np.uint8)
# Delphi: Globals.pas, [0..65]
MOVCOLOR_B = np.array([20, 250, 150, 200, 150, 0, 120, 50, 0, 0, 50, 50, 180, 200, 150, 190, 70, 250, 150, 230, 50, 40, 80, 150, 50, 150, 50, 50, 160, 50, 50, 170, 50, 90, 200, 90, 90, 190, 90, 90, 180, 90, 0, 0, 0, 0, 50, 40, 20, 10, 230, 115, 250, 125, 230, 200, 250, 240, 200, 100, 50, 0, 0, 100, 100, 100], dtype=np.uint8)
# Delphi: Globals.pas, [0..14]
BIRTHCOLOR_R = np.array([0, 240, 0, 50, 140, 160, 180, 200, 140, 180, 0, 100, 200, 0, 140], dtype=np.uint8)
# Delphi: Globals.pas, [0..14]
BIRTHCOLOR_G = np.array([150, 0, 160, 180, 140, 160, 180, 200, 160, 180, 210, 150, 140, 240, 240], dtype=np.uint8)
# Delphi: Globals.pas, [0..14]
BIRTHCOLOR_B = np.array([240, 0, 250, 240, 140, 160, 180, 200, 200, 0, 180, 240, 140, 240, 140], dtype=np.uint8)
# [1..24] (index 0 is padding): the largest value of each gene. All-time modules (8, 9)
# go up to 64, child modules (13) up to 19 and adult modules (14, 15) up to 71; Delphi
# had 63, 13 and 68 (child module 14 added 2026-09-28; all-time 64, child 15, 16 and
# adult 69..71 added 2026-09-29; child 17 added 2026-09-30; child 18, 19 added 2026-10-06).
# Gene 7 packs two favourite directions in its halves, up to 255 (2026-10-16; was 26).
# Gene 2 (food) goes up to 12: 7..12 are the omnivores (2026-10-17; was 6).
# Sensor genes 21..24 go up to SENS_LAST (2026-10-26; was 203).
DNAVar = np.array([0, 255, 12, 5, 14, 25, 10, 255, 64, 64, 255, 255, 15, 19, 71, 71, 255, 255, 255, 255, 100, 200, 200, 200, 200], dtype=np.uint8)
# Sensor genes (DNA 21..24): 0 disabled; 1..100 the cell itself (1 Energy a turn),
# 101..168 the chemistry, light and temperature here and 169..187 the place in the
# favourite direction (2 Energy), 188..200 the 4 neighbours (3 Energy). The neighbours were
# 191..203 until 2026-10-26, when the unused 188..190 (always false) went (user decision).
SENS_INNER_LAST = 100
SENS_ENV_LAST = 168
SENS_LOOK_LAST = 187
SENS_LAST = 200
# Delphi: Unit1.pas, [1..43] (index 0 is padding)
PIC1 = np.array([0, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 5, 5, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 9, 9, 9, 0], dtype=np.uint8)
# Delphi: Unit1.pas, [1..43] (index 0 is padding)
PIC2 = np.array([0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 3, 0, 0, 0, 4, 4, 0, 0, 5, 0, 0, 0, 5, 0, 0, 6, 6, 0, 0, 7, 7, 7, 0, 0, 0, 8, 8, 0, 0, 9, 0, 0, 0, 9], dtype=np.uint8)
# Delphi: Unit1.pas, [1..43] (index 0 is padding)
PIC3 = np.array([0, 0, 1, 0, 0, 0, 0, 2, 0, 3, 0, 3, 0, 4, 0, 0, 4, 0, 5, 0, 0, 0, 0, 0, 6, 0, 0, 6, 0, 7, 0, 0, 7, 0, 8, 0, 0, 8, 0, 9, 0, 0, 0, 0], dtype=np.uint8)
# Delphi: Unit1.pas, [1..43] (index 0 is padding)
PIC4 = np.array([0, 0, 1, 0, 0, 0, 0, 2, 0, 3, 0, 0, 0, 4, 4, 4, 4, 0, 5, 0, 0, 0, 0, 0, 6, 6, 6, 6, 0, 7, 0, 0, 7, 0, 8, 8, 8, 8, 0, 0, 9, 9, 9, 0], dtype=np.uint8)
# Delphi: Unit1.pas, [1..43] (index 0 is padding)
PIC5 = np.array([0, 0, 1, 0, 0, 0, 0, 2, 0, 3, 3, 0, 0, 4, 0, 0, 0, 0, 5, 0, 0, 5, 5, 0, 6, 0, 0, 0, 0, 7, 0, 0, 7, 0, 8, 0, 0, 0, 0, 0, 0, 0, 0, 9], dtype=np.uint8)
# Delphi: Unit1.pas, [1..43] (index 0 is padding)
PIC6 = np.array([0, 0, 1, 0, 0, 1, 0, 2, 0, 3, 0, 0, 0, 4, 0, 0, 4, 0, 5, 0, 0, 0, 5, 0, 6, 0, 0, 6, 0, 7, 0, 0, 7, 0, 8, 0, 0, 8, 0, 9, 0, 0, 0, 9], dtype=np.uint8)
# Delphi: Unit1.pas, [1..43] (index 0 is padding)
PIC7 = np.array([0, 1, 1, 1, 1, 1, 0, 2, 0, 3, 0, 0, 0, 0, 4, 4, 0, 0, 0, 5, 5, 5, 0, 0, 0, 6, 6, 0, 0, 7, 0, 0, 7, 0, 0, 8, 8, 0, 0, 0, 9, 9, 9, 0], dtype=np.uint8)

