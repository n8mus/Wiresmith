"""EZNEC RMS ⇄ NEC peak convention: invariants verified against ezcalc."""

import pathlib
import re
import subprocess

import pytest

from wiresmith import convention, necout

ROOT = pathlib.Path(__file__).resolve().parents[1]
EZCALC = ROOT / "engine/build/ezcalc"
needs_ezcalc = pytest.mark.skipif(not EZCALC.exists(), reason="ezcalc not built")


def run(ex_amplitude: float, tmp_path: pathlib.Path) -> str:
    deck = tmp_path / "d.nec"
    deck.write_text(
        "CE dipole\n"
        "GW 1 11 0 0 -0.25 0 0 0.25 0.0005\n"
        "GE 0\n"
        "FR 0 1 0 0 299.7925 0\n"
        f"EX 0 1 6 0 {ex_amplitude} 0\n"
        "XQ\n"
        "EN\n"
    )
    subprocess.run([str(EZCALC), "-i", str(deck), "-o", "d.out"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=60)
    return (tmp_path / "d.out").read_text()


def source_power(text: str) -> float:
    block = re.search(r"ANTENNA INPUT PARAMETERS.*?\n(.*?)\n\n", text, re.S).group(1)
    return float(block.split()[-1])


def test_roundtrip():
    assert convention.peak_to_rms(convention.rms_to_peak(2.5)) == pytest.approx(2.5)


@needs_ezcalc
def test_impedance_is_convention_invariant(tmp_path):
    """Z = V/I: identical whether the source is 1 (peak) or √2 (EZNEC 1 V RMS)."""
    z_peak = necout.input_impedance(run(1.0, tmp_path))
    z_rms = necout.input_impedance(run(convention.rms_to_peak(1.0), tmp_path))
    assert abs(z_rms - z_peak) / abs(z_peak) < 1e-6


@needs_ezcalc
def test_power_scales_with_amplitude_squared(tmp_path):
    """Feeding √2× the peak amplitude (1 V RMS) doubles the delivered power —
    which is exactly why EZNEC divides source magnitudes by √2 so reported
    powers agree with a NEC deck that used the peak value.
    """
    p1 = source_power(run(1.0, tmp_path))
    p2 = source_power(run(convention.rms_to_peak(1.0), tmp_path))
    assert p2 / p1 == pytest.approx(2.0, rel=1e-4)
