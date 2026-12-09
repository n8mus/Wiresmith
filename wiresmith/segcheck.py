"""Segmentation check and length tapering (EZNEC's Segmentation Check and
Length Tapering, reimplemented from the documented rules).

NEC-2 models a source, load or network port as a field across ONE segment,
and the answer only converges if that segment's neighbours are about the same
length. A short gap wire (a feed point, an insulator carrying a stub) next to
long segments is the classic violation: the Super Mini-Loop's 4" feed between
16" segments moved Z by 18% and gain by 0.6 dB between 40 and 320 segments
per wavelength. Tapering the neighbours (short segments at the port, growing
geometrically) brings the coarse model onto the converged answer.

Rules checked (EZNEC v7 manual, "Segmentation Check"):
  error    segment shorter than 0.001 wavelength (at the LOWEST frequency)
  warning  segment longer than 0.1 wavelength (at the HIGHEST frequency)
  warning  segment length under 4x the wire radius... (thin-wire limit; NEC's
           guideline is length/radius > 8, EZNEC's kernel takes it lower)
  warning  a port's segment and an adjacent one differ in length by more than
           `ratio` (EZNEC: "Adjacent seg different len or dia")
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .ezfile import Model, Wire, _seg_for_pct

C_M_MHZ = 299.7924
TOL = 1e-4                      # metres: wire ends closer than this connect


def _dia(w: Wire) -> float:
    from .necdeck import awg_diameter_m
    return awg_diameter_m(w.gauge) if w.gauge >= 0 else w.diameter_m


def seg_len(w: Wire) -> float:
    return math.dist(w.end1, w.end2) / w.segments


@dataclass
class Issue:
    level: str                  # "error" or "warning"
    text: str

    def __str__(self):
        return f"{self.level.upper()}: {self.text}"


def ports(m: Model) -> list[tuple[str, int, int]]:
    """(label, wire, segment) for every source, load and network port."""
    out = []

    def add(label, wn, pct):
        if 1 <= wn <= len(m.wires) and wn != m.virtual_wire:
            out.append((label, wn, _seg_for_pct(pct, m.wires[wn - 1].segments)))

    for i, s in enumerate(m.sources, 1):
        add(f"Source {i}", s.wire, s.percent)
    for i, ld in enumerate(m.loads, 1):
        add(f"Load {i}", ld.wire, ld.percent)
    for i, t in enumerate(m.tlines, 1):
        if t.wnr1 > 0:
            add(f"Trans line {i} end 1", t.wnr1, t.pct1)
        if t.wnr2 > 0:
            add(f"Trans line {i} end 2", t.wnr2, t.pct2)
    for i, x in enumerate(m.transformers, 1):
        add(f"Transformer {i} port 1", x.p1_wire, x.p1_pct)
        add(f"Transformer {i} port 2", x.p2_wire, x.p2_pct)
    for i, n in enumerate(m.lnets, 1):
        add(f"L network {i} port 1", n.p1_wire, n.p1_pct)
        add(f"L network {i} port 2", n.p2_wire, n.p2_pct)
    return out


def _attached(m: Model, point, skip: int) -> list[tuple[int, int]]:
    """(wire, 1|2) of every OTHER wire whose end touches `point`."""
    out = []
    for j, w in enumerate(m.wires, 1):
        if j == skip or j == m.virtual_wire:
            continue
        if math.dist(w.end1, point) < TOL:
            out.append((j, 1))
        elif math.dist(w.end2, point) < TOL:
            out.append((j, 2))
    return out


def neighbours(m: Model, wn: int, seg: int) -> list[tuple[int, int, float]]:
    """(wire, segment, length) of the segments adjacent to (wn, seg)."""
    w = m.wires[wn - 1]
    ls = seg_len(w)
    out = []
    if seg > 1:
        out.append((wn, seg - 1, ls))
    else:
        for j, e in _attached(m, w.end1, wn):
            o = m.wires[j - 1]
            out.append((j, 1 if e == 1 else o.segments, seg_len(o)))
    if seg < w.segments:
        out.append((wn, seg + 1, ls))
    else:
        for j, e in _attached(m, w.end2, wn):
            o = m.wires[j - 1]
            out.append((j, 1 if e == 1 else o.segments, seg_len(o)))
    return out


def check(m: Model, f_low: float | None = None, f_high: float | None = None,
          ratio: float = 1.5) -> list[Issue]:
    f_low = f_low or m.freq_mhz
    f_high = f_high or m.freq_mhz
    lam_lo, lam_hi = C_M_MHZ / f_low, C_M_MHZ / f_high
    out: list[Issue] = []
    for i, w in enumerate(m.wires, 1):
        if i == m.virtual_wire:
            continue
        ls = seg_len(w)
        if ls < lam_lo / 1000:
            out.append(Issue("error", f"Wire {i} segment length {ls:.4g} m is under 0.001 λ "
                                      f"at {f_low:g} MHz (minimum {lam_lo / 1000:.4g} m)."))
        if ls > lam_hi / 10:
            out.append(Issue("warning", f"Wire {i} segment length {ls:.4g} m is over 0.1 λ "
                                        f"at {f_high:g} MHz — use more segments."))
        if ls < 2 * _dia(w):
            out.append(Issue("warning", f"Wire {i} segments ({ls:.4g} m) are shorter than "
                                        f"4x the wire radius; thin-wire results suffer."))
    for label, wn, seg in ports(m):
        lp = seg_len(m.wires[wn - 1])
        for j, s, ln in neighbours(m, wn, seg):
            if max(ln, lp) / min(ln, lp) > ratio:
                out.append(Issue("warning",
                                 f"{label} (wire {wn} seg {seg}, {lp:.4g} m) is next to wire "
                                 f"{j} seg {s} ({ln:.4g} m): adjacent segment lengths differ "
                                 f"by {max(ln, lp) / min(ln, lp):.1f}x. Taper the neighbour "
                                 f"(Edit ▸ Taper Segments at Ports)."))
    return out


# --------------------------------------------------------------------------- #
#  Length tapering
# --------------------------------------------------------------------------- #
def _taper_lengths(seg0: float, nominal: float, ratio: float) -> list[float]:
    out, s = [], seg0
    while s < nominal / ratio * 1.0001 or (not out and s < nominal * 0.999):
        out.append(s)
        s *= ratio
    return out


def split_tapered(w: Wire, seg0_end1: float | None, seg0_end2: float | None,
                  ratio: float = 1.5) -> list[Wire]:
    """Replace `w` by collinear wires whose segments start at seg0 at a tapered
    end and grow by `ratio` up to the wire's own segment length."""
    L = math.dist(w.end1, w.end2)
    nominal = L / w.segments
    a = _taper_lengths(seg0_end1, nominal, ratio) if seg0_end1 else []
    c = _taper_lengths(seg0_end2, nominal, ratio)[::-1] if seg0_end2 else []
    if sum(a) + sum(c) >= L * 0.9:              # wire too short to taper
        return [w]
    mid = L - sum(a) - sum(c)
    pieces = [(x, 1) for x in a] + [(mid, max(1, round(mid / nominal)))] + [(x, 1) for x in c]
    out, t = [], 0.0

    def P(f):
        return tuple(p + f * (q - p) for p, q in zip(w.end1, w.end2))

    for k, (ln, n) in enumerate(pieces):
        e2 = w.end2 if k == len(pieces) - 1 else P((t + ln) / L)   # exact shared end
        out.append(Wire(w.end1 if k == 0 else out[-1].end2, e2, w.diameter_m, n, w.gauge))
        t += ln
    return out


