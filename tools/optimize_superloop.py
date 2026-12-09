"""Optimize the Super Mini-Loop shape for one 80 m frequency under a height cap.

Free (feet): top height (<= --max-height), top half A-B, ladder B-G, and the
feed drop below the top (so the slopers A-E = hypot(A-B, drop)).
Constraints: feed >= 1 ft below the ladder's shorted end G-H (the cord to the
balun), feed >= --min-feed ft above ground, A-B <= --max-ab.
Held: 450 ohm / VF 0.91 ladder line (shorted stub), #12 copper, 4" gaps,
average ground, SWR referenced to 200 ohm (4:1 balun into 50 ohm coax).

Objective (minimised), all real engine runs:
    - G30                      dBi at 30 deg elevation, best azimuth (DX-ish)
    - 0.3 * Gpeak              peak gain
    + 4 * (SWRedge - 1)        worst SWR at f0 +/- 100 kHz (2:1 width proxy)
    + 20 * max(0, SWR0 - 1.15) SWR at f0 must be ~ matched
Differential evolution (scipy, all cores), then the winner is re-measured with
a full 2:1 sweep and the hemisphere pattern, and at finer segmentation.

Usage: python tools/optimize_superloop.py 3.921 [3.853 ...] [--max-height 60]
                                          [--save] [--maxiter 40]
"""

from __future__ import annotations

import argparse
import math
import pathlib
import sys
import time

import numpy as np
from scipy.optimize import differential_evolution

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import build_superloop as b  # noqa: E402
from wiresmith import engine, ezfile, necdeck, necout, segcheck  # noqa: E402

Z0 = 200.0
OPT_FTOP = 8.0          # segmentation frequency while searching (80 m only)
FINAL_FTOP = 18.168     # the published models' segmentation
CFG = dict(max_height=60.0, min_feed=8.0, max_ab=75.0, cord=1.0)


def model(x, f0, ftop=OPT_FTOP):
    top, ab, bg, drop = x
    b.F_TOP_MHZ = ftop
    m = b.build("stub", top_ft=top, ab_ft=ab, bg_ft=bg, ae_ft=math.hypot(ab, drop))
    m.freq_mhz = f0
    return m


def feasible(x) -> float:
    """0 if OK, else how far outside (feet) — used as a penalty."""
    top, ab, bg, drop = x
    v = 0.0
    v += max(0.0, top - CFG["max_height"])
    v += max(0.0, (bg + CFG["cord"]) - drop)                 # feed below G-H
    v += max(0.0, CFG["min_feed"] - (top - drop))            # feed off ground
    v += max(0.0, ab - CFG["max_ab"])
    return v


def pattern(m, step_az=10):
    """(peak dBi, takeoff deg, best dBi @ 30 deg, best dBi @ 20 deg, Z at f0)."""
    rp = f"RP 0 91 {360 // step_az + 1} 1000 0 0 1 {step_az}"
    text = engine._run_deck(necdeck.generate(m, rp_card=rp))
    z = engine.source_impedances(m, text)[0]
    pts = necout.parse_far_field(text)[0]
    best = max(pts, key=lambda p: p.total_db)
    g30 = max(p.total_db for p in pts if abs(p.theta - 60.0) < 0.01)
    g20 = max(p.total_db for p in pts if abs(p.theta - 70.0) < 0.01)
    return best.total_db, 90.0 - best.theta, g30, g20, z


def score(x, f0):
    pen = feasible(x)
    if pen > 0:
        return 100.0 + 10 * pen
    try:
        m = model(x, f0)
        gpk, _to, g30, _g20, z = pattern(m)
        s0 = engine.swr(z, Z0)
        se = max(engine.swr(engine.impedance_at(m, f0 + d), Z0) for d in (-0.1, 0.1))
    except Exception:
        return 200.0
    se = min(se, 10.0)
    return -g30 - 0.3 * gpk + 4.0 * (se - 1.0) + 20.0 * max(0.0, min(s0, 10.0) - 1.15)


