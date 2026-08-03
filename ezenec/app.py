"""ezenec — Control Center GUI (PySide6).

An EZNEC-style antenna modeler front end over the ezcalc engine: open/save .EZ
models, edit wires/sources/loads, calculate, and view the 2D pattern, feedpoint
impedance/SWR, an SWR frequency sweep, and segment currents.

Run:  python -m ezenec.app  [model.ez]
"""

from __future__ import annotations

import math
import sys

from PySide6 import QtCore, QtGui, QtWidgets

from . import engine, ezfile, units


# --------------------------------------------------------------------------- #
#  2D polar pattern plot (QPainter)
# --------------------------------------------------------------------------- #
class PolarPlot(QtWidgets.QWidget):
    def __init__(self, angles, values, title="2D Pattern", ref_db=None):
        super().__init__()
        self.setWindowTitle(title)
        self.resize(560, 600)
        self.angles = angles
        self.values = values
        self.peak = max(values) if values else 0.0
        self.ref = ref_db if ref_db is not None else math.ceil(self.peak / 5) * 5
        self.span = 40.0  # dB shown from ref inward
        self.cursor = int(max(range(len(values)), key=lambda i: values[i])) if values else 0
        self.setMouseTracking(True)

    def _r(self, db, radius):
        frac = max(0.0, (db - (self.ref - self.span)) / self.span)
        return frac * radius

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("white"))
        w, h = self.width(), self.height() - 70
        cx, cy = w / 2, h / 2 + 10
        radius = min(w, h) / 2 - 30

        p.setPen(QtGui.QPen(QtGui.QColor(200, 200, 200)))
        for ring in range(1, 5):
            rr = radius * ring / 4
            p.drawEllipse(QtCore.QPointF(cx, cy), rr, rr)
            db = self.ref - self.span + self.span * ring / 4
            p.setPen(QtGui.QColor(120, 120, 120))
            p.drawText(QtCore.QPointF(cx + 3, cy - rr + 12), f"{db:.0f}")
            p.setPen(QtGui.QPen(QtGui.QColor(200, 200, 200)))
        for a in range(0, 360, 30):
            rad = math.radians(a - 90)
            p.drawLine(QtCore.QPointF(cx, cy),
                       QtCore.QPointF(cx + radius * math.cos(rad), cy + radius * math.sin(rad)))
            p.setPen(QtGui.QColor(80, 80, 80))
            p.drawText(QtCore.QPointF(cx + (radius + 12) * math.cos(rad) - 8,
                                      cy + (radius + 12) * math.sin(rad) + 4), f"{a}")
            p.setPen(QtGui.QPen(QtGui.QColor(200, 200, 200)))

        if self.values:
            path = QtGui.QPainterPath()
            for i, (ang, db) in enumerate(zip(self.angles, self.values)):
                rr = self._r(db, radius)
                rad = math.radians(ang - 90)
                pt = QtCore.QPointF(cx + rr * math.cos(rad), cy + rr * math.sin(rad))
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            p.setPen(QtGui.QPen(QtGui.QColor(200, 0, 0), 2))
            p.drawPath(path)

            db = self.values[self.cursor]
            rr = self._r(db, radius)
            rad = math.radians(self.angles[self.cursor] - 90)
            pt = QtCore.QPointF(cx + rr * math.cos(rad), cy + rr * math.sin(rad))
            p.setPen(QtGui.QPen(QtGui.QColor(0, 150, 0), 1))
            p.drawLine(QtCore.QPointF(cx, cy), pt)
            p.setBrush(QtGui.QColor(0, 150, 0))
            p.drawEllipse(pt, 3, 3)

        p.setPen(QtGui.QColor(0, 0, 0))
        f = p.font(); f.setPointSize(9); p.setFont(f)
        fb = self._front_back()
        p.drawText(10, self.height() - 44,
                   f"Peak {self.peak:.2f} dBi    Ref {self.ref:.0f} dBi    F/B {fb:.2f} dB")
        p.drawText(10, self.height() - 26,
                   f"Cursor  {self.angles[self.cursor]:.0f}°   {self.values[self.cursor]:.2f} dBi"
                   f"   ({self.values[self.cursor] - self.peak:+.2f} dB)")
        p.drawText(10, self.height() - 8, "Move mouse to read the pattern.")

    def _front_back(self):
        i = max(range(len(self.values)), key=lambda k: self.values[k])
        return self.values[i] - self.values[(i + len(self.values) // 2) % len(self.values)]

    def mouseMoveEvent(self, e):
        cx, cy = self.width() / 2, (self.height() - 70) / 2 + 10
        ang = (math.degrees(math.atan2(e.position().y() - cy, e.position().x() - cx)) + 90) % 360
        self.cursor = min(range(len(self.angles)), key=lambda i: abs(self.angles[i] - ang))
        self.update()


class LinePlot(QtWidgets.QWidget):
    """Simple rectangular line plot (used for SWR vs frequency)."""
    def __init__(self, xs, ys, title, ylabel, ymin=1.0):
        super().__init__()
        self.setWindowTitle(title)
        self.resize(560, 380)
        self.xs, self.ys, self.ylabel = xs, ys, ylabel
        self.ymin = ymin

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("white"))
        m = 50
        w, h = self.width() - 2 * m, self.height() - 2 * m
        x0, y0 = m, self.height() - m
        ymax = max(max(self.ys), self.ymin + 1) * 1.05
        xmin, xmax = self.xs[0], self.xs[-1]
        p.setPen(QtGui.QColor(0, 0, 0))
        p.drawLine(x0, y0, x0 + w, y0)
        p.drawLine(x0, y0, x0, y0 - h)
        p.setPen(QtGui.QColor(210, 210, 210))
        for k in range(1, 6):
            yy = y0 - h * k / 5
            p.drawLine(x0, yy, x0 + w, yy)
            p.setPen(QtGui.QColor(90, 90, 90))
            p.drawText(5, yy + 4, f"{self.ymin + (ymax - self.ymin) * k / 5:.1f}")
            p.setPen(QtGui.QColor(210, 210, 210))
        path = QtGui.QPainterPath()
        for i, (x, y) in enumerate(zip(self.xs, self.ys)):
            px = x0 + w * (x - xmin) / (xmax - xmin or 1)
            py = y0 - h * (min(y, ymax) - self.ymin) / (ymax - self.ymin)
            path.moveTo(px, py) if i == 0 else path.lineTo(px, py)
        p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 200), 2))
        p.drawPath(path)
        p.setPen(QtGui.QColor(0, 0, 0))
        p.drawText(x0, y0 + 20, f"{xmin:.3f} MHz")
        p.drawText(x0 + w - 60, y0 + 20, f"{xmax:.3f} MHz")
        p.drawText(x0, m - 10, self.ylabel)


