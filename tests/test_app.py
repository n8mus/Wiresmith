"""Headless GUI smoke test: the Control Center opens models, drives the engine,
and its plot widgets paint without a display."""

import os
import pathlib

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "reference/examples"
needs_ezcalc = pytest.mark.skipif(not (ROOT / "engine/build/ezcalc").exists(),
                                  reason="ezcalc not built")


@pytest.fixture(scope="module")
def qapp():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield app


def test_control_center_opens_and_summarises(qapp):
    from ezenec.app import ControlCenter
    w = ControlCenter(str(EXAMPLES / "20m5elya.ez"))
    assert w.tbl.item(0, 1).text() == "20m5elya.ez"
    assert "55 Wires" in w.tbl.item(3, 1).text()
    w._open(str(EXAMPLES / "4Square L Network Feed ARRL Example.ez"))
    assert "1 L Networks" in w.tbl.item(8, 1).text()


@needs_ezcalc
def test_control_center_calculates_and_plots(qapp):
    from ezenec.app import ControlCenter, LinePlot, PolarPlot
    w = ControlCenter(str(EXAMPLES / "Dipole1.ez"))
    w.model.sources[0].stype = "V"
    r = w._calc()
    assert r.impedance is not None and r.far_field is not None
    PolarPlot(r.far_field.phi, r.far_field.total_db).grab()  # paints
    LinePlot([1, 2, 3], [1.2, 1.5, 2.0], "SWR", "SWR").grab()


def test_new_model_default(qapp):
    from ezenec.app import ControlCenter
    w = ControlCenter()
    assert len(w.model.wires) == 1 and len(w.model.sources) == 1
