"""Delphi arithmetic and RNG semantics for ported code (all usable inside @njit).

Python operators differ from Delphi on negative operands and rounding; ported code
must use these instead of `//`, `%`, `int()` or `round()` wherever the sign or the
tie-breaking can matter.
"""
import numpy as np
from numba import njit


@njit(cache=True)
def pas_div(a, b):
    """Delphi `a div b`: integer division truncating toward zero (Python `//` floors)."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


@njit(cache=True)
def pas_mod(a, b):
    """Delphi `a mod b`: the result takes the sign of the dividend (Python `%` takes the divisor's)."""
    return a - pas_div(a, b) * b


@njit(cache=True)
def pas_trunc(x):
    """Delphi `Trunc(x)`: toward zero."""
    return np.int64(np.trunc(x))


@njit(cache=True)
def pas_round(x):
    """Delphi `Round(x)`: to nearest, ties to even (banker's rounding)."""
    return np.int64(np.rint(x))


@njit(cache=True)
def u8(x):
    """Store into a Delphi `byte` variable: wraps modulo 256."""
    return x & 0xFF


@njit(cache=True)
def i16(x):
    """Store into a Delphi `smallint` variable: wraps into [-32768, 32767]."""
    return ((x + 32768) & 0xFFFF) - 32768


@njit(cache=True)
def pas_random(n):
    """Delphi `Random(n)`: uniform integer in [0, n).

    For n <= 0 Delphi returns 0 (n = 0) or implementation-defined values (n < 0);
    both are mapped to 0 here.
    """
    if n <= 0:
        return 0
    return np.random.randint(0, n)


@njit(cache=True)
def pas_random_float():
    """Delphi `Random` without argument: float in [0, 1)."""
    return np.random.random()


@njit(cache=True)
def seed_rng(seed):
    """Seed the RNG used by jitted code (separate from NumPy's global RNG)."""
    np.random.seed(seed)
