"""Wiresmith — Control Center GUI (PySide6).

An EZNEC-style antenna modeler front end over the ezcalc engine: open/save .EZ
models, edit wires/sources/loads, calculate, and view the 2D pattern, feedpoint
impedance/SWR, an SWR frequency sweep, and segment currents.

Run:  python -m wiresmith.app  [model.ez]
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


class Plot3D(QtWidgets.QWidget):
    """Rotatable 3D far-field surface (software-rendered: depth-sorted quads).

    Radius = gain over a 40 dB range below the peak; colour blue→red with gain.
    Drag to rotate, scroll to zoom. The peak direction is marked and reported
    with its elevation angle.
    """

    SPAN_DB = 40.0

    def __init__(self, p3, title="3D Pattern"):
        super().__init__()
        self.p3 = p3
        self.setWindowTitle(title)
        self.resize(680, 640)
        self.view_az = -35.0    # viewpoint azimuth, deg
        self.view_el = 22.0     # viewpoint elevation, deg
        self.zoom = 1.0
        self._drag = None
        self._quads_dirty = True
        self._verts = None
        self.setMouseTracking(False)
        self._build_geometry()

    # ---- geometry ----
    def _r(self, db):
        return max(0.0, (db - (self.p3.peak_dbi - self.SPAN_DB)) / self.SPAN_DB)

    def _build_geometry(self):
        import math as M
        p3 = self.p3
        self._verts = []
        for i, th in enumerate(p3.thetas):
            row = []
            for j, ph in enumerate(p3.phis):
                r = self._r(p3.gain[i][j])
                t = M.radians(th); f = M.radians(ph)
                row.append((r * M.sin(t) * M.cos(f),
                            r * M.sin(t) * M.sin(f),
                            r * M.cos(t)))
            self._verts.append(row)

    def _project(self, v, cx, cy, scale):
        import math as M
        az = M.radians(self.view_az); el = M.radians(self.view_el)
        x, y, z = v
        # rotate about z by -az
        xr = x * M.cos(az) + y * M.sin(az)
        yr = -x * M.sin(az) + y * M.cos(az)
        # rotate about x by el
        yd = yr * M.cos(el) - z * M.sin(el)      # depth
        zr = yr * M.sin(el) + z * M.cos(el)
        return QtCore.QPointF(cx + xr * scale, cy - zr * scale), yd

    @staticmethod
    def _colour(frac):
        h = 240.0 * (1.0 - max(0.0, min(1.0, frac)))  # blue -> red
        c = QtGui.QColor(); c.setHsvF(h / 360.0, 0.85, 0.92)
        return c

    # ---- painting ----
    def paintEvent(self, _):
        p3 = self.p3
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor(18, 24, 38))
        cx = self.width() / 2
        cy = (self.height() - 60) / 2 + 14
        scale = min(self.width(), self.height() - 70) * 0.42 * self.zoom

        # project all vertices once
        proj = [[self._project(v, cx, cy, scale) for v in row] for row in self._verts]

        # collect quads with average depth + gain
        quads = []
        g = p3.gain
        gmin = p3.peak_dbi - self.SPAN_DB
        for i in range(len(p3.thetas) - 1):
            for j in range(len(p3.phis) - 1):
                pts = (proj[i][j], proj[i + 1][j], proj[i + 1][j + 1], proj[i][j + 1])
                depth = sum(pt[1] for pt in pts) / 4.0
                gavg = (g[i][j] + g[i + 1][j] + g[i + 1][j + 1] + g[i][j + 1]) / 4.0
                quads.append((depth, [pt[0] for pt in pts], (gavg - gmin) / self.SPAN_DB))
        quads.sort(key=lambda q: q[0])   # far first

        pen = QtGui.QPen(QtGui.QColor(10, 14, 22), 0.6)
        for _d, pts, frac in quads:
            poly = QtGui.QPolygonF(pts)
            p.setBrush(self._colour(frac))
            p.setPen(pen)
            p.drawPolygon(poly)

        # axes
        p.setFont(QtGui.QFont("", 8))
        for vec, name in (((1.35, 0, 0), "X 0°"), ((0, 1.35, 0), "Y 90°"), ((0, 0, 1.25), "Z")):
            o, _ = self._project((0, 0, 0), cx, cy, scale)
            e, _ = self._project(vec, cx, cy, scale)
            p.setPen(QtGui.QPen(QtGui.QColor(140, 160, 185), 1, QtCore.Qt.DashLine))
            p.drawLine(o, e)
            p.setPen(QtGui.QColor(190, 205, 225))
            p.drawText(e + QtCore.QPointF(3, -3), name)

        # peak direction marker
        import math as M
        t = M.radians(90.0 - self.p3.peak_elevation)
        f = M.radians(self.p3.peak_azimuth)
        tip = (1.02 * M.sin(t) * M.cos(f), 1.02 * M.sin(t) * M.sin(f), 1.02 * M.cos(t))
        o, _ = self._project((0, 0, 0), cx, cy, scale)
        e, _ = self._project(tip, cx, cy, scale)
        p.setPen(QtGui.QPen(QtGui.QColor(90, 255, 120), 1.6))
        p.drawLine(o, e)
        p.setBrush(QtGui.QColor(90, 255, 120))
        p.drawEllipse(e, 3.5, 3.5)

        # colour bar
        bar_x, bar_y, bar_w, bar_h = 16, 40, 14, 180
        for k in range(bar_h):
            frac = 1.0 - k / bar_h
            p.setPen(self._colour(frac))
            p.drawLine(bar_x, bar_y + k, bar_x + bar_w, bar_y + k)
        p.setPen(QtGui.QColor(200, 210, 225))
        p.drawText(bar_x + bar_w + 4, bar_y + 8, f"{p3.peak_dbi:.1f} dBi")
        p.drawText(bar_x + bar_w + 4, bar_y + bar_h, f"{p3.peak_dbi - self.SPAN_DB:.0f}")

        # readout
        p.setFont(QtGui.QFont("", 9))
        p.setPen(QtGui.QColor(235, 240, 250))
        p.drawText(12, self.height() - 34,
                   f"Peak {p3.peak_dbi:.2f} dBi  @  azimuth {p3.peak_azimuth:g}°,  "
                   f"elevation {p3.peak_elevation:g}°   (marked ●)")
        p.setPen(QtGui.QColor(150, 165, 190))
        p.drawText(12, self.height() - 14,
                   "Drag to rotate · scroll to zoom")

    # ---- interaction ----
    def mousePressEvent(self, e):
        self._drag = (e.position(), self.view_az, self.view_el)

    def mouseMoveEvent(self, e):
        if self._drag:
            p0, az0, el0 = self._drag
            d = e.position() - p0
            self.view_az = az0 + d.x() * 0.5
            self.view_el = max(-89, min(89, el0 + d.y() * 0.5))
            self.update()

    def mouseReleaseEvent(self, _):
        self._drag = None

    def wheelEvent(self, e):
        self.zoom = max(0.4, min(3.0, self.zoom * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15)))
        self.update()


class SweepDialog(QtWidgets.QDialog):
    """Sweep range / steps / reference Z0 — all in one dialog, remembered."""

    def __init__(self, start, stop, steps, z0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("SWR Sweep Setup")
        form = QtWidgets.QFormLayout(self)
        self.start = QtWidgets.QDoubleSpinBox(); self.start.setDecimals(5)
        self.start.setRange(0.001, 1e5); self.start.setValue(start)
        self.stop = QtWidgets.QDoubleSpinBox(); self.stop.setDecimals(5)
        self.stop.setRange(0.001, 1e5); self.stop.setValue(stop)
        self.steps = QtWidgets.QSpinBox(); self.steps.setRange(2, 501); self.steps.setValue(steps)
        self.z0 = QtWidgets.QDoubleSpinBox(); self.z0.setDecimals(1)
        self.z0.setRange(1, 1000); self.z0.setValue(z0)
        form.addRow("Start (MHz):", self.start)
        form.addRow("Stop (MHz):", self.stop)
        form.addRow("Steps:", self.steps)
        form.addRow("Reference Z0 (Ω):", self.z0)
        note = QtWidgets.QLabel("These settings are remembered, so you can adjust the "
                                "antenna and re-run the same sweep repeatedly.")
        note.setWordWrap(True); note.setStyleSheet("color:#666"); form.addRow(note)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        form.addRow(bb)

    def values(self):
        lo, hi = self.start.value(), self.stop.value()
        if hi < lo:
            lo, hi = hi, lo
        return lo, hi, self.steps.value(), self.z0.value()


class SwrPlot(QtWidgets.QWidget):
    """SWR vs frequency with in-place re-run and a kept previous trace, so the
    effect of an antenna adjustment is visible immediately."""

    MAX_HISTORY = 3

    def __init__(self, owner: "ControlCenter"):
        super().__init__()
        self.owner = owner
        self.traces: list[tuple[str, list[float], list[float]]] = []
        self.setWindowTitle("SWR")
        self.resize(660, 460)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        bar = QtWidgets.QHBoxLayout()
        self.btn_run = QtWidgets.QPushButton("Re-run sweep")
        self.btn_run.setToolTip("Sweep the current model again with the same settings (F5)")
        self.btn_run.clicked.connect(self.rerun)
        self.btn_set = QtWidgets.QPushButton("Settings…")
        self.btn_set.clicked.connect(self.edit_settings)
        self.btn_clr = QtWidgets.QPushButton("Clear history")
        self.btn_clr.clicked.connect(self.clear_history)
        for b in (self.btn_run, self.btn_set, self.btn_clr):
            bar.addWidget(b)
        bar.addStretch()
        lay.addLayout(bar)
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setStyleSheet("color:#204; padding:2px 2px 0 2px;")
        lay.addWidget(self.lbl)
        self.canvas = _SwrCanvas(self)
        lay.addWidget(self.canvas, 1)
        QtGui.QShortcut(QtGui.QKeySequence("F5"), self, self.rerun)

    # -- data --
    def add_trace(self, xs, ys, label):
        self.traces.append((label, xs, ys))
        del self.traces[:-self.MAX_HISTORY]
        self._update_label()
        self.canvas.update()

    def clear_history(self):
        if self.traces:
            self.traces = self.traces[-1:]
        self._update_label()
        self.canvas.update()

    def _update_label(self):
        if not self.traces:
            self.lbl.setText(""); return
        _lab, xs, ys = self.traces[-1]
        i = min(range(len(ys)), key=lambda k: ys[k])
        j = max(range(len(ys)), key=lambda k: ys[k])
        bw = self._bandwidth(xs, ys, 2.0)
        txt = (f"min SWR {ys[i]:.2f} @ {xs[i]:.4f} MHz     "
               f"max SWR {ys[j]:.2f} @ {xs[j]:.4f} MHz")
        if bw:
            txt += f"     2:1 bandwidth {(bw[1] - bw[0]) * 1000:.0f} kHz ({bw[0]:.4f}–{bw[1]:.4f})"
        self.lbl.setText(txt)

    @staticmethod
    def _bandwidth(xs, ys, limit):
        """Contiguous span around the minimum where SWR <= limit."""
        if not ys:
            return None
        i = min(range(len(ys)), key=lambda k: ys[k])
        if ys[i] > limit:
            return None
        def edge(step):
            k = i
            while 0 <= k + step < len(ys) and ys[k + step] <= limit:
                k += step
            # linear interpolation to the crossing
            j = k + step
            if 0 <= j < len(ys) and ys[j] > limit and ys[j] != ys[k]:
                t = (limit - ys[k]) / (ys[j] - ys[k])
                return xs[k] + t * (xs[j] - xs[k])
            return xs[k]
        return edge(-1), edge(1)

    # -- actions --
    def edit_settings(self):
        if self.owner.sweep_dialog():
            self.rerun()

    def rerun(self):
        data = self.owner.run_sweep()
        if data is None:
            return
        xs, ys, label = data
        self.add_trace(xs, ys, label)


class _SwrCanvas(QtWidgets.QWidget):
    def __init__(self, plot: SwrPlot):
        super().__init__()
        self.plot = plot
        self.setMinimumHeight(280)

    def paintEvent(self, _):
        pl = self.plot
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("white"))
        if not pl.traces:
            p.setPen(QtGui.QColor(120, 120, 120))
            p.drawText(self.rect(), QtCore.Qt.AlignCenter, "No sweep yet — press Re-run sweep.")
            return
        ml, mr, mt, mb = 56, 16, 16, 44
        w = self.width() - ml - mr
        h = self.height() - mt - mb
        xmin = min(min(xs) for _l, xs, _y in pl.traces)
        xmax = max(max(xs) for _l, xs, _y in pl.traces)
        ymax = max(2.5, min(10.0, max(max(ys) for _l, _x, ys in pl.traces) * 1.1))
        ymin = 1.0

        def X(v): return ml + w * (v - xmin) / ((xmax - xmin) or 1)
        def Y(v): return mt + h * (1 - (min(v, ymax) - ymin) / (ymax - ymin))

        # grid + SWR reference lines
        p.setFont(QtGui.QFont("", 8))
        for val in [1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 7.0, 10.0]:
            if val > ymax:
                break
            yy = Y(val)
            special = val in (2.0, 3.0)
            p.setPen(QtGui.QPen(QtGui.QColor(190, 205, 190) if special else QtGui.QColor(232, 232, 232),
                                1, QtCore.Qt.DashLine if special else QtCore.Qt.SolidLine))
            p.drawLine(QtCore.QPointF(ml, yy), QtCore.QPointF(ml + w, yy))
            p.setPen(QtGui.QColor(90, 90, 90))
            p.drawText(QtCore.QPointF(8, yy + 4), f"{val:g}")
        nx = 6
        for k in range(nx + 1):
            fv = xmin + (xmax - xmin) * k / nx
            xx = X(fv)
            p.setPen(QtGui.QPen(QtGui.QColor(232, 232, 232)))
            p.drawLine(QtCore.QPointF(xx, mt), QtCore.QPointF(xx, mt + h))
            p.setPen(QtGui.QColor(90, 90, 90))
            p.drawText(QtCore.QPointF(xx - 22, mt + h + 16), f"{fv:.3f}")
        p.setPen(QtGui.QColor(0, 0, 0))
        p.drawLine(QtCore.QPointF(ml, mt + h), QtCore.QPointF(ml + w, mt + h))
        p.drawLine(QtCore.QPointF(ml, mt), QtCore.QPointF(ml, mt + h))

        # model frequency marker
        f0 = pl.owner.model.freq_mhz
        if xmin <= f0 <= xmax:
            p.setPen(QtGui.QPen(QtGui.QColor(200, 120, 0), 1, QtCore.Qt.DotLine))
            p.drawLine(QtCore.QPointF(X(f0), mt), QtCore.QPointF(X(f0), mt + h))

        # traces: older ones faded, newest bold
        n = len(pl.traces)
        for idx, (label, xs, ys) in enumerate(pl.traces):
            newest = idx == n - 1
            colour = QtGui.QColor(0, 0, 210) if newest else QtGui.QColor(170, 170, 170)
            p.setPen(QtGui.QPen(colour, 2.2 if newest else 1.2))
            path = QtGui.QPainterPath()
            for i, (x, y) in enumerate(zip(xs, ys)):
                pt = QtCore.QPointF(X(x), Y(y))
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            p.drawPath(path)
            if newest:
                i = min(range(len(ys)), key=lambda k: ys[k])
                p.setBrush(colour)
                p.drawEllipse(QtCore.QPointF(X(xs[i]), Y(ys[i])), 3.5, 3.5)

        # legend
        p.setFont(QtGui.QFont("", 8))
        ly = mt + 6
        for idx, (label, _xs, _ys) in enumerate(pl.traces):
            newest = idx == n - 1
            p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 210) if newest else QtGui.QColor(170, 170, 170), 2))
            p.drawLine(QtCore.QPointF(ml + w - 118, ly), QtCore.QPointF(ml + w - 98, ly))
            p.setPen(QtGui.QColor(60, 60, 60))
            p.drawText(QtCore.QPointF(ml + w - 92, ly + 4), label)
            ly += 14
        p.setPen(QtGui.QColor(0, 0, 0))
        p.setFont(QtGui.QFont("", 9))
        p.drawText(ml, self.height() - 8,
                   f"Frequency (MHz)      Z0 = {pl.owner.sweep_z0:g} Ω"
                   f"      (F5 re-runs after you change the antenna)")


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
        dn = units.DIA_NAMES.get(u, "mm")
        cols = [f"End1 X ({un})", f"End1 Y ({un})", f"End1 Z ({un})",
                f"End2 X ({un})", f"End2 Y ({un})", f"End2 Z ({un})",
                f"Dia ({dn} or #AWG)", "Segs"]
        self.t = QtWidgets.QTableWidget(len(model.wires), len(cols))
        self.t.setHorizontalHeaderLabels(cols)
        for r, w in enumerate(model.wires):
            vals = [units.m_to_disp(c, u, f) for c in (*w.end1, *w.end2)]
            for c, v in enumerate(vals):
                self.t.setItem(r, c, QtWidgets.QTableWidgetItem(f"{v:.5g}"))
            if w.gauge >= 0:
                dia = f"#{w.gauge}"
            else:
                dia = f"{units.dia_m_to_disp(w.diameter_m, u, f):.5g}"
            self.t.setItem(r, 6, QtWidgets.QTableWidgetItem(dia))
            self.t.setItem(r, 7, QtWidgets.QTableWidgetItem(str(w.segments)))
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.t)
        hint = QtWidgets.QLabel(f'Diameter: enter a number in {units.DIA_NAMES.get(u,"mm")} '
                                f'or an AWG wire size like "#14" or "#12".')
        hint.setStyleSheet("color:#666"); lay.addWidget(hint)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        row = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton("Add wire"); rm = QtWidgets.QPushButton("Delete row")
        add.clicked.connect(lambda: self.t.insertRow(self.t.rowCount()))
        rm.clicked.connect(lambda: self.t.removeRow(self.t.currentRow()))
        row.addWidget(add); row.addWidget(rm); row.addStretch(); row.addWidget(bb)
        lay.addLayout(row)

    def apply(self):
        from .necdeck import awg_diameter_m
        u, f = self.model.units, self.model.freq_mhz
        wires = []
        for r in range(self.t.rowCount()):
            try:
                v = [float(self.t.item(r, c).text()) for c in range(6)]
                dia_txt = self.t.item(r, 6).text().strip()
                segs = int(self.t.item(r, 7).text())
                if dia_txt.startswith("#"):
                    gauge = int(dia_txt[1:])
                    dia_m = awg_diameter_m(gauge)
                else:
                    gauge = -1
                    dia_m = units.dia_disp_to_m(float(dia_txt), u, f)
            except (ValueError, AttributeError):
                continue
            wires.append(ezfile.Wire(
                tuple(units.disp_to_m(x, u, f) for x in v[0:3]),
                tuple(units.disp_to_m(x, u, f) for x in v[3:6]),
                dia_m, segs, gauge))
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


class _NetEditorBase(QtWidgets.QDialog):
    """Shared table + Add/Delete/OK/Cancel scaffolding for the network editors."""

    def __init__(self, model: ezfile.Model, title: str, cols: list[str],
                 nrows: int, note: str = "", parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle(title)
        self.resize(80 + 90 * len(cols), 280)
        self.t = QtWidgets.QTableWidget(nrows, len(cols))
        self.t.setHorizontalHeaderLabels(cols)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.t)
        if note:
            lbl = QtWidgets.QLabel(note)
            lbl.setWordWrap(True); lbl.setStyleSheet("color:#666")
            lay.addWidget(lbl)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        row = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton("Add"); rm = QtWidgets.QPushButton("Delete")
        add.clicked.connect(lambda: self.t.insertRow(self.t.rowCount()))
        rm.clicked.connect(lambda: self.t.removeRow(self.t.currentRow()))
        row.addWidget(add); row.addWidget(rm); row.addStretch(); row.addWidget(bb)
        lay.addLayout(row)

    def _set(self, r: int, c: int, v) -> None:
        self.t.setItem(r, c, QtWidgets.QTableWidgetItem(v if isinstance(v, str) else f"{v:g}"))

    def _txt(self, r: int, c: int) -> str:
        it = self.t.item(r, c)
        return it.text().strip() if it else ""

    def _remember(self, objs: list) -> None:
        """Snapshot the displayed text so untouched rows keep their original
        objects bit-exactly (the display rounds float32 file values)."""
        self._orig = [( [self._txt(r, c) for c in range(self.t.columnCount())], o)
                      for r, o in enumerate(objs)]

    def _unchanged(self, r: int):
        if r < len(getattr(self, "_orig", [])):
            texts, obj = self._orig[r]
            if [self._txt(r, c) for c in range(self.t.columnCount())] == texts:
                return obj
        return None


_FT_PER_100 = 30.48   # dB/100ft <-> dB/m


class TransLinesEditor(_NetEditorBase):
    """EZNEC-style transmission-line table. Length: number = physical length in
    display units, "90d" = electrical degrees, "A"/blank = actual end-to-end
    distance. End 2 wire also accepts S (shorted stub) or O (open stub)."""

    def __init__(self, model: ezfile.Model, parent=None):
        u, f = model.units, model.freq_mhz
        un = units.NAMES.get(u, "m")
        cols = ["Wire 1", "% 1", "Wire 2 (or S/O)", "% 2", "Z0 (Ω)",
                f"Length ({un}, \"90d\", or A)", "VF", "Loss dB/100ft", "Loss @ MHz", "Rev?"]
        super().__init__(model, "Transmission Lines", cols, len(model.tlines),
                         'Length: a number = physical length; "90d" = electrical degrees; '
                         '"A" or blank = the actual distance between the connection points. '
                         'Wire 2 "S" = shorted stub, "O" = open stub. Rev? Y swaps the '
                         "conductors (crossed line). Loss is matched-line loss in dB per "
                         "100 ft at the given frequency (scales as √f).", parent)
        for r, tl in enumerate(model.tlines):
            self._set(r, 0, tl.wnr1); self._set(r, 1, tl.pct1)
            self._set(r, 2, {-1: "S", -2: "O"}.get(tl.wnr2, f"{tl.wnr2:g}"))
            self._set(r, 3, tl.pct2); self._set(r, 4, tl.z0)
            if tl.length_m is not None:
                self._set(r, 5, f"{units.m_to_disp(tl.length_m, u, f):.5g}")
            elif tl.length_deg is not None:
                self._set(r, 5, f"{tl.length_deg:g}d")
            else:
                self._set(r, 5, "A")
            self._set(r, 6, tl.vf)
            self._set(r, 7, tl.loss_db_per_m * _FT_PER_100)
            self._set(r, 8, tl.loss_freq_mhz or model.freq_mhz)
            self._set(r, 9, "Y" if tl.reversed else "N")
        self._remember(model.tlines)

    def apply(self):
        u, f = self.model.units, self.model.freq_mhz
        tls = []
        for r in range(self.t.rowCount()):
            orig = self._unchanged(r)
            if orig is not None:
                tls.append(orig)
                continue
            try:
                w1 = int(float(self._txt(r, 0)))
                p1 = float(self._txt(r, 1))
                w2t = self._txt(r, 2).upper()
                w2 = {"S": -1, "O": -2}.get(w2t)
                w2 = int(float(w2t)) if w2 is None else w2
                p2 = float(self._txt(r, 3) or "0")
                z0 = float(self._txt(r, 4))
                vf = float(self._txt(r, 6) or "1")
                loss = float(self._txt(r, 7) or "0") / _FT_PER_100
                lossf = float(self._txt(r, 8) or "0")
            except ValueError:
                continue
            ltxt = self._txt(r, 5).upper().rstrip("°")
            lm = ldeg = None
            if ltxt and ltxt != "A":
                if ltxt.endswith("D"):
                    ldeg = float(ltxt[:-1])
                else:
                    lm = units.disp_to_m(float(ltxt), u, f)
            tls.append(ezfile.TransLine(w1, p1, w2, p2, abs(z0), lm, ldeg, vf,
                                        self._txt(r, 9).upper().startswith("Y") or z0 < 0,
                                        loss, lossf))
        self.model.tlines = tls


class TransformersEditor(_NetEditorBase):
    """Ideal two-port transformers; impedance ratio = P1 Z0 : P2 Z0."""

    def __init__(self, model: ezfile.Model, parent=None):
        cols = ["P1 Wire", "P1 %", "P1 Z0 (Ω)", "P2 Wire", "P2 %", "P2 Z0 (Ω)"]
        super().__init__(model, "Transformers", cols, len(model.transformers),
                         "Ideal transformer: turns ratio = √(P1 Z0 / P2 Z0). "
                         "A negative P2 Z0 reverses the winding polarity.", parent)
        for r, x in enumerate(model.transformers):
            for c, v in enumerate((x.p1_wire, x.p1_pct, x.p1_z,
                                   x.p2_wire, x.p2_pct, x.p2_z)):
                self._set(r, c, v)
        self._remember(model.transformers)

    def apply(self):
        xs = []
        for r in range(self.t.rowCount()):
            orig = self._unchanged(r)
            if orig is not None:
                xs.append(orig)
                continue
            try:
                w1 = int(float(self._txt(r, 0))); p1 = float(self._txt(r, 1))
                z1 = float(self._txt(r, 2))
                w2 = int(float(self._txt(r, 3))); p2 = float(self._txt(r, 4))
                z2 = float(self._txt(r, 5))
            except ValueError:
                continue
            xs.append(ezfile.Transformer(w1, p1, w2, p2, z1, z2))
        self.model.transformers = xs


class LNetsEditor(_NetEditorBase):
    """L networks with fixed R+jX branches (RLC-type networks are preserved)."""

    def __init__(self, model: ezfile.Model, parent=None):
        cols = ["P1 Wire", "P1 %", "P2 Wire", "P2 %",
                "Ser R (Ω)", "Ser X (Ω)", "Shunt R (Ω)", "Shunt X (Ω)"]
        self._zrows = [ln for ln in model.lnets if ln.kind == "Z"]
        super().__init__(model, "L Networks", cols, len(self._zrows),
                         "Series branch between port 1 and port 2; shunt branch across "
                         "port 2. Only R+jX networks are edited here; RLC-type networks "
                         "in the model are preserved.", parent)
        for r, ln in enumerate(self._zrows):
            for c, v in enumerate((ln.p1_wire, ln.p1_pct, ln.p2_wire, ln.p2_pct,
                                   ln.b1_z.real, ln.b1_z.imag,
                                   ln.b2_z.real, ln.b2_z.imag)):
                self._set(r, c, v)
        self._remember(self._zrows)

    def apply(self):
        keep = [ln for ln in self.model.lnets if ln.kind != "Z"]
        for r in range(self.t.rowCount()):
            orig = self._unchanged(r)
            if orig is not None:
                keep.append(orig)
                continue
            try:
                w1 = int(float(self._txt(r, 0))); p1 = float(self._txt(r, 1))
                w2 = int(float(self._txt(r, 2))); p2 = float(self._txt(r, 3))
                vals = [float(self._txt(r, c) or "0") for c in (4, 5, 6, 7)]
            except ValueError:
                continue
            keep.append(ezfile.LNetwork(w1, p1, w2, p2, "Z",
                                        complex(vals[0], vals[1]),
                                        complex(vals[2], vals[3])))
        self.model.lnets = keep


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
        pts = [c for w in model.antenna_wires()
               for c in (w.end1, w.end2)] or [(0, 0, 0)]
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
        # only the physical antenna: distant virtual-node wires (networks,
        # current-source hosts) would collapse the auto-scale to a dot
        numbered = [(i, w) for i, w in enumerate(m.wires, 1)
                    if m.is_antenna_wire(w)]
        wires = [w for _i, w in numbered]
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
        if len(numbered) <= 12:
            for i, w_ in numbered:
                mid = tuple((a + b) / 2 for a, b in zip(w_.end1, w_.end2))
                p.drawText(scr(mid) + QtCore.QPointF(4, -4), str(i))

        def marker(items, colour, square=False):
            p.setBrush(QtGui.QColor(*colour)); p.setPen(QtGui.QPen(QtGui.QColor(*colour)))
            for it in items:
                if not (1 <= it.wire <= len(m.wires)):
                    continue
                w_ = m.wires[it.wire - 1]
                if not m.is_antenna_wire(w_):    # marker on a virtual node
                    continue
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
        ("SWR Ref Z0", "_swrz0"),
    ]

    def __init__(self, path=None):
        super().__init__()
        self.model = ezfile.Model(title="Untitled", wires=[
            ezfile.Wire((0, -5, 0), (0, 5, 0), 0.001, 21)],
            sources=[ezfile.Source(1, 50, 1, 0, "V")])
        self.path = None
        self._dirty = False
        self._plots = []
        self._swr_win = None
        self._cut = "azimuth"
        self._cut_angle = None
        self._sweep_run = 0
        self.sweep_start = self.sweep_stop = None
        self.sweep_steps, self.sweep_z0 = 21, 50.0
        self._load_sweep_settings()
        self.setWindowTitle("Wiresmith — Control Center")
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
        fm.addAction("Save", self.save, "Ctrl+S")
        fm.addAction("Save As…", self.save_dialog, "Ctrl+Shift+S")
        fm.addSeparator()
        fm.addAction("Import NEC deck…", self.import_nec)
        fm.addAction("Export NEC deck…", self.export_nec)
        fm.addSeparator()
        fm.addAction("Exit", self.close)
        em = mb.addMenu("&Edit")
        em.addAction("Wires…", self.edit_wires)
        em.addAction("Sources…", self.edit_sources)
        em.addAction("Loads…", self.edit_loads)
        em.addAction("Trans Lines…", self.edit_tls)
        em.addAction("Transformers…", self.edit_xfmrs)
        em.addAction("L Networks…", self.edit_lnets)
        em.addAction("Frequency…", self.edit_freq)
        em.addAction("Ground…", self.edit_ground)
        em.addAction("Antenna Height…", self.edit_height)
        em.addAction("Wire Loss…", self.edit_wireloss)
        em.addAction("Units…", self.edit_units)
        em.addSeparator()
        em.addAction("SWR Sweep Setup…", self.sweep_dialog)

        central = QtWidgets.QWidget(); self.setCentralWidget(central)
        h = QtWidgets.QHBoxLayout(central)

        side = QtWidgets.QVBoxLayout()
        for label, slot in [("Open", self.open_dialog), ("Save", self.save),
                            (None, None), ("Src Dat", self.src_dat), ("FF Plot", self.ff_plot),
                            ("SWR", self.swr_plot), ("FF 3D", self.ff_plot3d),
                            ("Currents", self.currents),
                            ("View Ant", self.view_antenna),
                            (None, None), ("Wires", self.edit_wires),
                            ("Sources", self.edit_sources), ("Loads", self.edit_loads),
                            ("Trans Lines", self.edit_tls), ("Networks", self.edit_lnets),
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
        star = "*" if self._dirty else ""
        vals = {
            "_file": (self.path.split("/")[-1] if self.path else "(unsaved)") + star,
            "_freq": f"{m.freq_mhz:g} MHz", "_wl": f"{wl:.4g} m",
            "_wires": f"{len(m.wires)} Wires, {sum(w.segments for w in m.wires)} segments",
            "_sources": f"{len(m.sources)} Source(s)", "_loads": f"{len(m.loads)} Loads",
            "_tls": f"{len(m.tlines)} Transmission Lines",
            "_xfmr": f"{len(m.transformers)} Transformers", "_lnet": f"{len(m.lnets)} L Networks",
            "_gnd": gnd, "_wloss": WireLossEditor.describe(m),
            "_units": un,
            "_swrz0": f"{self.sweep_z0:g} \u03a9"
                      + (f"   (sweep {self.sweep_start:g}\u2013{self.sweep_stop:g} MHz)"
                         if self.sweep_start else ""),
        }
        for r, (_, key) in enumerate(self.ROWS):
            self.tbl.item(r, 1).setText(vals.get(key, ""))
        self.setWindowTitle(f"Wiresmith — {m.title}{star}")

    def _mark_dirty(self):
        self._dirty = True
        self._refresh()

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
        self._dirty = False
        self._load_sweep_from_model()
        self._refresh(); self.status.showMessage(f"Opened {p}", 4000)

    def _load_sweep_from_model(self):
        """Adopt the model's saved SWR sweep range + reference Z0, if it has them."""
        m = self.model
        if m.swr_start is not None and m.swr_stop is not None:
            self.sweep_start, self.sweep_stop = m.swr_start, m.swr_stop
            self.sweep_steps = m.swr_steps
        self.sweep_z0 = m.swr_z0 or 50.0

    def _store_sweep_to_model(self):
        """Persist the current sweep range + Z0 into the model so Save writes them."""
        self.model.swr_start = self.sweep_start
        self.model.swr_stop = self.sweep_stop
        self.model.swr_steps = self.sweep_steps
        self.model.swr_z0 = self.sweep_z0

    def save(self):
        """Plain Save: overwrite the current file, or fall through to Save As."""
        if not self.path:
            self.save_dialog(); return
        self._write(self.path)

    def save_dialog(self):
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save model", self.path or "",
                                                     "EZNEC models (*.ez)")
        if not p:
            return
        if not p.lower().endswith(".ez"):
            p += ".ez"
        self._write(p)

    def _write(self, p):
        self._store_sweep_to_model()
        try:
            ezfile.write(self.model, p); self.path = p
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Save failed", str(e)); return
        self._dirty = False
        self._refresh(); self.status.showMessage(f"Saved {p}", 4000)

    def closeEvent(self, ev):
        if self._dirty:
            r = QtWidgets.QMessageBox.question(
                self, "Unsaved changes",
                "The model has unsaved changes. Save before closing?",
                QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard
                | QtWidgets.QMessageBox.Cancel, QtWidgets.QMessageBox.Save)
            if r == QtWidgets.QMessageBox.Save:
                self.save()
                if self._dirty:            # save was cancelled or failed
                    ev.ignore(); return
            elif r == QtWidgets.QMessageBox.Cancel:
                ev.ignore(); return
        super().closeEvent(ev)

    def import_nec(self):
        from . import necimport
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Import NEC deck", "", "NEC decks (*.nec *.NEC *.txt);;All files (*)")
        if not p:
            return
        try:
            model, warns = necimport.read(p)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Import failed", str(e)); return
        self.model, self.path = model, None
        self._dirty = True
        self._load_sweep_from_model()
        self._refresh()
        msg = f"Imported {p}"
        if warns:
            QtWidgets.QMessageBox.warning(self, "Imported with notes", "\n\n".join(warns))
        self.status.showMessage(msg, 4000)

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
         "_tls": self.edit_tls, "_xfmr": self.edit_xfmrs, "_lnet": self.edit_lnets,
         "_gnd": self.edit_ground, "_wloss": self.edit_wireloss,
         "_units": self.edit_units,
         "_swrz0": self.sweep_dialog}.get(key, lambda: None)()

    def edit_wires(self):
        d = WiresEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._mark_dirty()

    def edit_sources(self):
        d = SourcesEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._mark_dirty()

    def edit_loads(self):
        d = LoadsEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._mark_dirty()

    def edit_tls(self):
        d = TransLinesEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._mark_dirty()

    def edit_xfmrs(self):
        d = TransformersEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._mark_dirty()

    def edit_lnets(self):
        d = LNetsEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._mark_dirty()

    def edit_wireloss(self):
        d = WireLossEditor(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._mark_dirty()

    def edit_units(self):
        opts = ["m", "mm", "ft", "in", "wl"]
        codes = ["M", "L", "F", "I", "W"]
        cur = codes.index(self.model.units) if self.model.units in codes else 0
        item, ok = QtWidgets.QInputDialog.getItem(self, "Units", "Display units:", opts, cur, False)
        if ok:
            self.model.units = codes[opts.index(item)]
            self._mark_dirty()

    def view_antenna(self):
        w = AntennaView(self.model); w.show(); self._plots.append(w)

    def edit_freq(self):
        v, ok = QtWidgets.QInputDialog.getDouble(self, "Frequency", "Frequency (MHz):",
                                                 self.model.freq_mhz, 0.001, 1e5, 4)
        if ok:
            self.model.freq_mhz = v; self._mark_dirty()

    def edit_ground(self):
        opts = ["Free Space", "Perfect", "Real (High Accuracy)", "Real (MININEC)"]
        cur = {"F": 0, "P": 1}.get(self.model.ground, 2 if self.model.ganal in ("H", "F") else 3)
        item, ok = QtWidgets.QInputDialog.getItem(self, "Ground", "Ground type:", opts, cur, False)
        if not ok:
            return
        i = opts.index(item)
        was_free = self.model.ground == "F"
        self.model.ground = ["F", "P", "R", "R"][i]
        if i >= 2:
            self.model.ganal = "H" if i == 2 else "M"
            if not self.model.media:
                self.model.media = [ezfile.Medium(0.005, 13.0)]
        self._mark_dirty()
        # free space -> over ground: an antenna at Z<=0 needs a height now
        if i >= 1 and was_free and self.model.antenna_min_z() <= 0:
            self.edit_height(
                prompt="The antenna is at or below ground level.\n"
                       "Height of its lowest point above ground:")

    def edit_height(self, prompt: str | None = None):
        """Shift the whole antenna vertically (EZNEC's 'change height')."""
        m = self.model
        u, f = m.units, m.freq_mhz
        un = units.NAMES.get(u, "m")
        cur = units.m_to_disp(m.antenna_min_z(), u, f)
        if cur <= 0 and prompt:
            cur = units.m_to_disp(10.0, u, f)      # sensible starting offer
        v, ok = QtWidgets.QInputDialog.getDouble(
            self, "Antenna Height",
            prompt or f"Height of the antenna's lowest point ({un}):",
            cur, -1e6, 1e6, 3)
        if not ok:
            return
        m.raise_to(units.disp_to_m(v, u, f))
        self._mark_dirty()
        self.status.showMessage(f"Antenna lowest point now at {v:g} {un}", 4000)

    # ---- compute ----
    def _precheck(self) -> bool:
        """Warn about modelling problems; return False to abort the calc."""
        warns = engine.geometry_warnings(self.model)
        if not warns:
            return True
        r = QtWidgets.QMessageBox.warning(
            self, "Check the model", "\n\n".join(warns) + "\n\nTry anyway?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
        return r == QtWidgets.QMessageBox.Yes

    def _calc(self):
        if not self._precheck():
            return None
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            return engine.calculate(self.model, cut=self._cut, at_angle=self._cut_angle)
        except engine.EngineError as e:
            QtWidgets.QMessageBox.critical(self, "Model rejected by the engine",
                                           f"NEC could not run this model:\n\n{e}"); return None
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

    # ---- SWR sweep (settings persist so you can tune and re-run) ----
    def _default_sweep(self):
        f0 = self.model.freq_mhz
        return f0 * 0.95, f0 * 1.05, 21, 50.0

    def sweep_dialog(self) -> bool:
        """Show the sweep setup; returns True if accepted. Settings persist."""
        if self.sweep_start is None:
            self.sweep_start, self.sweep_stop, self.sweep_steps, self.sweep_z0 = self._default_sweep()
        d = SweepDialog(self.sweep_start, self.sweep_stop, self.sweep_steps, self.sweep_z0, self)
        if d.exec() != QtWidgets.QDialog.Accepted:
            return False
        (self.sweep_start, self.sweep_stop,
         self.sweep_steps, self.sweep_z0) = d.values()
        self._save_sweep_settings()
        self._store_sweep_to_model()
        self._mark_dirty()
        return True

    def _save_sweep_settings(self):
        st = QtCore.QSettings("wiresmith", "wiresmith")
        st.setValue("sweep/start", self.sweep_start)
        st.setValue("sweep/stop", self.sweep_stop)
        st.setValue("sweep/steps", self.sweep_steps)
        st.setValue("sweep/z0", self.sweep_z0)

    def _load_sweep_settings(self):
        st = QtCore.QSettings("wiresmith", "wiresmith")
        try:
            self.sweep_start = float(st.value("sweep/start")) if st.value("sweep/start") is not None else None
            self.sweep_stop = float(st.value("sweep/stop")) if st.value("sweep/stop") is not None else None
            self.sweep_steps = int(st.value("sweep/steps", 21))
            self.sweep_z0 = float(st.value("sweep/z0", 50.0))
        except (TypeError, ValueError):
            self.sweep_start = self.sweep_stop = None
            self.sweep_steps, self.sweep_z0 = 21, 50.0

    def run_sweep(self):
        """Sweep the current model with the stored settings.
        Returns (xs, ys, label) or None."""
        if not self._precheck():
            return None
        if self.sweep_start is None:
            self.sweep_start, self.sweep_stop, self.sweep_steps, self.sweep_z0 = self._default_sweep()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            sweep = engine.swr_sweep(self.model, self.sweep_start, self.sweep_stop,
                                     self.sweep_steps, self.sweep_z0)
        except engine.EngineError as e:
            QtWidgets.QMessageBox.critical(self, "Model rejected by the engine",
                                           f"NEC could not run this model:\n\n{e}")
            return None
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Sweep failed", str(e))
            return None
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._sweep_run += 1
        xs = [f for f, _z, _s in sweep]
        ys = [min(s, 99.0) for _f, _z, s in sweep]
        return xs, ys, f"run {self._sweep_run}"

    def ff_plot3d(self):
        if not self._precheck():
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            p3 = engine.pattern_3d(self.model)
        except engine.EngineError as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.critical(self, "Model rejected by the engine",
                                           f"NEC could not run this model:\n\n{e}"); return
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.critical(self, "3D pattern failed", str(e)); return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        w = Plot3D(p3, f"3D Pattern — {self.model.title}")
        w.show(); self._plots.append(w)

    def swr_plot(self):
        """Open (or raise) the SWR window. First use asks for the range; after
        that the same settings are reused so you can adjust and re-run."""
        first = self.sweep_start is None
        if first and not self.sweep_dialog():
            return
        if self._swr_win is None or not self._swr_win.isVisible():
            self._swr_win = SwrPlot(self)
            self._plots.append(self._swr_win)
            self._swr_win.show()
        else:
            self._swr_win.raise_(); self._swr_win.activateWindow()
        self._swr_win.setWindowTitle(f"SWR — {self.model.title}")
        self._swr_win.rerun()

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
