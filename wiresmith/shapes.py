"""Wire-shape helpers: point paths and loops -> connected Wires.

The GUI's Create menu and the model-building scripts both use these, so a loop
typed in a dialog and one built in Python come out segment-for-segment the same.
All lengths are metres; a path's wires share their end points exactly, so NEC
sees them as connected.

Segmentation follows EZNEC's guideline: a fixed number of segments per
wavelength at the HIGHEST frequency you will analyse (default 40/λ, about
twice EZNEC's conservative minimum), never fewer than one per wire. A wire
that will carry a source gets an odd count so a segment sits at its centre.
"""

from __future__ import annotations

import math
from typing import Sequence

from .ezfile import Model, Source, Wire

C_M_MHZ = 299.7924
Point = tuple[float, float, float]


def segs_for(length_m: float, freq_mhz: float, per_wl: float = 40.0,
             odd: bool = False) -> int:
    """Segments for a wire of `length_m` at `freq_mhz`, `per_wl` per wavelength."""
    lam = C_M_MHZ / freq_mhz
    n = max(1, math.ceil(length_m / lam * per_wl - 1e-9))
    if odd and n % 2 == 0:
        n += 1
    return n


def path(points: Sequence[Point], freq_mhz: float, *, gauge: int = -1,
         diameter_m: float = 0.002, per_wl: float = 40.0, closed: bool = False,
         odd: Sequence[int] = ()) -> list[Wire]:
    """Wires joining consecutive points (and last->first when `closed`).

    `odd` lists 0-based wire indexes that must have an odd segment count
    (wires that will carry a source)."""
    pts = [tuple(float(c) for c in p) for p in points]
    if len(pts) < 2:
        raise ValueError("a wire path needs at least two points")
    if closed and len(pts) < 3:
        raise ValueError("a closed loop needs at least three points")
    pairs = list(zip(pts, pts[1:]))
    if closed and pts[0] != pts[-1]:
        pairs.append((pts[-1], pts[0]))
    wires = []
    for i, (a, b) in enumerate(pairs):
        length = math.dist(a, b)
        if length == 0:
            raise ValueError(f"points {i + 1} and {i + 2} are the same point")
        n = segs_for(length, freq_mhz, per_wl, odd=i in odd)
        wires.append(Wire(a, b, diameter_m, n, gauge=gauge))
    return wires


def _place(local: Sequence[tuple[float, float]], plane: str, height_m: float,
           center: tuple[float, float] = (0.0, 0.0)) -> list[Point]:
    """Map 2-D shape coordinates (u, v) into 3-D.

    plane "H" = horizontal at Z = height (u -> X, v -> Y);
    plane "V" = vertical in the X-Z plane, bottom edge at Z = height
    (u -> X, v -> Z above that); "VY" = vertical in the Y-Z plane."""
    cx, cy = center
    out = []
    if plane == "H":
        for u, v in local:
            out.append((cx + u, cy + v, height_m))
    else:
        vmin = min(v for _u, v in local)
        for u, v in local:
            z = height_m + (v - vmin)
            out.append((cx + u, cy, z) if plane == "V" else (cx, cy + u, z))
    return out


def rectangle_points(width_m: float, depth_m: float, plane: str = "H",
                     height_m: float = 10.0) -> list[Point]:
    """Four corners, side 1 first (centred on the origin, side 1 along -v).

    Horizontal: width along X, depth along Y. Vertical: width along the
    horizontal axis, depth = the loop's height above its bottom edge."""
    w, d = width_m / 2.0, depth_m / 2.0
    local = [(-w, -d), (w, -d), (w, d), (-w, d)]
    return _place(local, plane, height_m)


def polygon_points(n_sides: int, perimeter_m: float, plane: str = "H",
                   height_m: float = 10.0) -> list[Point]:
    """Regular polygon of given perimeter; side 1 is horizontal (bottom)."""
    if n_sides < 3:
        raise ValueError("a loop needs at least three sides")
    side = perimeter_m / n_sides
    r = side / (2.0 * math.sin(math.pi / n_sides))
    a0 = -math.pi / 2 - math.pi / n_sides          # side 1 = bottom edge
    local = [(r * math.cos(a0 + 2 * math.pi * k / n_sides),
              r * math.sin(a0 + 2 * math.pi * k / n_sides)) for k in range(n_sides)]
    return _place(local, plane, height_m)


def loop_model(points: Sequence[Point], freq_mhz: float, *, title: str = "Loop",
               gauge: int = 12, diameter_m: float = 0.002, per_wl: float = 40.0,
               feed_side: int = 1) -> Model:
    """A closed loop through `points`, fed at the middle of side `feed_side`."""
    m = Model(title=title, freq_mhz=freq_mhz)
    m.wires = path(points, freq_mhz, gauge=gauge, diameter_m=diameter_m,
                   per_wl=per_wl, closed=True, odd=[feed_side - 1])
    m.sources = [Source(feed_side, 50.0, 1.0, 0.0)]
    return m


def parse_points(text: str) -> list[tuple[float, float, float]]:
    """'x y z' per line (commas or spaces; '#' comments; blank lines ignored)."""
    pts = []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split("#", 1)[0].replace(",", " ").strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 3:
            raise ValueError(f"line {n}: expected three numbers (x y z), got {line!r}")
        try:
            pts.append(tuple(float(p) for p in parts))
        except ValueError:
            raise ValueError(f"line {n}: not a number in {line!r}") from None
    return pts
