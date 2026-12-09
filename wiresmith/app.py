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

from . import engine, ezfile, scale, segcheck, shapes, units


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
    """Frequency sweep with in-place re-run and kept previous traces, so the
    effect of an antenna adjustment is visible immediately.

    Views: SWR, R & X, |Z| & phase, and a Smith chart normalised to the
    sweep's reference Z0. Hover any view for the nearest point's readout."""

    MAX_HISTORY = 3
    VIEWS = ["SWR", "R & X", "|Z| & phase", "Smith chart"]

    def __init__(self, owner: "ControlCenter"):
        super().__init__()
        self.owner = owner
        # (label, freqs, swr, impedances)
        self.traces: list[tuple[str, list[float], list[float], list[complex]]] = []
        self.hover: int | None = None
        self.setWindowTitle("SWR")
        self.resize(700, 520)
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
        bar.addWidget(QtWidgets.QLabel("Show:"))
        self.view = QtWidgets.QComboBox(); self.view.addItems(self.VIEWS)
        st = QtCore.QSettings("wiresmith", "wiresmith")
        try:
            self.view.setCurrentIndex(int(st.value("sweep/view", 0)))
        except (TypeError, ValueError):
            pass
        self.view.currentIndexChanged.connect(self._view_changed)
        bar.addWidget(self.view)
        lay.addLayout(bar)
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setStyleSheet("color:#204; padding:2px 2px 0 2px;")
        lay.addWidget(self.lbl)
        self.hover_lbl = QtWidgets.QLabel(" ")
        self.hover_lbl.setStyleSheet("color:#630; padding:0 2px;")
        lay.addWidget(self.hover_lbl)
        self.canvas = _SwrCanvas(self)
        lay.addWidget(self.canvas, 1)
        QtGui.QShortcut(QtGui.QKeySequence("F5"), self, self.rerun)

    def _view_changed(self, i):
        QtCore.QSettings("wiresmith", "wiresmith").setValue("sweep/view", i)
        self.canvas.update()

    # -- data --
    def add_trace(self, xs, ys, label, zs=None):
        self.traces.append((label, xs, ys, list(zs) if zs else []))
        del self.traces[:-self.MAX_HISTORY]
        self.hover = None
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
        _lab, xs, ys, _zs = self.traces[-1]
        i = min(range(len(ys)), key=lambda k: ys[k])
        j = max(range(len(ys)), key=lambda k: ys[k])
        bw = self._bandwidth(xs, ys, 2.0)
        txt = (f"min SWR {ys[i]:.2f} @ {xs[i]:.4f} MHz     "
               f"max SWR {ys[j]:.2f} @ {xs[j]:.4f} MHz")
        if bw:
            txt += f"     2:1 bandwidth {(bw[1] - bw[0]) * 1000:.0f} kHz ({bw[0]:.4f}–{bw[1]:.4f})"
        self.lbl.setText(txt)

    def set_hover(self, i: int | None):
        self.hover = i
        if i is None or not self.traces or not self.traces[-1][3]:
            self.hover_lbl.setText(" ")
        else:
            _l, xs, ys, zs = self.traces[-1]
            z = zs[i]
            ph = math.degrees(math.atan2(z.imag, z.real))
            self.hover_lbl.setText(
                f"{xs[i]:.4f} MHz   Z = {z.real:.2f} {'+' if z.imag >= 0 else '−'} "
                f"j{abs(z.imag):.2f} Ω   |Z| = {abs(z):.2f} Ω ∠ {ph:.1f}°   SWR {ys[i]:.2f}")
        self.canvas.update()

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
        xs, ys, label, zs = data
        self.add_trace(xs, ys, label, zs)


def _nice_step(span: float, n: int = 6) -> float:
    raw = span / max(n, 1)
    if raw <= 0:
        return 1.0
    mag = 10 ** math.floor(math.log10(raw))
    for mult in (1, 2, 2.5, 5, 10):
        if raw <= mag * mult:
            return mag * mult
    return mag * 10


