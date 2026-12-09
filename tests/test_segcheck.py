"""Segmentation check + length tapering around ports."""

import math
import pathlib
import sys

import pytest

from wiresmith import engine, segcheck
from wiresmith.ezfile import Load, Model, Source, TransLine, Wire

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
needs_ezcalc = pytest.mark.skipif(not (ROOT / "engine/build/ezcalc").exists(),
                                  reason="ezcalc not built")


def gap_dipole(gap=0.1, arm=5.0, segs=13):
    """Dipole fed in a short one-segment gap wire between two long arms."""
    m = Model(title="gap", freq_mhz=14.0)
    m.wires = [Wire((0, -gap / 2, 10), (0, gap / 2, 10), 0.002, 1),
               Wire((0, -gap / 2 - arm, 10), (0, -gap / 2, 10), 0.002, segs),
               Wire((0, gap / 2, 10), (0, gap / 2 + arm, 10), 0.002, segs)]
    m.sources = [Source(1, 50.0, 1.0, 0.0)]
    return m


def test_check_flags_short_and_mismatched_segments():
    m = gap_dipole(gap=0.01)
    txt = "\n".join(map(str, segcheck.check(m, 3.5, 30.0)))
    assert "under 0.001 λ" in txt
    assert "adjacent segment lengths differ" in txt
    assert "over 0.1 λ" not in txt


def test_taper_keeps_geometry_and_connection():
    m = gap_dipole()
    n = segcheck.taper_ports(m)
    assert n == 2
    # still one source on the gap wire, total length unchanged, ends shared exactly
    assert m.sources[0].wire == 1 and m.wires[0].segments == 1
    total = sum(math.dist(w.end1, w.end2) for w in m.wires)
    assert total == pytest.approx(10.1)
    ends = [w.end1 for w in m.wires] + [w.end2 for w in m.wires]
    for w in m.wires:                                  # every end meets another
        assert sum(1 for e in ends if e == w.end1) >= 2 or w.end1[1] == pytest.approx(-5.05)
    assert not [i for i in segcheck.check(m) if "adjacent" in i.text]
    assert segcheck.taper_ports(m) == 0                # idempotent


def test_taper_remaps_references_on_tapered_wires():
    m = gap_dipole()
    m.loads = [Load(2, 50.0, "Z", z=complex(10, 0)), Load(3, 99.0, "Z", z=complex(5, 0))]
    p_before = [_point(m, 2, 50.0), _point(m, 3, 99.0)]
    segcheck.taper_ports(m)
    p_after = [_point(m, ld.wire, ld.percent) for ld in m.loads]
    for a, b in zip(p_before, p_after):
        assert math.dist(a, b) < 1e-9


def _point(m, wn, pct):
    w = m.wires[wn - 1]
    return tuple(a + pct / 100 * (b - a) for a, b in zip(w.end1, w.end2))


@needs_ezcalc
def test_taper_converges_super_loop():
    """The coarse tapered Super Mini-Loop matches the fine untapered one."""
    import build_superloop as b
    old = b.PER_WL
    try:
        b.PER_WL = 160
        fine = b.build("stub", ground="free", taper=False)
        z_fine = engine.impedance_at(fine, 3.99)
        b.PER_WL = 40
        coarse = b.build("stub", ground="free", taper=False)
        z_raw = engine.impedance_at(coarse, 3.99)
        segcheck.taper_ports(coarse)
        z_tap = engine.impedance_at(coarse, 3.99)
    finally:
        b.PER_WL = old
    assert abs(z_raw - z_fine) / abs(z_fine) > 0.15       # the untapered error
    assert abs(z_tap - z_fine) / abs(z_fine) < 0.03       # tapered: converged
