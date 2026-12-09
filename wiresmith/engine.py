"""Run an ezfile.Model through the ezcalc engine and return structured results.

The clean library boundary between the model/file layer and the compute engine:
build a NEC deck (necdeck), run ezcalc, parse the outputs (necout), and convert
back to EZNEC's RMS convention where magnitudes are reported. This is also the
interface the GUI and any future AI-automation layer call.
"""

from __future__ import annotations

import math
import pathlib
import subprocess
import tempfile
from dataclasses import dataclass, field

from . import necdeck, necout
from .convention import peak_to_rms
from .ezfile import Model

_ENGINE = pathlib.Path(__file__).resolve().parents[1] / "engine/build/ezcalc"


def engine_path() -> pathlib.Path:
    return _ENGINE


@dataclass
class FarField:
    """A far-field cut: angles in degrees, gains in dBi.

    `plot_angle` is what a polar display should use: azimuth for an azimuth
    cut; for an elevation cut it is the zenith angle on the near side and
    360-theta on the far side, so 0 = straight up and 90 = horizon.
    """
    theta: list[float]
    phi: list[float]
    total_db: list[float]
    horiz_db: list[float]
    vert_db: list[float]
    plot_angle: list[float] = field(default_factory=list)
    cut: str = "azimuth"
    at_angle: float = 0.0

    @property
    def peak_dbi(self) -> float:
        return max(self.total_db)

    def front_to_back(self) -> float:
        v = self.total_db
        i = max(range(len(v)), key=lambda k: v[k])
        return v[i] - v[(i + len(v) // 2) % len(v)]


@dataclass
class Result:
    impedance: complex | None = None       # ohms, first source
    impedances: list[complex] = field(default_factory=list)  # per source
    swr50: float | None = None
    far_field: FarField | None = None
    currents: list[tuple[int, int, complex]] = field(default_factory=list)  # seg,tag,I (RMS)
    deck: str = ""
    raw_output: str = ""


def swr(z: complex, z0: float = 50.0) -> float:
    if z.real <= 0:
        return float("inf")
    rho = abs((z - z0) / (z + z0))
    return (1 + rho) / (1 - rho) if rho < 1 else float("inf")


def source_impedances(model: Model, text: str) -> list[complex]:
    """Feedpoint impedance of each model source, in model order.

    necdeck emits one EX card per source, in order, so NEC's ANTENNA INPUT
    PARAMETERS rows map 1:1 onto model.sources. Voltage sources report the
    feedpoint directly. Current sources are driven through EZNEC's gyrator
    (NT with Y12 = j1) on a distant host wire, so NEC reports the *host port*
    impedance; an ideal gyrator inverts, giving Z_feedpoint = 1 / Z_host
    (verified exactly against the equivalent voltage-source model).
    """
    blocks = necout.parse_source_data(text)
    if not blocks:
        raise ValueError("no ANTENNA INPUT PARAMETERS block found in output")
    rows = blocks[0]
    out: list[complex] = []
    for i, s in enumerate(model.sources):
        if i >= len(rows):
            break
        z = rows[i].impedance
        if s.stype == "I":
            z = 1.0 / z if z != 0 else complex(float("inf"), 0.0)
        out.append(z)
    return out


class EngineError(RuntimeError):
    """The engine ran but rejected the model; `message` is the NEC diagnostic."""


def _nec_error(text: str, stderr: str) -> str:
    for line in text.splitlines():
        u = line.upper()
        if any(k in u for k in ("DATA ERROR", "DATA FAULT", "RUN ABORTED",
                                "ERROR --", "CANNOT", "IMPOSSIBLE")):
            return line.strip()
    return (stderr.strip() or "no output")[:300]


def _run_deck(deck: str, timeout: int = 300) -> str:
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d)
        (p / "m.nec").write_text(deck)
        r = subprocess.run([str(_ENGINE), "-i", str(p / "m.nec"), "-o", "m.out"],
                           cwd=d, capture_output=True, text=True, timeout=timeout)
        out = (p / "m.out")
        text = out.read_text() if out.exists() else ""
        if not text or ("ANTENNA INPUT PARAMETERS" not in text and "CURRENTS" not in text):
            raise EngineError(_nec_error(text, r.stderr))
        return text


DEFAULT_ELEV_DEG = 20.0   # used when a ground model stores no plot elevation


def azimuth_elevation(model: Model) -> float:
    """Elevation angle to use for an azimuth cut. Over real ground an azimuth
    cut at 0 deg elevation has no sky wave at all (EZNEC warns about this), so
    fall back to the model's stored plot angle or a sensible low HF angle."""
    if model.ground == "F":
        return model.pangle if model.pangle else 0.0
    return model.pangle if model.pangle and model.pangle > 0 else DEFAULT_ELEV_DEG


def _rp_azimuth(elev_deg: float) -> str:
    theta = max(0.001, 90.0 - elev_deg)
    return f"RP 0 1 361 1000 {theta:.3f} 0 0 1"


def _rp_elevation(phi_deg: float) -> str:
    """Two half-planes (phi and phi+180), theta 0..90, to make a full cut."""
    return f"RP 0 91 2 1000 0 {phi_deg:.3f} 1 180"


def geometry_warnings(model: Model) -> list[str]:
    """Human-readable modelling problems to flag before a heavy calculation."""
    warns: list[str] = []
    if model.ground in ("R", "P"):
        zmin = min((min(w.end1[2], w.end2[2]) for w in model.wires), default=0.0)
        on_ground = [i + 1 for i, w in enumerate(model.wires)
                     if min(w.end1[2], w.end2[2]) < 1e-6 and max(w.end1[2], w.end2[2]) < 1e-6]
        if zmin < -1e-9:
            warns.append(f"Some wires are below ground (Z < 0). NEC-2 can't model "
                         f"buried wires; raise the antenna above ground (Z > 0).")
        elif on_ground and model.ground == "R":
            warns.append(f"Wire {on_ground[0]} lies flat in the ground plane (Z = 0). "
                         f"A horizontal wire can't sit exactly on the ground — raise it "
                         f"above ground (Z > 0) for real-ground analysis.")
    return warns


def calculate(model: Model, want_currents: bool = True,
              cut: str = "azimuth", at_angle: float | None = None) -> Result:
    """Single-frequency impedance + far-field (+ currents).

    cut="azimuth"   : full azimuth circle at elevation `at_angle` (default:
                      the model's plot angle, or 20 deg over real ground).
    cut="elevation" : full vertical plane through azimuth `at_angle`.
    """
    if cut == "elevation":
        ang = 0.0 if at_angle is None else at_angle
        rp = _rp_elevation(ang)
    else:
        ang = azimuth_elevation(model) if at_angle is None else at_angle
        rp = _rp_azimuth(ang)
    deck = necdeck.generate(model, rp_card=rp)
    text = _run_deck(deck)
    res = Result(deck=deck, raw_output=text)
    try:
        zs = source_impedances(model, text)
        if zs:
            res.impedances = zs
            res.impedance = zs[0]
            res.swr50 = swr(res.impedance)
    except ValueError:
        pass
    cuts = necout.parse_far_field(text)
    if cuts:
        c = cuts[0]
        ff = FarField(
            [p.theta for p in c], [p.phi for p in c],
            [p.total_db for p in c], [p.horiz_db for p in c], [p.vert_db for p in c],
            cut=cut, at_angle=ang)
        if cut == "elevation":
            base = ff.phi[0] if ff.phi else 0.0
            ff.plot_angle = [t if abs(((p - base) % 360)) < 90 else (360.0 - t) % 360.0
                             for t, p in zip(ff.theta, ff.phi)]
            order = sorted(range(len(ff.plot_angle)), key=lambda i: ff.plot_angle[i])
            for name in ("theta", "phi", "total_db", "horiz_db", "vert_db", "plot_angle"):
                seq = getattr(ff, name)
                setattr(ff, name, [seq[i] for i in order])
        else:
            ff.plot_angle = list(ff.phi)
        res.far_field = ff
    if want_currents:
        res.currents = [(sc.seg, sc.tag, complex(peak_to_rms(sc.current.real),
                                                 peak_to_rms(sc.current.imag)))
                        for sc in necout.parse_currents(text)]
    return res


@dataclass
class Pattern3D:
    """Full 3D far-field: gain over a theta x phi grid (degrees, dBi)."""
    thetas: list[float]                 # zenith angles
    phis: list[float]                   # azimuths
    gain: list[list[float]]             # [i_theta][i_phi] total dBi
    peak_dbi: float = 0.0
    peak_azimuth: float = 0.0
    peak_elevation: float = 0.0         # 90 - theta of the maximum

    def elevation_cut_at_peak(self) -> tuple[list[float], list[float]]:
        """(elevations, gains) through the peak azimuth."""
        j = min(range(len(self.phis)), key=lambda k: abs(self.phis[k] - self.peak_azimuth))
        return ([90.0 - t for t in self.thetas], [row[j] for row in self.gain])


def pattern_3d(model: Model, step_deg: float = 5.0) -> Pattern3D:
    """Compute the full 3D pattern: hemisphere over ground, sphere in free space."""
    th_max = 180.0 if model.ground == "F" else 90.0
    nth = int(round(th_max / step_deg)) + 1
    nph = int(round(360.0 / step_deg)) + 1
    rp = f"RP 0 {nth} {nph} 1000 0 0 {step_deg:g} {step_deg:g}"
    deck = necdeck.generate(model, rp_card=rp)
    text = _run_deck(deck)
    pts = necout.parse_far_field(text)
    if not pts:
        raise RuntimeError("engine returned no far-field data")
    rows = pts[0]
    thetas = sorted({round(p.theta, 4) for p in rows})
    phis = sorted({round(p.phi, 4) for p in rows})
    idx = {(round(p.theta, 4), round(p.phi, 4)): p.total_db for p in rows}
    gain = [[idx.get((t, ph), -999.99) for ph in phis] for t in thetas]
    p3 = Pattern3D(thetas, phis, gain)
    best = (-1e9, 0, 0)
    for i, t in enumerate(thetas):
        for j, ph in enumerate(phis):
            if gain[i][j] > best[0]:
                best = (gain[i][j], i, j)
    p3.peak_dbi = best[0]
    p3.peak_azimuth = phis[best[2]]
    p3.peak_elevation = 90.0 - thetas[best[1]]
    return p3


def impedance_at(model: Model, freq_mhz: float) -> complex:
    """Feedpoint impedance of source 1 at an arbitrary frequency.

    Frequency-dependent insertion objects (loads, lines, networks) are
    re-evaluated at freq_mhz by regenerating the deck at that frequency.
    """
    import copy
    m = copy.deepcopy(model)
    m.freq_mhz = freq_mhz
    deck = necdeck.generate(m, rp_card="XQ")
    zs = source_impedances(m, _run_deck(deck))
    if not zs:
        raise ValueError("no source impedance returned")
    return zs[0]


def swr_sweep(model: Model, f_start: float, f_stop: float, steps: int,
              z0: float = 50.0) -> list[tuple[float, complex, float]]:
    """(freq, Z, SWR) across a frequency range."""
    out = []
    for i in range(steps):
        f = f_start + (f_stop - f_start) * i / max(1, steps - 1)
        z = impedance_at(model, f)
        out.append((f, z, swr(z, z0)))
    return out


# --------------------------------------------------------------------------- #
#  Multi-band summary
# --------------------------------------------------------------------------- #
# (name, low, high, default analysis MHz) — US amateur bands
HAM_BANDS = [
    ("160 m", 1.8, 2.0, 1.85), ("80 m", 3.5, 3.8, 3.6), ("75 m", 3.8, 4.0, 3.9),
    ("60 m", 5.3305, 5.4065, 5.3685), ("40 m", 7.0, 7.3, 7.15),
    ("30 m", 10.1, 10.15, 10.125), ("20 m", 14.0, 14.35, 14.175),
    ("17 m", 18.068, 18.168, 18.118), ("15 m", 21.0, 21.45, 21.225),
    ("12 m", 24.89, 24.99, 24.94), ("10 m", 28.0, 29.7, 28.5),
    ("6 m", 50.0, 54.0, 50.125),
]


@dataclass
class BandRow:
    name: str
    freq_mhz: float
    impedance: complex
    swr: float
    peak_dbi: float
    peak_azimuth: float          # degrees, NEC phi (0 = +X, CCW)
    takeoff_deg: float           # elevation of the maximum (90 = zenith)
    gain_at_low: float           # dBi at `low_angle` in the peak's azimuth
    low_angle: float
    min_swr: float | None = None         # over the band edges' sweep, if asked
    min_swr_mhz: float | None = None


def band_summary(model: Model, bands: list[tuple[str, float]], z0: float = 50.0,
                 low_angle: float = 15.0, edges: dict | None = None,
                 edge_steps: int = 11) -> list[BandRow]:
    """Per band: feed Z and SWR (re `z0`), peak gain, its azimuth and takeoff
    angle, and the gain at `low_angle` elevation toward the peak's azimuth.

    One engine run per band: a hemisphere (sphere in free space) at 1 deg in
    elevation and 5 deg in azimuth. `edges` maps band name -> (lo, hi) MHz to
    also report the minimum SWR across that range (`edge_steps` points)."""
    import copy
    rows = []
    free = model.ground == "F"
    th_max = 180.0 if free else 90.0
    nth = int(th_max) + 1
    for name, f in bands:
        m = copy.deepcopy(model)
        m.freq_mhz = f
        rp = f"RP 0 {nth} 73 1000 0 0 1 5"
        text = _run_deck(necdeck.generate(m, rp_card=rp))
        zs = source_impedances(m, text)
        z = zs[0] if zs else complex("nan")
        pts = necout.parse_far_field(text)
        if not pts:
            raise RuntimeError(f"engine returned no far-field data at {f} MHz")
        best = max(pts[0], key=lambda p: p.total_db)
        az = best.phi % 360.0
        want_th = 90.0 - low_angle
        low = [p.total_db for p in pts[0]
               if abs(p.theta - want_th) < 0.01 and abs(((p.phi - best.phi) + 180) % 360 - 180) < 0.01]
        row = BandRow(name, f, z, swr(z, z0), best.total_db, az, 90.0 - best.theta,
                      low[0] if low else float("nan"), low_angle)
        if edges and name in edges:
            lo, hi = edges[name]
            sw = swr_sweep(model, lo, hi, edge_steps, z0)
            fbest, _z, sbest = min(sw, key=lambda t: t[2])
            row.min_swr, row.min_swr_mhz = sbest, fbest
        rows.append(row)
    return rows
