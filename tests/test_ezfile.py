"""The .EZ file layer: corpus parsing, spot checks, writer round-trip, and
end-to-end import validation against established golden numbers."""

import pathlib
import subprocess

import pytest

from wiresmith import ezfile, lastz, necdeck, necout

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "reference/examples"
EZCALC = ROOT / "engine/build/ezcalc"
needs_ezcalc = pytest.mark.skipif(not EZCALC.exists(), reason="ezcalc not built")
needs_corpus = pytest.mark.skipif(not EXAMPLES.exists(), reason="example corpus missing")


# ---------- reader ----------

@needs_corpus
def test_whole_corpus_parses():
    files = sorted(list(EXAMPLES.glob("*.ez")) + list(EXAMPLES.glob("*.EZ")))
    assert len(files) >= 25
    for f in files:
        m = ezfile.read(str(f))
        assert m.freq_mhz > 0 and len(m.wires) >= 1


@needs_corpus
def test_dipole1_fields():
    m = ezfile.read(str(EXAMPLES / "Dipole1.ez"))
    assert m.title == "Dipole in free space"
    assert m.freq_mhz == pytest.approx(299.7925, abs=1e-3)
    assert m.ground == "F"
    w = m.wires[0]
    assert w.end1[1] == pytest.approx(-0.25) and w.end2[1] == pytest.approx(0.25)
    assert w.diameter_m == pytest.approx(0.001, rel=1e-4)
    assert w.segments == 11
    assert m.sources[0].percent == 50.0


@needs_corpus
def test_vert1_mininec_ground():
    m = ezfile.read(str(EXAMPLES / "Vert1.ez"))
    assert m.ground == "R" and m.ganal not in ("H", "F")  # MININEC-type
    assert m.media[0].sigma == pytest.approx(0.005, rel=1e-4)
    assert m.media[0].epsr == pytest.approx(13.0)
    assert m.wires[0].end2[2] == pytest.approx(10.3, rel=1e-5)


@needs_corpus
def test_diptl1_transmission_line():
    m = ezfile.read(str(EXAMPLES / "DipTL1.ez"))
    t = m.tlines[0]
    assert t.z0 == pytest.approx(50.0)
    assert t.vf == pytest.approx(0.66, rel=1e-4)
    assert t.length_m is None and t.length_deg is None  # actual distance
    assert m.wires[0].gauge == 12  # AWG-specified wire


def test_magic_rejected(tmp_path):
    bad = tmp_path / "bad.ez"
    bad.write_bytes(b"\0" * 400)
    with pytest.raises(ValueError):
        ezfile.read(str(bad))


# ---------- writer round-trip ----------

def _sample_model() -> ezfile.Model:
    m = ezfile.Model(title="Round trip", freq_mhz=14.0, ground="F")
    m.wires = [ezfile.Wire((0, 0, 0), (0, 0, 1.0), 0.001, 3),
               ezfile.Wire((9, 0, 0), (9, 0, 1.0), 0.002, 5)]
    m.sources = [ezfile.Source(1, 50.0, 1.0, 30.0, "V")]
    m.loads = [ezfile.Load(2, 50.0, "Z", z=complex(100.0, -25.0))]
    m.tlines = [ezfile.TransLine(1, 50.0, 2, 50.0, 75.0, 12.5, vf=0.66,
                                 reversed=True, loss_db_per_m=0.03,
                                 loss_freq_mhz=10.0)]
    return m


def test_write_read_round_trip(tmp_path):
    p = tmp_path / "rt.ez"
    ezfile.write(_sample_model(), str(p))
    m = ezfile.read(str(p))
    assert m.title == "Round trip"
    assert m.freq_mhz == pytest.approx(14.0)
    assert len(m.wires) == 2 and m.wires[1].diameter_m == pytest.approx(0.002)
    assert m.sources[0].phase_deg == pytest.approx(30.0)
    assert m.loads[0].z == pytest.approx(complex(100.0, -25.0))
    t = m.tlines[0]
    assert t.z0 == pytest.approx(75.0) and t.reversed
    assert t.length_m == pytest.approx(12.5) and t.vf == pytest.approx(0.66, rel=1e-6)
    assert t.loss_db_per_m == pytest.approx(0.03, rel=1e-6)
    assert t.loss_freq_mhz == pytest.approx(10.0)


def test_write_with_sweep_block(tmp_path):
    p = tmp_path / "sw.ez"
    ezfile.write(_sample_model(), str(p),
                 sweep_paths=(r"C:\X\$Freqs$.txt", r"C:\X\$Sweep$.txt"))
    data = p.read_bytes()
    assert ezfile.read(str(p)).title == "Round trip"  # still parses
    assert b"$Freqs$.txt" in data and data[-2:] != b""  # block present


# ---------- end-to-end import vs golden numbers ----------

