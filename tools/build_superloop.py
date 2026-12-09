"""Build WD4ERM's Super Mini-Loop (as posted on N8EM's QRZ page) as .EZ models.

Published dimensions (one continuous #12 solid wire E-A-B-G-H-C-D-F):
  AB = CD = 49' 9"   horizontal top, 80 ft up, insulator between B and C
  BG = CH = 29' 10"  ladder line hanging down from B/C, shorted at G-H
  AE = DF = 59'      slopers from the top ends down to the feed E-F
  E-F feeds a 4:1 balun (K) -> 50 ohm coax, so SWR is referenced to 200 ohm.
"80 ft high across the top and the feed point is about 40 ft" — but a 59 ft
sloper spanning 49' 9" horizontally can only drop sqrt(59^2 - 49.75^2) =
31.7 ft, so with an 80 ft top the feed sits at ~48.3 ft, ~1.9 ft below the
ladder line's shorted end (the 12-18" cord from G-H down to the balun fits).
The dimensions win; the 40 ft is taken as approximate.

The antenna lies in the X-Z plane (X = the top wire's run; broadside is +/-Y,
NEC azimuth 90/270). Two ways to model the ladder line:

  wire  - its two conductors as #18 wires `spacing` apart, shorted at G-H
          (at 4" that is a ~630 ohm line, not the real ~450 — this variant
          is for the line's radiation, the stub one for its impedance). Captures any radiation from the line, but bare wire has
          VF = 1, so the line is electrically SHORT by the real line's VF.
  stub  - a shorted transmission-line stub (Z0, VF) across a one-segment
          gap wire at B-C. Right electrical length; the line can't radiate.

Usage:  python tools/build_superloop.py [--z0 450] [--vf 0.91] [--spacing 1]
        [--top 80] [--ground average|free|perfect] [--outdir "antenna models"]
Writes "Super Mini-Loop - published, 80ft top (wire ladder|TL stub).ez".
"""

from __future__ import annotations

import argparse
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wiresmith import engine, ezfile, segcheck, shapes  # noqa: E402
from wiresmith.ezfile import Medium, Model, Source, TransLine, Wire  # noqa: E402

FT, IN = 0.3048, 0.0254
AB = 49.75 * FT
BG = (29 + 10 / 12) * FT
AE = 59.0 * FT
F_TOP_MHZ = 18.168          # highest band of use -> segmentation
PER_WL = 40
BANDS = [("80 m", 3.6), ("75 m", 3.99), ("60 m", 5.3685), ("40 m", 7.15), ("17 m", 18.118)]


def points(top_ft: float, spacing_in: float, ab: float = AB, bg: float = BG,
           ae: float = AE):
    """Corner points; ab/bg/ae are the A-B, B-G and A-E lengths in metres."""
    if ae <= ab:
        raise ValueError("the sloper A-E must be longer than the top A-B")
    s = spacing_in * IN / 2.0
    zt = top_ft * FT
    ze = zt - math.sqrt(ae ** 2 - ab ** 2)
    zg = zt - bg
    if ze <= 0 or zg <= 0:
        raise ValueError("the feed or the ladder's end would be below ground")
    return dict(A=(-(ab + s), 0.0, zt), B=(-s, 0.0, zt), C=(s, 0.0, zt),
                D=(ab + s, 0.0, zt), G=(-s, 0.0, zg), H=(s, 0.0, zg),
                E=(-s, 0.0, ze), F=(s, 0.0, ze))


# Window line ("450 ohm") is #18 on ~1" centres, so the ladder conductors are
# #18. The gaps (feed E-F, insulator B-C, and the G-H short in the wire model)
# are `spacing` wide, 4" by default: EZNEC's segmentation check wants every
# segment >= 0.001 wavelength (3.4" at 3.5 MHz), and a 1" gap fails it.
THIN = {("B", "G"), ("G", "H"), ("H", "C")}


def _wires(seq, p):
    out = []
    for a, b in seq:
        n = shapes.segs_for(math.dist(p[a], p[b]), F_TOP_MHZ, PER_WL)
        out.append(Wire(p[a], p[b], 0.0, n, gauge=18 if (a, b) in THIN else 12))
    return out


