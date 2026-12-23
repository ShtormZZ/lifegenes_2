"""World state: record dtypes mirroring the Delphi records, and the World container.

Field names keep the Pascal spelling so ported code can be compared with the original
line by line. Arrays that are 1-based in Pascal get one extra leading element (index 0
unused; for the grid it doubles as the "off-world" sentinel row/column produced by
GetY and rejected by the neighbour queries). Numba cannot handle nested boolean arrays, so boolean
array fields are stored as uint8 (0/1).
"""
from dataclasses import dataclass, field

import numpy as np

from .constants import DNAMax, EnvX, EnvY

# Delphi: LifeGlobals.pas, record BioVar
BIO_DTYPE = np.dtype([
    ("free", np.bool_),
    ("BioFlags", np.uint8),      # bit 1 isNew, 2 isMature, 4 isAttacked, 8 Memory
    ("LifeCount", np.int16),
    ("Life", np.int16),
    ("Mass", np.int16),
    ("Energy", np.int16),
    ("EvoTree", np.uint16),
    ("NextMovie", np.uint8),
    ("MoveCost", np.int16),      # the Energy its move took: 3/4 comes back if it fails; kept
                                 # after a move until its next turn (stats: Move price)
    ("Messages", np.uint8),      # high nibble MsgOut, low nibble MsgIn
    ("Actions", np.uint8),
    ("DNA", np.uint8, (DNAMax + 1,)),
])

# Delphi: LifeGlobals.pas, record EnvParams
ENVP_DTYPE = np.dtype([
    ("Diff", np.float64),
    ("StartCO", np.uint8),
    ("StartO", np.uint8),
    ("StartBIO", np.uint8),
    ("Temp_Up", np.uint8),
    ("Temp_Down", np.uint8),
    ("Sun_Up", np.uint8),
    ("Sun_Down", np.uint8),
    ("BioMut", np.uint8),
    ("BioDef", np.uint8),
    ("BIOECO", np.uint8),
    ("BIOEO", np.uint8),
    ("BIOEB", np.uint8),
    ("BIOLifeAdd", np.uint8),
    ("BIOStoreEn", np.uint8),
    ("BIOMatureAge", np.uint8),
    ("BIOModEnergy", np.uint8),
    ("BIOMatureEn", np.uint8),
    ("BIOMoveEn", np.uint8),
    ("BIOMoveEnForMass", np.uint8),  # a move costs this much more per 1 Mass (2026-10-16)
    ("isDev", np.bool_),
    ("EnvSun", np.float32, (EnvY + 1,)),
    ("EnvTemp", np.float32, (EnvY + 1,)),
    ("EnvCurRad", np.int32),
    ("isSeason", np.bool_),
    ("SeasonTemp", np.uint8),
    ("SeasonSun", np.uint8),
    ("SeasonIts", np.int16),
    ("SeasonCurr", np.int16),
    ("SeasonRad", np.uint8),
    ("SeasonType", np.bool_),
    ("Flow", np.bool_),
    ("BIODevMax", np.uint8),
    ("BIOBirthEnergy", np.int16),
    ("StartRandomBio", np.bool_),
    ("BioDna", np.uint8, (DNAMax + 1,)),
    ("isViruses", np.bool_),
    ("EnvCreateType", np.uint8),       # 0 standard, 1 sphere, 2 islands, 3 Perlin noise
    ("EnvCreateMainChem", np.uint8),   # 0 all, 1..3 O, CO, BIOD
    ("AutoBalance", np.bool_),
    ("AutoTarget", np.int32),
    ("ConstDNAAge", np.uint8, (7,)),     # [0..6]
    ("ConstDNAMbz", np.float32, (7,)),   # [0..6]
    ("ConstDNATemp", np.uint8, (26,)),   # [0..25]
    ("isDiffusion", np.bool_),
    ("DiffON", np.uint8, (4,)),          # [1..3], bool
    ("Gravity", np.uint8),
    ("DNAFoodTypeOn", np.uint8, (13,)),  # [0..12], bool (7..12, the omnivores, 2026-10-17)
    ("BIOVirusLifeDec", np.uint8),
    ("BIOVirusEnergyDec", np.uint8),
    ("BIOVirusVictimLifeDec", np.uint8),
    ("BIOVirusVictimDeathChance", np.uint8),
    ("BIOTempPenalty", np.uint8),
    # messages are sent and paid for but never delivered: a test of whether cells use them
    # (user decision, 2026-10-26)
    ("NoMessages", np.bool_),
    # the world restarts with random parameters after this many iterations, 0: never
    # (user decision, 2026-10-27); random parameters keep it
    ("RestartAfter", np.int32),
])


def _grid(dtype):
    return np.zeros((EnvX + 1, EnvY + 1), dtype=dtype)


@dataclass
class World:
    """Everything the Delphi globals (Globals.pas, LifeGlobals.pas) hold for one world."""

    BioMass: np.ndarray = field(default_factory=lambda: _grid(BIO_DTYPE))
    EnvO: np.ndarray = field(default_factory=lambda: _grid(np.float32))
    EnvCO: np.ndarray = field(default_factory=lambda: _grid(np.float32))
    EnvBI: np.ndarray = field(default_factory=lambda: _grid(np.float32))
    # Shape (1,) so jitted code gets a mutable record view via envp[0].
    envp: np.ndarray = field(default_factory=lambda: np.zeros(1, dtype=ENVP_DTYPE))
    Diffuse: float = 0.0
    isFlow: bool = False
    turn: int = 0
    turn_m: int = 0
    Its: int = 0

    def __post_init__(self):
        # Delphi zero-fills globals (free=False) and relies on PrepareBio; start empty instead.
        self.BioMass["free"] = True

    @property
    def EnvP(self):
        return self.envp[0]
