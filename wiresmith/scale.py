"""Scaling (EZNEC's Rescale and Scale Wires).

rescale_to(model, f_new) — EZNEC's Frequency ▸ Rescale: every wire end, every
diameter not given as a wire gauge, insulation thickness, the second medium's
height and boundary, and every transmission line length not given in degrees,
multiplied by f_old / f_new, about the origin; then the frequency becomes
f_new. As in EZNEC, gauge wires, conductivity and ground are not scaled, so
the result is very close to, not exactly, the same antenna. We also move the
model's SWR sweep range by f_new / f_old (EZNEC leaves it; it then sweeps the
old band, which is never what you want after a rescale).

scale_wires(model, factor, ...) — EZNEC's Wires ▸ Scale Wires: a factor on
chosen wires, along chosen axes, about a chosen centre, optionally diameters.
We add `tl_lengths` for models whose lines are physical parts of the antenna
(a ladder-line stub that has to grow with the wires around it).
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

from .ezfile import Model


def parse_wire_list(text: str, n_wires: int) -> list[int]:
    """'all', '' or '1-4, 7, 9-10' -> sorted 1-based wire numbers."""
    t = text.strip().lower()
    if t in ("", "all", "*"):
        return list(range(1, n_wires + 1))
    out: set[int] = set()
    for part in t.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            lo, hi = int(a), int(b)
            if lo > hi:
                lo, hi = hi, lo
            out.update(range(lo, hi + 1))
        else:
            out.add(int(part))
    bad = [w for w in out if not 1 <= w <= n_wires]
    if bad:
        raise ValueError(f"no wire {bad[0]} (the model has {n_wires})")
    return sorted(out)


def scale_wires(m: Model, factor: float, wires: Iterable[int] | None = None,
                axes: Sequence[bool] = (True, True, True),
                center: Sequence[float] = (0.0, 0.0, 0.0),
                diameters: bool = False, tl_lengths: bool = False) -> list[int]:
    """Scale the chosen wires' end coordinates about `center` along the axes
    flagged in `axes`. Returns the wires scaled. A wire end shared with an
    unscaled wire will come apart — check connections afterwards."""
    if factor <= 0:
        raise ValueError("scale factor must be positive")
    sel = list(wires) if wires is not None else list(range(1, len(m.wires) + 1))
    sel = [w for w in sel if w != m.virtual_wire]

    def sc(p):
        return tuple(c0 + (c - c0) * factor if ax else c
                     for c, c0, ax in zip(p, center, axes))

    for wn in sel:
        w = m.wires[wn - 1]
        w.end1, w.end2 = sc(w.end1), sc(w.end2)
        if diameters and w.gauge < 0:
            w.diameter_m *= factor
            if m.insulation and wn - 1 < len(m.insulation):
                d, thk, lt = m.insulation[wn - 1]
                m.insulation[wn - 1] = (d, thk * factor, lt)
    if tl_lengths:
        for t in m.tlines:
            if t.length_m is not None:
                t.length_m *= factor
    return sel


def rescale_to(m: Model, f_new: float) -> float:
    """EZNEC Rescale: scale the whole model for f_new. Returns the factor."""
    if f_new <= 0:
        raise ValueError("frequency must be positive")
    k = m.freq_mhz / f_new
    scale_wires(m, k, diameters=True, tl_lengths=True)
    for md in m.media[1:]:
        md.coord_m *= k
        md.height_m *= k
    if m.swr_start and m.swr_stop:
        m.swr_start /= k
        m.swr_stop /= k
    m.freq_mhz = f_new
    return k


def disconnected_ends(m: Model, tol: float = 1e-4) -> int:
    """How many wire ends now touch nothing that they touched before isn't
    knowable afterwards; this counts ends that touch no other wire at all,
    a quick sanity number to show next to a scaling result."""
    ends = [(i, e) for i, w in enumerate(m.wires) for e in (w.end1, w.end2)
            if i + 1 != m.virtual_wire]
    n = 0
    for i, p in ends:
        if not any(j != i and math.dist(p, q) < tol for j, q in ends):
            n += 1
    return n
