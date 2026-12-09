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
    from wiresmith.app import ControlCenter
    w = ControlCenter(str(EXAMPLES / "20m5elya.ez"))
    assert w.tbl.item(0, 1).text() == "20m5elya.ez"
    assert "55 Wires" in w.tbl.item(3, 1).text()
    w._open(str(EXAMPLES / "4Square L Network Feed ARRL Example.ez"))
    assert "1 L Networks" in w.tbl.item(8, 1).text()


@needs_ezcalc
def test_control_center_calculates_and_plots(qapp):
    from wiresmith.app import ControlCenter, LinePlot, PolarPlot
    w = ControlCenter(str(EXAMPLES / "Dipole1.ez"))
    w.model.sources[0].stype = "V"
    r = w._calc()
    assert r.impedance is not None and r.far_field is not None
    PolarPlot(r.far_field.phi, r.far_field.total_db).grab()  # paints
    LinePlot([1, 2, 3], [1.2, 1.5, 2.0], "SWR", "SWR").grab()


def test_new_model_default(qapp):
    from wiresmith.app import ControlCenter
    w = ControlCenter()
    assert len(w.model.wires) == 1 and len(w.model.sources) == 1


@needs_ezcalc
def test_current_source_impedance_is_feedpoint(qapp):
    """Regression: a current-source model must report the ANTENNA feedpoint Z,
    not the gyrator host-wire port (which gave SWR ~4900)."""
    from wiresmith import engine, ezfile
    m = ezfile.read(str(EXAMPLES / "Bydipole1.ez"))
    assert m.sources[0].stype == "I"
    r_i = engine.calculate(m)
    m2 = ezfile.read(str(EXAMPLES / "Bydipole1.ez"))
    m2.sources[0].stype = "V"          # same one-port, source-type invariant Z
    r_v = engine.calculate(m2)
    assert abs(r_i.impedance - r_v.impedance) < 0.01
    assert r_i.swr50 < 3.0


@needs_ezcalc
def test_wire_loss_changes_impedance(qapp):
    """Copper wire loss must add feedpoint resistance vs a lossless model."""
    from wiresmith import engine, ezfile
    from wiresmith.app import WireLossEditor
    m = ezfile.read(str(EXAMPLES / "Bydipole1.ez"))
    z0 = engine.calculate(m).impedance
    m.wire_rho, m.wire_mu = 1.72e-8, 1.0
    assert WireLossEditor.describe(m) == "Copper"
    z1 = engine.calculate(m).impedance
    assert z1.real > z0.real


@needs_ezcalc
def test_pattern_cuts_over_ground(qapp):
    """Over real ground an azimuth cut must not sit at 0 deg elevation (no sky
    wave there); and an elevation cut must return a full vertical plane."""
    from wiresmith import engine, ezfile
    m = ezfile.read(str(EXAMPLES / "Bydipole1.ez"))
    az = engine.calculate(m, cut="azimuth")
    assert az.far_field.at_angle > 0
    assert az.far_field.peak_dbi > -100
    el = engine.calculate(m, cut="elevation", at_angle=0.0)
    assert el.far_field.peak_dbi > 0
    assert len(el.far_field.plot_angle) > 100


