"""Leeson stepped-diameter correction: model properties + engine integration."""

import math
import pathlib
import subprocess

import pytest

from wiresmith import necout
from wiresmith.leeson import (
    C_M_MHZ, NotApplicable, Section, cascade_reactance,
    check_group_geometry, correct_symmetric_element, equivalent_half,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]
EZCALC = ROOT / "engine/build/ezcalc"
needs_ezcalc = pytest.mark.skipif(not EZCALC.exists(), reason="ezcalc not built")


def test_uniform_element_is_fixed_point():
    """A uniform 'stepped' element must map to itself: same radius, same length.
    (All section impedances equal, so the cascade collapses to one line.)"""
    f = 14.0
    quarter = (C_M_MHZ / f) / 4.0
    h = quarter * 0.98  # near resonance
    secs = [Section(h / 3, 0.01), Section(h / 3, 0.01), Section(h / 3, 0.01)]
    h_eq, a_eq = equivalent_half(secs, f)
    assert a_eq == pytest.approx(0.01, rel=1e-12)
    assert h_eq == pytest.approx(h, rel=1e-9)


def test_tapered_equivalent_is_shorter_with_intermediate_radius():
    """Fat-centre/thin-tip taper: equivalent radius lies between the extremes,
    and the equivalent uniform element is shorter than the physical taper
    (the classic result: a tapered element must be built longer to resonate)."""
    f = 14.0
    quarter = (C_M_MHZ / f) / 4.0
    h = quarter * 1.0
    secs = [Section(h * 0.4, 0.019), Section(h * 0.35, 0.0127), Section(h * 0.25, 0.008)]
    h_eq, a_eq = equivalent_half(secs, f)
    assert 0.008 < a_eq < 0.019
    assert h_eq < h


def test_resonance_window_enforced():
    f = 14.0
    secs = [Section(1.0, 0.01), Section(1.0, 0.005)]  # ~2 m: far from 5.35 m quarter wave
    with pytest.raises(NotApplicable):
        equivalent_half(secs, f)


def test_geometry_rules():
    collinear = [(0, 0, 0), (1, 0, 0), (2.5, 0, 0)]
    check_group_geometry(collinear, [0.01, 0.005])  # ok
    with pytest.raises(NotApplicable):  # single wire
        check_group_geometry([(0, 0, 0), (1, 0, 0)], [0.01])
    with pytest.raises(NotApplicable):  # all same diameter
        check_group_geometry(collinear, [0.01, 0.01])
    with pytest.raises(NotApplicable):  # bent
        check_group_geometry([(0, 0, 0), (1, 0, 0), (2, 1, 0)], [0.01, 0.005])


def test_cascade_reactance_sign_behaviour():
    """Below resonance the open-tipped element is capacitive (X<0), above it
    inductive (X>0) — on the principal branch the model must reproduce that."""
    secs = [Section(2.7, 0.012), Section(2.6, 0.006)]  # h = 5.3 m
    f_res = None
    lo, hi = 12.0, 16.0
    assert cascade_reactance(secs, lo) < 0
    assert cascade_reactance(secs, hi) > 0
    # bisect the model resonance
    for _ in range(60):
        mid = (lo + hi) / 2
        if cascade_reactance(secs, mid) < 0:
            lo = mid
        else:
            hi = mid
    f_res = (lo + hi) / 2
    # equivalent element computed AT model resonance has kh = pi/2 exactly
    h_eq, _ = equivalent_half(secs, f_res)
    k = 2 * math.pi * f_res / C_M_MHZ
    assert k * h_eq == pytest.approx(math.pi / 2, abs=1e-6)


@needs_ezcalc
def test_correction_changes_nec2_result(tmp_path):
    """Engine integration: substituting the Leeson equivalent for a stepped
    dipole changes the NEC-2 feedpoint impedance measurably (the raw stepped
    result is the thing being corrected), while staying in a sane range."""
    f = 14.0
    half = [Section(2.7, 0.012), Section(2.6, 0.006)]
    full_len, a_eq = correct_symmetric_element(half, f)

    def run(deck):
        p = tmp_path / "m.nec"
        p.write_text(deck)
        subprocess.run([str(EZCALC), "-i", str(p), "-o", "m.out"],
                       cwd=tmp_path, check=True, capture_output=True, timeout=60)
        return necout.input_impedance((tmp_path / "m.out").read_text())

    # raw stepped element: 4 wires (tip-thin | fat | fat | tip-thin), fed at centre
    stepped = (
        "CE stepped dipole raw\n"
        "GW 1 5 -5.3 0 0 -2.7 0 0 0.006\n"
        "GW 2 6 -2.7 0 0 0 0 0 0.012\n"
        "GW 3 6 0 0 0 2.7 0 0 0.012\n"
        "GW 4 5 2.7 0 0 5.3 0 0 0.006\n"
        "GE 0\nFR 0 1 0 0 14 0\nEX 0 2 6 0 1 0\nXQ\nEN\n"
    )
    # Leeson equivalent: one uniform wire of full_len centred at origin
    half_eq = full_len / 2
    corrected = (
        "CE stepped dipole with Leeson equivalent\n"
        f"GW 1 21 {-half_eq:.6f} 0 0 {half_eq:.6f} 0 0 {a_eq:.6f}\n"
        "GE 0\nFR 0 1 0 0 14 0\nEX 0 1 11 0 1 0\nXQ\nEN\n"
    )
    z_raw = run(stepped)
    z_corr = run(corrected)
    assert abs(z_raw - z_corr) > 1.0          # the correction moves the result
    assert 10 < z_corr.real < 500             # and stays physical