def two_to_one(m, f0, half=0.3, n=61):
    fs = np.linspace(f0 - half, f0 + half, n)
    sw = np.array([engine.swr(engine.impedance_at(m, f), Z0) for f in fs])
    i0 = int(np.argmin(abs(fs - f0)))
    if sw[i0] > 2.0:
        return None, None
    lo = hi = i0
    while lo > 0 and sw[lo - 1] <= 2.0:
        lo -= 1
    while hi < n - 1 and sw[hi + 1] <= 2.0:
        hi += 1

    def cross(a, c):
        return fs[a] + (2.0 - sw[a]) / (sw[c] - sw[a]) * (fs[c] - fs[a])

    return (cross(lo, lo - 1) if lo > 0 else fs[0]), (cross(hi, hi + 1) if hi < n - 1 else fs[-1])


def report(x, f0, ftop=FINAL_FTOP):
    m = model(x, f0, ftop)
    gpk, to, g30, g20, z = pattern(m, step_az=5)
    lo, hi = two_to_one(m, f0)
    top, ab, bg, drop = x
    return dict(m=m, top=top, ab=ab, bg=bg, drop=drop, ae=math.hypot(ab, drop),
                feed=top - drop, gh=top - bg, span=2 * ab + 4 / 12,
                wire=2 * (ab + bg + math.hypot(ab, drop)), z=z, swr=engine.swr(z, Z0),
                lo=lo, hi=hi, gpk=gpk, to=to, g30=g30, g20=g20)


def show(tag, r):
    bw = f"{(r['hi'] - r['lo']) * 1000:.0f} kHz ({r['lo']:.3f}-{r['hi']:.3f})" if r["lo"] else "none"
    print(f"  {tag}: top {r['top']:.1f} ft, A-B {r['ab']:.2f}, ladder {r['bg']:.2f}, "
          f"slopers {r['ae']:.2f} ft; span {r['span']:.1f}, feed {r['feed']:.1f}, "
          f"G-H {r['gh']:.1f} ft, wire {r['wire']:.0f} ft")
    print(f"      Z {r['z'].real:.1f}{r['z'].imag:+.1f}j SWR {r['swr']:.2f}; 2:1 {bw}; "
          f"peak {r['gpk']:.2f} dBi @ {r['to']:.0f}°; {r['g30']:.2f} dBi @ 30°, "
          f"{r['g20']:.2f} dBi @ 20°")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("freqs", nargs="+", type=float)
    ap.add_argument("--max-height", type=float, default=60.0)
    ap.add_argument("--max-ab", type=float, default=75.0)
    ap.add_argument("--min-feed", type=float, default=8.0)
    ap.add_argument("--maxiter", type=int, default=40)
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--label", default="model 2")
    a = ap.parse_args()
    CFG.update(max_height=a.max_height, max_ab=a.max_ab, min_feed=a.min_feed)
    H = a.max_height
    bounds = [(H * 0.6, H), (30.0, a.max_ab), (5.0, H - a.min_feed - 1), (6.0, H - a.min_feed)]
    for f0 in a.freqs:
        t = time.time()
        r = differential_evolution(score, bounds, args=(f0,), maxiter=a.maxiter, popsize=12,
                                   tol=1e-3, seed=1, polish=False, workers=-1,
                                   updating="deferred", init="sobol")
        x = r.x
        print(f"\n=== {f0} MHz, top <= {H:g} ft: score {r.fun:.2f} after {r.nfev} runs "
              f"({time.time() - t:.0f} s) ===")
        fine = report(x, f0)
        show("best", fine)
        coarse = report(x, f0, OPT_FTOP)
        print(f"      search segmentation gave Z {coarse['z'].real:.1f}{coarse['z'].imag:+.1f}j "
              f"SWR {coarse['swr']:.2f}, 30° {coarse['g30']:.2f} dBi (convergence check)")
        issues = segcheck.check(fine["m"], f0 - 0.3, f0 + 0.3)
        print(f"      segmentation: {'clean' if not issues else issues[0]}")
        if a.save:
            m = fine["m"]
            m.title = f"Super Mini-Loop {f0:.3f} MHz {H:g}ft"
            m.swr_start, m.swr_stop, m.swr_steps = round(f0 - 0.15, 3), round(f0 + 0.15, 3), 31
            out = ROOT / "antenna models" / f"Super Mini-Loop {f0:.3f} MHz {H:g} ft {a.label}.ez"
            ezfile.write(m, str(out))
            print(f"      saved {out.name}")
        print("      x =", [round(v, 3) for v in x], flush=True)


if __name__ == "__main__":
    main()
