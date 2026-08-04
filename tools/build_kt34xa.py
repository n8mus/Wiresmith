"""Build a KT-34XA model from factory documentation.

Geometry: KLM KT-34XA update kit + M2 KT36XA dimension sheet (boom layout is
unchanged by the upgrade). Boom positions center-to-center from the reflector:
0, 74, 129, 188, 283, 381 inches (R, RD, FD, D1, D2, D3), 32 ft boom.

Electrical approximation (documented, honest): the linear-loading + coaxial
capacitor-tube network on each tri-band element is represented as two
parallel-LC (trap-equivalent) loads per element half. The Cs are the real
computed coaxial capacitances of the factory tubes (2πε0/ln(D/d): 3/4"x.049
over 3/8" = 100.5 pF/m -> 8"=20.4 pF ... 16"=40.9 pF); the Ls are set so each
network isolates just below its band, then the whole array is checked with the
engine. Dual driven cell: front driven fed, rear driven coupled by the crossed
3/8" phasing lines (~390 ohm, 57"). The 4:1-balun T-match is not modeled; the
model is fed directly, so absolute SWR differs from the factory curve even
when resonances land right.
"""

import math
import sys

sys.path.insert(0, "/home/jon/Wiresmith")

from wiresmith import engine, ezfile

IN = 0.0254

# ---- factory numbers ----
BOOM_POS = {"R": 0.0, "RD": 74.0, "FD": 129.0, "D1": 188.0, "D2": 283.0, "D3": 381.0}
# element half-lengths, in: main-strap point ~96" + KT36XA per-element 20m dims
HALF = {"R": 155.5, "RD": 145.5, "FD": 141.5, "D1": 149.0, "D2": 96.125, "D3": 147.5}
# coaxial capacitor values, pF (per factory tube lengths; 2.55 pF/in)
C10 = {"R": 25.5, "RD": 23.0, "FD": 20.4, "D1": 20.4, "D3": 20.4}   # 10/9/8"
C15 = 40.9                                                           # 16" all

H = 0.0                       # free space first; user sets height in the app


def build(l10_uh: float, l15_uh: float, pos10_in: float, pos15_in: float,
          tip_scale: float = 1.0) -> ezfile.Model:
    m = ezfile.Model(title="KLM KT-34XA 32ft boom", freq_mhz=14.175,
                     ground="F", units="F")
    m.wires, m.sources, m.loads, m.tlines = [], [], [], []

    def add_element(name, segs=31):
        x = BOOM_POS[name] * IN
        half = HALF[name] * IN * (tip_scale if name != "D2" else 1.0)
        m.wires.append(ezfile.Wire((x, -half, H), (x, half, H), 0.022, segs))
        w = len(m.wires)
        if name != "D2":                     # tri-band loading, both halves
            for pct_off in (+1, -1):
                for pos_in, c_pf, l_uh in ((pos10_in, C10[name], l10_uh),
                                           (pos15_in, C15, l15_uh)):
                    pct = 50.0 + pct_off * (pos_in / HALF[name]) * 50.0
                    m.loads.append(ezfile.Load(
                        w, pct, "RLC", r=0.0, l=l_uh * 1e-6, c=c_pf * 1e-12,
                        rlc_config="P"))
        return w

    for name in ("R", "RD", "FD", "D1", "D2", "D3"):
        w = add_element(name)
        if name == "FD":
            m.sources = [ezfile.Source(w, 50.0, 1.0, 0.0, "V")]
            fd = w
        elif name == "RD":
            rd = w
    # crossed phasing lines: two 3/8" tubes, ~4.75" apart, 57" long
    m.tlines = [ezfile.TransLine(rd, 50.0, fd, 50.0, 390.0, 57 * IN, None,
                                 1.0, True)]
    m.ltype = "RLC"
    return m


def band_swr(m, z0=50.0):
    out = {}
    for band, freqs in (("20m", (14.0, 14.175, 14.35)),
                        ("15m", (21.0, 21.2, 21.45)),
                        ("10m", (28.0, 28.5, 29.0))):
        zs = [engine.impedance_at(m, f) for f in freqs]
        out[band] = [(f, z, engine.swr(z, z0)) for f, z in zip(freqs, zs)]
    return out


def show(res):
    for band, rows in res.items():
        cells = "  ".join(f"{f:g}: {z.real:5.1f}{z.imag:+6.1f}j SWR{s:6.2f}"
                          for f, z, s in rows)
        print(f"  {band}: {cells}")


if __name__ == "__main__":
    args = [float(a) for a in sys.argv[1:]] or [1.45, 1.45, 91.0, 122.0, 1.0]
    m = build(*args)
    warns = engine.geometry_warnings(m)
    for w in warns:
        print("warn:", w)
    show(band_swr(m))
