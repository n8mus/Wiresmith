"""Golden-data validation: ezcalc vs the real EZNEC engine.

Golden fixtures in tests/golden/openpf/ are OpenPF far-field files exported
from EZNEC Pro/2+ v7 running under Wine (see tools/ezdrive.py, docs/golden-data.md).
We decode them with wiresmith.openpf and compare peak gain against a fresh ezcalc
run of the equivalent NEC deck. Peak total gain is orientation-independent, so
it is the robust cross-engine metric.
"""

import pathlib
import subprocess

import pytest

from wiresmith import necout, openpf

ROOT = pathlib.Path(__file__).resolve().parents[1]
EZCALC = ROOT / "engine/build/ezcalc"
GOLDEN = ROOT / "tests/golden/openpf"

needs_ezcalc = pytest.mark.skipif(not EZCALC.exists(), reason="engine/build/ezcalc not built")


def run_ezcalc(deck_text: str, tmp_path: pathlib.Path) -> str:
    deck = tmp_path / "m.nec"
    deck.write_text(deck_text)
    subprocess.run([str(EZCALC), "-i", str(deck), "-o", "m.out"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=120)
    return (tmp_path / "m.out").read_text()


@needs_ezcalc
def test_dipole1_peak_gain_matches_eznec(tmp_path):
    """Dipole1.ez: free-space 0.5 m dipole. EZNEC peak = 2.161 dBi."""
    hdr, cuts = openpf.parse(str(GOLDEN / "Dipole1_2D.PF"))
    assert hdr.source.startswith("EZNEC")
    eznec_peak = next(c for c in cuts if c.kind == "total").peak

    out = run_ezcalc(
        "CE Dipole1.ez equivalent\n"
        "GW 1 11 0 0 -0.25 0 0 0.25 0.0005\n"
        "GE 0\n"
        "FR 0 1 0 0 299.7925 0\n"
        "EX 0 1 6 0 1 0\n"
        "RP 0 1 361 1000 90 0 0 1\n"
        "EN\n",
        tmp_path,
    )
    ff = necout.parse_far_field(out)[0]
    ezcalc_peak = max(p.total_db for p in ff)

    assert abs(ezcalc_peak - eznec_peak) < 0.05, (
        f"ezcalc {ezcalc_peak:.3f} dBi vs EZNEC {eznec_peak:.3f} dBi"
    )


VERT1_DECK = (
    "CE Vert1.ez equivalent: 10.3 m grounded vertical, 7 MHz, MININEC ground\n"
    "GW 1 20 0 0 0 0 0 10.3 0.02\n"
    "GE 1\n"
    "GN 3 0 0 0 13 0.005\n"  # IPERF 3 = MININEC-type
    "FR 0 1 0 0 7.0 0\n"
    "EX 0 1 1 0 1 0\n"
    "RP 0 91 1 1000 0 0 1 0\n"
    "EN\n"
)


@needs_ezcalc
def test_vert1_mininec_peak_gain_matches_eznec(tmp_path):
    """Vert1.ez: grounded vertical over MININEC-type ground. EZNEC peak ~ -0.03 dBi.

    Exercises the MININEC far-field path: perfect-ground currents but
    real-ground Fresnel reflection (null at the horizon, peak aloft).
    """
    hdr, cuts = openpf.parse(str(GOLDEN / "Vert1_2D.PF"))
    assert "MININEC" in hdr.environment
    eznec_peak = next(c for c in cuts if c.kind == "total").peak

    out = run_ezcalc(VERT1_DECK, tmp_path)
    ff = necout.parse_far_field(out)[0]
    ezcalc_peak = max(p.total_db for p in ff)

    assert abs(ezcalc_peak - eznec_peak) < 0.05, (
        f"ezcalc {ezcalc_peak:.3f} dBi vs EZNEC {eznec_peak:.3f} dBi"
    )


@needs_ezcalc
def test_mininec_impedance_equals_perfect_ground(tmp_path):
    """MININEC's defining property: currents/impedance use perfect ground,
    so source Z must be identical to a perfect-ground run (only the pattern
    sees the real ground). Distinct from Sommerfeld, which loads the matrix.
    """
    perfect = VERT1_DECK.replace("GN 3 0 0 0 13 0.005", "GN 1")
    z_perfect = necout.input_impedance(run_ezcalc(perfect, tmp_path))
    z_mininec = necout.input_impedance(run_ezcalc(VERT1_DECK, tmp_path))
    assert abs(z_mininec - z_perfect) < 1e-6, f"{z_mininec} vs {z_perfect}"