# --------------------------------------------------------------------------- #
#  Table editors
# --------------------------------------------------------------------------- #
class WiresEditor(QtWidgets.QDialog):
    def __init__(self, model: ezfile.Model, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle("Wires")
        self.resize(720, 320)
        u, f = model.units, model.freq_mhz
        un = units.NAMES.get(u, "m")
        cols = [f"End1 X ({un})", f"End1 Y ({un})", f"End1 Z ({un})",
                f"End2 X ({un})", f"End2 Y ({un})", f"End2 Z ({un})",
                f"Dia ({units.NAMES.get(u,'mm') if u!='W' else 'wl'})", "Segs"]
        self.t = QtWidgets.QTableWidget(len(model.wires), len(cols))
        self.t.setHorizontalHeaderLabels(cols)
        for r, w in enumerate(model.wires):
            vals = [units.m_to_disp(c, u, f) for c in (*w.end1, *w.end2)]
            vals.append(units.dia_m_to_disp(w.diameter_m, u, f))
            for c, v in enumerate(vals):
                self.t.setItem(r, c, QtWidgets.QTableWidgetItem(f"{v:.5g}"))
            self.t.setItem(r, 7, QtWidgets.QTableWidgetItem(str(w.segments)))
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.t)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        row = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton("Add wire"); rm = QtWidgets.QPushButton("Delete row")
        add.clicked.connect(lambda: self.t.insertRow(self.t.rowCount()))
        rm.clicked.connect(lambda: self.t.removeRow(self.t.currentRow()))
        row.addWidget(add); row.addWidget(rm); row.addStretch(); row.addWidget(bb)
        lay.addLayout(row)

    def apply(self):
        u, f = self.model.units, self.model.freq_mhz
        wires = []
        for r in range(self.t.rowCount()):
            try:
                v = [float(self.t.item(r, c).text()) for c in range(7)]
                segs = int(self.t.item(r, 7).text())
            except (ValueError, AttributeError):
                continue
            wires.append(ezfile.Wire(
                tuple(units.disp_to_m(x, u, f) for x in v[0:3]),
                tuple(units.disp_to_m(x, u, f) for x in v[3:6]),
                units.dia_disp_to_m(v[6], u, f), segs))
        if wires:
            self.model.wires = wires


