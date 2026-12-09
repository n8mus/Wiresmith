"""Transmission-line stubs (one end shorted or open).

A stub alone on a segment is a series impedance in the wire; next to a source
on the same segment it is in parallel with the source (EZNEC's rule). Both are
checked against the equivalent load, through the real engine.
"""

import cmath
import math
import pathlib

import pytest

from wiresmith import engine, ezfile, necdeck
from wiresmith.ezfile import Load, Model, Source, TransLine, Wire
from wiresmith.network import C_M_MHZ

ROOT = pathlib.Path(__file__).resolve().parents[1]
needs_ezcalc = pytest.mark.skipif(not (ROOT / "engine/build/ezcalc").exists(),
                                  reason="ezcalc not built")


def stub_z(z0, length_m, vf, f, shorted):
    t = math.tan(2 * math.pi * length_m / (vf * C_M_MHZ / f))
    return 1j * z0 * t if shorted else -1j * z0 / t


def dipole(f=14.0) -> Model:
    m = Model(title="stub test", freq_mhz=f)
    m.wires = [Wire((0, -5.0, 10), (0, 5.0, 10), 0.002, 21)]
    m.sources = [Source(1, 50.0, 1.0, 0.0)]
    return m


@needs_ezcalc
@pytest.mark.parametrize("end", [-1, -2])
def test_stub_alone_is_series_load(end):
    """A stub off-centre on the element = a series load of the stub's Zin."""
    m = dipole()
    m.tlines = [TransLine(1, 25.0, end, 0.0, 450.0, 2.0, vf=0.91)]
    z_stub = engine.calculate(m, want_currents=False).impedance

    ref = dipole()
    zl = stub_z(450.0, 2.0, 0.91, 14.0, end == -1)
    ref.loads = [Load(1, 25.0, "Z", z=zl)]
    z_load = engine.calculate(ref, want_currents=False).impedance
    assert abs(z_stub - z_load) / abs(z_load) < 1e-4


@needs_ezcalc
def test_stub_on_source_segment_is_parallel():
    """A shorted stub on the fed segment shunts the source (hairpin idea)."""
    m = dipole()
    z_bare = engine.calculate(m, want_currents=False).impedance
    m.tlines = [TransLine(1, 50.0, -1, 0.0, 300.0, 1.0, vf=1.0)]
    z_hair = engine.calculate(m, want_currents=False).impedance
    zs = stub_z(300.0, 1.0, 1.0, 14.0, True)
    expect = 1 / (1 / z_bare + 1 / zs)
    assert abs(z_hair - expect) / abs(expect) < 2e-3


def test_stub_either_end_and_ez_roundtrip(tmp_path):
    """The stub end may be End 1 or End 2; .EZ keeps it."""
    a, b = dipole(), dipole()
    a.tlines = [TransLine(1, 25.0, -1, 0.0, 450.0, 2.0, vf=0.91)]
    b.tlines = [TransLine(-1, 0.0, 1, 25.0, 450.0, 2.0, vf=0.91)]
    nt = [ln for ln in necdeck.generate(a).splitlines() if ln.startswith("NT")]
    assert nt == [ln for ln in necdeck.generate(b).splitlines() if ln.startswith("NT")]
    p = tmp_path / "stub.ez"
    ezfile.write(a, str(p))
    back = ezfile.read(str(p))
    assert back.tlines[0].wnr2 == -1 and math.isclose(back.tlines[0].vf, 0.91, rel_tol=1e-6)


def test_quarter_wave_shorted_stub_is_near_open():
    m = dipole()
    lam = C_M_MHZ / 14.0
    m.tlines = [TransLine(1, 25.0, -1, 0.0, 450.0, lam / 4 * 0.999, vf=1.0)]
    card = [ln for ln in necdeck.generate(m).splitlines() if ln.startswith("NT")][0]
    y = complex(float(card.split()[5]), float(card.split()[6]))
    assert abs(y) < 1e-3          # |Z| > 1 kohm