@needs_ezcalc
def test_sweep_settings_persist_and_rerun(qapp, tmp_path, monkeypatch):
    """The sweep range must stick so the antenna can be adjusted and re-swept
    repeatedly, keeping the previous trace for comparison."""
    from PySide6 import QtCore
    from wiresmith.app import ControlCenter, SwrPlot
    QtCore.QCoreApplication.setOrganizationName("wiresmith-test")
    st = QtCore.QSettings("wiresmith", "wiresmith")
    st.clear()

    w = ControlCenter(str(EXAMPLES / "Bydipole1.ez"))
    w.sweep_start, w.sweep_stop, w.sweep_steps, w.sweep_z0 = 13.9, 14.3, 5, 50.0
    w._save_sweep_settings()

    sp = SwrPlot(w)
    sp.rerun()
    xs1, ys1 = sp.traces[-1][1], sp.traces[-1][2]

    # adjust the antenna, then re-run with NO new prompt
    wire = w.model.wires[0]
    e2 = list(wire.end2); e2[1] *= 0.97; wire.end2 = tuple(e2)
    sp.rerun()

    assert len(sp.traces) == 2, "previous trace kept for comparison"
    assert sp.traces[-1][1] == xs1, "same frequency points across runs"
    assert sp.traces[-1][2] != ys1, "shortening the antenna must change SWR"
    lab = sp.lbl.text()
    assert "min SWR" in lab and "max SWR" in lab   # both endpoints reported

    # a fresh window (app restart) picks the settings back up
    w2 = ControlCenter(str(EXAMPLES / "Bydipole1.ez"))
    assert (w2.sweep_start, w2.sweep_stop, w2.sweep_steps) == (13.9, 14.3, 5)


def test_sweep_bandwidth_helper(qapp):
    from wiresmith.app import SwrPlot
    xs = [14.0 + 0.01 * i for i in range(21)]
    ys = [3.0 - 0.2 * i if i <= 10 else 1.0 + 0.2 * (i - 10) for i in range(21)]
    lo, hi = SwrPlot._bandwidth(xs, ys, 2.0)
    assert 14.0 < lo < 14.1 and 14.1 < hi < 14.2 and hi > lo
    assert SwrPlot._bandwidth(xs, [5.0] * 21, 2.0) is None


@needs_ezcalc
def test_3d_pattern_with_peak_elevation(qapp):
    """The 3D pattern must report peak gain with its elevation angle, and the
    Plot3D widget must paint."""
    from wiresmith import engine, ezfile
    from wiresmith.app import Plot3D
    m = ezfile.read(str(EXAMPLES / "Bydipole1.ez"))
    p3 = engine.pattern_3d(m)
    assert len(p3.thetas) >= 10 and len(p3.phis) >= 36
    assert p3.peak_dbi > 0
    assert 0 < p3.peak_elevation <= 90          # over ground: beam is aloft
    # peak agrees with the dedicated elevation cut through the same azimuth
    els, gains = p3.elevation_cut_at_peak()
    assert max(gains) == pytest.approx(p3.peak_dbi, abs=1e-6)
    Plot3D(p3).grab()                            # renders without a display


@needs_ezcalc
def test_wire_in_ground_plane_reports_clearly(qapp):
    """A horizontal wire at Z=0 over real ground is invalid (NEC rejects it);
    the app must warn beforehand and surface the NEC error, not fail silently."""
    from wiresmith import engine, ezfile
    m = ezfile.read(str(EXAMPLES / "Dipole1.ez"))
    m.ground, m.ganal, m.media = "R", "H", [ezfile.Medium(0.005, 13.0)]
    warns = engine.geometry_warnings(m)
    assert warns and "ground plane" in warns[0].lower()
    with pytest.raises(engine.EngineError) as ei:
        engine.pattern_3d(m)
    assert "GROUND PLANE" in str(ei.value).upper()


@needs_ezcalc
def test_elevated_antenna_over_ground_3d_ok(qapp):
    """A properly elevated antenna over real ground gives a 3D pattern with the
    beam aloft, and raises no geometry warning."""
    from wiresmith import engine, ezfile
    m = ezfile.Model(title="up", freq_mhz=14.0, ground="R", ganal="H",
                     media=[ezfile.Medium(0.005, 13.0)])
    m.wires = [ezfile.Wire((-5, 0, 10), (5, 0, 10), 0.002, 21)]
    m.sources = [ezfile.Source(1, 50, 1, 0, "V")]
    assert engine.geometry_warnings(m) == []
    p = engine.pattern_3d(m)
    assert p.peak_dbi > 0 and p.peak_elevation > 0


