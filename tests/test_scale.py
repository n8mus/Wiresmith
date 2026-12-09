"""Rescale (frequency) and Scale Wires."""

import math
import os
import pathlib

import pytest

from wiresmith import engine, scale, shapes
from wiresmith.ezfile import Model, Source, TransLine, Wire

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = pathlib.Path(__file__).resolve().parents[1]
needs_ezcalc = pytest.mark.skipif(not (ROOT / "engine/build/ezcalc").exists(),
                                  reason="ezcalc not built")


def dipole():
    m = Model(title="d", freq_mhz=14.0)
    m.wires = [Wire((0, -5.0, 0), (0, 5.0, 0), 0.002, 21)]
    m.sources = [Source(1, 50.0, 1.0, 0.0)]
    return m


def test_parse_wire_list():
    assert scale.parse_wire_list("all", 4) == [1, 2, 3, 4]
    assert scale.parse_wire_list("1-2, 4", 4) == [1, 2, 4]
    with pytest.raises(ValueError):
        scale.parse_wire_list("5", 4)


@needs_ezcalc
def test_rescale_keeps_electrical_behaviour():
    """Free-space dipole, explicit diameter: rescaled Z at the new frequency
    equals the original Z at the old one (exact proportional scaling)."""
    m = dipole()
    z14 = engine.impedance_at(m, 14.0)
    m.swr_start, m.swr_stop = 13.9, 14.1
    k = scale.rescale_to(m, 7.0)
    assert k == pytest.approx(2.0) and m.freq_mhz == 7.0
    assert m.wires[0].end2[1] == pytest.approx(10.0)
    assert m.wires[0].diameter_m == pytest.approx(0.004)
    assert (m.swr_start, m.swr_stop) == (pytest.approx(6.95), pytest.approx(7.05))
    z7 = engine.impedance_at(m, 7.0)
    assert abs(z7 - z14) / abs(z14) < 2e-3


def test_scale_wires_axes_centre_and_lines():
    m = dipole()
    m.wires[0].end1, m.wires[0].end2 = (-5.0, 0, 20.0), (5.0, 0, 10.0)
    m.tlines = [TransLine(1, 50.0, -1, 0.0, 450.0, 3.0)]
    scale.scale_wires(m, 1.1, axes=(True, False, True), center=(0, 0, 20.0),
                      tl_lengths=True)
    assert m.wires[0].end1 == pytest.approx((-5.5, 0, 20.0))   # top stays put
    assert m.wires[0].end2 == pytest.approx((5.5, 0, 9.0))
    assert m.tlines[0].length_m == pytest.approx(3.3)
    assert m.wires[0].diameter_m == 0.002                       # not asked


def test_scale_some_wires_reports_loose_ends():
    m = shapes.loop_model(shapes.polygon_points(4, 40.0, "H", 10.0), 7.0)
    assert scale.disconnected_ends(m) == 0
    scale.scale_wires(m, 1.2, wires=[1])
    assert scale.disconnected_ends(m) > 0


def test_dialogs(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6 import QtWidgets
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from wiresmith.app import FrequencyDialog, ScaleWiresDialog
    m = dipole(); m.units = "F"
    m.wires[0].end1, m.wires[0].end2 = (-5.0, 0, 20.0), (5.0, 0, 10.0)
    d = ScaleWiresDialog(m)
    d.factor.setText("110%"); d.ax[1].setChecked(False)
    d._centre_top()
    assert float(d.center[2].text()) == pytest.approx(20.0 / 0.3048, rel=1e-5)
    n, loose = d.apply()
    assert n == 1 and loose == 0
    assert m.wires[0].end2[2] == pytest.approx(9.0)
    f = FrequencyDialog(m); f.f.setValue(7.0); f.rescale.setChecked(True)
    assert f.values() == (7.0, True) and "2.00000" in f.info.text()
