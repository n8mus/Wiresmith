"""Wire-shape helpers (paths, loops) and the GUI Create dialogs."""

import math
import os
import pathlib

import pytest

from wiresmith import engine, shapes
from wiresmith.ezfile import Model, Source

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = pathlib.Path(__file__).resolve().parents[1]
needs_ezcalc = pytest.mark.skipif(not (ROOT / "engine/build/ezcalc").exists(),
                                  reason="ezcalc not built")


def test_segs_for():
    lam = shapes.C_M_MHZ / 10.0
    assert shapes.segs_for(lam, 10.0, 40) == 40
    assert shapes.segs_for(lam / 2, 10.0, 40, odd=True) == 21
    assert shapes.segs_for(0.01, 10.0) == 1


def test_path_connects_and_closes():
    pts = [(0, 0, 10), (10, 0, 10), (10, 10, 10)]
    ws = shapes.path(pts, 14.0, closed=True)
    assert len(ws) == 3
    for a, b in zip(ws, ws[1:] + ws[:1]):
        assert a.end2 == b.end1            # exact shared points = connected
    with pytest.raises(ValueError):
        shapes.path([(0, 0, 0), (0, 0, 0)], 14.0)


def test_square_and_rectangle_geometry():
    sq = shapes.polygon_points(4, 40.0, "H", 12.0)
    sides = [math.dist(a, b) for a, b in zip(sq, sq[1:] + sq[:1])]
    assert all(abs(s - 10.0) < 1e-9 for s in sides)
    assert all(abs(p[2] - 12.0) < 1e-12 for p in sq)
    rect = shapes.rectangle_points(30.0, 10.0, "V", 5.0)
    assert min(p[2] for p in rect) == pytest.approx(5.0)
    assert max(p[2] for p in rect) == pytest.approx(15.0)
    assert all(p[1] == 0 for p in rect)
    tri = shapes.polygon_points(3, 30.0, "V", 2.0)
    assert min(p[2] for p in tri) == pytest.approx(2.0)


def test_parse_points():
    pts = shapes.parse_points("# loop\n0, 0, 10\n\n1 2 3  # corner\n")
    assert pts == [(0.0, 0.0, 10.0), (1.0, 2.0, 3.0)]
    with pytest.raises(ValueError, match="line 1"):
        shapes.parse_points("1 2")


@needs_ezcalc
def test_full_wave_loop_impedance():
    """A 1 λ square loop in free space: resonant near 1.05 λ perimeter, R ~ 100-130 ohm."""
    f = 14.0
    lam = shapes.C_M_MHZ / f
    m = shapes.loop_model(shapes.polygon_points(4, lam * 1.05, "V", 0.0), f,
                          gauge=12, per_wl=60)
    z = engine.calculate(m, want_currents=False).impedance
    assert 90 < z.real < 150 and abs(z.imag) < 60


def test_loop_dialog_builds_model(monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6 import QtWidgets
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from wiresmith.app import LoopDialog, WirePathDialog
    m = Model(title="x", freq_mhz=1.85, units="F")
    m.wires = []
    d = LoopDialog(m)
    d.shape.setCurrentIndex(0); d.perim.setText("540"); d.height.setText("60")
    d.feed.setValue(1)
    d.apply()
    assert len(m.wires) == 4 and m.sources == [Source(1, 50.0, 1.0, 0.0)]
    side_ft = math.dist(m.wires[0].end1, m.wires[0].end2) / 0.3048
    assert side_ft == pytest.approx(135.0)
    assert m.wires[0].segments % 2 == 1 and m.wires[0].gauge == 12
    assert m.wires[0].end1[2] == pytest.approx(60 * 0.3048)
    p = WirePathDialog(m)
    p.replace.setChecked(False)
    p.text.setPlainText("0 0 10\n0 0 20")
    p.feed.setValue(1); p.wire.setText("#14")
    p.apply()
    assert len(m.wires) == 5 and m.sources[-1].wire == 5