def build(ladder: str = "stub", z0: float = 450.0, vf: float = 0.91,
          spacing_in: float = 4.0, top_ft: float = 80.0,
          ground: str = "average", taper: bool = True,
          ab_ft: float | None = None, bg_ft: float | None = None,
          ae_ft: float | None = None) -> Model:
    """ab_ft / bg_ft / ae_ft override the published A-B, ladder and sloper
    lengths (feet) — tools/optimize_superloop.py resizes the loop with them."""
    ab = AB if ab_ft is None else ab_ft * FT
    bg = BG if bg_ft is None else bg_ft * FT
    ae = AE if ae_ft is None else ae_ft * FT
    p = points(top_ft, spacing_in, ab, bg, ae)
    m = Model(title=f"Super Loop published {'TL stub' if ladder == 'stub' else 'wire ldr'}",
              freq_mhz=7.15, units="F")
    # wire 1 = the feed gap E-F (one segment, source in it)
    if ladder == "wire":
        seq = [("E", "F"), ("E", "A"), ("A", "B"), ("B", "G"), ("G", "H"),
               ("H", "C"), ("C", "D"), ("D", "F")]
        m.wires = _wires(seq, p)
    elif ladder == "stub":
        seq = [("E", "F"), ("E", "A"), ("A", "B"), ("B", "C"), ("C", "D"), ("D", "F")]
        m.wires = _wires(seq, p)
        # shorted stub across the one-segment B-C gap wire (wire 4 before tapering)
        m.tlines = [TransLine(4, 50.0, -1, 0.0, z0, bg, vf=vf)]
    else:
        raise ValueError("ladder must be 'wire' or 'stub'")
    m.wires[0].segments = 1
    m.sources = [Source(1, 50.0, 1.0, 0.0)]
    m.wire_rho, m.wire_mu = 1.72e-8, 1.0           # copper
    if ground == "average":
        m.ground, m.ganal, m.media = "R", "H", [Medium(0.005, 13.0)]
    elif ground == "perfect":
        m.ground = "P"
    m.swr_z0 = 200.0
    m.swr_start, m.swr_stop, m.swr_steps = 7.0, 7.3, 31
    if taper:
        # the 4" feed and B-C gaps sit between ~16" segments; untapered, Z
        # moved 18% between 40 and 320 segments/wavelength (segcheck.py)
        if ladder == "wire":
            # close parallel wires converge only with segments ~ their spacing:
            # the ladder at `spacing`, the top wires tapered down to it at B/C
            sp = spacing_in * IN
            for w in m.wires:
                if w.gauge == 18 and math.dist(w.end1, w.end2) > 2 * sp:
                    w.segments = max(w.segments, math.ceil(math.dist(w.end1, w.end2) / sp))
            segcheck.taper_at(m, p["B"], sp)
            segcheck.taper_at(m, p["C"], sp)
        segcheck.taper_ports(m)
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--z0", type=float, default=450.0)
    ap.add_argument("--vf", type=float, default=0.91)
    ap.add_argument("--spacing", type=float, default=4.0, help="gap/ladder spacing, inches")
    ap.add_argument("--top", type=float, default=80.0, help="top wire height, ft")
    ap.add_argument("--ground", default="average", choices=["average", "free", "perfect"])
    ap.add_argument("--outdir", default=str(ROOT / "antenna models"))
    ap.add_argument("--no-taper", action="store_true",
                    help="leave the long segments next to the feed and stub gaps")
    a = ap.parse_args()
    p = points(a.top, a.spacing)
    print(f"feed E-F at {p['E'][2] / FT:.2f} ft, shorted end G-H at {p['G'][2] / FT:.2f} ft")
    for kind, name in (("wire", "wire ladder"), ("stub", "TL stub")):
        m = build(kind, a.z0, a.vf, a.spacing, a.top, a.ground, not a.no_taper)
        path = pathlib.Path(a.outdir) / f"Super Mini-Loop - published, 80ft top ({name}).ez"
        ezfile.write(m, str(path))
        print(f"\n{path.name}: {len(m.wires)} wires, "
              f"{sum(w.segments for w in m.wires)} segments")
        for r in engine.band_summary(m, BANDS, z0=200.0):
            print(f"  {r.name:5s} {r.freq_mhz:8.4f}  Z = {r.impedance.real:8.1f} "
                  f"{r.impedance.imag:+8.1f}j  SWR200 {min(r.swr, 999):7.2f}  "
                  f"peak {r.peak_dbi:6.2f} dBi @ {r.takeoff_deg:2.0f}° el, az {r.peak_azimuth:3.0f}")


if __name__ == "__main__":
    main()
