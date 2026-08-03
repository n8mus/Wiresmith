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
    """A far-field cut: angles in degrees, gains in dBi."""
    theta: list[float]
    phi: list[float]
    total_db: list[float]
    horiz_db: list[float]
    vert_db: list[float]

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


def _run_deck(deck: str, timeout: int = 300) -> str:
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d)
        (p / "m.nec").write_text(deck)
        r = subprocess.run([str(_ENGINE), "-i", str(p / "m.nec"), "-o", "m.out"],
                           cwd=d, capture_output=True, text=True, timeout=timeout)
        out = (p / "m.out")
        text = out.read_text() if out.exists() else ""
        if not text or "ANTENNA INPUT PARAMETERS" not in text and "CURRENTS" not in text:
            raise RuntimeError(f"engine produced no results:\n{r.stderr[:400] or r.stdout[:400]}")
        return text


def _rp_card(model: Model) -> str:
    """Choose a pattern cut: azimuth over ground/free space, at the model's plot angle."""
    if model.ground == "F":
        # elevation cut in the principal plane for free-space single elements,
        # azimuth otherwise; default to a full azimuth cut at theta=90
        return "RP 0 1 361 1000 90 0 0 1"
    # over ground: azimuth cut at the elevation (take-off) angle
    theta = max(1.0, 90.0 - model.pangle)
    return f"RP 0 1 361 1000 {theta:.3f} 0 0 1"


def calculate(model: Model, want_currents: bool = True) -> Result:
    """Run a single-frequency far-field + impedance (+ currents) calculation."""
    deck = necdeck.generate(model, rp_card=_rp_card(model))
    text = _run_deck(deck)
    res = Result(deck=deck, raw_output=text)
    try:
        res.impedance = necout.input_impedance(text)
        res.swr50 = swr(res.impedance)
    except ValueError:
        pass
    cuts = necout.parse_far_field(text)
    if cuts:
        c = cuts[0]
        res.far_field = FarField(
            [p.theta for p in c], [p.phi for p in c],
            [p.total_db for p in c], [p.horiz_db for p in c], [p.vert_db for p in c])
    if want_currents:
        res.currents = [(sc.seg, sc.tag, complex(peak_to_rms(sc.current.real),
                                                 peak_to_rms(sc.current.imag)))
                        for sc in necout.parse_currents(text)]
    return res


def impedance_at(model: Model, freq_mhz: float) -> complex:
    """Feedpoint impedance at an arbitrary frequency (geometry unchanged)."""
    deck = necdeck.generate(model, rp_card="XQ")
    deck = deck.replace(f"FR 0 1 0 0 {model.freq_mhz:.6f} 0",
                        f"FR 0 1 0 0 {freq_mhz:.6f} 0")
    return necout.input_impedance(_run_deck(deck))


def swr_sweep(model: Model, f_start: float, f_stop: float, steps: int,
              z0: float = 50.0) -> list[tuple[float, complex, float]]:
    """(freq, Z, SWR) across a frequency range."""
    out = []
    for i in range(steps):
        f = f_start + (f_stop - f_start) * i / max(1, steps - 1)
        z = impedance_at(model, f)
        out.append((f, z, swr(z, z0)))
    return out