@needs_ezcalc
def test_grounded_vertical_not_flagged(qapp):
    """A base-grounded vertical (base at Z=0, tip up) is valid and must not be
    warned about."""
    from wiresmith import engine, ezfile
    m = ezfile.read(str(EXAMPLES / "Vert1.ez"))
    assert engine.geometry_warnings(m) == []
    engine.pattern_3d(m)  # runs without error


def test_wires_editor_awg_gauge(qapp):
    """The Dia column must show '#12' for AWG wires, accept '#14' entry
    (setting gauge + the right diameter), accept plain numbers in the model's
    diameter units, and the gauge must survive save/reopen."""
    import os
    import tempfile
    from wiresmith import ezfile
    from wiresmith.app import WiresEditor
    from wiresmith.necdeck import awg_diameter_m

    m = ezfile.read(str(EXAMPLES / "Bydipole1.ez"))
    d = WiresEditor(m, None)
    assert d.t.item(0, 6).text() == "#12"
    assert "in" in d.t.horizontalHeaderItem(6).text()   # feet model -> inches

    d.t.item(0, 6).setText("#14")
    d.apply()
    assert m.wires[0].gauge == 14
    assert m.wires[0].diameter_m == pytest.approx(awg_diameter_m(14))

    d2 = WiresEditor(m, None)
    d2.t.item(0, 6).setText("0.1")                       # 0.1 inch
    d2.apply()
    assert m.wires[0].gauge == -1
    assert m.wires[0].diameter_m == pytest.approx(0.00254)

    m.wires[0].gauge, m.wires[0].diameter_m = 14, awg_diameter_m(14)
    tf = tempfile.mktemp(suffix=".ez")
    ezfile.write(m, tf)
    assert ezfile.read(tf).wires[0].gauge == 14
    os.remove(tf)


def test_sweep_settings_saved_in_model(qapp, tmp_path):
    """The SWR sweep range and reference Z0 must persist through Save As /
    reopen -- they live on the model, not just app-global settings.
    (Field-test: set 14-14.35 MHz and 75 ohm on Bydipole1, it kept reverting.)"""
    import math
    from wiresmith import ezfile
    from wiresmith.app import ControlCenter

    w = ControlCenter(str(EXAMPLES / "Bydipole1.ez"))
    w.sweep_start, w.sweep_stop, w.sweep_steps, w.sweep_z0 = 14.0, 14.35, 15, 75.0
    w._store_sweep_to_model()
    assert w.model.swr_z0 == 75.0 and w.model.swr_start == 14.0

    p = tmp_path / "tuned.ez"
    ezfile.write(w.model, str(p))
    m = ezfile.read(str(p))
    assert math.isclose(m.swr_start, 14.0, abs_tol=1e-4)
    assert math.isclose(m.swr_stop, 14.35, abs_tol=1e-4)
    assert m.swr_steps == 15
    assert math.isclose(m.swr_z0, 75.0, abs_tol=1e-4)

    # a fresh window adopts them on open
    w2 = ControlCenter(str(p))
    assert w2.sweep_z0 == pytest.approx(75.0, abs=1e-4)
    assert w2.sweep_steps == 15


def test_network_editors_round_trip(qapp):
    """TL / transformer / L-network table editors populate from the model and
    write edited rows back."""
    from wiresmith import ezfile
    from wiresmith.app import LNetsEditor, TransformersEditor, TransLinesEditor
    m = ezfile.Model(wires=[ezfile.Wire((0, -5, 9), (0, 5, 9), 0.002, 21),
                            ezfile.Wire((2, -5, 9), (2, 5, 9), 0.002, 21)])
    m.tlines = [ezfile.TransLine(1, 50, 2, 50, 450.0, 12.5, None, 0.66,
                                 True, 0.55 / 30.48, 14.0)]
    m.transformers = [ezfile.Transformer(1, 50, 2, 50, 50.0, 200.0)]
    m.lnets = [ezfile.LNetwork(1, 50, 2, 50, "Z", complex(0, 43), complex(0, -95))]

    d = TransLinesEditor(m)
    assert d.t.item(0, 4).text() == "450"
    assert d.t.item(0, 9).text() == "Y"
    d.t.item(0, 4).setText("300")               # change Z0
    d.t.item(0, 5).setText("90d")               # electrical length
    d.apply()
    t = m.tlines[0]
    assert t.z0 == 300 and t.length_deg == 90 and t.length_m is None
    assert t.reversed and t.vf == 0.66
    assert t.loss_db_per_m == pytest.approx(0.55 / 30.48)

    d = TransformersEditor(m)
    d.t.item(0, 5).setText("450")
    d.apply()
    assert m.transformers[0].p2_z == 450

    d = LNetsEditor(m)
    assert d.t.item(0, 5).text() == "43"
    d.t.item(0, 7).setText("-120")
    d.apply()
    assert m.lnets[0].b2_z == complex(0, -120)
    assert m.lnets[0].b1_z == complex(0, 43)