class _SwrCanvas(QtWidgets.QWidget):
    NEW = QtGui.QColor(0, 0, 210)
    NEW2 = QtGui.QColor(200, 30, 30)
    OLD = QtGui.QColor(170, 170, 170)

    def __init__(self, plot: SwrPlot):
        super().__init__()
        self.plot = plot
        self.setMinimumHeight(300)
        self.setMouseTracking(True)
        self._xmap = None          # (ml, w, xmin, xmax) for rectangular views
        self._smith = None         # (cx, cy, r) for the Smith chart

    # -- mouse readout --
    def mouseMoveEvent(self, e):
        pl = self.plot
        if not pl.traces:
            return
        _l, xs, _ys, zs = pl.traces[-1]
        pos = e.position()
        if pl.view.currentIndex() == 3 and self._smith and zs:
            cx, cy, r = self._smith
            pts = [self._gamma_xy(z) for z in zs]
            i = min(range(len(pts)), key=lambda k: (pts[k][0] - pos.x()) ** 2 + (pts[k][1] - pos.y()) ** 2)
            pl.set_hover(i)
        elif self._xmap:
            ml, w, xmin, xmax = self._xmap
            f = xmin + (pos.x() - ml) / (w or 1) * (xmax - xmin)
            pl.set_hover(min(range(len(xs)), key=lambda k: abs(xs[k] - f)))

    def leaveEvent(self, _):
        self.plot.set_hover(None)

    def paintEvent(self, _):
        pl = self.plot
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("white"))
        if not pl.traces:
            p.setPen(QtGui.QColor(120, 120, 120))
            p.drawText(self.rect(), QtCore.Qt.AlignCenter, "No sweep yet — press Re-run sweep.")
            return
        v = pl.view.currentIndex()
        if v != 0 and not pl.traces[-1][3]:
            p.setPen(QtGui.QColor(120, 120, 120))
            p.drawText(self.rect(), QtCore.Qt.AlignCenter, "Re-run the sweep to get impedances.")
            return
        if v == 3:
            self._paint_smith(p)
        else:
            self._paint_rect(p, v)

    # -- rectangular views --
    def _paint_rect(self, p, view):
        pl = self.plot
        ml, mr, mt, mb = 64, 60 if view == 2 else 16, 16, 44
        w = self.width() - ml - mr
        h = self.height() - mt - mb
        xmin = min(min(xs) for _l, xs, _y, _z in pl.traces)
        xmax = max(max(xs) for _l, xs, _y, _z in pl.traces)
        self._xmap = (ml, w, xmin, xmax)
        self._smith = None

        def X(val): return ml + w * (val - xmin) / ((xmax - xmin) or 1)

        # series per trace: list of (values, colour_new, dashed)
        if view == 0:
            ymin = 1.0
            ymax = max(2.5, min(10.0, max(max(ys) for _l, _x, ys, _z in pl.traces) * 1.1))
            series = lambda tr: [([min(y, 99.0) for y in tr[2]], self.NEW, False)]
            ylab = "SWR"
        elif view == 1:
            vals = [c for tr in pl.traces for z in tr[3] for c in (z.real, z.imag)]
            lo, hi = min(vals + [0.0]), max(vals + [0.0])
            pad = (hi - lo) * 0.06 or 1.0
            ymin, ymax = lo - pad, hi + pad
            series = lambda tr: [([z.real for z in tr[3]], self.NEW2, False),
                                 ([z.imag for z in tr[3]], self.NEW, True)]
            ylab = "R solid red, X dashed blue (Ω)"
        else:
            vals = [abs(z) for tr in pl.traces for z in tr[3]]
            ymin, ymax = 0.0, max(vals) * 1.08 or 1.0
            series = lambda tr: [([abs(z) for z in tr[3]], self.NEW2, False)]
            ylab = "|Z| Ω (red)   phase ° (blue dashed, right axis)"

        def Y(val): return mt + h * (1 - (min(max(val, ymin), ymax) - ymin) / ((ymax - ymin) or 1))

        p.setFont(QtGui.QFont("", 8))
        if view == 0:
            ticks = [t for t in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 7.0, 10.0) if t <= ymax]
        else:
            st = _nice_step(ymax - ymin)
            t = math.ceil(ymin / st) * st
            ticks = []
            while t <= ymax + 1e-9:
                ticks.append(t); t += st
        for val in ticks:
            yy = Y(val)
            special = (view == 0 and val in (2.0, 3.0)) or (view == 1 and abs(val) < 1e-9)
            p.setPen(QtGui.QPen(QtGui.QColor(190, 205, 190) if special else QtGui.QColor(232, 232, 232),
                                1, QtCore.Qt.DashLine if special else QtCore.Qt.SolidLine))
            p.drawLine(QtCore.QPointF(ml, yy), QtCore.QPointF(ml + w, yy))
            p.setPen(QtGui.QColor(90, 90, 90))
            p.drawText(QtCore.QPointF(6, yy + 4), f"{val:g}")
        if view == 1:   # reference resistance
            z0 = pl.owner.sweep_z0
            if ymin <= z0 <= ymax:
                p.setPen(QtGui.QPen(QtGui.QColor(230, 160, 160), 1, QtCore.Qt.DotLine))
                p.drawLine(QtCore.QPointF(ml, Y(z0)), QtCore.QPointF(ml + w, Y(z0)))
                p.drawText(QtCore.QPointF(ml + 4, Y(z0) - 3), f"Z0 {z0:g}")
        if view == 2:   # phase axis on the right, -90..+90
            for ph in (-90, -45, 0, 45, 90):
                yy = mt + h * (1 - (ph + 90) / 180)
                p.setPen(QtGui.QColor(90, 90, 160))
                p.drawText(QtCore.QPointF(ml + w + 6, yy + 4), f"{ph}°")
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

        f0 = pl.owner.model.freq_mhz
        if xmin <= f0 <= xmax:
            p.setPen(QtGui.QPen(QtGui.QColor(200, 120, 0), 1, QtCore.Qt.DotLine))
            p.drawLine(QtCore.QPointF(X(f0), mt), QtCore.QPointF(X(f0), mt + h))

        n = len(pl.traces)
        for idx, tr in enumerate(pl.traces):
            newest = idx == n - 1
            xs = tr[1]
            lines = series(tr)
            if view == 2:
                ph = [math.degrees(math.atan2(z.imag, z.real)) for z in tr[3]]
                lines.append(([ymin + (q + 90) / 180 * (ymax - ymin) for q in ph], self.NEW, True))
            for vals, colour, dashed in lines:
                pen = QtGui.QPen(colour if newest else self.OLD, 2.2 if newest else 1.2)
                if dashed:
                    pen.setStyle(QtCore.Qt.DashLine)
                p.setPen(pen)
                path = QtGui.QPainterPath()
                for i, (x, y) in enumerate(zip(xs, vals)):
                    pt = QtCore.QPointF(X(x), Y(y))
                    path.moveTo(pt) if i == 0 else path.lineTo(pt)
                p.drawPath(path)
            if newest and view == 0:
                ys = tr[2]
                i = min(range(len(ys)), key=lambda k: ys[k])
                p.setBrush(self.NEW)
                p.drawEllipse(QtCore.QPointF(X(xs[i]), Y(ys[i])), 3.5, 3.5)
                p.setBrush(QtCore.Qt.NoBrush)
        if pl.hover is not None:
            xs = pl.traces[-1][1]
            if 0 <= pl.hover < len(xs):
                p.setPen(QtGui.QPen(QtGui.QColor(160, 90, 0), 1))
                xx = X(xs[pl.hover])
                p.drawLine(QtCore.QPointF(xx, mt), QtCore.QPointF(xx, mt + h))

        self._legend(p, ml + w - 118, mt + 6)
        p.setPen(QtGui.QColor(0, 0, 0))
        p.setFont(QtGui.QFont("", 9))
        p.drawText(ml, self.height() - 8,
                   f"Frequency (MHz)      Z0 = {pl.owner.sweep_z0:g} Ω      {ylab}")

    def _legend(self, p, x, y):
        pl = self.plot
        p.setFont(QtGui.QFont("", 8))
        n = len(pl.traces)
        for idx, tr in enumerate(pl.traces):
            newest = idx == n - 1
            p.setPen(QtGui.QPen(QtGui.QColor(60, 60, 60) if newest else self.OLD, 2))
            p.drawLine(QtCore.QPointF(x, y), QtCore.QPointF(x + 20, y))
            p.setPen(QtGui.QColor(60, 60, 60))
            p.drawText(QtCore.QPointF(x + 26, y + 4), tr[0])
            y += 14

    # -- Smith chart --
    def _gamma_xy(self, z: complex):
        cx, cy, r = self._smith
        z0 = self.plot.owner.sweep_z0
        g = (z - z0) / (z + z0) if (z + z0) != 0 else 1.0
        return cx + r * g.real, cy - r * g.imag

    def _paint_smith(self, p):
        pl = self.plot
        self._xmap = None
        r = min(self.width(), self.height() - 30) / 2 - 24
        cx, cy = self.width() / 2, (self.height() - 30) / 2 + 6
        self._smith = (cx, cy, r)
        unit = QtCore.QRectF(cx - r, cy - r, 2 * r, 2 * r)
        p.setPen(QtGui.QPen(QtGui.QColor(80, 80, 80), 1.2))
        p.drawEllipse(unit)
        clip = QtGui.QPainterPath(); clip.addEllipse(unit)
        p.save(); p.setClipPath(clip)
        grid = QtGui.QPen(QtGui.QColor(215, 215, 215), 1)
        p.setPen(grid)
        p.drawLine(QtCore.QPointF(cx - r, cy), QtCore.QPointF(cx + r, cy))
        for rn in (0.2, 0.5, 1.0, 2.0, 5.0):        # constant-resistance circles
            c = rn / (1 + rn); rad = 1 / (1 + rn)
            p.setPen(QtGui.QPen(QtGui.QColor(190, 190, 215), 1.4) if rn == 1.0 else grid)
            p.drawEllipse(QtCore.QPointF(cx + r * c, cy), r * rad, r * rad)
        p.setPen(grid)
        for xn in (0.2, 0.5, 1.0, 2.0, 5.0):        # constant-reactance arcs
            rad = 1 / xn
            for sgn in (1, -1):
                p.drawEllipse(QtCore.QPointF(cx + r, cy - sgn * r * rad), r * rad, r * rad)
        # 2:1 and 3:1 SWR circles
        for swr_c, col in ((2.0, QtGui.QColor(120, 180, 120)), (3.0, QtGui.QColor(200, 170, 110))):
            g = (swr_c - 1) / (swr_c + 1)
            p.setPen(QtGui.QPen(col, 1, QtCore.Qt.DashLine))
            p.drawEllipse(QtCore.QPointF(cx, cy), r * g, r * g)
        p.restore()
        p.setFont(QtGui.QFont("", 7))
        p.setPen(QtGui.QColor(110, 110, 110))
        for rn in (0.2, 0.5, 1.0, 2.0, 5.0):
            xx = cx + r * (rn - 1) / (rn + 1)
            p.drawText(QtCore.QPointF(xx + 2, cy - 3), f"{rn * pl.owner.sweep_z0:g}")
        for xn in (0.5, 1.0, 2.0):
            g = complex(0, xn); g = (g - 1) / (g + 1)
            for sgn in (1, -1):
                p.drawText(QtCore.QPointF(cx + r * g.real * 1.06 - 10, cy - sgn * r * g.imag * 1.06 + 4),
                           f"{'+' if sgn > 0 else '−'}j{xn * pl.owner.sweep_z0:g}")
        n = len(pl.traces)
        for idx, tr in enumerate(pl.traces):
            newest = idx == n - 1
            zs = tr[3]
            if not zs:
                continue
            pts = [QtCore.QPointF(*self._gamma_xy(z)) for z in zs]
            p.setPen(QtGui.QPen(self.NEW if newest else self.OLD, 2.2 if newest else 1.2))
            path = QtGui.QPainterPath(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            p.drawPath(path)
            if newest:
                p.setFont(QtGui.QFont("", 8))
                p.setBrush(QtGui.QColor(0, 150, 0)); p.drawEllipse(pts[0], 3.5, 3.5)
                p.setBrush(QtGui.QColor(200, 0, 0)); p.drawEllipse(pts[-1], 3.5, 3.5)
                p.setBrush(QtCore.Qt.NoBrush)
                p.setPen(QtGui.QColor(0, 120, 0))
                p.drawText(pts[0] + QtCore.QPointF(6, -4), f"{tr[1][0]:.3f}")
                p.setPen(QtGui.QColor(170, 0, 0))
                p.drawText(pts[-1] + QtCore.QPointF(6, 12), f"{tr[1][-1]:.3f}")
                if pl.hover is not None and 0 <= pl.hover < len(pts):
                    p.setPen(QtGui.QPen(QtGui.QColor(160, 90, 0), 2))
                    p.drawEllipse(pts[pl.hover], 6, 6)
        self._legend(p, 10, 16)
        p.setPen(QtGui.QColor(0, 0, 0))
        p.setFont(QtGui.QFont("", 9))
        p.drawText(10, self.height() - 8,
                   f"Smith chart, normalised to Z0 = {pl.owner.sweep_z0:g} Ω   "
                   f"(green = start, red = stop; dashed circles = 2:1 and 3:1 SWR)")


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


class FrequencyDialog(QtWidgets.QDialog):
    """Frequency, with EZNEC's Rescale box."""

    def __init__(self, model: ezfile.Model, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Frequency")
        self.f0 = model.freq_mhz
        form = QtWidgets.QFormLayout(self)
        self.f = QtWidgets.QDoubleSpinBox(); self.f.setDecimals(4)
        self.f.setRange(0.001, 1e5); self.f.setValue(model.freq_mhz); self.f.setSuffix(" MHz")
        self.f.lineEdit().selectAll()
        form.addRow("Frequency:", self.f)
        self.rescale = QtWidgets.QCheckBox("Rescale the antenna to the new frequency")
        form.addRow(self.rescale)
        self.info = QtWidgets.QLabel(); self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#666")
        form.addRow(self.info)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.f.valueChanged.connect(self._update); self.rescale.toggled.connect(self._update)
        self._update()

    def _update(self):
        if not self.rescale.isChecked():
            self.info.setText("Only the analysis frequency changes.")
            return
        k = self.f0 / self.f.value()
        self.info.setText(
            f"Every wire end (about the origin, so heights too), diameters not given "
            f"as a gauge, and physical line lengths × {k:.5f} ({(k - 1) * 100:+.2f} %). "
            "The SWR sweep range moves with the frequency. To keep the antenna's "
            "height, use Edit ▸ Scale Wires with a centre point instead.")

    def values(self) -> tuple[float, bool]:
        return self.f.value(), self.rescale.isChecked()


class ScaleWiresDialog(QtWidgets.QDialog):
    """EZNEC's Scale Wires: factor, wires, axes, centre, diameters (+ lines)."""

    def __init__(self, model: ezfile.Model, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle("Scale Wires")
        u, f = model.units, model.freq_mhz
        un = units.NAMES.get(u, "m")
        form = QtWidgets.QFormLayout(self)
        self.factor = QtWidgets.QLineEdit("1.0")
        form.addRow("Scale factor (or %, e.g. 105%):", self.factor)
        self.wires = QtWidgets.QLineEdit("all")
        form.addRow("Wires (e.g. all, 1-4, 7):", self.wires)
        row = QtWidgets.QHBoxLayout()
        self.ax = [QtWidgets.QCheckBox(a) for a in "XYZ"]
        for c in self.ax:
            c.setChecked(True); row.addWidget(c)
        row.addStretch()
        form.addRow("Axes:", row)
        crow = QtWidgets.QHBoxLayout()
        self.center = [QtWidgets.QLineEdit("0") for _ in range(3)]
        for a, e in zip("XYZ", self.center):
            crow.addWidget(QtWidgets.QLabel(a)); crow.addWidget(e)
        form.addRow(f"Scale centre ({un}):", crow)
        top = QtWidgets.QPushButton("Centre on the antenna's highest point")
        top.clicked.connect(self._centre_top)
        form.addRow(top)
        self.dia = QtWidgets.QCheckBox("Scale wire diameters (not gauge wires)")
        form.addRow(self.dia)
        self.tl = QtWidgets.QCheckBox("Scale transmission line lengths too")
        self.tl.setChecked(bool(model.tlines))
        form.addRow(self.tl)
        note = QtWidgets.QLabel("Scaling only some wires can disconnect them from the "
                                "rest; the status bar reports loose ends afterwards.")
        note.setWordWrap(True); note.setStyleSheet("color:#666")
        form.addRow(note)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _centre_top(self):
        m = self.model
        ws = [w for i, w in enumerate(m.wires, 1) if i != m.virtual_wire]
        zt = max(max(w.end1[2], w.end2[2]) for w in ws)
        pts = [e for w in ws for e in (w.end1, w.end2) if abs(e[2] - zt) < 1e-6]
        cx = (min(p[0] for p in pts) + max(p[0] for p in pts)) / 2
        cy = (min(p[1] for p in pts) + max(p[1] for p in pts)) / 2
        u, f = m.units, m.freq_mhz
        for e, v in zip(self.center, (cx, cy, zt)):
            e.setText(f"{units.m_to_disp(v, u, f):.6g}")

    def params(self):
        t = self.factor.text().strip()
        k = float(t[:-1]) / 100.0 if t.endswith("%") else float(t)
        wires = scale.parse_wire_list(self.wires.text(), len(self.model.wires))
        u, f = self.model.units, self.model.freq_mhz
        c = [units.disp_to_m(float(e.text()), u, f) for e in self.center]
        return k, wires, [a.isChecked() for a in self.ax], c

    def _ok(self):
        try:
            k, *_r = self.params()
            if k <= 0:
                raise ValueError("the scale factor must be positive")
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Scale Wires", str(e)); return
        self.accept()

    def apply(self) -> tuple[int, int]:
        k, wires, axes, c = self.params()
        before = scale.disconnected_ends(self.model)
        n = scale.scale_wires(self.model, k, wires, axes, c, self.dia.isChecked(),
                              self.tl.isChecked())
        return len(n), max(0, scale.disconnected_ends(self.model) - before)


class GroundEditor(QtWidgets.QDialog):
    """Ground type plus the real ground's conductivity and dielectric constant."""

    TYPES = [("Free Space", "F", ""), ("Perfect", "P", ""),
             ("Real, High Accuracy (Sommerfeld)", "R", "H"), ("Real, MININEC", "R", "M")]
    # (name, conductivity S/m, dielectric constant) — the usual EZNEC/ITU table
    SOILS = [
        ("Salt water", 5.0, 81.0),
        ("Fresh water", 0.001, 80.0),
        ("Very good (rich soil, pastoral, low hills)", 0.0303, 20.0),
        ("Average (pastoral, medium hills, forest)", 0.005, 13.0),
        ("Poor (rocky soil, steep hills)", 0.002, 13.0),
        ("Very poor (cities, industrial)", 0.001, 5.0),
        ("Extremely poor (cities, high buildings)", 0.001, 3.0),
    ]

    def __init__(self, model: ezfile.Model, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle("Ground")
        form = QtWidgets.QFormLayout(self)
        self.kind = QtWidgets.QComboBox()
        for name, _g, _a in self.TYPES:
            self.kind.addItem(name)
        cur = {"F": 0, "P": 1}.get(model.ground, 2 if model.ganal in ("H", "F") else 3)
        self.kind.setCurrentIndex(cur)
        form.addRow("Ground type:", self.kind)
        md = model.media[0] if model.media else ezfile.Medium(0.005, 13.0)
        self.soil = QtWidgets.QComboBox()
        for name, _s, _e in self.SOILS:
            self.soil.addItem(name)
        self.soil.addItem("User defined")
        self.sigma = QtWidgets.QLineEdit(f"{md.sigma:g}")
        self.epsr = QtWidgets.QLineEdit(f"{md.epsr:g}")
        self.soil.setCurrentIndex(self._match(md.sigma, md.epsr))
        self.soil.currentIndexChanged.connect(self._pick)
        self.sigma.textEdited.connect(self._typed); self.epsr.textEdited.connect(self._typed)
        form.addRow("Soil:", self.soil)
        form.addRow("Conductivity (S/m):", self.sigma)
        form.addRow("Dielectric constant:", self.epsr)
        note = QtWidgets.QLabel(
            "High Accuracy uses NEC's Sommerfeld-Norton ground (use it for "
            "horizontal antennas and anything elevated). MININEC computes currents "
            "over perfect ground and applies the real ground only to the pattern "
            "— the right choice for verticals whose base touches the ground.")
        note.setWordWrap(True); note.setStyleSheet("color:#666")
        form.addRow(note)
        if len(model.media) > 1:
            warn = QtWidgets.QLabel("This model has a second ground medium; only the "
                                    "first is used in calculations.")
            warn.setWordWrap(True); warn.setStyleSheet("color:#a40")
            form.addRow(warn)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.kind.currentIndexChanged.connect(self._enable); self._enable()

    @classmethod
    def _match(cls, sigma: float, epsr: float) -> int:
        for i, (_n, s, e) in enumerate(cls.SOILS):
            if abs(sigma - s) <= s * 1e-6 and abs(epsr - e) < 1e-6:
                return i
        return len(cls.SOILS)

    def _enable(self):
        real = self.kind.currentIndex() >= 2
        for w in (self.soil, self.sigma, self.epsr):
            w.setEnabled(real)

    def _pick(self, i):
        if i < len(self.SOILS):
            _n, s, e = self.SOILS[i]
            self.sigma.setText(f"{s:g}"); self.epsr.setText(f"{e:g}")

    def _typed(self, _text):
        try:
            i = self._match(float(self.sigma.text()), float(self.epsr.text()))
        except ValueError:
            i = len(self.SOILS)
        self.soil.blockSignals(True); self.soil.setCurrentIndex(i); self.soil.blockSignals(False)

    def values(self) -> tuple[float, float]:
        return float(self.sigma.text()), float(self.epsr.text())

    def _ok(self):
        if self.kind.currentIndex() >= 2:
            try:
                s, e = self.values()
                if s <= 0 or e < 1:
                    raise ValueError
            except ValueError:
                QtWidgets.QMessageBox.warning(
                    self, "Ground", "Conductivity must be > 0 S/m and the dielectric "
                    "constant at least 1.")
                return
        self.accept()

    def apply(self):
        _n, g, a = self.TYPES[self.kind.currentIndex()]
        m = self.model
        m.ground = g
        if g == "R":
            m.ganal = a
            s, e = self.values()
            if m.media:
                m.media[0].sigma, m.media[0].epsr = s, e
            else:
                m.media = [ezfile.Medium(s, e)]

    @classmethod
    def describe(cls, m: ezfile.Model) -> str:
        if m.ground == "F":
            return "Free Space"
        if m.ground == "P":
            return "Perfect"
        kind = "Sommerfeld" if m.ganal in ("H", "F") else "MININEC"
        if not m.media:
            return f"Real/{kind}"
        md = m.media[0]
        i = cls._match(md.sigma, md.epsr)
        soil = cls.SOILS[i][0].split(" (")[0] if i < len(cls.SOILS) else "user"
        return f"Real/{kind}, {soil}: {md.sigma:g} S/m, εr {md.epsr:g}"


class _ShapeDialog(QtWidgets.QDialog):
    """Common part of the Create dialogs: wire size, segmentation, replace/append."""

    def _common(self, form: QtWidgets.QFormLayout, model: ezfile.Model):
        u, f = model.units, model.freq_mhz
        self.wire = QtWidgets.QLineEdit("#12")
        form.addRow(f"Wire (#AWG or dia {units.DIA_NAMES.get(u, 'mm')}):", self.wire)
        self.fmax = QtWidgets.QDoubleSpinBox(); self.fmax.setRange(0.001, 1e5)
        self.fmax.setDecimals(4); self.fmax.setValue(f); self.fmax.setSuffix(" MHz")
        form.addRow("Highest frequency of use:", self.fmax)
        self.per_wl = QtWidgets.QSpinBox(); self.per_wl.setRange(10, 400); self.per_wl.setValue(40)
        form.addRow("Segments per wavelength:", self.per_wl)
        self.replace = QtWidgets.QCheckBox("Replace the model's wires (clears sources, "
                                           "loads and networks)")
        self.replace.setChecked(True)
        form.addRow(self.replace)

    def _wire_size(self) -> tuple[int, float]:
        from .necdeck import awg_diameter_m
        t = self.wire.text().strip()
        if t.startswith("#"):
            g = int(t[1:])
            return g, awg_diameter_m(g)
        return -1, units.dia_disp_to_m(float(t), self.model.units, self.model.freq_mhz)

    def _install(self, wires: list, feed_wire: int | None):
        """Put the new wires in the model (feed_wire = 1-based within `wires`)."""
        m = self.model
        if self.replace.isChecked():
            m.wires = list(wires)
            m.sources, m.loads, m.tlines = [], [], []
            m.transformers, m.lnets = [], []
            m.virtual_wire, m.vseg_segments, m.n_virtual = None, [], 0
            m.insulation = []
            base = 0
        else:
            base = len(m.wires)
            m.wires.extend(wires)
        if feed_wire is not None:
            m.sources.append(ezfile.Source(base + feed_wire, 50.0, 1.0, 0.0))


class LoopDialog(_ShapeDialog):
    """Create ▸ Loop: square / rectangle / triangle / regular polygon."""

    SHAPES = ["Square", "Rectangle", "Triangle (delta)", "Regular polygon"]
    PLANES = [("Horizontal", "H"), ("Vertical, in the X–Z plane", "V"),
              ("Vertical, in the Y–Z plane", "VY")]

    def __init__(self, model: ezfile.Model, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle("Create Loop")
        u, f = model.units, model.freq_mhz
        un = units.NAMES.get(u, "m")
        form = QtWidgets.QFormLayout(self)
        self.shape = QtWidgets.QComboBox(); self.shape.addItems(self.SHAPES)
        form.addRow("Shape:", self.shape)
        self.nsides = QtWidgets.QSpinBox(); self.nsides.setRange(3, 64); self.nsides.setValue(8)
        form.addRow("Sides (polygon):", self.nsides)
        lam = units.m_to_disp(units.C_M_MHZ / f, u, f)
        self.perim = QtWidgets.QLineEdit(f"{lam:.4g}")
        form.addRow(f"Perimeter ({un}):", self.perim)
        self.width = QtWidgets.QLineEdit(f"{lam * 0.3:.4g}")
        self.depth = QtWidgets.QLineEdit(f"{lam * 0.2:.4g}")
        form.addRow(f"Rectangle width ({un}):", self.width)
        form.addRow(f"Rectangle depth/height ({un}):", self.depth)
        self.plane = QtWidgets.QComboBox()
        for name, _c in self.PLANES:
            self.plane.addItem(name)
        form.addRow("Orientation:", self.plane)
        self.height = QtWidgets.QLineEdit(f"{units.m_to_disp(10.0, u, f):.4g}")
        form.addRow(f"Height of lowest wire ({un}):", self.height)
        self.feed = QtWidgets.QSpinBox(); self.feed.setRange(0, 64); self.feed.setValue(1)
        self.feed.setSpecialValueText("no source")
        form.addRow("Feed at middle of side:", self.feed)
        self._common(form, model)
        self.info = QtWidgets.QLabel(); self.info.setStyleSheet("color:#666")
        form.addRow(self.info)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        form.addRow(bb)
        for w in (self.shape, self.plane):
            w.currentIndexChanged.connect(self._update)
        for w in (self.perim, self.width, self.depth, self.height, self.wire):
            w.textChanged.connect(self._update)
        self.nsides.valueChanged.connect(self._update)
        self.fmax.valueChanged.connect(self._update)
        self.per_wl.valueChanged.connect(self._update)
        self._update()

    def points(self) -> list:
        u, f = self.model.units, self.model.freq_mhz
        d = lambda le: units.disp_to_m(float(le.text()), u, f)
        plane = self.PLANES[self.plane.currentIndex()][1]
        h = d(self.height)
        k = self.shape.currentIndex()
        if k == 1:
            return shapes.rectangle_points(d(self.width), d(self.depth), plane, h)
        n = {0: 4, 2: 3}.get(k, self.nsides.value())
        return shapes.polygon_points(n, d(self.perim), plane, h)

    def wires(self) -> list:
        g, dia = self._wire_size()
        feed = self.feed.value()
        return shapes.path(self.points(), self.fmax.value(), gauge=g, diameter_m=dia,
                           per_wl=self.per_wl.value(), closed=True,
                           odd=[feed - 1] if feed else [])

    def _update(self):
        k = self.shape.currentIndex()
        self.nsides.setEnabled(k == 3)
        self.perim.setEnabled(k != 1)
        self.width.setEnabled(k == 1); self.depth.setEnabled(k == 1)
        try:
            ws = self.wires()
        except (ValueError, ZeroDivisionError):
            self.info.setText("Enter numbers in every enabled field."); return
        self.feed.setMaximum(len(ws))
        u, f = self.model.units, self.model.freq_mhz
        per = sum(math.dist(w.end1, w.end2) for w in ws)
        self.info.setText(
            f"{len(ws)} wires, {sum(w.segments for w in ws)} segments, perimeter "
            f"{units.m_to_disp(per, u, f):.4g} {units.NAMES.get(u, 'm')} "
            f"= {per / (units.C_M_MHZ / f):.3f} λ at {f:g} MHz")

    def _ok(self):
        try:
            self.wires()
        except (ValueError, ZeroDivisionError) as e:
            QtWidgets.QMessageBox.warning(self, "Create Loop", str(e) or "Check the numbers.")
            return
        self.accept()

    def apply(self):
        self._install(self.wires(), self.feed.value() or None)


class WirePathDialog(_ShapeDialog):
    """Create ▸ Wire Path: a list of points becomes connected wires."""

    def __init__(self, model: ezfile.Model, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle("Create Wire Path")
        self.resize(460, 520)
        un = units.NAMES.get(model.units, "m")
        form = QtWidgets.QFormLayout(self)
        lbl = QtWidgets.QLabel(
            f"One point per line: X Y Z in {un} (spaces or commas; # starts a "
            "comment). Each consecutive pair becomes a wire; shared points connect.")
        lbl.setWordWrap(True)
        form.addRow(lbl)
        self.text = QtWidgets.QPlainTextEdit()
        self.text.setPlaceholderText("0 0 10\n10 0 10\n10 10 10")
        form.addRow(self.text)
        self.closed = QtWidgets.QCheckBox("Close the path (last point back to the first)")
        form.addRow(self.closed)
        self.feed = QtWidgets.QSpinBox(); self.feed.setRange(0, 999); self.feed.setValue(0)
        self.feed.setSpecialValueText("no source")
        form.addRow("Source at middle of wire:", self.feed)
        self._common(form, model)
        self.info = QtWidgets.QLabel(); self.info.setStyleSheet("color:#666")
        form.addRow(self.info)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.text.textChanged.connect(self._update)
        self.closed.toggled.connect(self._update)

    def wires(self) -> list:
        u, f = self.model.units, self.model.freq_mhz
        pts = [tuple(units.disp_to_m(c, u, f) for c in p)
               for p in shapes.parse_points(self.text.toPlainText())]
        g, dia = self._wire_size()
        feed = self.feed.value()
        return shapes.path(pts, self.fmax.value(), gauge=g, diameter_m=dia,
                           per_wl=self.per_wl.value(), closed=self.closed.isChecked(),
                           odd=[feed - 1] if feed else [])

    def _update(self):
        try:
            ws = self.wires()
        except ValueError as e:
            self.info.setText(str(e)); return
        self.info.setText(f"{len(ws)} wires, {sum(w.segments for w in ws)} segments")

    def _ok(self):
        try:
            ws = self.wires()
            if self.feed.value() > len(ws):
                raise ValueError(f"there are only {len(ws)} wires to feed")
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Create Wire Path", str(e)); return
        self.accept()

    def apply(self):
        self._install(self.wires(), self.feed.value() or None)


class BandSummary(QtWidgets.QWidget):
    """Multi-band summary: pick bands (and the frequency inside each), run,
    and get Z, SWR, peak gain, takeoff angle and low-angle gain side by side.
    The selection, frequencies and reference Z0 are remembered."""

    COLS = ["Band", "MHz", "R (Ω)", "X (Ω)", "SWR", "Best SWR in band", "Peak dBi",
            "Takeoff °", "Azimuth °", "dBi @ low angle"]

    def __init__(self, owner: "ControlCenter"):
        super().__init__()
        self.owner = owner
        self.setWindowTitle(f"Band Summary — {owner.model.title}")
        self.resize(940, 560)
        st = QtCore.QSettings("wiresmith", "wiresmith")
        chosen = st.value("bands/selected")
        if isinstance(chosen, str):
            chosen = [chosen]
        chosen = set(chosen or ["80 m", "40 m", "20 m"])
        lay = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        grid = QtWidgets.QGridLayout()
        self.checks, self.freqs = {}, {}
        for i, (name, lo, hi, fdef) in enumerate(engine.HAM_BANDS):
            cb = QtWidgets.QCheckBox(name); cb.setChecked(name in chosen)
            sp = QtWidgets.QDoubleSpinBox(); sp.setDecimals(4); sp.setRange(lo, hi)
            sp.setSingleStep(0.01); sp.setSuffix(" MHz")
            try:
                sp.setValue(float(st.value(f"bands/freq/{name}", fdef)))
            except (TypeError, ValueError):
                sp.setValue(fdef)
            r, c = i % 6, (i // 6) * 2
            grid.addWidget(cb, r, c); grid.addWidget(sp, r, c + 1)
            self.checks[name], self.freqs[name] = cb, sp
        top.addLayout(grid)
        form = QtWidgets.QFormLayout()
        self.z0 = QtWidgets.QDoubleSpinBox(); self.z0.setRange(1, 5000); self.z0.setDecimals(1)
        self.z0.setValue(float(st.value("bands/z0", owner.sweep_z0 or 50.0)))
        self.z0.setSuffix(" Ω")
        form.addRow("SWR reference Z0:", self.z0)
        self.low = QtWidgets.QDoubleSpinBox(); self.low.setRange(1, 89); self.low.setDecimals(0)
        self.low.setValue(float(st.value("bands/low", 15.0))); self.low.setSuffix(" °")
        form.addRow("Low angle:", self.low)
        self.edges = QtWidgets.QCheckBox("Also sweep each band edge to edge")
        self.edges.setChecked(str(st.value("bands/edges", "true")).lower() == "true")
        form.addRow(self.edges)
        btns = QtWidgets.QHBoxLayout()
        self.btn_run = QtWidgets.QPushButton("Run"); self.btn_run.clicked.connect(self.run)
        self.btn_copy = QtWidgets.QPushButton("Copy table"); self.btn_copy.clicked.connect(self.copy)
        btns.addWidget(self.btn_run); btns.addWidget(self.btn_copy)
        form.addRow(btns)
        top.addLayout(form)
        lay.addLayout(top)
        self.t = QtWidgets.QTableWidget(0, len(self.COLS))
        self.t.setHorizontalHeaderLabels(self.COLS)
        self.t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.t.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        lay.addWidget(self.t, 1)
        self.note = QtWidgets.QLabel(
            "Takeoff = elevation of the strongest lobe (1° steps); azimuth in NEC "
            "convention (0° = +X, counter-clockwise), 5° steps. Best SWR is the "
            "lowest of 11 points across the band.")
        self.note.setWordWrap(True); self.note.setStyleSheet("color:#666")
        lay.addWidget(self.note)
        self.rows: list = []

    def selected(self) -> list[tuple[str, float]]:
        return [(n, self.freqs[n].value()) for n, *_r in engine.HAM_BANDS
                if self.checks[n].isChecked()]

    def _save(self):
        st = QtCore.QSettings("wiresmith", "wiresmith")
        st.setValue("bands/selected", [n for n, _f in self.selected()])
        for n, sp in self.freqs.items():
            st.setValue(f"bands/freq/{n}", sp.value())
        st.setValue("bands/z0", self.z0.value())
        st.setValue("bands/low", self.low.value())
        st.setValue("bands/edges", "true" if self.edges.isChecked() else "false")

    def run(self):
        bands = self.selected()
        if not bands or not self.owner._precheck():
            return
        self._save()
        edges = ({n: (lo, hi) for n, lo, hi, _f in engine.HAM_BANDS}
                 if self.edges.isChecked() else None)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self.rows = engine.band_summary(self.owner.model, bands, self.z0.value(),
                                            self.low.value(), edges)
        except engine.EngineError as e:
            QtWidgets.QMessageBox.critical(self, "Model rejected by the engine",
                                           f"NEC could not run this model:\n\n{e}"); return
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Band summary failed", str(e)); return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._fill()

    @staticmethod
    def _cells(r) -> list[str]:
        sw = "—" if not math.isfinite(r.swr) or r.swr > 999 else f"{r.swr:.2f}"
        best = ("" if r.min_swr is None else
                ("> 999" if r.min_swr > 999 else f"{r.min_swr:.2f} @ {r.min_swr_mhz:.4f}"))
        return [r.name, f"{r.freq_mhz:.4f}", f"{r.impedance.real:.1f}",
                f"{r.impedance.imag:+.1f}", sw, best, f"{r.peak_dbi:.2f}",
                f"{r.takeoff_deg:.0f}", f"{r.peak_azimuth:.0f}",
                f"{r.gain_at_low:.2f} @ {r.low_angle:.0f}°"]

    def _fill(self):
        self.t.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            for c, v in enumerate(self._cells(r)):
                it = QtWidgets.QTableWidgetItem(v)
                if c:
                    it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
                self.t.setItem(i, c, it)

    def text(self) -> str:
        lines = ["\t".join(self.COLS)]
        lines += ["\t".join(self._cells(r)) for r in self.rows]
        return "\n".join(lines) + "\n"

    def copy(self):
        QtWidgets.QApplication.clipboard().setText(self.text())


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
        em.addAction("Scale Wires…", self.scale_wires)
        em.addAction("Ground…", self.edit_ground)
        em.addAction("Antenna Height…", self.edit_height)
        em.addAction("Wire Loss…", self.edit_wireloss)
        em.addAction("Units…", self.edit_units)
        em.addSeparator()
        em.addAction("Segmentation Check…", self.seg_check)
        em.addAction("Taper Segments at Ports", self.taper_ports)
        em.addSeparator()
        em.addAction("SWR Sweep Setup…", self.sweep_dialog)
        cm = mb.addMenu("&Create")
        cm.addAction("Loop…", self.create_loop)
        cm.addAction("Wire Path…", self.create_path)

        central = QtWidgets.QWidget(); self.setCentralWidget(central)
        h = QtWidgets.QHBoxLayout(central)

        side = QtWidgets.QVBoxLayout()
        for label, slot in [("Open", self.open_dialog), ("Save", self.save),
                            (None, None), ("Src Dat", self.src_dat), ("FF Plot", self.ff_plot),
                            ("SWR", self.swr_plot), ("Bands", self.band_summary),
                            ("FF 3D", self.ff_plot3d),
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
        gnd = GroundEditor.describe(m)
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

    def _freq_span(self) -> tuple[float, float]:
        m = self.model
        fs = [m.freq_mhz] + [f for f in (m.swr_start, m.swr_stop, self.sweep_start,
                                         self.sweep_stop) if f]
        return min(fs), max(fs)

    def seg_check(self):
        lo, hi = self._freq_span()
        issues = segcheck.check(self.model, lo, hi)
        d = QtWidgets.QDialog(self); d.setWindowTitle("Segmentation Check"); d.resize(720, 360)
        lay = QtWidgets.QVBoxLayout(d)
        lay.addWidget(QtWidgets.QLabel(f"Checked from {lo:g} to {hi:g} MHz "
                                       "(model frequency and the SWR sweep range)."))
        t = QtWidgets.QPlainTextEdit(); t.setReadOnly(True)
        t.setPlainText("\n\n".join(str(i) for i in issues) if issues
                       else "No segmentation problems found.")
        lay.addWidget(t, 1)
        row = QtWidgets.QHBoxLayout()
        if any("Taper" in i.text for i in issues):
            b = QtWidgets.QPushButton("Taper Segments at Ports")
            b.clicked.connect(lambda: (d.accept(), self.taper_ports()))
            row.addWidget(b)
        row.addStretch()
        c = QtWidgets.QPushButton("Close"); c.clicked.connect(d.accept); row.addWidget(c)
        lay.addLayout(row)
        d.show(); self._plots.append(d)

    def taper_ports(self):
        n_before = len(self.model.wires)
        n = segcheck.taper_ports(self.model)
        if not n:
            self.status.showMessage("Nothing to taper: every port's neighbours "
                                    "already match its segment length.", 6000)
            return
        self._mark_dirty()
        self.status.showMessage(f"Tapered {n} wire end(s): {n_before} → "
                                f"{len(self.model.wires)} wires. Sources, loads and "
                                f"networks were renumbered to match.", 8000)

    def create_loop(self):
        d = LoopDialog(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._mark_dirty()

    def create_path(self):
        d = WirePathDialog(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            d.apply(); self._mark_dirty()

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
        d = FrequencyDialog(self.model, self)
        if d.exec() != QtWidgets.QDialog.Accepted:
            return
        f_new, rescale = d.values()
        if rescale and f_new != self.model.freq_mhz:
            k = scale.rescale_to(self.model, f_new)
            self.status.showMessage(f"Rescaled the antenna by {k:.5f} "
                                    f"({(k - 1) * 100:+.2f} %) for {f_new:g} MHz", 8000)
        else:
            self.model.freq_mhz = f_new
        self._mark_dirty()

    def scale_wires(self):
        d = ScaleWiresDialog(self.model, self)
        if d.exec() == QtWidgets.QDialog.Accepted:
            n, gaps = d.apply()
            self._mark_dirty()
            msg = f"Scaled {n} wire(s)."
            if gaps:
                msg += f" {gaps} wire end(s) now touch nothing — check connections."
            self.status.showMessage(msg, 8000)

    def edit_ground(self):
        dlg = GroundEditor(self.model, self)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        was_free = self.model.ground == "F"
        dlg.apply()
        self._mark_dirty()
        # free space -> over ground: an antenna at Z<=0 needs a height now
        if self.model.ground != "F" and was_free and self.model.antenna_min_z() <= 0:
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
        zs = [z for _f, z, _s in sweep]
        return xs, ys, f"run {self._sweep_run}", zs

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

    def band_summary(self):
        w = BandSummary(self)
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
