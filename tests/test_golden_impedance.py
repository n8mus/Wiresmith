"""Golden impedance validation: ezcalc feedpoint Z vs the real EZNEC engine.

Golden LastZ.txt fixtures are harvested from EZNEC under Wine (tools/ezdrive.py,
docs/golden-data.md). EZNEC uses the RMS convention and ezcalc uses NEC peak,
but feedpoint impedance Z = V/I is convention-invariant, so the values compare
directly.
"""

import pathlib
import subprocess

import pytest

from wiresmith import lastz, necout

ROOT = pathlib.Path(__file__).resolve().parents[1]
EZCALC = ROOT / "engine/build/ezcalc"
GOLDEN = ROOT / "tests/golden/lastz"
needs_ezcalc = pytest.mark.skipif(not EZCALC.exists(), reason="ezcalc not built")


def run_ezcalc(deck: str, tmp_path: pathlib.Path) -> str:
    p = tmp_path / "m.nec"
    p.write_text(deck)
    subprocess.run([str(EZCALC), "-i", str(p), "-o", "m.out"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=60)
    return (tmp_path / "m.out").read_text()


@needs_ezcalc
def test_dipole1_impedance_matches_eznec(tmp_path):
    """EZNEC Dipole1 feedpoint Z = 81.76 + j46.03 ohm (from LastZ.txt)."""
    rows = lastz.parse((GOLDEN / "Dipole1_LastZ.txt").read_text())
    assert len(rows) == 1
    z_eznec = rows[0].impedance

    out = run_ezcalc(
        "CE Dipole1.ez equivalent\n"
        "GW 1 11 0 0 -0.25 0 0 0.25 0.0005\n"
        "GE 0\n"
        "FR 0 1 0 0 299.7925 0\n"
        "EX 0 1 6 0 1 0\n"
        "XQ\n"
        "EN\n",
        tmp_path,
    )
    z_ezcalc = necout.input_impedance(out)
    # cross-engine agreement (segmentation/constant differences dominate)
    assert abs(z_ezcalc - z_eznec) / abs(z_eznec) < 0.005, f"{z_ezcalc} vs {z_eznec}"


TLTEST_DECK = (GOLDEN / "tltest.nec").read_text() if (GOLDEN / "tltest.nec").exists() else None


@needs_ezcalc
@pytest.mark.skipif(TLTEST_DECK is None, reason="tltest fixture missing")
def test_transmission_line_impedance_matches_eznec(tmp_path):
    """Cross-engine TL check: source wire -> 50 ohm 30 m line -> 100 ohm load.

    EZNEC (via LastZ.txt) transforms the load to Z = 0.022 + j71.814 ohm at
    14 MHz. ezcalc's native lossless TL card must reproduce it (the small
    reactance gap is EZNEC's c=299.7925 vs the engine's CVEL=299.8).
    """
    rows = lastz.parse((GOLDEN / "TLtest_lossless_LastZ.txt").read_text())
    z_eznec = rows[0].impedance

    z_ezcalc = necout.input_impedance(run_ezcalc(TLTEST_DECK, tmp_path))
    assert abs(z_ezcalc - z_eznec) / abs(z_eznec) < 0.005, f"{z_ezcalc} vs {z_eznec}"


@needs_ezcalc
@pytest.mark.skipif(TLTEST_DECK is None, reason="tltest fixture missing")
def test_nt_card_reproduces_eznec_tl_impedance(tmp_path):
    """Our computed NT card (from wiresmith.network) reproduces EZNEC's TL result
    in the same topology — closing the loop from the network module to EZNEC."""
    from wiresmith.network import TransmissionLine

    rows = lastz.parse((GOLDEN / "TLtest_lossless_LastZ.txt").read_text())
    z_eznec = rows[0].impedance

    # same deck, TL card replaced by our computed NT card (lossless, VF=1)
    nt = TransmissionLine(z0=50.0, length_m=30.0).yparams(14.0)
    deck = TLTEST_DECK.replace("TL 1 2 2 2 50 30", nt.card(1, 2, 2, 2))
    z_nt = necout.input_impedance(run_ezcalc(deck, tmp_path))
    assert abs(z_nt - z_eznec) / abs(z_eznec) < 0.005, f"{z_nt} vs {z_eznec}"
