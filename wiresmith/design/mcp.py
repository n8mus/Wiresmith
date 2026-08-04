"""wiresmith-mcp — MCP server exposing the design layer to AI assistants.

Run over stdio (`wiresmith-mcp`); register in Claude Code via the repo's
.mcp.json. Every tool drives the real ezcalc engine — same code path as the
GUI and the wiresmith-design CLI. Tools return plain-language reports (the
consumer is a language model); design_antenna keeps its result in memory so
save_design can write it out after the conversation settles on a design.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .. import engine, ezfile
from .goal import GROUNDS, Goal
from .optimize import resonate as _resonate
from .report import DesignResult, design as _design, save as _save
from .templates import TEMPLATES, build

server = MCPServer(
    "wiresmith",
    instructions=(
        "Antenna design and analysis backed by the Wiresmith NEC-2 engine "
        "(EZNEC-compatible). Start with list_options to see templates and "
        "ground presets. design_antenna runs the full pipeline (seconds to "
        "~30 s); evaluate_ez / sweep_ez analyze existing .ez model files."),
)

_last_design: DesignResult | None = None


def _goal(freq_mhz: float, band_lo: float | None, band_hi: float | None,
          height_m: float, ground: str, wire: str, z0: float,
          swr_target: float, match: bool = True) -> Goal:
    if ground not in GROUNDS:
        raise ValueError(f"unknown ground {ground!r}; one of {sorted(GROUNDS)}")
    band = (band_lo, band_hi) if band_lo and band_hi else None
    return Goal(freq_mhz=freq_mhz, band=band, swr_target=swr_target, z0=z0,
                ground=ground, height_m=height_m, wire=wire, match=match)


@server.tool()
def list_options() -> str:
    """Templates, ground presets, and parameter conventions for the design tools."""
    lines = ["# Antenna templates"]
    for kind in sorted(TEMPLATES):
        t = TEMPLATES[kind]
        lines.append(f"- {kind}: parameters {', '.join(t.params)}")
    lines += [
        "",
        "# Ground presets (--ground)",
        ", ".join(sorted(GROUNDS)),
        "  (average = 0.005 S/m, εr 13 — the usual default; 'free' = free space)",
        "",
        "# Conventions",
        '- wire: "#14" / "#12" AWG, or bare millimetres like "2.0"',
        "- heights/lengths in metres; reports include feet",
        "- band as lo/hi in MHz; defaults to ±1% of the design frequency",
        "- swr_target default 2.0 at z0 (default 50 Ω)",
    ]
    return "\n".join(lines)


@server.tool()
def design_antenna(kind: str, freq_mhz: float,
                   band_lo: float | None = None, band_hi: float | None = None,
                   height_m: float = 10.0, ground: str = "average",
                   wire: str = "#14", z0: float = 50.0,
                   swr_target: float = 2.0, match: bool = True,
                   optimize: bool = True, max_evals: int = 80,
                   save_path: str | None = None) -> str:
    """Design an antenna to a goal with the real NEC-2 engine: resonate, tune
    across the band, evaluate SWR and 3-D pattern, and design an L-network
    match if the SWR target is missed. kind is one of list_options' templates.
    Takes ~5 s (single-parameter templates) to ~30 s (inverted-v). The result
    is remembered for save_design; pass save_path to write the .ez directly."""
    global _last_design
    if kind not in TEMPLATES:
        raise ValueError(f"unknown template {kind!r}; one of {sorted(TEMPLATES)}")
    g = _goal(freq_mhz, band_lo, band_hi, height_m, ground, wire, z0,
              swr_target, match)
    r = _design(kind, g, optimize=optimize, max_evals=max_evals)
    _last_design = r
    out = r.narrative()
    if save_path:
        _save(r, save_path)
        out += f"\n\nsaved: {save_path} (opens in the Wiresmith GUI, sweep pre-set)"
    return out


@server.tool()
def resonate_antenna(kind: str, freq_mhz: float, height_m: float = 10.0,
                     ground: str = "average", wire: str = "#14") -> str:
    """Fast resonant-dimension calculation only (a few engine runs, ~1-2 s):
    adjust the template's length-like parameter until feedpoint X ~= 0.
    No band optimization, no pattern — use design_antenna for the full story."""
    if kind not in TEMPLATES:
        raise ValueError(f"unknown template {kind!r}; one of {sorted(TEMPLATES)}")
    g = _goal(freq_mhz, None, None, height_m, ground, wire, 50.0, 2.0)
    p = _resonate(kind, g)
    z = engine.impedance_at(build(kind, g, p), freq_mhz)
    t = TEMPLATES[kind]
    dims = ", ".join(f"{n} = {v:.3f} m" if "deg" not in n else f"{n} = {v:.1f}°"
                     for n, v in zip(t.params, p))
    ft = p[0] / 0.3048
    return (f"{kind} resonant at {freq_mhz:g} MHz: {dims} "
            f"({ft:.2f} ft first dimension); feedpoint "
            f"{z.real:.1f} {'+' if z.imag >= 0 else '−'} j{abs(z.imag):.1f} Ω")


def _situate(m, height_m: float | None, ground: str | None) -> None:
    """Apply optional what-if height / ground overrides to a loaded model."""
    if ground is not None:
        if ground not in GROUNDS:
            raise ValueError(f"unknown ground {ground!r}; one of {sorted(GROUNDS)}")
        g = GROUNDS[ground]
        if g is None:
            m.ground = "F"
        elif g == "P":
            m.ground = "P"
        else:
            m.ground, m.ganal = "R", "H"
            m.media = [ezfile.Medium(*g)]
    if height_m is not None:
        m.raise_to(height_m)


@server.tool()
def evaluate_ez(path: str, freq_mhz: float | None = None,
                height_m: float | None = None,
                ground: str | None = None) -> str:
    """Analyze an existing .ez model file: feedpoint impedance and SWR per
    source at freq_mhz (default: the model's frequency), plus peak gain and
    takeoff elevation from a full 3-D pattern. What-if overrides (not saved):
    height_m raises the antenna's lowest point to that height; ground applies
    a preset from list_options (e.g. "average") to a free-space model."""
    m = ezfile.read(path)
    if freq_mhz:
        m.freq_mhz = freq_mhz
    _situate(m, height_m, ground)
    f = m.freq_mhz
    warns = engine.geometry_warnings(m)
    res = engine.calculate(m, want_currents=False)
    lines = [f"{m.title.strip() or path} at {f:g} MHz "
             f"({len(m.wires)} wires, ground {m.ground!r}):"]
    for i, z in enumerate(res.impedances, 1):
        s = engine.swr(z, m.swr_z0)
        lines.append(f"  source {i}: Z = {z.real:.2f} "
                     f"{'+' if z.imag >= 0 else '−'} j{abs(z.imag):.2f} Ω, "
                     f"SWR({m.swr_z0:g}) = {s:.2f}")
    p3 = engine.pattern_3d(m)
    lines.append(f"  pattern: peak {p3.peak_dbi:.2f} dBi at "
                 f"{p3.peak_elevation:g}° elevation, {p3.peak_azimuth:g}° azimuth")
    for w in warns:
        lines.append(f"  warning: {w}")
    return "\n".join(lines)


@server.tool()
def sweep_ez(path: str, start_mhz: float | None = None,
             stop_mhz: float | None = None, steps: int = 21,
             z0: float | None = None, height_m: float | None = None,
             ground: str | None = None) -> str:
    """SWR sweep of a .ez model. Defaults to the sweep range and reference Z0
    stored in the file (or ±2% of the model frequency if none is stored).
    height_m / ground are what-if overrides as in evaluate_ez (not saved)."""
    m = ezfile.read(path)
    _situate(m, height_m, ground)
    lo = start_mhz or m.swr_start or m.freq_mhz * 0.98
    hi = stop_mhz or m.swr_stop or m.freq_mhz * 1.02
    ref = z0 or m.swr_z0
    freqs, swrs = [], []
    n = max(steps, 2)
    for i in range(n):
        f = lo + (hi - lo) * i / (n - 1)
        z = engine.impedance_at(m, f)
        freqs.append(f)
        swrs.append(engine.swr(z, ref))
    i_min = min(range(n), key=lambda i: swrs[i])
    i_max = max(range(n), key=lambda i: swrs[i])
    rows = "\n".join(f"  {f:.4f} MHz  SWR {s:.2f}" for f, s in zip(freqs, swrs))
    return (f"SWR sweep {lo:g}–{hi:g} MHz (Z0 {ref:g} Ω), {n} points:\n{rows}\n"
            f"min SWR {swrs[i_min]:.2f} @ {freqs[i_min]:.4f} MHz; "
            f"max SWR {swrs[i_max]:.2f} @ {freqs[i_max]:.4f} MHz")


@server.tool()
def save_design(path: str) -> str:
    """Write the most recent design_antenna result as a .ez model file with
    the band sweep and reference Z0 embedded, ready for the Wiresmith GUI."""
    if _last_design is None:
        raise ValueError("no design yet — run design_antenna first")
    out = path if path.lower().endswith(".ez") else path + ".ez"
    _save(_last_design, out)
    r = _last_design
    return (f"saved {r.kind} for {r.goal.freq_mhz:g} MHz to {out} "
            f"(open with: wiresmith {out})")


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
