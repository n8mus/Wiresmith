"""NEC deck import: round-trips through necdeck.generate and edge cards."""

import pathlib

import pytest

from wiresmith import ezfile, necdeck, necimport

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "reference/examples"
needs_ezcalc = pytest.mark.skipif(not (ROOT / "engine/build/ezcalc").exists(),
                                  reason="ezcalc not built")


def _dipole(**kw):
    m = ezfile.Model(title="rt dipole", freq_mhz=14.1,
                     wires=[ezfile.Wire((0, -5.2, 9), (0, 5.2, 9), 0.0016, 21)],
                     sources=[ezfile.Source(1, 50, 1.0, 0.0, "V")], **kw)
    return m


def test_voltage_source_round_trip():
    m = _dipole(ground="R", ganal="H", media=[ezfile.Medium(0.005, 13.0)])
    m2, warns = necimport.parse(necdeck.generate(m))
    assert not warns
    assert len(m2.wires) == 1 and m2.wires[0].segments == 21
    assert m2.wires[0].end1 == pytest.approx((0, -5.2, 9))
    assert m2.wires[0].diameter_m == pytest.approx(0.0016, rel=1e-4)
    assert m2.freq_mhz == pytest.approx(14.1)
    assert m2.ground == "R" and m2.ganal == "H"
    assert m2.media[0].sigma == pytest.approx(0.005)
    s = m2.sources[0]
    assert s.stype == "V" and s.wire == 1
    assert s.magnitude == pytest.approx(1.0, rel=1e-5)     # peak -> RMS undone
    assert s.percent == pytest.approx(50, abs=3)


def test_current_source_gyrator_recognized():
    m = _dipole()
    m.sources[0] = ezfile.Source(1, 50, 2.0, 30.0, "I")
    m2, warns = necimport.parse(necdeck.generate(m))
    assert not warns
    assert len(m2.wires) == 1          # gyrator host wire folded away
    s = m2.sources[0]
    assert s.stype == "I" and s.wire == 1
    assert s.magnitude == pytest.approx(2.0, rel=1e-5)
    assert s.phase_deg == pytest.approx(30.0, abs=1e-3)


def test_tl_and_loads_round_trip():
    m = _dipole()
    m.wires.append(ezfile.Wire((2, -5.2, 9), (2, 5.2, 9), 0.0016, 21))
    m.tlines = [ezfile.TransLine(1, 50, 2, 50, 450.0, 12.5, None, 1.0, True)]
    m.loads = [ezfile.Load(1, 25, "Z", z=complex(10, -370))]
    m.wire_rho = 1.72e-8
    m2, warns = necimport.parse(necdeck.generate(m))
    assert not warns
    t = m2.tlines[0]
    assert (t.wnr1, t.wnr2) == (1, 2) and t.z0 == pytest.approx(450)
    assert t.reversed and t.length_m == pytest.approx(12.5)
    ld = m2.loads[0]
    assert ld.kind == "Z" and ld.z == pytest.approx(complex(10, -370))
    assert ld.percent == pytest.approx(25, abs=3)
    assert m2.wire_rho == pytest.approx(1.72e-8, rel=1e-4)


def test_mininec_ground_and_perfect_ground():
    m = _dipole(ground="R", ganal="M", media=[ezfile.Medium(0.0303, 20.0)])
    m2, _ = necimport.parse(necdeck.generate(m))
    assert m2.ground == "R" and m2.ganal == "M"
    m = _dipole(ground="P")
    m2, _ = necimport.parse(necdeck.generate(m))
    assert m2.ground == "P"


def test_unsupported_cards_raise():
    with pytest.raises(necimport.NecImportError, match="GM"):
        necimport.parse("CE x\nGW 1 9 0 -5 3 0 5 3 .001\nGM 0 1 0 0 45 0 0 0\nGE 0\nEN")
    with pytest.raises(necimport.NecImportError, match="incident"):
        necimport.parse("CE x\nGW 1 9 0 -5 3 0 5 3 .001\nGE 0\nEX 1 1 1 0 10 0\nEN")


def test_gs_scaling():
    deck = ("CE inches\nGW 1 9 0 -196.85 118.11 0 196.85 118.11 0.0315\n"
            "GS 0 0 0.0254\nGE 0\nFR 0 1 0 0 14.1 0\nEX 0 1 5 0 1.414214 0\nEN")
    m, _ = necimport.parse(deck)
    assert m.wires[0].end2[1] == pytest.approx(5.0, rel=1e-3)
    assert m.wires[0].end1[2] == pytest.approx(3.0, rel=1e-3)


@needs_ezcalc
def test_imported_deck_computes_identically():
    """Corpus model -> deck -> import -> deck again: the engine sees the same Z."""
    from wiresmith import engine
    m = ezfile.read(str(EXAMPLES / "Dipole1.ez"))
    z1 = engine.impedance_at(m, m.freq_mhz)
    m2, _ = necimport.parse(necdeck.generate(m))
    z2 = engine.impedance_at(m2, m2.freq_mhz)
    assert z2 == pytest.approx(z1, rel=2e-3)
