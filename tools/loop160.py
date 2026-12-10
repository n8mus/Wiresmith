"""160 m horizontal loop for the Saginaw, MI QTH — built and optimized for
160 AND 80 m, local (overhead) and DX (Europe ~50°, VK/ZL ~255°) together.

Site: a rectangle at most 160 ft east-west (X) by 135 ft north-south (Y),
top <= 60 ft, fed with 75 ohm RG-11 through a 1:1 / 1.5:1 / 2:1 / 4:1
balun (SWR referenced to 75 x ratio). X = east, Y = north, so a compass
bearing B is NEC phi = 90 - B.

Free: E-W length, N-S length, height, feed point (anywhere on the
perimeter), balun ratio (each ratio searched separately).
Score (lower is better), per band at its target frequency:
    - 1.0 x mean dBi at 20° elevation toward Europe (50°) and VK/ZL (255°)
    - 0.5 x dBi straight up (local / NVIS)
    - 0.3 x weakest dBi at 30° elevation, any azimuth (US coverage, no deep nulls)
    + 3 x (worst SWR at the band-segment edges - 1)
    + 10 x (SWR at target over 1.5)

Usage: python tools/loop160.py [--f160 1.85] [--f80 3.853] [--ratios 1,1.5,2,4]
                               [--maxiter 40] [--save]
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

from wiresmith import engine, ezfile, necdeck, necout, segcheck, shapes  # noqa: E402
from wiresmith.ezfile import Medium, Model, Source  # noqa: E402

FT = 0.3048
ZLINE = 75.0                    # RG-11
MAX_EW, MAX_NS, MAX_H = 160.0, 135.0, 60.0
EU_BRG, VK_BRG = 50.0, 255.0
SEG_F = 4.0                     # segment for 80 m (40 per wavelength)
CFG = dict(f160=1.85, f80=3.853, e160=(1.80, 1.90), e80=(3.75, 3.95))


def phi(bearing):
    return (90.0 - bearing) % 360.0


def build(ew_ft, ns_ft, h_ft, feed_frac, f0=1.85, gauge=12, seg_f=SEG_F, title="160m loop"):
    """Rectangle; corner 1 = SW, sides S (W->E), E, N, W. The feed sits at
    `feed_frac` of the perimeter measured from the SW corner going east."""
    pts = shapes.rectangle_points(ew_ft * FT, ns_ft * FT, "H", h_ft * FT)
    sides = [ew_ft, ns_ft, ew_ft, ns_ft]
    s = (feed_frac % 1.0) * sum(sides)
    k = 0
    while s > sides[k]:
        s -= sides[k]
        k += 1
    m = Model(title=title, freq_mhz=f0, units="F")
    m.wires = shapes.path(pts, seg_f, gauge=gauge, closed=True)
    pct = min(max(100.0 * s / sides[k], 0.5), 99.5)
    m.sources = [Source(k + 1, pct, 1.0, 0.0)]
    m.ground, m.ganal, m.media = "R", "H", [Medium(0.005, 13.0)]
    return m


def feed_text(ew_ft, ns_ft, feed_frac):
    sides = [("south", "from the SW corner going east", ew_ft),
             ("east", "from the SE corner going north", ns_ft),
             ("north", "from the NE corner going west", ew_ft),
             ("west", "from the NW corner going south", ns_ft)]
    s = (feed_frac % 1.0) * (2 * ew_ft + 2 * ns_ft)
    for name, how, L in sides:
        if s <= L:
            return f"{name} side, {s:.0f} ft {how}"
        s -= L
    return "?"


def _on_side(x, side_i):
    """[ew, ns, h, t along side i] -> [ew, ns, h, perimeter fraction]."""
    ew, ns, h, t = x
    sides = [ew, ns, ew, ns]
    s = sum(sides[:side_i]) + min(max(t, 0.0), 1.0) * sides[side_i]
    return [ew, ns, h, s / sum(sides)]


def pattern(m, f):
    m.freq_mhz = f
    text = engine._run_deck(necdeck.generate(m, rp_card="RP 0 19 73 1000 0 0 5 5"))
    z = engine.source_impedances(m, text)[0]
    pts = necout.parse_far_field(text)[0]

    def g(theta, ph):
        return next(p.total_db for p in pts
                    if abs(p.theta - theta) < 0.01 and abs((p.phi - ph) % 360) < 0.01)

    zen = max(p.total_db for p in pts if p.theta < 0.01)
    eu, vk = g(70, phi(EU_BRG)), g(70, phi(VK_BRG))
    min30 = min(p.total_db for p in pts if abs(p.theta - 60) < 0.01)
    best = max(pts, key=lambda p: p.total_db)
    return dict(z=z, zen=zen, eu=eu, vk=vk, min30=min30, peak=best.total_db,
                peak_el=90 - best.theta, peak_brg=(90 - best.phi) % 360)


def band(m, f, edges, zref):
    r = pattern(m, f)
    r["swr"] = engine.swr(r["z"], zref)
    r["edge"] = max(engine.swr(engine.impedance_at(m, e), zref) for e in edges)
    return r


def score(x, ratio):
    ew, ns, h, p = x
    try:
        m = build(ew, ns, h, p)
        tot = 0.0
        for f, e in ((CFG["f160"], CFG["e160"]), (CFG["f80"], CFG["e80"])):
            r = band(m, f, e, ZLINE * ratio)
            tot += (-(r["eu"] + r["vk"]) / 2 - 0.5 * r["zen"] - 0.3 * r["min30"]
                    + 3 * (min(r["edge"], 10) - 1) + 10 * max(0, min(r["swr"], 10) - 1.5))
        return tot
    except Exception:
        return 500.0


def sweep_2to1(m, lo, hi, zref, n=41):
    fs = np.linspace(lo, hi, n)
    sw = [engine.swr(engine.impedance_at(m, f), zref) for f in fs]
    ok = [f for f, s in zip(fs, sw) if s <= 2.0]
    return (min(sw), fs[int(np.argmin(sw))], (ok[0], ok[-1]) if ok else None)


def describe(x, ratio, tag=""):
    ew, ns, h, p = x
    m = build(ew, ns, h, p)
    zref = ZLINE * ratio
    print(f"  {tag}{ew:.1f} ft E-W x {ns:.1f} ft N-S at {h:.1f} ft, perimeter "
          f"{2 * (ew + ns):.0f} ft; feed {feed_text(ew, ns, p)}; balun {ratio:g}:1 "
          f"(SWR re {zref:g} ohm on the RG-11)")
    for name, f, e, span in (("160", CFG["f160"], CFG["e160"], (1.8, 2.0)),
                             ("80", CFG["f80"], CFG["e80"], (3.5, 4.0))):
        r = band(m, f, e, zref)
        mn, fmn, rng = sweep_2to1(m, *span, zref)
        rng_t = f"2:1 {rng[0]:.3f}-{rng[1]:.3f}" if rng else "never under 2:1"
        print(f"    {name:>3} m @ {f}: Z {r['z'].real:.0f}{r['z'].imag:+.0f}j SWR {r['swr']:.2f} "
              f"(edges {r['edge']:.2f}); best {mn:.2f} @ {fmn:.3f}, {rng_t}")
        print(f"           overhead {r['zen']:.2f} dBi | 20° EU {r['eu']:.2f}, VK/ZL {r['vk']:.2f} dBi"
              f" | weakest at 30° {r['min30']:.2f} | peak {r['peak']:.2f} dBi @ {r['peak_el']:.0f}°"
              f" el, {r['peak_brg']:.0f}°")
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--f160", type=float, default=1.85)
    ap.add_argument("--f80", type=float, default=3.853)
    ap.add_argument("--ratios", default="1,1.5,2,4")
    ap.add_argument("--maxiter", type=int, default=40)
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--feed-side", choices=["any", "south", "east", "north", "west"], default="any",
                    help="keep the feed on one side (west = nearest the shack)")
    a = ap.parse_args()
    CFG.update(f160=a.f160, f80=a.f80, e160=(a.f160 - 0.05, a.f160 + 0.05),
               e80=(a.f80 - 0.1, a.f80 + 0.1))
    print("Reference: max-size rectangle at 60 ft, fed mid-south side, 1:1")
    describe([MAX_EW, MAX_NS, MAX_H, MAX_EW / 2 / (2 * (MAX_EW + MAX_NS))], 1.0)
    bounds = [(90.0, MAX_EW), (70.0, MAX_NS), (35.0, MAX_H), (0.0, 1.0)]
    side_i = ["south", "east", "north", "west"].index(a.feed_side) if a.feed_side != "any" else None
    obj = score
    if side_i is not None:
        bounds[3] = (0.0, 1.0)          # position along that side, 0..1

        def obj(x, ratio):              # noqa: F811 — map side position -> perimeter fraction
            return score(_on_side(x, side_i), ratio)
    results = []
    for ratio in [float(r) for r in a.ratios.split(",")]:
        t = time.time()
        r = differential_evolution(obj, bounds, args=(ratio,), maxiter=a.maxiter, popsize=12,
                                   tol=1e-3, seed=1, polish=False, workers=-1,
                                   updating="deferred", init="sobol")
        if side_i is not None:
            r.x = np.array(_on_side(r.x, side_i))
        results.append((r.fun, ratio, r.x))
        print(f"\n=== balun {ratio:g}:1 — score {r.fun:.2f} ({r.nfev} runs, {time.time() - t:.0f} s) ===",
              flush=True)
        describe(r.x, ratio)
        print("    x =", [round(float(v), 4) for v in r.x], flush=True)
    results.sort(key=lambda t: t[0])
    _, ratio, x = results[0]
    print(f"\nBEST: balun {ratio:g}:1")
    m = describe(x, ratio)
    issues = segcheck.check(m, 1.8, 4.0)
    print("  segmentation:", "clean" if not issues else issues[0])
    if a.save:
        ew, ns, h, p = x
        m.title = f"160m loop {ew:.0f}x{ns:.0f} {h:.0f}ft {ratio:g}to1"
        m.freq_mhz = CFG["f160"]
        m.swr_start, m.swr_stop, m.swr_steps = 1.8, 2.0, 41
        m.swr_z0 = ZLINE * ratio
        side = "" if side_i is None else f", {a.feed_side} feed"
        out = ROOT / "antenna models" / (f"160m Horizontal Loop - {ew:.0f}x{ns:.0f}ft at {h:.0f}ft, "
                                          f"{ratio:g}to1 balun{side}, RG-11.ez")
        ezfile.write(m, str(out))
        print("  saved", out.name)


if __name__ == "__main__":
    main()
