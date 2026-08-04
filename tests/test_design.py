"""The design layer: goal spec, templates, resonate, L-match, CLI round-trip."""

import math
import pathlib

import pytest

from wiresmith import engine, ezfile
from wiresmith.design import Goal, TEMPLATES, build, l_match, resonate
from wiresmith.design.report import design, save

ROOT = pathlib.Path(__file__).resolve().parents[1]
needs_ezcalc = pytest.mark.skipif(not (ROOT / "engine/build/ezcalc").exists(),
                                  reason="ezcalc not built")


def test_goal_wire_parsing():
    g = Goal(freq_mhz=14.0, wire="#14")
    assert g.wire_gauge() == 14 and 0.0015 < g.wire_diameter_m() < 0.0018
    g2 = Goal(freq_mhz=14.0, wire="2.0")
    assert g2.wire_gauge() == -1 and g2.wire_diameter_m() == pytest.approx(0.002)
    lo, hi = Goal(freq_mhz=14.175, band=(14.35, 14.0)).band_or_default()
    assert (lo, hi) == (14.0, 14.35)   # normalized


def test_templates_build_valid_models():
    for kind, t in TEMPLATES.items():
        g = Goal(freq_mhz=14.1, height_m=10.0)
        m = build(kind, g, t.start(g))
        assert m.wires and m.sources
        assert all(w.segments >= 1 for w in m.wires)
        if kind == "vertical":
            assert m.ganal == "M"      # grounded -> MININEC
        elif m.ground == "R":
            assert m.ganal == "H"      # elevated -> Sommerfeld


@needs_ezcalc
def test_resonate_dipole():
    """Resonate must drive |X| below ~2 ohm and land near the classic length."""
    g = Goal(freq_mhz=14.175, height_m=9.0, ground="average")
    p = resonate("dipole", g, tol_ohm=2.0)
    z = engine.impedance_at(build("dipole", g, p), 14.175)
    assert abs(z.imag) < 5.0
    lam = 299.7924 / 14.175
    assert 0.44 * lam < p[0] < 0.52 * lam


def test_l_match_analytic():
    """Pure math check: matching 80+j10 to 50 gives SWR ~1 at f0."""
    g = Goal(freq_mhz=14.0, band=(13.9, 14.1), z0=50.0)
    zfun = lambda f: complex(80.0, 10.0 + 30 * (f - 14.0))  # gentle slope
    d = l_match(zfun, g, [])
    assert d is not None
    centre = min(d.matched_swr, key=lambda t: abs(t[0] - 14.0))
    assert centre[1] < 1.05
    assert d.series_component and d.shunt_component


@needs_ezcalc
def test_design_and_save_round_trip(tmp_path):
    """Full pipeline (resonate-only for speed): report has engine numbers and
    the saved .ez reloads with the sweep range + Z0 embedded."""
    g = Goal(freq_mhz=14.175, band=(14.0, 14.35), height_m=9.0)
    r = design("dipole", g, optimize=False)
    assert r.z_center.real > 40 and abs(r.z_center.imag) < 30
    assert r.peak_dbi > 4 and 20 <= r.peak_elevation <= 60
    assert "dipole" in r.narrative()
    p = tmp_path / "d.ez"
    save(r, str(p))
    m = ezfile.read(str(p))
    assert math.isclose(m.swr_start, 14.0, abs_tol=1e-4)
    assert math.isclose(m.swr_z0, 50.0, abs_tol=1e-4)
    assert len(m.wires) == 1


@needs_ezcalc
def test_cli_smoke(tmp_path):
    from wiresmith.design.cli import main
    out = tmp_path / "v40.ez"
    rc = main(["vertical", "--freq", "7.15", "--no-optimize", "--no-match",
               "-o", str(out)])
    assert rc == 0 and out.exists()
    assert ezfile.read(str(out)).wires[0].end2[2] > 5  # a real vertical
