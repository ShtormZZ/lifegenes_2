import numpy as np

from lifegenes.constants import DNAMax, EnvX, EnvY
from lifegenes.state import BIO_DTYPE, ENVP_DTYPE, World


def test_world_shapes_are_one_based():
    w = World()
    assert w.BioMass.shape == (EnvX + 1, EnvY + 1)
    for chem in (w.EnvO, w.EnvCO, w.EnvBI):
        assert chem.shape == (EnvX + 1, EnvY + 1) and chem.dtype == np.float32
    assert w.BioMass["free"].all()
    assert w.BioMass["DNA"].shape[-1] == DNAMax + 1


def test_envp_is_mutable_view():
    w = World()
    w.EnvP["EnvSun"][EnvY] = 2.5
    assert w.envp[0]["EnvSun"][EnvY] == np.float32(2.5)


def test_record_field_types_match_delphi():
    assert BIO_DTYPE["Energy"] == np.int16 and BIO_DTYPE["EvoTree"] == np.uint16
    assert BIO_DTYPE["BioFlags"] == np.uint8
    assert ENVP_DTYPE["Diff"] == np.float64 and ENVP_DTYPE["AutoTarget"] == np.int32
    assert ENVP_DTYPE["EnvSun"].shape == (EnvY + 1,)

