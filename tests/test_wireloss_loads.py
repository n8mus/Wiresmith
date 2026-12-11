"""Wire loss must survive alongside loads.

NEC-2 clears every load when an LD card follows another card type, so the
deck must emit wire loss (LD 5) and series loads (LD 4) as one group. Before
the fix, a model with both lost its wire loss without a word (found on a
copper-strap magnetic loop: feed R came out at the radiation resistance alone).
"""

import pathlib

import pytest

from wiresmith import engine, necdeck
from wiresmith.ezfile import Load, Model, Source, Wire

ROOT = pathlib.Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not (ROOT / "engine/build/ezcalc").exists(),
                                reason="ezcalc not built")


def dipole(rho=0.0, load=False):
    m = Model(title="t", freq_mhz=14.0, ground="F")
    m.wires = [Wire((0, -5.0, 0), (0, 5.0, 0), 0.001, 21)]
    m.sources = [Source(1, 50.0, 1.0, 0.0)]
    m.wire_rho = rho
    if load:
        m.loads = [Load(1, 30.0, "RLC", r=0.0, l=1e-6, rlc_config="S")]
    return m


STEEL = 1.0e-7  # ohm-m: lossy enough that the loss is plain to see


def test_ld_cards_are_one_group():
    deck = necdeck.generate(dipole(STEEL, load=True), rp_card="RP 0 1 1 1000 0 0 1 1")
    kinds = [ln.split()[0] for ln in deck.splitlines()]
    first = kinds.index("LD")
    last = len(kinds) - 1 - kinds[::-1].index("LD")
    assert all(k == "LD" for k in kinds[first:last + 1]), kinds


def test_wire_loss_kept_with_a_load():
    loss_only = (engine.impedance_at(dipole(STEEL), 14.0)
                 - engine.impedance_at(dipole(0.0), 14.0)).real
    loss_with_load = (engine.impedance_at(dipole(STEEL, True), 14.0)
                      - engine.impedance_at(dipole(0.0, True), 14.0)).real
    assert loss_only > 0.5
    assert loss_with_load == pytest.approx(loss_only, rel=0.25)
