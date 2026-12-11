"""N8EM's tower as a shunt-fed 160 m vertical, as an .EZ model.

Wilson MT-61 crank-up at 53 ft, mast to ~61 ft, KLM KT34XA at 54 ft (1 ft up the mast) (32 ft
boom, six elements ~29-35 ft) and M2 6M5X at the mast top (20 ft boom, five
~9.5 ft elements) — the beams are the top hat (elements modelled bonded to
their booms). Gamma feed: the whole tower turns on its base rotator, so the gamma
wire hangs from the KT34XA boom at 54 ft (beam parked on one heading, wire
stored when off 160 m) down to the ground bus, the source at the gamma's foot with a series
capacitor (the 2-500 pF vacuum variable).

Ground: EZNEC's MININEC-type real ground (perfect ground for the currents and
feed impedance, real soil for the far field) plus a series resistor in the one
wire from the ground bus to earth, standing for the radial field's loss — NEC-2 cannot compute the
loss of radials on or in the soil. Typical 160 m values, average soil:
16 x 50 ft ~18 ohm, 32 x 50 ft ~12, 60 x 130 ft ~4.

SWR is referenced to 75 ohm (RG-11, the station's feedline).

Usage: python tools/shuntfed_tower.py [--rground 12] [--f 1.85] [--save]
"""

from __future__ import annotations

import argparse
import math
import pathlib
import sys

from scipy.optimize import minimize

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wiresmith import engine, ezfile, segcheck  # noqa: E402
from wiresmith.ezfile import Load, Medium, Model, Source, Wire  # noqa: E402

FT = 0.3048
ZLINE = 75.0
TOWER, YAGI, MAST = 53.0, 54.0, 61.0
KT34XA = [(-16, 35), (-9, 34), (-3, 33), (4, 31), (10, 30), (16, 29)]  # (boom ft, element ft)
SIXM = [-10, -5, 0, 5, 10]


def build(arm_ft=2.2, c_pf=145.0, rground=12.0, f=1.85, gamma_dia_m=0.00205, seg_f=12.0, tower_ft=TOWER):
    """The gamma wire hangs from the KT34XA boom `arm_ft` out from the mast
    (the whole MT-61 turns on its base rotator, so the beam is set to one
    heading and the wire stored when off 160 m) down to the ground bus."""
    TOWER, YAGI, MAST = tower_ft, tower_ft + 1.0, tower_ft + 8.0   # crank height moves all three
    m = Model(title="160m shunt-fed tower", freq_mhz=f, units="F")
    w = []

    def wire(a, b, dia_m, per_wl=100, nmin=1):
        L = math.dist(a, b) * FT            # metres, as the wavelength
        n = max(nmin, math.ceil(L / (299.792458 / seg_f) * per_wl))
        w.append(Wire(tuple(c * FT for c in a), tuple(c * FT for c in b), dia_m, n))
        return len(w)

    # Ground bus 2 ft up: the tower base and the gamma's foot both stand on it,
    # and ONE wire (wire 1) takes it down to earth and carries the radial
    # field's loss resistor. Only the radiating current reaches the ground; the
    # gamma's circulating (stub) current goes up the gamma, down the tower and
    # closes through the bus, as it does through a real tower's ground.
    B, d = 2.0, arm_ft
    t1 = wire((d / 2, 0, 0), (d / 2, 0, B), 0.01, nmin=1)
    wire((0, 0, B), (d / 2, 0, B), 0.01, nmin=1)
    wire((d / 2, 0, B), (d, 0, B), 0.01, nmin=1)
    wire((0, 0, B), (0, 0, TOWER), 0.24, per_wl=40, nmin=4)  # segs >= 4x radius
    wire((0, 0, TOWER), (0, 0, YAGI), 0.05, per_wl=40)   # 1 ft: one segment
    wire((0, 0, YAGI), (0, 0, MAST), 0.05)
    # KT34XA boom along X (split where the gamma hangs), elements along Y
    xs = sorted(set([-16, 16, 0, d] + [x for x, _ in KT34XA]))
    for a, b in zip(xs, xs[1:]):
        if b - a > 0.05:
            wire((a, 0, YAGI), (b, 0, YAGI), 0.05)
    for x, L in KT34XA:
        wire((x, -L / 2, YAGI), (x, L / 2, YAGI), 0.016)
    for a, b in zip(SIXM, SIXM[1:]):
        wire((a, 0, MAST), (b, 0, MAST), 0.032)
    for x in SIXM:
        wire((x, -4.75, MAST), (x, 4.75, MAST), 0.01)
    # gamma wire: source + series capacitor at its foot
    g = wire((d, 0, B), (d, 0, YAGI), gamma_dia_m, nmin=11)
    m.wires = w
    m.sources = [Source(g, 0.1, 1.0, 0.0)]
    m.loads = [Load(g, 0.1, "RLC", r=0.02, c=c_pf * 1e-12, rlc_config="S"),
               Load(t1, 50.0, "Z", z=complex(rground, 0.0))]
    m.ground, m.ganal, m.media = "R", "M", [Medium(0.005, 13.0)]
    m.swr_z0 = ZLINE
    return m


def tune(rground, f):
    """Arm length and series capacitor for a 75 ohm match at f, the gamma
    tapped at the TOWER TOP (a tubular crank-up's sections nest, so nothing
    can clamp lower down)."""
    def err(v):
        if not (1.0 < v[0] < 15.5 and 5.0 < v[1] < 1000.0):
            return 10.0
        try:
            z = engine.impedance_at(build(v[0], v[1], rground, f), f)
        except engine.EngineError:
            return 10.0
        return abs((z - ZLINE) / (z + ZLINE))
    r = minimize(err, [2.2, 145.0], method="Nelder-Mead",
                 options=dict(xatol=0.02, fatol=1e-5, maxiter=200))
    return r.x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rground", type=float, default=12.0)
    ap.add_argument("--f", type=float, default=1.85)
    ap.add_argument("--save", action="store_true")
    a = ap.parse_args()
    arm, c = tune(a.rground, a.f)
    arm = round(arm * 10) / 10
    r = minimize(lambda v: abs(engine.swr(engine.impedance_at(
        build(arm, v[0], a.rground, a.f), a.f), ZLINE) - 1), [c], method="Nelder-Mead")
    c = round(float(r.x[0]), 1)
    m = build(arm, c, a.rground, a.f)
    z = engine.impedance_at(m, a.f)
    print(f"gamma hung from the KT34XA boom ({YAGI:g} ft) {arm:g} ft out, series {c:g} pF,"
          f" ground loss {a.rground:g} ohm: Z {z.real:.1f}{z.imag:+.1f}j, SWR {engine.swr(z, ZLINE):.2f} on RG-11")
    issues = segcheck.check(m, 1.8, 2.0)
    print("  segmentation:", "clean" if not issues else issues[:2])
    if a.save:
        rad = {18.0: "16 radials", 12.0: "32 radials", 4.0: "60 radials"}.get(a.rground, f"Rg {a.rground:g}")
        m.title = f"160m shunt tower boom {arm:g}ft"[:30]
        m.swr_start, m.swr_stop, m.swr_steps = 1.8, 2.0, 41
        out = ROOT / "antenna models" / (f"160m Shunt-Fed Tower - MT-61 53ft + KT34XA + 6M5X, "
                                          f"gamma off boom {arm:g}ft out, {c:g}pF, {rad}, RG-11.ez")
        ezfile.write(m, str(out))
        print("  saved", out.name)


if __name__ == "__main__":
    main()