def taper_ports(m: Model, ratio: float = 1.5) -> int:
    """Taper every wire whose end segment sits next to a shorter port segment.
    Rewrites the model's wires and renumbers every reference. Returns the
    number of wire ends tapered."""
    want: dict[int, list[float | None]] = {}
    for _label, wn, seg in ports(m):
        w = m.wires[wn - 1]
        lp = seg_len(w)
        ends = []
        if seg == 1:
            ends.append(w.end1)
        if seg == w.segments:
            ends.append(w.end2)
        for pt in ends:
            for j, e in _attached(m, pt, wn):
                if seg_len(m.wires[j - 1]) > lp * ratio and not _carries_port(m, j):
                    slot = want.setdefault(j, [None, None])
                    slot[e - 1] = lp if slot[e - 1] is None else min(slot[e - 1], lp)
    return apply_taper(m, want, ratio)


def taper_at(m: Model, point, seg0: float, ratio: float = 1.5) -> int:
    """Taper every wire end touching `point` down to `seg0` (e.g. where close
    parallel wires or a short gap wire meet long segments)."""
    want: dict[int, list[float | None]] = {}
    for j, e in _attached(m, point, 0):
        if seg_len(m.wires[j - 1]) > seg0 * ratio:
            want.setdefault(j, [None, None])[e - 1] = seg0
    return apply_taper(m, want, ratio)