def _run(deck: str, tmp_path: pathlib.Path) -> str:
    p = tmp_path / "m.nec"
    p.write_text(deck)
    subprocess.run([str(EZCALC), "-i", str(p), "-o", "m.out"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=120)
    return (tmp_path / "m.out").read_text()


@needs_ezcalc
@needs_corpus
def test_imported_dipole1_impedance(tmp_path):
    """Import -> deck -> engine matches the EZNEC LastZ golden (81.76+j46.03)."""
    m = ezfile.read(str(EXAMPLES / "Dipole1.ez"))
    m.sources[0].stype = "V"  # Z is source-type invariant; V reads directly
    z = necout.input_impedance(_run(necdeck.generate(m), tmp_path))
    assert abs(z - complex(81.756, 46.031)) / abs(complex(81.756, 46.031)) < 0.005


@needs_ezcalc
@needs_corpus
def test_imported_yagi_matches_uncorrected_golden(tmp_path):
    """55-wire Yagi import reproduces EZNEC's uncorrected pattern (9.089/16.03)."""
    m = ezfile.read(str(EXAMPLES / "20m5elya.ez"))
    out = _run(necdeck.generate(m, rp_card="RP 0 1 73 1000 90 0 0 5"), tmp_path)
    ff = necout.parse_far_field(out)[0]
    v = [p.total_db for p in ff]
    pk = max(range(len(v)), key=lambda i: v[i])
    fb = v[pk] - v[(pk + len(v) // 2) % len(v)]
    assert v[pk] == pytest.approx(9.089, abs=0.05)
    assert fb == pytest.approx(16.03, abs=0.5)


@needs_ezcalc
def test_lossy_tl_matches_eznec(tmp_path):
    """The lossy-TL cross-engine check (previously blocked by the Wine window
    bug): our writer produced tests/golden/ezfiles/lossytest.ez, EZNEC computed
    it (LossyTL_LastZ fixture), and our reader->deck->engine pipeline must
    reproduce EZNEC's feedpoint Z. Validates the EZNEC TL loss model."""
    rows = lastz.parse((ROOT / "tests/golden/lastz/LossyTL_LastZ.txt").read_text())
    z_eznec = rows[0].impedance
    m = ezfile.read(str(ROOT / "tests/golden/ezfiles/lossytest.ez"))
    assert m.tlines[0].loss_db_per_m == pytest.approx(0.03, rel=1e-6)
    deck = necdeck.generate(m).replace("RP 0 1 361 1000 90 0 0 1", "XQ")
    z = necout.input_impedance(_run(deck, tmp_path))
    assert abs(z - z_eznec) / abs(z_eznec) < 0.005, f"{z} vs {z_eznec}"


# ---------- network blocks round-trip (transformers, L-nets, virtual segs) ----------

@needs_corpus
@pytest.mark.parametrize("name", [
    "4Square L Network Feed ARRL Example.ez",
    "4Square L Network Feed With Z Matching.ez",
    "Cardioid L Network Feed ARRL Example.ez",
])
def test_network_blocks_round_trip(name, tmp_path):
    m = ezfile.read(str(EXAMPLES / name))
    assert m.lnets and (m.n_virtual > 0)          # these models exercise the blocks
    p = tmp_path / "rt.ez"
    ezfile.write(m, str(p))
    m2 = ezfile.read(str(p))
    assert len(m2.transformers) == len(m.transformers)
    assert len(m2.lnets) == len(m.lnets)
    assert m2.vseg_segments == m.vseg_segments
    a, b = m.lnets[0], m2.lnets[0]
    assert a.kind == b.kind and a.b1_cfg == b.b1_cfg
    assert a.b1_l == pytest.approx(b.b1_l) and a.b1_c == pytest.approx(b.b1_c)


@needs_corpus
def test_transformer_block_round_trip(tmp_path):
    m = ezfile.read(str(EXAMPLES / "4Square L Network Feed With Z Matching.ez"))
    assert m.transformers
    p = tmp_path / "x.ez"
    ezfile.write(m, str(p))
    x = ezfile.read(str(p)).transformers[0]
    assert x.p1_z == pytest.approx(m.transformers[0].p1_z)
    assert x.p2_z == pytest.approx(m.transformers[0].p2_z)


@needs_corpus
def test_native_40byte_sweep_block_tolerated():
    """EZNEC's own files carry a 40-byte block 11 (not AutoEZ's 340); the reader
    must skip it by header length, not choke."""
    m = ezfile.read(str(EXAMPLES / "4Square L Network Feed ARRL Example.ez"))
    assert m.freq_mhz == pytest.approx(7.15)  # parses past the native sweep block


def test_antenna_height_helpers():
    """raise_to shifts the physical antenna; distant virtual wires untouched."""
    from wiresmith.ezfile import Model, Wire
    m = Model(wires=[
        Wire((0, -5, 0), (0, 5, 0), 0.002, 21),        # element at Z=0
        Wire((2, -5, 1), (2, 5, 1), 0.002, 21),        # element at Z=1
        Wire((10000, 0, 0), (10000, 0, 0.005), 0.0005, 1),   # virtual node
    ])
    assert m.antenna_min_z() == 0.0
    delta = m.raise_to(12.0)
    assert delta == 12.0
    assert m.wires[0].end1[2] == 12.0 and m.wires[1].end1[2] == 13.0
    assert m.wires[2].end1[2] == 0.0                   # virtual wire untouched
    assert m.antenna_min_z() == 12.0
    assert m.raise_to(12.0) == 0.0                     # already there: no-op
