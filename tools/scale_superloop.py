"""Size the Super Mini-Loop for an 80 m frequency by SCALING it (EZNEC's
Scale Wires): the whole antenna, ladder stub included, grows about the middle
of the top wire, so the top stays at 80 ft and everything else keeps the
published proportions. A 1-D search on the factor finds the lowest SWR
(re 200 ohm: 4:1 balun into 50 ohm coax) at the target frequency.

Usage: python tools/scale_superloop.py 3.921 3.853 3.525 [--save]
Saves "Super Mini-Loop - 80ft top, scaled for <f> MHz.ez" in antenna models/.
"""

from __future__ import annotations

import argparse
import copy
import math
import pathlib
import sys

import numpy as np
from scipy.optimize import minimize_scalar

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import build_superloop as b  # noqa: E402
from wiresmith import engine, ezfile, scale, segcheck  # noqa: E402

FT = 0.3048
Z0 = 200.0
TOP = (0.0, 0.0, 80.0 * FT)
BASE = b.build("stub")                     # published dimensions, tapered


def scaled(k: float, f0: float | None = None):
    m = copy.deepcopy(BASE)
    scale.scale_wires(m, k, axes=(True, False, True), center=TOP, tl_lengths=True)
    if f0:
        m.freq_mhz = f0
    return m


def swr(m, f):
    return engine.swr(engine.impedance_at(m, f), Z0)


def two_to_one(m, f0, half=0.25, n=51):
    fs = np.linspace(f0 - half, f0 + half, n)
    sw = np.array([swr(m, f) for f in fs])
    i = int(np.argmin(sw))
    inside = sw <= 2.0
    if not inside[i]:
        return fs[i], sw[i], None, None
    lo = hi = i
    while lo > 0 and inside[lo - 1]:
        lo -= 1
    while hi < n - 1 and inside[hi + 1]:
        hi += 1

    def cross(a, c):
        return fs[a] + (2.0 - sw[a]) / (sw[c] - sw[a]) * (fs[c] - fs[a])

    flo = cross(lo, lo - 1) if lo > 0 else fs[0]
    fhi = cross(hi, hi + 1) if hi < n - 1 else fs[-1]
    return fs[i], sw[i], flo, fhi


def dims(k: float) -> dict:
    ab, bg, ae = b.AB * k / FT, b.BG * k / FT, b.AE * k / FT
    drop = math.sqrt(ae ** 2 - ab ** 2)
    return dict(ab=ab, bg=bg, ae=ae, gap_in=4.0 * k, span=2 * ab + 4 * k / 12,
                feed=80 - drop, ladder_end=80 - bg, wire=2 * (ab + bg + ae))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("freqs", nargs="+", type=float)
    ap.add_argument("--save", action="store_true")
    a = ap.parse_args()
    fmin, smin, *_ = two_to_one(BASE, 3.95)
    print(f"published size: lowest SWR {smin:.2f} at {fmin:.3f} MHz")
    for f0 in a.freqs:
        k0 = fmin / f0
        r = minimize_scalar(lambda k: swr(scaled(k), f0), bounds=(k0 * 0.9, k0 * 1.1),
                            method="bounded", options={"xatol": 1e-4})
        k = r.x
        m = scaled(k, f0)
        z = engine.impedance_at(m, f0)
        fbest, sbest, lo, hi = two_to_one(m, f0)
        d = dims(k)
        (row,) = engine.band_summary(m, [("80 m", f0)], z0=Z0)
        issues = segcheck.check(m, 3.5, 18.168)
        print(f"\n=== {f0} MHz: scale {k:.4f} ({(k - 1) * 100:+.2f} %) ===")
        print(f"  top A-B / C-D  {d['ab']:6.2f} ft each   (span {d['span']:.1f} ft at 80 ft)")
        print(f"  ladder B-G     {d['bg']:6.2f} ft         (shorted end at {d['ladder_end']:.1f} ft)")
        print(f"  slopers A-E    {d['ae']:6.2f} ft each   (feed at {d['feed']:.1f} ft)")
        print(f"  total wire     {d['wire']:6.0f} ft;  gaps {d['gap_in']:.1f}\"")
        print(f"  {f0} MHz: Z {z.real:.1f} {z.imag:+.1f}j, SWR {engine.swr(z, Z0):.2f};"
              f" lowest {sbest:.2f} @ {fbest:.3f}")
        if lo:
            print(f"  2:1 from {lo:.3f} to {hi:.3f} MHz ({(hi - lo) * 1000:.0f} kHz)")
        print(f"  peak {row.peak_dbi:.2f} dBi @ {row.takeoff_deg:.0f}° elevation")
        print(f"  segmentation check: {'clean' if not issues else '; '.join(map(str, issues))}")
        if a.save:
            m.title = f"Super Loop 80ft scaled {f0:.3f}"  # .EZ titles hold 30 chars
            m.swr_start, m.swr_stop, m.swr_steps = round(f0 - 0.15, 3), round(f0 + 0.15, 3), 31
            out = ROOT / "antenna models" / f"Super Mini-Loop - 80ft top, scaled for {f0:.3f} MHz.ez"
            ezfile.write(m, str(out))
            print(f"  saved {out.name}")


if __name__ == "__main__":
    main()