class SourcesEditor(QtWidgets.QDialog):
    def __init__(self, model: ezfile.Model, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle("Sources")
        self.resize(520, 240)
        self.t = QtWidgets.QTableWidget(len(model.sources), 5)
        self.t.setHorizontalHeaderLabels(["Wire", "% from End1", "Mag (RMS)", "Phase °", "Type"])
        for r, s in enumerate(model.sources):
            for c, v in enumerate((s.wire, s.percent, s.magnitude, s.phase_deg)):
                self.t.setItem(r, c, QtWidgets.QTableWidgetItem(f"{v:g}"))
            cb = QtWidgets.QComboBox(); cb.addItems(["V", "I"]); cb.setCurrentText(s.stype if s.stype in ("V", "I") else "V")
            self.t.setCellWidget(r, 4, cb)
        lay = QtWidgets.QVBoxLayout(self); lay.addWidget(self.t)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        row = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton("Add"); rm = QtWidgets.QPushButton("Delete")
        add.clicked.connect(self._add); rm.clicked.connect(lambda: self.t.removeRow(self.t.currentRow()))
        row.addWidget(add); row.addWidget(rm); row.addStretch(); row.addWidget(bb); lay.addLayout(row)

    def _add(self):
        r = self.t.rowCount(); self.t.insertRow(r)
        cb = QtWidgets.QComboBox(); cb.addItems(["V", "I"]); self.t.setCellWidget(r, 4, cb)

    def apply(self):
        srcs = []
        for r in range(self.t.rowCount()):
            try:
                w = int(float(self.t.item(r, 0).text()))
                pct, mag, ph = (float(self.t.item(r, c).text()) for c in (1, 2, 3))
            except (ValueError, AttributeError):
                continue
            cb = self.t.cellWidget(r, 4)
            srcs.append(ezfile.Source(w, pct, mag, ph, cb.currentText() if cb else "V"))
        if srcs:
            self.model.sources = srcs


class LoadsEditor(QtWidgets.QDialog):
    """R+jX (Z-type) loads editor."""
    def __init__(self, model: ezfile.Model, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle("Loads (R + jX)")
        self.resize(460, 240)
        zloads = [l for l in model.loads if l.kind == "Z"]
        self.t = QtWidgets.QTableWidget(len(zloads), 4)
        self.t.setHorizontalHeaderLabels(["Wire", "% from End1", "R (Ω)", "X (Ω)"])
        for r, ld in enumerate(zloads):
            for c, v in enumerate((ld.wire, ld.percent, ld.z.real, ld.z.imag)):
                self.t.setItem(r, c, QtWidgets.QTableWidgetItem(f"{v:g}"))
        lay = QtWidgets.QVBoxLayout(self); lay.addWidget(self.t)
        note = QtWidgets.QLabel("Only R+jX loads are shown/edited here; RLC and "
                                "Laplace loads in the model are preserved.")
        note.setWordWrap(True); note.setStyleSheet("color:#666"); lay.addWidget(note)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        row = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton("Add"); rm = QtWidgets.QPushButton("Delete")
        add.clicked.connect(lambda: self.t.insertRow(self.t.rowCount()))
        rm.clicked.connect(lambda: self.t.removeRow(self.t.currentRow()))
        row.addWidget(add); row.addWidget(rm); row.addStretch(); row.addWidget(bb); lay.addLayout(row)

    def apply(self):
        keep = [l for l in self.model.loads if l.kind != "Z"]
        for r in range(self.t.rowCount()):
            try:
                w = int(float(self.t.item(r, 0).text()))
                pct, rr, xx = (float(self.t.item(r, c).text()) for c in (1, 2, 3))
            except (ValueError, AttributeError):
                continue
            keep.append(ezfile.Load(w, pct, "Z", z=complex(rr, xx)))
        self.model.loads = keep
        self.model.ltype = "Z"


class AntennaView(QtWidgets.QWidget):
    """2D projection of the wire geometry with source and load markers."""
    def __init__(self, model: ezfile.Model):
        super().__init__()
        self.model = model
        self.setWindowTitle(f"View Antenna — {model.title}")
        self.resize(520, 520)

    def paintEvent(self, _):
        m = self.model
        p = QtGui.QPainter(self); p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("white"))
        if not m.wires:
            return
        # project onto the two axes with the largest spread
        pts = [c for w in m.wires for c in (w.end1, w.end2)]
        spans = [max(pt[a] for pt in pts) - min(pt[a] for pt in pts) for a in range(3)]
        ax = sorted(range(3), key=lambda a: -spans[a])[:2]
        names = "XYZ"
        def proj(pt):
            return pt[ax[0]], pt[ax[1]]
        xs = [proj(pt)[0] for pt in pts]; ys = [proj(pt)[1] for pt in pts]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        mgn = 40
        w, h = self.width() - 2 * mgn, self.height() - 2 * mgn
        sx = w / (x1 - x0 or 1); sy = h / (y1 - y0 or 1)
        s = min(sx, sy)
        def to_screen(pt):
            px, py = proj(pt)
            return QtCore.QPointF(mgn + (px - x0) * s, self.height() - mgn - (py - y0) * s)
        p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 160), 2))
        for w_ in m.wires:
            # skip the far-away current-source host wires if any leaked in
            if abs(w_.end1[0]) > 1e5:
                continue
            p.drawLine(to_screen(w_.end1), to_screen(w_.end2))
        p.setBrush(QtGui.QColor(200, 0, 0))
        for s_ in m.sources:
            if not (1 <= s_.wire <= len(m.wires)):
                continue
            w_ = m.wires[s_.wire - 1]
            f = s_.percent / 100.0
            pt = tuple(a + f * (b - a) for a, b in zip(w_.end1, w_.end2))
            p.drawEllipse(to_screen(pt), 4, 4)
        p.setBrush(QtGui.QColor(0, 150, 0))
        for l_ in m.loads:
            if not (1 <= l_.wire <= len(m.wires)):
                continue
            w_ = m.wires[l_.wire - 1]
            f = l_.percent / 100.0
            pt = tuple(a + f * (b - a) for a, b in zip(w_.end1, w_.end2))
            p.drawRect(QtCore.QRectF(to_screen(pt).x() - 3, to_screen(pt).y() - 3, 6, 6))
        p.setPen(QtGui.QColor(0, 0, 0))
        p.drawText(10, self.height() - 8,
                   f"Projection {names[ax[0]]}–{names[ax[1]]}   "
                   f"red = source, green = load   ({len(m.wires)} wires)")


