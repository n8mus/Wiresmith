"""Phase 1: ezcalc (LAPACK LU fork) must reproduce reference nec2c results.

The reference binary lives in the gitignored upstream clone; build it per
CLAUDE.md. ezcalc is built with CMake into engine/build/.
"""

import os
import pathlib
import subprocess

import pytest

from wiresmith import necout

ROOT = pathlib.Path(__file__).resolve().parents[1]
REFERENCE = pathlib.Path(os.environ.get("EZENEC_NEC2C", ROOT / "reference/upstream/nec2c/nec2c"))
EZCALC = ROOT / "engine/build/ezcalc"

DECKS = [
    "ex1_dipole.nec",  # canonical free-space dipole, currents only
    "19el_432_tonna.nec",  # large free-space Yagi with wire loads, patterns
    "dip7_perfgnd.nec",  # dipole over perfect ground (GN 1)
    "dipole_gn2.nec",  # dipole over Sommerfeld-Norton real ground (GN 2)
]

needs_binaries = pytest.mark.skipif(
    not (REFERENCE.exists() and EZCALC.exists()),
    reason="reference nec2c and/or engine/build/ezcalc not built",
)


def run(binary: pathlib.Path, deck: pathlib.Path, workdir: pathlib.Path) -> str:
    out = workdir / f"{binary.name}.out"
    subprocess.run(
        [str(binary), "-i", str(deck), "-o", out.name],
        cwd=workdir,
        check=True,
        capture_output=True,
        timeout=600,
    )
    return out.read_text()


@needs_binaries
@pytest.mark.parametrize("deck", DECKS)
def test_matches_reference(deck, tmp_path):
    ref = run(REFERENCE, ROOT / "tests/decks" / deck, tmp_path)
    got = run(EZCALC, ROOT / "tests/decks" / deck, tmp_path)

    ref_z = necout.parse_source_data(ref)
    got_z = necout.parse_source_data(got)
    assert len(ref_z) == len(got_z) and ref_z, "source data block mismatch"
    for rb, gb in zip(ref_z, got_z):
        for r, g in zip(rb, gb, strict=True):
            assert abs(g.impedance - r.impedance) / abs(r.impedance) < 1e-6, (
                f"{deck}: Z {g.impedance} vs {r.impedance}"
            )

    ref_ff = necout.parse_far_field(ref)
    got_ff = necout.parse_far_field(got)
    assert len(ref_ff) == len(got_ff)
    for rb, gb in zip(ref_ff, got_ff):
        for r, g in zip(rb, gb, strict=True):
            assert (r.theta, r.phi) == (g.theta, g.phi)
            # -999.99 marks nulls; printed at 2 decimals, allow last-digit flips
            if r.total_db > -900:
                assert abs(g.total_db - r.total_db) <= 0.011, (
                    f"{deck}: gain {g.total_db} vs {r.total_db} at {r.theta},{r.phi}"
                )
