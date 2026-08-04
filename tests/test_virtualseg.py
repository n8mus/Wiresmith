"""EZNEC virtual segments: allocator unit tests + ezcalc node-behavior checks."""

import pathlib
import subprocess

import pytest

from wiresmith import necout
from wiresmith.network import TransmissionLine, shunt_load
from wiresmith.virtualseg import VirtualSegments

ROOT = pathlib.Path(__file__).resolve().parents[1]
EZCALC = ROOT / "engine/build/ezcalc"
needs_ezcalc = pytest.mark.skipif(not EZCALC.exists(), reason="ezcalc not built")


def run_ezcalc(deck: str, tmp_path: pathlib.Path) -> complex:
    p = tmp_path / "m.nec"
    p.write_text(deck)
    subprocess.run([str(EZCALC), "-i", str(p), "-o", "m.out"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=60)
    return necout.input_impedance((tmp_path / "m.out").read_text())


DIPOLE = "GW 1 21 0 0 -5 0 0 5 0.005\n"          # ~half-wave at 14 MHz
DIPOLE_Z = complex(65.7420, -34.4150)             # bare feedpoint (ezcalc)


def test_allocator_mapping():
    vs = VirtualSegments(first_tag=2)
    assert vs.resolve(10) == (2, 1)      # first seen -> tag 2
    assert vs.resolve(5) == (3, 1)       # next distinct -> tag 3
    assert vs.resolve(10) == (2, 1)      # same number -> same node
    assert vs.count == 2


def test_allocator_range_check():
    vs = VirtualSegments(first_tag=2)
    for bad in (0, 1000, -1):
        with pytest.raises(ValueError):
            vs.resolve(bad)


def test_gw_cards_are_distant_and_distinct():
    vs = VirtualSegments(first_tag=2)
    vs.resolve(1)
    vs.resolve(2)
    cards = vs.gw_cards()
    assert len(cards) == 2
    assert cards[0].startswith("GW 2 1 ") and cards[1].startswith("GW 3 1 ")
    # distant (>= 10 km) and distinct positions
    x0 = float(cards[0].split()[3])
    x1 = float(cards[1].split()[3])
    assert x0 >= 1e4 and x1 > x0


@needs_ezcalc
def test_source_through_line_on_virtual_segment(tmp_path):
    """Source on a virtual node feeding the dipole through a 6 m line reproduces
    the analytic TL-transformed feedpoint impedance."""
    vs = VirtualSegments(first_tag=2)
    vtag, vseg = vs.resolve(1)
    deck = (
        "CE virtual-segment feed\n" + DIPOLE
        + "\n".join(vs.gw_cards()) + "\n"
        + "GE 0\nFR 0 1 0 0 14 0\n"
        + f"TL {vtag} {vseg} 1 11 50 6\n"      # node -> dipole centre, 50 ohm 6 m
        + f"EX 0 {vtag} {vseg} 0 1 0\n"         # source on the virtual node
        + "XQ\nEN\n"
    )
    z = run_ezcalc(deck, tmp_path)
    z_expected = TransmissionLine(z0=50.0, length_m=6.0).yparams(14.0).input_impedance(DIPOLE_Z)
    assert abs(z - z_expected) / abs(z_expected) < 5e-4, f"{z} vs {z_expected}"


@needs_ezcalc
def test_parallel_load_on_virtual_node(tmp_path):
    """A parallel-connected load shunts the node: the source sees R ∥ Zin."""
    vs = VirtualSegments(first_tag=2)
    vtag, vseg = vs.resolve(1)
    rload = 200.0
    shunt = shunt_load(complex(rload, 0.0))
    deck = (
        "CE parallel load on a virtual node\n" + DIPOLE
        + "\n".join(vs.gw_cards()) + "\n"
        + "GE 0\nFR 0 1 0 0 14 0\n"
        + f"TL {vtag} {vseg} 1 11 50 6\n"
        + shunt.card(vtag, vseg, vtag, vseg) + "\n"
        + f"EX 0 {vtag} {vseg} 0 1 0\n"
        + "XQ\nEN\n"
    )
    z = run_ezcalc(deck, tmp_path)
    z_line = TransmissionLine(z0=50.0, length_m=6.0).yparams(14.0).input_impedance(DIPOLE_Z)
    z_expected = 1.0 / (1.0 / rload + 1.0 / z_line)
    assert abs(z - z_expected) / abs(z_expected) < 5e-4, f"{z} vs {z_expected}"