def apply_taper(m: Model, want: dict[int, list[float | None]], ratio: float = 1.5) -> int:
    """Split the wires in `want` (wire -> [seg0 at end 1, seg0 at end 2]) and
    renumber every reference to them. Returns the number of ends tapered."""
    if not want:
        return 0
    new_wires: list[Wire] = []
    pieces_of: dict[int, list[tuple[int, float, float]]] = {}   # old -> (new, start, len)
    for i, w in enumerate(m.wires, 1):
        parts = split_tapered(w, *want[i], ratio=ratio) if i in want else [w]
        L = math.dist(w.end1, w.end2)
        t = 0.0
        pieces_of[i] = []
        for p in parts:
            new_wires.append(p)
            ln = math.dist(p.end1, p.end2)
            pieces_of[i].append((len(new_wires), t / L if L else 0.0, ln / L if L else 1.0))
            t += ln

    def remap(wn: int, pct: float) -> tuple[int, float]:
        if wn <= 0 or wn not in pieces_of:
            return wn, pct
        f = pct / 100.0
        for nw, start, frac in pieces_of[wn]:
            if f <= start + frac + 1e-12:
                return nw, max(0.0, min(100.0, (f - start) / frac * 100.0))
        nw, _s, _f = pieces_of[wn][-1]
        return nw, 100.0

    for s in m.sources:
        s.wire, s.percent = remap(s.wire, s.percent)
    for ld in m.loads:
        ld.wire, ld.percent = remap(ld.wire, ld.percent)
    for t in m.tlines:
        t.wnr1, t.pct1 = remap(t.wnr1, t.pct1)
        t.wnr2, t.pct2 = remap(t.wnr2, t.pct2)
    for x in m.transformers:
        x.p1_wire, x.p1_pct = remap(x.p1_wire, x.p1_pct)
        x.p2_wire, x.p2_pct = remap(x.p2_wire, x.p2_pct)
    for n in m.lnets:
        n.p1_wire, n.p1_pct = remap(n.p1_wire, n.p1_pct)
        n.p2_wire, n.p2_pct = remap(n.p2_wire, n.p2_pct)
    if m.virtual_wire:
        m.virtual_wire = pieces_of[m.virtual_wire][0][0]
    if m.insulation:
        ins = []
        for i in range(1, len(m.wires) + 1):
            val = m.insulation[i - 1] if i - 1 < len(m.insulation) else (1.0, 0.0, 0.0)
            ins += [val] * len(pieces_of[i])
        m.insulation = ins
    m.wires = new_wires
    return sum(1 for v in want.values() for e in v if e is not None)


def _carries_port(m: Model, wn: int) -> bool:
    return any(p[1] == wn for p in ports(m))
