"""Resize the Super Mini-Loop for a target 80/75 m frequency.

Held fixed: the 80 ft top, the 4" gaps, the ladder line (450 ohm / VF 0.91,
modelled as the shorted stub), and the published 1.89 ft drop from the
ladder's shorted end G-H down to the feed (the cord to the balun) — so the
sloper A-E follows from the top A-B and the ladder B-G.

Free: A-B (the top half) and B-G (the ladder). Matching 200 ohm (the 4:1
balun into 50 ohm coax) at one frequency leaves a whole family of (A-B, B-G)
pairs — a longer top wants a shorter ladder — so for each A-B the ladder is
solved for the lowest SWR at the target, then the family member with the
widest 2:1 bandwidth around the target wins (SWR at the target must be
<= 1.1).
80 m only: other bands are checked afterwards, not optimized for. Every number is a real engine run.

Usage: python tools/optimize_superloop.py 3.921 3.853 3.525 [--save]
"""

from __future__ import annotations

import argparse
import math
import pathlib
import sys

import numpy as np
from scipy.optimize import minimize_scalar

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import build_superloop as b  # noqa: E402
from wiresmith import engine, ezfile  # noqa: E402

GAP_FT = math.sqrt(59.0 ** 2 - 49.75 ** 2) - (29 + 10 / 12)   # 1.89 ft
Z0 = 200.0


def model(ab: float, bg: float, f0: float | None = None):
    m = b.build("stub", ab_ft=ab, bg_ft=bg, ae_ft=math.hypot(ab, bg + GAP_FT))
    if f0:
        m.freq_mhz = f0
    return m


def swr_at(ab, bg, f):
    try:
        return engine.swr(engine.impedance_at(model(ab, bg), f), Z0)
    except ValueError:          # geometry impossible (below ground)
        return 1e3


def bandwidth(ab, bg, f0, half=0.2, n=41):
    """2:1 span (MHz) containing f0, and the sweep (f, swr)."""
    fs = np.linspace(f0 - half, f0 + half, n)
    sw = [engine.swr(engine.impedance_at(model(ab, bg), f), Z0) for f in fs]
    i0 = int(np.argmin(abs(fs - f0)))
    if sw[i0] > 2.0:
        return 0.0, None, None
    def edge(step):
        k = i0
        while 0 <= k + step < n and sw[k + step] <= 2.0:
            k += step
        j = k + step
        if 0 <= j < n:
            t = (2.0 - sw[k]) / (sw[j] - sw[k])
            return fs[k] + t * (fs[j] - fs[k])
        return fs[k]          # still under 2:1 at the sweep's edge
    lo, hi = edge(-1), edge(1)
    return hi - lo, lo, hi


def best_ladder(ab, f0):
    r = minimize_scalar(lambda bg: swr_at(ab, bg, f0), bounds=(5.0, 75.0),
                        method="bounded", options={"xatol": 0.02})
    return r.x, r.fun


MAX_SWR = 1.1


def optimize(f0: float, abs_ft=None):
    abs_ft = abs_ft if abs_ft is not None else np.arange(46.0, 66.1, 2.0)
    rows = []
    for ab in abs_ft:
        bg, s = best_ladder(ab, f0)
        if s > MAX_SWR:
            rows.append((ab, bg, s, 0.0, None, None)); continue
        bw, lo, hi = bandwidth(ab, bg, f0)
        rows.append((ab, bg, s, bw, lo, hi))
    good = [r for r in rows if r[2] <= MAX_SWR]
    if not good:
        return rows, None
    k = max(range(len(good)), key=lambda i: good[i][3])
    # refine A-B around the winner at 0.25 ft
    ab0 = good[k][0]
    fine = []
    for ab in np.arange(ab0 - 1.75, ab0 + 1.76, 0.25):
        bg, s = best_ladder(ab, f0)
        if s <= MAX_SWR:
            bw, lo, hi = bandwidth(ab, bg, f0)
            fine.append((ab, bg, s, bw, lo, hi))
    win = max(fine or [good[k]], key=lambda r: r[3])
    return rows, win


def describe(ab, bg, f0):
    m = model(ab, bg, f0)
    ae = math.hypot(ab, bg + GAP_FT)
    z = engine.impedance_at(m, f0)
    feed = 80.0 - (bg + GAP_FT)
    rows = engine.band_summary(m, [("80 m", f0)], z0=Z0)
    return dict(ab=ab, bg=bg, ae=ae, span=2 * ab + 4 / 12, feed=feed,
                ladder_end=80.0 - bg, wire=2 * (ab + ae + bg), z=z, rows=rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("freqs", nargs="+", type=float)
    ap.add_argument("--save", action="store_true")
    a = ap.parse_args()
    for f0 in a.freqs:
        rows, win = optimize(f0)
        print(f"\n=== {f0} MHz — family of 200-ohm matches (A-B, best ladder) ===")
        print(f"{'A-B ft':>7} {'B-G ft':>7} {'SWR':>5} {'2:1 kHz':>8}  range")
        for ab, bg, s, bw, lo, hi in rows:
            rng = f"{lo:.3f}-{hi:.3f}" if lo else ""
            print(f"{ab:7.2f} {bg:7.2f} {s:5.2f} {bw * 1000:8.0f}  {rng}")
        if not win:
            print("no match found"); continue
        ab, bg, s, bw, lo, hi = win
        d = describe(ab, bg, f0)
        (r80,) = d["rows"]
        print(f"BEST: A-B {ab:.2f} ft, ladder B-G {bg:.2f} ft, sloper A-E {d['ae']:.2f} ft; "
              f"span {d['span']:.1f} ft, feed {d['feed']:.1f} ft, wire {d['wire']:.0f} ft")
        print(f"  {f0} MHz: Z {d['z'].real:.1f}{d['z'].imag:+.1f}j SWR {s:.2f}, "
              f"2:1 {bw * 1000:.0f} kHz ({lo:.3f}-{hi:.3f}), peak {r80.peak_dbi:.2f} dBi "
              f"@ {r80.takeoff_deg:.0f}°")
        if a.save:
            m = model(ab, bg, f0)
            m.title = f"Super Mini-Loop {f0:.3f} MHz"
            m.swr_start, m.swr_stop, m.swr_steps = round(f0 - 0.15, 3), round(f0 + 0.15, 3), 31
            out = ROOT / "antenna models" / f"Super Mini-Loop {f0:.3f} MHz model 1.ez"
            ezfile.write(m, str(out))
            print(f"  saved {out.name}")


if __name__ == "__main__":
    main()
