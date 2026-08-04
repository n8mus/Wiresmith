"""Analytic L-network matching from a computed feedpoint impedance.

Given the engine's Z at the design frequency, design the two-element L network
(series + shunt reactance) that transforms it to the reference Z0, report the
component values, and predict the matched SWR across the band by cascading the
exact two-port (network.LNetwork) with the engine's Z(f) — analytic, no
hand-waving. Embedding the network into the .ez model itself is future work;
the report gives buildable L and C values.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .. import engine
from ..network import Branch, LNetwork


@dataclass
class MatchDesign:
    topology: str                 # "series-first" (shunt at load) or "shunt-first"
    series_x: float               # ohms at f0 (+L, -C)
    shunt_x: float                # ohms at f0
    series_component: str = ""    # human description ("2.1 uH" / "180 pF")
    shunt_component: str = ""
    matched_swr: list[tuple[float, float]] = field(default_factory=list)

    def network(self, f0_mhz: float) -> LNetwork:
        def branch(x: float) -> Branch:
            w = 2 * math.pi * f0_mhz * 1e6
            if x >= 0:
                return Branch("series", l=x / w)
            return Branch("series", c=-1.0 / (w * x))
        return LNetwork(branch(self.series_x), branch(self.shunt_x))


def _component(x: float, f0_mhz: float) -> str:
    w = 2 * math.pi * f0_mhz * 1e6
    if x >= 0:
        return f"{x / w * 1e6:.2f} µH"
    return f"{-1.0 / (w * x) * 1e12:.0f} pF"


def l_match(kind_build, goal, params) -> MatchDesign | None:
    """Design an L network matching Z(f0) to goal.z0 — exact solve.

    kind_build: callable(f_mhz) -> complex feedpoint Z (engine-backed).
    Two candidate topologies, both solved exactly at f0:
      shunt-at-load  (needs Re(1/Z) < 1/z0): shunt across the antenna,
                     series element toward the line;
      shunt-at-line  (needs R < z0): series element at the antenna,
                     shunt across the line side.
    The ± solutions are compared by worst-case matched SWR over the band.
    """
    f0 = goal.freq_mhz
    z = kind_build(f0)
    r, x = z.real, z.imag
    z0 = goal.z0
    if r <= 0:
        return None

    candidates: list[tuple[str, float, float]] = []   # (topology, xs, xsh)

    y = 1.0 / z
    g, b = y.real, y.imag
    if g < 1.0 / z0 and g / z0 - g * g > 0:
        root = math.sqrt(g / z0 - g * g)
        for bsh in (root - b, -root - b):
            if bsh == 0:
                continue
            y1 = complex(g, b + bsh)
            z1 = 1.0 / y1                      # Re(z1) == z0 exactly
            xs = -z1.imag                      # series cancels the rest
            candidates.append(("shunt-at-load", xs, -1.0 / bsh))
    if r < z0 and r * z0 - r * r > 0:
        root = math.sqrt(r * z0 - r * r)
        for xs in (root - x, -root - x):
            z1 = complex(r, x + xs)
            y1 = 1.0 / z1                      # Re(y1) == 1/z0 exactly
            bsh = -y1.imag
            if bsh == 0:
                continue
            candidates.append(("shunt-at-line", xs, -1.0 / bsh))
    if not candidates:
        return None

    def band_swr(topology, xs, xsh):
        d = MatchDesign(topology, xs, xsh)
        net = d.network(f0)
        out = []
        for f in goal.band_freqs(7):
            zl = kind_build(f)
            if topology == "shunt-at-load":
                zin = net.yparams(f).input_impedance(zl)
            else:
                ser = net.series.impedance(f)
                sh = net.shunt.impedance(f)
                zser = ser + zl
                zin = (sh * zser) / (sh + zser)
            out.append((f, engine.swr(zin, goal.z0)))
        return d, out

    best = None
    for topo, xs, xsh in candidates:
        d, sw = band_swr(topo, xs, xsh)
        worst = max(s for _f, s in sw)
        if best is None or worst < best[0]:
            d.matched_swr = sw
            best = (worst, d)
    d = best[1]
    d.series_component = _component(d.series_x, f0)
    d.shunt_component = _component(d.shunt_x, f0)
    return d
