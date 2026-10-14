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
# Delphi: Globals.pas, [0..7]
BIOCOLOR_R = np.array([20, 180, 20, 220, 150, 160, 220, 0], dtype=np.uint8)
# Delphi: Globals.pas, [0..7]
BIOCOLOR_G = np.array([200, 200, 160, 20, 20, 30, 90, 40], dtype=np.uint8)
# Delphi: Globals.pas, [0..7]
BIOCOLOR_B = np.array([20, 20, 250, 20, 20, 250, 20, 20], dtype=np.uint8)
# Delphi: Globals.pas, [0..7]
BIOCOLOR_RS1 = np.array([10, 90, 10, 110, 75, 80, 110, 0], dtype=np.uint8)
# Delphi: Globals.pas, [0..7]
BIOCOLOR_GS1 = np.array([100, 100, 80, 10, 10, 15, 45, 20], dtype=np.uint8)
# Delphi: Globals.pas, [0..7]
BIOCOLOR_BS1 = np.array([10, 10, 125, 10, 10, 125, 10, 10], dtype=np.uint8)
# Delphi: Globals.pas, [0..7]
BIOCOLOR_RS2 = np.array([5, 45, 5, 55, 38, 40, 55, 0], dtype=np.uint8)
# Delphi: Globals.pas, [0..7]
BIOCOLOR_GS2 = np.array([50, 50, 40, 5, 5, 8, 23, 10], dtype=np.uint8)
# Delphi: Globals.pas, [0..7]
BIOCOLOR_BS2 = np.array([5, 5, 62, 5, 5, 63, 5, 5], dtype=np.uint8)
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
DNAVar = np.array([0, 255, 6, 5, 14, 25, 10, 26, 64, 64, 255, 255, 15, 19, 71, 71, 255, 255, 255, 255, 100, 203, 203, 203, 203], dtype=np.uint8)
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

