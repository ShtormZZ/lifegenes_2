import numpy as np
import pytest

from lifegenes.pascal import pas_div, pas_mod, pas_random, pas_round, pas_trunc, seed_rng


@pytest.mark.parametrize("a,b,q,r", [
    (7, 2, 3, 1),
    (-7, 2, -3, -1),   # Python: -7 // 2 == -4, -7 % 2 == 1
    (7, -2, -3, 1),
    (-7, -2, 3, -1),
    (0, 5, 0, 0),
])
def test_div_mod_truncate_toward_zero(a, b, q, r):
    assert pas_div(a, b) == q
    assert pas_mod(a, b) == r


@pytest.mark.parametrize("x,expected", [
    (0.5, 0), (1.5, 2), (2.5, 2), (-0.5, 0), (-1.5, -2), (2.4999, 2), (2.5001, 3),
])
def test_round_is_bankers(x, expected):
    assert pas_round(x) == expected


@pytest.mark.parametrize("x,expected", [(2.9, 2), (-2.9, -2), (0.0, 0)])
def test_trunc_toward_zero(x, expected):
    assert pas_trunc(x) == expected


def test_random_range_and_seed():
    seed_rng(42)
    first = [pas_random(4) for _ in range(200)]
    assert set(first) == {0, 1, 2, 3}
    seed_rng(42)
    assert [pas_random(4) for _ in range(200)] == first


def test_random_non_positive_is_zero():
    assert pas_random(0) == 0
    assert pas_random(-3) == 0


def test_int16_wraps_like_delphi_without_range_checks():
    from lifegenes.state import BIO_DTYPE
    a = np.zeros(1, BIO_DTYPE)
    a[0]["Energy"] = 32000
    a["Energy"] += np.int16(1000)
    assert a[0]["Energy"] == -32536
