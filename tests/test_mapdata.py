"""Legend breaks for the map (no files needed)."""

import pandas as pd

from zameen.mapdata import N_CLASSES, _breaks, _nice


def test_nice_rounds_to_two_significant_figures():
    assert _nice(4_637_000) == 4_600_000
    assert _nice(1_175_000) == 1_200_000
    assert _nice(72_917) == 73_000
    assert _nice(0) == 0


def test_breaks_split_listings_into_equal_classes():
    ppm = pd.Series(range(1_000_000, 6_000_000, 1000))   # uniform 10 lakh .. 60 lakh
    b = _breaks(ppm)
    assert len(b) == N_CLASSES - 1
    assert b == sorted(b)
    assert b[0] == 2_000_000 and b[-1] == 5_000_000      # quintiles of a uniform spread


def test_breaks_collapse_duplicates_instead_of_empty_classes():
    # A society where everything is listed at one rate must not produce
    # zero-width colour classes.
    b = _breaks(pd.Series([2_000_000] * 50 + [3_000_000] * 50))
    assert len(b) == len(set(b))
