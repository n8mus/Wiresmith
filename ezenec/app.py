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
    def __init__(self, angles, values, title="2D Pattern", ref_db=None,
                 subtitle="", elevation_style=False):
        super().__init__()
        self.setWindowTitle(title)
        self.resize(560, 620)
        self.subtitle = subtitle
        self.elev = elevation_style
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
        if self.elev:
            a = self.angles[self.cursor]
            ang = 90 - a if a <= 180 else a - 270
            p.drawText(10, self.height() - 8,
                       f"{self.subtitle}    (cursor elevation {ang:.0f}°)")
        else:
            p.drawText(10, self.height() - 8, self.subtitle or "Move mouse to read the pattern.")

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


class WireLossEditor(QtWidgets.QDialog):
    """Wire conductivity: material presets or a user resistivity/permeability."""

    # (name, resistivity ohm-m @20C, relative permeability)
    MATERIALS = [
        ("Zero (lossless)", 0.0, 1.0),
        ("Copper", 1.72e-8, 1.0),
        ("Aluminum", 2.83e-8, 1.0),
        ("Silver", 1.62e-8, 1.0),
        ("Gold", 2.44e-8, 1.0),
        ("Brass", 7.0e-8, 1.0),
        ("Zinc", 5.9e-8, 1.0),
        ("Tin", 1.15e-7, 1.0),
        ("Iron", 1.0e-7, 200.0),
        ("Stainless steel (304)", 7.2e-7, 1.0),
        ("Nichrome", 1.0e-6, 1.0),
    ]

    def __init__(self, model: ezfile.Model, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle("Wire Loss")
        form = QtWidgets.QFormLayout(self)
        self.cb = QtWidgets.QComboBox()
        for name, rho, mu in self.MATERIALS:
            self.cb.addItem(name)
        self.cb.addItem("User defined")
        self.rho = QtWidgets.QLineEdit(f"{model.wire_rho:g}")
        self.mu = QtWidgets.QLineEdit(f"{model.wire_mu:g}")
        # preselect the matching material
        idx = len(self.MATERIALS)  # user defined
        for i, (_n, r, mu_) in enumerate(self.MATERIALS):
            if abs(model.wire_rho - r) <= max(1e-12, r * 1e-6) and abs(model.wire_mu - mu_) < 1e-6:
                idx = i
                break
        self.cb.setCurrentIndex(idx)
        self.cb.currentIndexChanged.connect(self._pick)
        form.addRow("Material:", self.cb)
        form.addRow("Resistivity (Ω·m):", self.rho)
        form.addRow("Rel. permeability:", self.mu)
        note = QtWidgets.QLabel(
            "Loss is applied to every wire as a distributed surface impedance "
            "(NEC LD 5). Zero = perfectly conducting.")
        note.setWordWrap(True); note.setStyleSheet("color:#666")
        form.addRow(note)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _pick(self, i):
        if i < len(self.MATERIALS):
            _n, r, mu = self.MATERIALS[i]
            self.rho.setText(f"{r:g}"); self.mu.setText(f"{mu:g}")

    def apply(self):
        try:
            self.model.wire_rho = max(0.0, float(self.rho.text()))
            self.model.wire_mu = max(1.0, float(self.mu.text()))
        except ValueError:
            pass

    def label(self) -> str:
        i = self.cb.currentIndex()
        return self.MATERIALS[i][0] if i < len(self.MATERIALS) else "User defined"

    @classmethod
    def describe(cls, model: ezfile.Model) -> str:
        if model.wire_rho == 0:
            return "Zero (lossless)"
        for name, r, mu in cls.MATERIALS:
            if r and abs(model.wire_rho - r) <= r * 1e-6 and abs(model.wire_mu - mu) < 1e-6:
                return name
        return f"ρ={model.wire_rho:g} Ω·m, μr={model.wire_mu:g}"


class AntennaView(QtWidgets.QWidget):
    """Wire geometry with labelled X/Y/Z axes, a dimensioned grid, and
    source/load markers. Choose which plane to view."""

    PLANES = [("X–Y (top)", 0, 1), ("X–Z (front)", 0, 2), ("Y–Z (side)", 1, 2)]

    def __init__(self, model: ezfile.Model):
        super().__init__()
        self.model = model
        self.setWindowTitle(f"View Antenna — {model.title}")
        self.resize(600, 640)
        # default plane: the two axes with the largest extent
        pts = [c for w in model.wires for c in (w.end1, w.end2)] or [(0, 0, 0)]
        spans = [max(p[a] for p in pts) - min(p[a] for p in pts) for a in range(3)]
        wide = sorted(range(3), key=lambda a: -spans[a])[:2]
        self.plane = 0
        for i, (_n, a, b) in enumerate(self.PLANES):
            if {a, b} == set(wide):
                self.plane = i
                break
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(QtWidgets.QLabel("View:"))
        self.cb = QtWidgets.QComboBox()
        self.cb.addItems([n for n, _a, _b in self.PLANES])
        self.cb.setCurrentIndex(self.plane)
        self.cb.currentIndexChanged.connect(self._set_plane)
        bar.addWidget(self.cb); bar.addStretch()
        lay.addLayout(bar)
        self.canvas = _GeomCanvas(self)
        lay.addWidget(self.canvas, 1)

    def _set_plane(self, i):
        self.plane = i
        self.canvas.update()


class _GeomCanvas(QtWidgets.QWidget):
    def __init__(self, view: "AntennaView"):
        super().__init__()
        self.view = view
        self.setMinimumSize(400, 400)

    def paintEvent(self, _):
        v = self.view
        m = v.model
        _name, ax0, ax1 = v.PLANES[v.plane]
        names = "XYZ"
        u = m.units
        un = units.NAMES.get(u, "m")
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("white"))
        wires = [w for w in m.wires if abs(w.end1[0]) < 1e5]
        if not wires:
            return
        pts = [c for w in wires for c in (w.end1, w.end2)]
        xs = [pt[ax0] for pt in pts]; ys = [pt[ax1] for pt in pts]
        x0, x1 = min(xs), max(xs); y0, y1 = min(ys), max(ys)
        if x1 - x0 < 1e-9: x0 -= 0.5; x1 += 0.5
        if y1 - y0 < 1e-9: y0 -= 0.5; y1 += 0.5
        pad = 0.08 * max(x1 - x0, y1 - y0)
        x0 -= pad; x1 += pad; y0 -= pad; y1 += pad
        ml, mr, mt, mb = 78, 20, 26, 46
        w = self.width() - ml - mr
        h = self.height() - mt - mb
        s = min(w / (x1 - x0), h / (y1 - y0))       # equal aspect
        cxs = ml + (w - s * (x1 - x0)) / 2
        cys = mt + (h - s * (y1 - y0)) / 2

        def sx(vx): return cxs + (vx - x0) * s
        def sy(vy): return cys + (y1 - vy) * s      # y up
        def scr(pt): return QtCore.QPointF(sx(pt[ax0]), sy(pt[ax1]))

        def nice(span):
            raw = span / 5.0
            mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
            for mult in (1, 2, 2.5, 5, 10):
                if raw <= mag * mult:
                    return mag * mult
            return mag * 10

        f = m.freq_mhz
        # grid in display units
        stepd = nice(units.m_to_disp(x1 - x0, u, f))
        step = units.disp_to_m(stepd, u, f)
        p.setFont(QtGui.QFont("", 7))
        gx = math.ceil(x0 / step) * step
        while gx <= x1:
            X = sx(gx)
            p.setPen(QtGui.QPen(QtGui.QColor(232, 232, 232)))
            p.drawLine(QtCore.QPointF(X, sy(y1)), QtCore.QPointF(X, sy(y0)))
            p.setPen(QtGui.QColor(110, 110, 110))
            p.drawText(QtCore.QPointF(X - 14, sy(y0) + 14),
                       f"{units.m_to_disp(gx, u, f):g}")
            gx += step
        gy = math.ceil(y0 / step) * step
        while gy <= y1:
            Y = sy(gy)
            p.setPen(QtGui.QPen(QtGui.QColor(232, 232, 232)))
            p.drawLine(QtCore.QPointF(sx(x0), Y), QtCore.QPointF(sx(x1), Y))
            p.setPen(QtGui.QColor(110, 110, 110))
            p.drawText(QtCore.QPointF(24, Y + 4), f"{units.m_to_disp(gy, u, f):g}")
            gy += step

        # origin axes (heavier) if in view
        p.setPen(QtGui.QPen(QtGui.QColor(150, 150, 150), 1, QtCore.Qt.DashLine))
        if x0 <= 0 <= x1:
            p.drawLine(QtCore.QPointF(sx(0), sy(y1)), QtCore.QPointF(sx(0), sy(y0)))
        if y0 <= 0 <= y1:
            p.drawLine(QtCore.QPointF(sx(x0), sy(0)), QtCore.QPointF(sx(x1), sy(0)))

        # ground line for over-ground models (Z = 0)
        if m.ground != "F" and ax1 == 2 and y0 <= 0 <= y1:
            p.setPen(QtGui.QPen(QtGui.QColor(140, 90, 40), 2))
            p.drawLine(QtCore.QPointF(sx(x0), sy(0)), QtCore.QPointF(sx(x1), sy(0)))
            p.setPen(QtGui.QColor(140, 90, 40))
            p.drawText(QtCore.QPointF(sx(x1) - 46, sy(0) - 4), "ground")

        # wires
        p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 170), 2))
        for w_ in wires:
            p.drawLine(scr(w_.end1), scr(w_.end2))
        # wire numbers
        p.setPen(QtGui.QColor(0, 0, 170))
        p.setFont(QtGui.QFont("", 7))
        if len(wires) <= 12:
            for i, w_ in enumerate(wires, 1):
                mid = tuple((a + b) / 2 for a, b in zip(w_.end1, w_.end2))
                p.drawText(scr(mid) + QtCore.QPointF(4, -4), str(i))

        def marker(items, colour, square=False):
            p.setBrush(QtGui.QColor(*colour)); p.setPen(QtGui.QPen(QtGui.QColor(*colour)))
            for it in items:
                if not (1 <= it.wire <= len(m.wires)):
                    continue
                w_ = m.wires[it.wire - 1]
                fr = it.percent / 100.0
                pt = tuple(a + fr * (b - a) for a, b in zip(w_.end1, w_.end2))
                c = scr(pt)
                if square:
                    p.drawRect(QtCore.QRectF(c.x() - 3.5, c.y() - 3.5, 7, 7))
                else:
                    p.drawEllipse(c, 4, 4)
        marker(m.sources, (200, 0, 0))
        marker(m.loads, (0, 150, 0), square=True)

        # axis labels
        p.setPen(QtGui.QColor(0, 0, 0))
        p.setFont(QtGui.QFont("", 9, QtGui.QFont.Bold))
        p.drawText(QtCore.QPointF(self.width() / 2 - 24, self.height() - 8),
                   f"{names[ax0]} ({un})")
        p.save()
        p.translate(15, self.height() / 2 + 26)
        p.rotate(-90)
        p.drawText(0, 0, f"{names[ax1]} ({un})")
        p.restore()
        p.setFont(QtGui.QFont("", 8))
        p.setPen(QtGui.QColor(70, 70, 70))
        p.drawText(ml, 14, f"{len(wires)} wires   ● source   ■ load   "
                           f"grid {stepd:g} {un}")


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
        em.addAction("Wire Loss…", self.edit_wireloss)
        em.addAction("Units…", self.edit_units)

        central = QtWidgets.QWidget(); self.setCentralWidget(central)
        h = QtWidgets.QHBoxLayout(central)

        side = QtWidgets.QVBoxLayout()
        for label, slot in [("Open", self.open_dialog), ("Save As", self.save_dialog),
                            (None, None), ("Src Dat", self.src_dat), ("FF Plot", self.ff_plot),
                            ("SWR", self.swr_plot), ("Currents", self.currents),
                            ("View Ant", self.view_antenna),
                            (None, None), ("Wires", self.edit_wires),
                            ("Sources", self.edit_sources), ("Loads", self.edit_loads),
                            ("Wire Loss", self.edit_wireloss)]:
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
            "_gnd": gnd, "_wloss": WireLossEditor.describe(m),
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
         "_loads": self.edit_loads, "_freq": self.edit_freq, "_wl": self.edit_freq,
         "_gnd": self.edit_ground, "_wloss": self.edit_wireloss,
         "_units": self.edit_units}.get(key, lambda: None)()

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

    def edit_wireloss(self):
        d = WireLossEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._refresh()

    def edit_units(self):
        opts = ["m", "mm", "ft", "in", "wl"]
        codes = ["M", "L", "F", "I", "W"]
        cur = codes.index(self.model.units) if self.model.units in codes else 0
        item, ok = QtWidgets.QInputDialog.getItem(self, "Units", "Display units:", opts, cur, False)
        if ok:
            self.model.units = codes[opts.index(item)]
            self._refresh()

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
        kinds = ["Azimuth (horizontal plane)", "Elevation (vertical plane)"]
        kind, ok = QtWidgets.QInputDialog.getItem(self, "2D Pattern", "Plot type:", kinds, 0, False)
        if not ok:
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            if kind.startswith("Azimuth"):
                elev = engine.azimuth_elevation(self.model)
                QtWidgets.QApplication.restoreOverrideCursor()
                elev, ok = QtWidgets.QInputDialog.getDouble(
                    self, "Azimuth pattern", "Elevation angle (deg):", elev, -90, 90, 2)
                if not ok:
                    return
                QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
                r = engine.calculate(self.model, cut="azimuth", at_angle=elev)
                sub = f"azimuth @ {elev:g}° elevation"
            else:
                # slice through the azimuth of maximum radiation
                scout = engine.calculate(self.model, want_currents=False, cut="azimuth")
                az = 0.0
                if scout.far_field:
                    ffa = scout.far_field
                    az = ffa.plot_angle[max(range(len(ffa.total_db)),
                                            key=lambda i: ffa.total_db[i])]
                r = engine.calculate(self.model, cut="elevation", at_angle=az)
                sub = f"elevation @ {az:g}° azimuth"
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.critical(self, "Calculation failed", str(e)); return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if not r.far_field:
            QtWidgets.QMessageBox.warning(self, "No pattern", "The engine returned no far field.")
            return
        ff = r.far_field
        w = PolarPlot(ff.plot_angle or ff.phi, ff.total_db,
                      f"2D Pattern — {self.model.title}", subtitle=sub,
                      elevation_style=(ff.cut == "elevation"))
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