# --------------------------------------------------------------------------- #
#  Control Center
# --------------------------------------------------------------------------- #
class ControlCenter(QtWidgets.QMainWindow):
    ROWS = [
        ("File", "_file"), ("Frequency", "_freq"), ("Wavelength", "_wl"),
        ("Wires", "_wires"), ("Sources", "_sources"), ("Loads", "_loads"),
        ("Trans Lines", "_tls"), ("Transformers", "_xfmr"), ("L Networks", "_lnet"),
        ("Ground Type", "_gnd"), ("Wire Loss", "_wloss"), ("Units", "_units"),
    ]

    def __init__(self, path=None):
        super().__init__()
        self.model = ezfile.Model(title="Untitled", wires=[
            ezfile.Wire((0, -5, 0), (0, 5, 0), 0.001, 21)],
            sources=[ezfile.Source(1, 50, 1, 0, "V")])
        self.path = None
        self._plots = []
        self.setWindowTitle("ezenec — Control Center")
        self.resize(560, 480)
        self._build()
        if path:
            self._open(path)
        else:
            self._refresh()

    def _build(self):
        mb = self.menuBar()
        fm = mb.addMenu("&File")
        fm.addAction("Open…", self.open_dialog, "Ctrl+O")
        fm.addAction("Save As…", self.save_dialog, "Ctrl+S")
        fm.addSeparator()
        fm.addAction("Export NEC deck…", self.export_nec)
        fm.addSeparator()
        fm.addAction("Exit", self.close)
        em = mb.addMenu("&Edit")
        em.addAction("Wires…", self.edit_wires)
        em.addAction("Sources…", self.edit_sources)
        em.addAction("Frequency…", self.edit_freq)
        em.addAction("Ground…", self.edit_ground)

        central = QtWidgets.QWidget(); self.setCentralWidget(central)
        h = QtWidgets.QHBoxLayout(central)

        side = QtWidgets.QVBoxLayout()
        for label, slot in [("Open", self.open_dialog), ("Save As", self.save_dialog),
                            (None, None), ("Src Dat", self.src_dat), ("FF Plot", self.ff_plot),
                            ("SWR", self.swr_plot), ("Currents", self.currents),
                            ("View Ant", self.view_antenna),
                            (None, None), ("Wires", self.edit_wires),
                            ("Sources", self.edit_sources), ("Loads", self.edit_loads)]:
            if label is None:
                side.addSpacing(12); continue
            b = QtWidgets.QPushButton(label); b.setFixedWidth(90); b.clicked.connect(slot)
            side.addWidget(b)
        side.addStretch()
        self.engine_lbl = QtWidgets.QLabel("NEC-2D")
        side.addWidget(self.engine_lbl)
        h.addLayout(side)

        self.tbl = QtWidgets.QTableWidget(len(self.ROWS), 2)
        self.tbl.horizontalHeader().hide(); self.tbl.verticalHeader().hide()
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.tbl.setColumnWidth(0, 130)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.cellDoubleClicked.connect(self._row_dblclick)
        for r, (label, _) in enumerate(self.ROWS):
            it = QtWidgets.QTableWidgetItem(label)
            it.setFont(QtGui.QFont("", -1, QtGui.QFont.Bold))
            self.tbl.setItem(r, 0, it)
            self.tbl.setItem(r, 1, QtWidgets.QTableWidgetItem(""))
        h.addWidget(self.tbl, 1)
        self.status = self.statusBar()

    def _refresh(self):
        m = self.model
        un = units.NAMES.get(m.units, "m")
        wl = units.C_M_MHZ / m.freq_mhz
        gnd = {"F": "Free Space", "P": "Perfect"}.get(
            m.ground, f"Real/{'Sommerfeld' if m.ganal in ('H', 'F') else 'MININEC'}")
        vals = {
            "_file": (self.path.split("/")[-1] if self.path else "(unsaved)"),
            "_freq": f"{m.freq_mhz:g} MHz", "_wl": f"{wl:.4g} m",
            "_wires": f"{len(m.wires)} Wires, {sum(w.segments for w in m.wires)} segments",
            "_sources": f"{len(m.sources)} Source(s)", "_loads": f"{len(m.loads)} Loads",
            "_tls": f"{len(m.tlines)} Transmission Lines",
            "_xfmr": f"{len(m.transformers)} Transformers", "_lnet": f"{len(m.lnets)} L Networks",
            "_gnd": gnd, "_wloss": ("Zero" if m.wire_rho == 0 else f"ρ={m.wire_rho:g}"),
            "_units": un,
        }
        for r, (_, key) in enumerate(self.ROWS):
            self.tbl.item(r, 1).setText(vals.get(key, ""))
        self.setWindowTitle(f"ezenec — {m.title}")

    # ---- file ----
    def open_dialog(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open model", "",
                                                     "EZNEC models (*.ez *.EZ);;All files (*)")
        if p:
            self._open(p)

    def _open(self, p):
        try:
            self.model = ezfile.read(p); self.path = p
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Open failed", str(e)); return
        self._refresh(); self.status.showMessage(f"Opened {p}", 4000)

    def save_dialog(self):
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save model", self.path or "",
                                                     "EZNEC models (*.ez)")
        if not p:
            return
        if not p.lower().endswith(".ez"):
            p += ".ez"
        try:
            ezfile.write(self.model, p); self.path = p
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Save failed", str(e)); return
        self._refresh(); self.status.showMessage(f"Saved {p}", 4000)

    def export_nec(self):
        from . import necdeck
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export NEC deck", "", "NEC deck (*.nec)")
        if p:
            open(p, "w").write(necdeck.generate(self.model))
            self.status.showMessage(f"Wrote {p}", 4000)

    # ---- edit ----
    def _row_dblclick(self, r, _c):
        key = self.ROWS[r][1]
        {"_wires": self.edit_wires, "_sources": self.edit_sources,
         "_freq": self.edit_freq, "_wl": self.edit_freq,
         "_gnd": self.edit_ground}.get(key, lambda: None)()

    def edit_wires(self):
        d = WiresEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._refresh()

    def edit_sources(self):
        d = SourcesEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._refresh()

    def edit_loads(self):
        d = LoadsEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._refresh()

    def view_antenna(self):
        w = AntennaView(self.model); w.show(); self._plots.append(w)

    def edit_freq(self):
        v, ok = QtWidgets.QInputDialog.getDouble(self, "Frequency", "Frequency (MHz):",
                                                 self.model.freq_mhz, 0.001, 1e5, 4)
        if ok:
            self.model.freq_mhz = v; self._refresh()

    def edit_ground(self):
        opts = ["Free Space", "Perfect", "Real (High Accuracy)", "Real (MININEC)"]
        cur = {"F": 0, "P": 1}.get(self.model.ground, 2 if self.model.ganal in ("H", "F") else 3)
        item, ok = QtWidgets.QInputDialog.getItem(self, "Ground", "Ground type:", opts, cur, False)
        if not ok:
            return
        i = opts.index(item)
        self.model.ground = ["F", "P", "R", "R"][i]
        if i >= 2:
            self.model.ganal = "H" if i == 2 else "M"
            if not self.model.media:
                self.model.media = [ezfile.Medium(0.005, 13.0)]
        self._refresh()

    # ---- compute ----
    def _calc(self):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            return engine.calculate(self.model)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Calculation failed", str(e)); return None
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def src_dat(self):
        r = self._calc()
        if not r or r.impedance is None:
            return
        z = r.impedance
        QtWidgets.QMessageBox.information(
            self, "Source Data",
            f"Frequency: {self.model.freq_mhz:g} MHz\n\n"
            f"Impedance:  {z.real:.3f} {'+' if z.imag >= 0 else '−'} j{abs(z.imag):.3f} Ω\n"
            f"SWR (50 Ω): {r.swr50:.3f}\n"
            f"|Z|: {abs(z):.2f} Ω")

    def ff_plot(self):
        r = self._calc()
        if not r or not r.far_field:
            return
        ff = r.far_field
        w = PolarPlot(ff.phi, ff.total_db, f"2D Pattern — {self.model.title}", self.model.pangle)
        w.show(); self._plots.append(w)

    def swr_plot(self):
        f0 = self.model.freq_mhz
        lo, ok = QtWidgets.QInputDialog.getDouble(self, "SWR sweep", "Start (MHz):", f0 * 0.9, 0.001, 1e5, 4)
        if not ok:
            return
        hi, ok = QtWidgets.QInputDialog.getDouble(self, "SWR sweep", "Stop (MHz):", f0 * 1.1, 0.001, 1e5, 4)
        if not ok:
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            sweep = engine.swr_sweep(self.model, lo, hi, 21)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.critical(self, "Sweep failed", str(e)); return
        QtWidgets.QApplication.restoreOverrideCursor()
        xs = [f for f, _, _ in sweep]
        ys = [min(s, 20) for _, _, s in sweep]
        w = LinePlot(xs, ys, f"SWR — {self.model.title}", "SWR (50 Ω)", 1.0)
        w.show(); self._plots.append(w)

    def currents(self):
        r = self._calc()
        if not r or not r.currents:
            return
        d = QtWidgets.QDialog(self); d.setWindowTitle("Currents"); d.resize(460, 420)
        t = QtWidgets.QTableWidget(len(r.currents), 4)
        t.setHorizontalHeaderLabels(["Seg", "Wire", "|I| mA (RMS)", "Phase °"])
        for i, (seg, tag, cur) in enumerate(r.currents):
            for c, v in enumerate((str(seg), str(tag),
                                   f"{abs(cur) * 1000:.4f}", f"{math.degrees(math.atan2(cur.imag, cur.real)):.2f}")):
                t.setItem(i, c, QtWidgets.QTableWidgetItem(v))
        lay = QtWidgets.QVBoxLayout(d); lay.addWidget(t); d.show(); self._plots.append(d)


def main():
    app = QtWidgets.QApplication(sys.argv)
    path = sys.argv[1] if len(sys.argv) > 1 else None
    win = ControlCenter(path)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
