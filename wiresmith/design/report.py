"""Run the full design pipeline and produce an honest, plain-language report.

design(kind, goal) = resonate -> tune -> evaluate (sweep + 3D pattern) ->
optional L-match -> DesignResult. Every number is an engine result.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import engine, ezfile
from .goal import Goal
from .match import MatchDesign, l_match
from .optimize import TuneResult, tune
from .templates import TEMPLATES


@dataclass
class DesignResult:
    kind: str
    goal: Goal
    params: list[float]
    model: object                          # ezfile.Model
    swr: list[tuple[float, float]]         # raw feedpoint SWR across band
    f_res: float | None                    # resonant frequency found in band
    z_center: complex
    peak_dbi: float
    peak_elevation: float
    match: MatchDesign | None
    tune: TuneResult | None = None
    notes: list[str] = field(default_factory=list)

    def swr_at(self, seq) -> tuple[float, float]:
        worst = max(s for _f, s in seq)
        best = min(s for _f, s in seq)
        return best, worst

    def narrative(self) -> str:
        t = TEMPLATES[self.kind]
        g = self.goal
        lo, hi = g.band_or_default()
        lines = [f"# {t.name} — {g.freq_mhz:g} MHz design", ""]
        pdesc = ", ".join(f"{n} = {v:.3f}" for n, v in zip(t.params, self.params))
        lines.append(f"Dimensions: {pdesc} (metres/degrees)")
        ft = 1 / 0.3048
        if self.kind == "dipole":
            lines.append(f"  = total length {self.params[0]:.2f} m "
                         f"({self.params[0] * ft:.2f} ft), "
                         f"{self.params[0] / 2:.2f} m per side, at "
                         f"{g.height_m:.1f} m ({g.height_m * ft:.0f} ft)")
        elif self.kind == "inverted-v":
            lines.append(f"  = legs {self.params[0]:.2f} m "
                         f"({self.params[0] * ft:.2f} ft) each, included angle "
                         f"{self.params[1]:.0f}°, apex {g.height_m:.1f} m")
        elif self.kind == "vertical":
            lines.append(f"  = height {self.params[0]:.2f} m "
                         f"({self.params[0] * ft:.2f} ft), base fed, "
                         f"MININEC ground (radial loss not included)")
        lines.append("")
        z = self.z_center
        lines.append(f"Feedpoint at {g.freq_mhz:g} MHz: "
                     f"{z.real:.1f} {'+' if z.imag >= 0 else '−'} j{abs(z.imag):.1f} Ω"
                     + (f"; resonant at {self.f_res:.4g} MHz" if self.f_res else ""))
        best, worst = self.swr_at(self.swr)
        lines.append(f"SWR ({g.z0:g} Ω) across {lo:g}–{hi:g} MHz: "
                     f"best {best:.2f}, worst {worst:.2f}"
                     + ("  ✓ meets target" if worst <= g.swr_target
                        else f"  (target {g.swr_target:g})"))
        lines.append(f"Pattern: peak {self.peak_dbi:.2f} dBi at "
                     f"{self.peak_elevation:g}° elevation")
        if self.match:
            m = self.match
            mb, mw = self.swr_at(m.matched_swr)
            lines.append("")
            lines.append(f"L-network match ({m.topology}): series {m.series_component}, "
                         f"shunt {m.shunt_component}")
            lines.append(f"  matched SWR across band: best {mb:.2f}, worst {mw:.2f}")
        for n in self.notes:
            lines.append(f"note: {n}")
        return "\n".join(lines)


def design(kind: str, goal: Goal, optimize: bool = True,
           max_evals: int = 80) -> DesignResult:
    t = TEMPLATES[kind]
    tr = tune(kind, goal, max_evals=max_evals if optimize else 1)
    params = tr.params
    model = t.build(goal, params)

    z0f = lambda f: engine.impedance_at(model, f)
    z_center = z0f(goal.freq_mhz)

    # resonance inside the band (sign change of X)
    lo, hi = goal.band_or_default()
    f_res = None
    xs = [(f, z0f(f).imag) for f in (lo, goal.freq_mhz, hi)]
    for (f1, x1), (f2, x2) in zip(xs, xs[1:]):
        if x1 == 0 or x1 * x2 < 0:
            a, b, xa = f1, f2, x1
            for _ in range(20):
                mid = (a + b) / 2
                xm = z0f(mid).imag
                if xa * xm <= 0:
                    b = mid
                else:
                    a, xa = mid, xm
            f_res = (a + b) / 2
            break

    p3 = engine.pattern_3d(model)

    result = DesignResult(kind, goal, params, model, tr.swr_by_freq, f_res,
                          z_center, p3.peak_dbi, p3.peak_elevation, None, tr)

    _best, worst = result.swr_at(tr.swr_by_freq)
    if goal.match and worst > goal.swr_target:
        result.match = l_match(z0f, goal, params)
        if result.match:
            result.notes.append(
                "L-network values are for the feedpoint; build with a suitable "
                "enclosure and re-verify — component Q not modelled.")
    if goal.ground not in ("free", "perfect") and kind == "vertical":
        result.notes.append(
            "ground-mounted vertical over MININEC ground: add measured radial "
            "system resistance as a base load for realistic efficiency.")
    return result


def save(result: DesignResult, path: str) -> None:
    m = result.model
    lo, hi = result.goal.band_or_default()
    m.swr_start, m.swr_stop, m.swr_steps = lo, hi, 21
    m.swr_z0 = result.goal.z0
    ezfile.write(m, path)