def test_plain_save_and_dirty_marker(qapp, tmp_path):
    """Edits mark the model dirty (asterisk); Save overwrites the current file
    and clears the flag; reopening sees the change."""
    from wiresmith import ezfile
    from wiresmith.app import ControlCenter
    w = ControlCenter()
    p = str(tmp_path / "t.ez")
    w._write(p)
    assert not w._dirty and w.path == p
    w.model.freq_mhz = 7.2
    w._mark_dirty()
    assert w._dirty
    assert w.tbl.item(0, 1).text().endswith("*")
    assert w.windowTitle().endswith("*")
    w.save()                                    # plain save, no dialog
    assert not w._dirty
    assert ezfile.read(p).freq_mhz == pytest.approx(7.2)
    assert not w.tbl.item(0, 1).text().endswith("*")


def test_import_nec_deck(qapp, tmp_path):
    """File > Import NEC parses a deck into the live model, unsaved."""
    from wiresmith import necdeck
    from wiresmith.app import ControlCenter
    w = ControlCenter()
    deck = tmp_path / "d.nec"
    deck.write_text(necdeck.generate(w.model))
    from wiresmith import necimport
    m2, warns = necimport.read(str(deck))
    w.model, w.path = m2, None
    w._dirty = True
    w._refresh()
    assert not warns
    assert w.tbl.item(0, 1).text() == "(unsaved)*"
    assert len(w.model.wires) == 1


def test_network_editor_no_edit_apply_is_bit_exact(qapp):
    """OK without touching anything must not perturb float32 file values
    through the rounded display text."""
    from wiresmith import ezfile
    from wiresmith.app import LNetsEditor, TransformersEditor, TransLinesEditor
    p = str(EXAMPLES / "4Square TL ARRL Example.ez")
    m, orig = ezfile.read(p), ezfile.read(p)
    for E in (TransLinesEditor, TransformersEditor, LNetsEditor):
        E(m).apply()
    assert m.tlines == orig.tlines
    assert m.transformers == orig.transformers
    assert m.lnets == orig.lnets


def test_antenna_height_dialog(qapp, monkeypatch):
    """Edit > Antenna Height shifts all wires and marks the model dirty."""
    from PySide6 import QtWidgets
    from wiresmith.app import ControlCenter
    w = ControlCenter()
    monkeypatch.setattr(QtWidgets.QInputDialog, "getDouble",
                        staticmethod(lambda *a, **k: (12.0, True)))
    w.edit_height()
    assert w.model.antenna_min_z() == pytest.approx(12.0)
    assert w._dirty


def test_antenna_view_ignores_virtual_wires(qapp):
    """Regression: the KT-34XA's balun virtual-node wire 10 km out must not
    collapse the antenna view's auto-scale to a dot."""
    from wiresmith import ezfile
    from wiresmith.app import AntennaView
    m = ezfile.read(str(ROOT / "antenna models/KT34XA.ez"))
    phys = m.antenna_wires()
    assert len(phys) == len(m.wires) - 1          # exactly the virtual node out
    assert all(abs(w.end1[0]) < 20 for w in phys)  # all within the boom span
    v = AntennaView(m)
    v.canvas.grab()                                # paints, filtered


