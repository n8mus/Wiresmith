"""Phase 0 smoke tests: toolchain, reference engine, parser."""

import os
import pathlib
import subprocess

import pytest

from wiresmith import necout

ROOT = pathlib.Path(__file__).resolve().parents[1]
NEC2C = pathlib.Path(os.environ.get("EZENEC_NEC2C", ROOT / "reference/upstream/nec2c/nec2c"))


def run_nec2c(deck: pathlib.Path, workdir: pathlib.Path) -> str:
    # nec2c has a short fixed buffer for the output path: use cwd + relative name.
    subprocess.run(
        [str(NEC2C), "-i", str(deck), "-o", "run.out"],
        cwd=workdir,
        check=True,
        capture_output=True,
        timeout=120,
    )
    return (workdir / "run.out").read_text()


@pytest.mark.skipif(not NEC2C.exists(), reason="reference nec2c not built")
def test_ex1_dipole_impedance(tmp_path):
    """Canonical NEC-2 Example 1: λ/2 dipole, 7 segs → Z ≈ 82.70 + j46.31 Ω."""
    out = run_nec2c(ROOT / "tests/decks/ex1_dipole.nec", tmp_path)
    z = necout.input_impedance(out)
    expected = complex(82.698, 46.306)
    assert abs(z - expected) / abs(expected) < 0.01, f"got {z}"


def test_pyside6_offscreen():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    assert app is not None
