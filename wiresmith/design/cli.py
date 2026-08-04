"""wiresmith-design — goal-driven antenna design from the command line.

Examples:
  wiresmith-design dipole --freq 14.175 --band 14.0:14.35 --height 9 -o dip20.ez
  wiresmith-design inverted-v --freq 7.15 --band 7.0:7.3 --height 12 --z0 50
  wiresmith-design vertical --freq 7.15 --ground good --wire 2.0
"""

from __future__ import annotations

import argparse
import sys

from .goal import GROUNDS, Goal
from .report import design, save
from .templates import TEMPLATES


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="wiresmith-design",
        description="Design an antenna to a goal using the ezcalc engine.")
    ap.add_argument("kind", choices=sorted(TEMPLATES),
                    help="antenna template")
    ap.add_argument("--freq", type=float, required=True, help="design frequency, MHz")
    ap.add_argument("--band", help="lo:hi MHz (default ±1%%)")
    ap.add_argument("--height", type=float, default=10.0,
                    help="support/feed height, metres (default 10)")
    ap.add_argument("--ground", choices=sorted(GROUNDS), default="average")
    ap.add_argument("--wire", default="#14", help='"#AWG" or mm (default #14)')
    ap.add_argument("--z0", type=float, default=50.0, help="reference impedance")
    ap.add_argument("--swr", type=float, default=2.0, help="SWR target (default 2)")
    ap.add_argument("--no-match", action="store_true",
                    help="skip L-network matching design")
    ap.add_argument("--no-optimize", action="store_true",
                    help="resonate only, skip band optimization")
    ap.add_argument("--evals", type=int, default=80,
                    help="max optimizer evaluations (default 80)")
    ap.add_argument("-o", "--output", help="write the design as a .ez model")
    a = ap.parse_args(argv)

    band = None
    if a.band:
        lo, hi = a.band.split(":")
        band = (float(lo), float(hi))
    goal = Goal(freq_mhz=a.freq, band=band, swr_target=a.swr, z0=a.z0,
                ground=a.ground, height_m=a.height, wire=a.wire,
                match=not a.no_match)

    print(f"designing {a.kind} for {a.freq:g} MHz "
          f"({goal.band_or_default()[0]:g}–{goal.band_or_default()[1]:g}), "
          f"{a.ground} ground, {a.wire} wire … (running the engine)")
    r = design(a.kind, goal, optimize=not a.no_optimize, max_evals=a.evals)
    print()
    print(r.narrative())
    if a.output:
        out = a.output if a.output.lower().endswith(".ez") else a.output + ".ez"
        save(r, out)
        print(f"\nsaved model: {out}   (open it with: wiresmith {out})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