def test_ground_editor_constants(qapp, tmp_path):
    """Ground dialog: soil preset fills sigma/epsr, typed values stick, the
    summary names the soil, and the constants reach the deck and the file."""
    from wiresmith import ezfile, necdeck
    from wiresmith.app import GroundEditor
    m = ezfile.Model(title="g", freq_mhz=7.1)
    m.wires = [ezfile.Wire((0, -10, 10), (0, 10, 10), 0.002, 21)]
    m.sources = [ezfile.Source(1, 50.0, 1.0, 0.0)]
    d = GroundEditor(m)
    assert not d.sigma.isEnabled()                 # free space: no constants
    d.kind.setCurrentIndex(2)
    d.soil.setCurrentIndex(4)                      # Poor
    assert d.sigma.text() == "0.002" and d.epsr.text() == "13"
    d.sigma.setText("0.0075"); d._typed("")
    assert d.soil.currentText() == "User defined"
    d.apply()
    assert m.ground == "R" and m.ganal == "H"
    assert (m.media[0].sigma, m.media[0].epsr) == (0.0075, 13.0)
    assert "0.0075 S/m" in GroundEditor.describe(m)
    assert "GN 2 0 0 0 13 0.0075" in necdeck.generate(m)
    p = tmp_path / "g.ez"; ezfile.write(m, str(p))
    back = ezfile.read(str(p))
    assert abs(back.media[0].sigma - 0.0075) < 1e-9 and back.ganal in ("H", "F")
    m.media[0].sigma, m.media[0].epsr = 0.005, 13.0
    assert "Average" in GroundEditor.describe(m)


@needs_ezcalc
def test_sweep_views_rx_z_smith(qapp, tmp_path, monkeypatch):
    """The sweep window keeps impedances and paints all four views, with a
    hover readout of the nearest point."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from wiresmith.app import ControlCenter, SwrPlot
    w = ControlCenter(str(EXAMPLES / "Dipole1.ez"))
    w.model.sources[0].stype = "V"
    f0 = w.model.freq_mhz
    w.sweep_start, w.sweep_stop, w.sweep_steps, w.sweep_z0 = f0 * 0.9, f0 * 1.1, 11, 50.0
    sp = SwrPlot(w); sp.resize(700, 520)
    sp.rerun()
    _l, xs, ys, zs = sp.traces[-1]
    assert len(zs) == len(xs) == 11 and all(isinstance(z, complex) for z in zs)
    for v in range(len(SwrPlot.VIEWS)):
        sp.view.setCurrentIndex(v)
        sp.canvas.grab()                              # paints without error
    sp.set_hover(5)
    assert f"{xs[5]:.4f} MHz" in sp.hover_lbl.text() and "SWR" in sp.hover_lbl.text()
    # Smith: a matched point sits at the centre
    sp.view.setCurrentIndex(3); sp.canvas.grab()
    cx, cy, _r = sp.canvas._smith
    x, y = sp.canvas._gamma_xy(complex(50, 0))
    assert abs(x - cx) < 1e-9 and abs(y - cy) < 1e-9


@needs_ezcalc
def test_band_summary_window(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from wiresmith.app import BandSummary, ControlCenter
    w = ControlCenter(str(EXAMPLES / "Dipole1.ez"))
    w.model.sources[0].stype = "V"
    b = BandSummary(w)
    for n, cb in b.checks.items():
        cb.setChecked(n in ("40 m", "20 m"))
    b.edges.setChecked(False)
    b.run()
    assert b.t.rowCount() == 2
    assert b.t.item(0, 0).text() == "40 m" and b.t.item(1, 0).text() == "20 m"
    txt = b.text()
    assert txt.count("\n") == 3 and "Takeoff" in txt
    r = b.rows[1]
    assert -30 < r.peak_dbi < 15 and 0 <= r.takeoff_deg <= 90
