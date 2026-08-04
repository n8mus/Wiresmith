"""KT-34XA with the FULL linear-loading line as physical geometry.

Supersedes the trap-equivalent builder (build_kt34xa.py, kept as fallback).
Per tri-band element half, straight from the KLM update-kit charts and the
M2 KT36XA drawings — every dimension chain below closes against the factory
A/B/C/D columns:

  main element (1" + 3/4" exposed, ends at main_end = 72 + D_exp)
    |- clamp strap (M-10) at main_end down to the 30" loading tube
  30" tube runs INBOARD to the C jumper strap at Cpos = anchor - C
  long 3/8" tube (72"/77") runs OUTBOARD from Cpos to Cpos+len
    floating capacitor-tube sleeve over it near caps_y (poly caps insulate):
    10M tube (8/9/10") and 15M tube (16") strapped together = a series
    C10*C15/(C10+C15) bridge between two points of the long tube
    (coaxial C from tube dimensions: 3/4" x .049 over 3/8" = 2.55 pF/in)
  B shorting strap at Bpos = anchor + B connects long tube to the 1/2" tip
  tip tube: insulated from the main element (fiberglass), spans
    main_end+2 .. anchor + A

All strap junctions land on wire ENDS (split wires at Bpos) — NEC connects
only at shared endpoints. The capacitor bridge is an LNetwork (series-C NT)
between two segments of the long tube; no coax approximation needed.

Free parameters (physical uncertainties only): s1/s2 = drop of the two
loading conductors below the element, cap_scale = end-cap fringing on the
computed coaxial C, T-match bar/gap, phasing line Z0/len.
"""

import math
import sys

sys.path.insert(0, "/home/jon/Wiresmith")

from wiresmith import engine, ezfile

IN = 0.0254

#         x_boom  Dexp  Ltube  C10pF  capsC   tip    A      B      C
DIMS = {
    "R":  (0.0,   18.0, 77.0,  25.5,  28.75,  59.0,  61.5,  47.5,  27.75),
    "RD": (74.0,  20.0, 77.0,  23.0,  28.5,   51.0,  53.0,  47.75, 27.25),
    "FD": (129.0, 18.0, 72.0,  20.4,  28.0,   41.0,  43.75, 43.0,  26.75),
    "D1": (188.0, 20.0, 72.0,  20.4,  27.75,  51.0,  53.5,  43.5,  27.0),
    "D3": (381.0, 20.0, 72.0,  20.4,  27.0,   51.0,  53.0,  44.0,  26.0),
}
D2_X, D2_HALF = 283.0, 96.125
C15_PF = 40.9

DIA_MAIN, DIA_TIP, DIA_TUBE = 0.022, 0.0127, 0.0095
H = 0.0
PITCH = 7.5 * IN                       # target segment length everywhere


def _segs(length_m, odd=False):
    n = max(1, round(length_m / PITCH))
    return (n | 1) if odd else n


def build(s1_in: float = 3.0, s2_in: float = 5.5, cap_scale: float = 1.0,
          bar_in: float = 26.0, rod_gap_in: float = 4.5,
          tl_z0: float = 435.0, tl_len_in: float = 57.0,
          feed: str = "balun", tip_scale: float = 1.0,
          topo: str = "cross", single: str | None = None) -> ezfile.Model:
    """topo — capacitor-sleeve interpretation of the factory drawings:
      'same'   both sleeves on the long tube, bridging 12" of it
      'cross'  sleeves on the two folded-line conductors, bridged at caps_y
      'elem'   sleeve bonded to the main-element end, C to the long tube
      'tipser' progressive band switch: no B-strap wire; C10 couples the
               main element end to the long tube, C15 couples the long
               tube to the tip at the B position
    single — build just that one element, direct-fed, no T-match/phasing
    (isolates element physics for topology identification)."""
    m = ezfile.Model(title="KLM KT-34XA full loading line", freq_mhz=14.175,
                     ground="F", units="F")
    m.wires, m.sources, m.loads, m.tlines, m.lnets = [], [], [], [], []

    def W(p1, p2, dia, segs):
        m.wires.append(ezfile.Wire(p1, p2, dia, max(1, segs)))
        return len(m.wires)

    def element(name):
        x_in, dexp, ltube, c10, capsc, _tip, a_dim, b_dim, c_dim = DIMS[name]
        x = x_in * IN
        main_end = (72.0 + dexp) * IN
        anchor = main_end
        cpos = anchor - c_dim * IN
        lend = cpos + ltube * IN
        bpos = anchor + b_dim * IN
        tip_in = main_end + 2.0 * IN
        tip_end = (anchor + a_dim * IN) * tip_scale
        caps_y = cpos + capsc * IN
        z1, z2 = H - s1_in * IN, H - s2_in * IN

        # main element, continuous through centre (FD is split by the caller)
        if name == "FD":
            bar = bar_in * IN
            wl = W((x, -main_end, H), (x, -bar, H), DIA_MAIN, _segs(main_end - bar))
            wc = W((x, -bar, H), (x, bar, H), DIA_MAIN, _segs(2 * bar, odd=True))
            wr = W((x, bar, H), (x, main_end, H), DIA_MAIN, _segs(main_end - bar))
            centre = wc
        else:
            centre = W((x, -main_end, H), (x, main_end, H), DIA_MAIN,
                       _segs(2 * main_end, odd=True))

        def series_c(w1, pct1, w2, pct2, c_pf):
            m.lnets.append(ezfile.LNetwork(
                w1, pct1, w2, pct2, "RLC",
                b1_r=0.0, b1_l=0.0, b1_c=c_pf * 1e-12, b1_cfg="S",
                b2_r=0.0, b2_l=0.0, b2_c=0.0, b2_cfg="P"))   # shunt open

        for sgn in (-1.0, 1.0):
            def y(v):                                  # mirrored coordinate
                return sgn * v
            # 30" tube: C strap position up to the clamp at the main-element end
            t30 = W((x, y(cpos), z1), (x, y(main_end), z1), DIA_TUBE,
                    _segs(main_end - cpos))
            # clamp strap: main end -> 30" tube end
            W((x, y(main_end), H), (x, y(main_end), z1), DIA_TUBE, 1)
            # long tube, split at the B strap
            tl1 = W((x, y(cpos), z2), (x, y(bpos), z2), DIA_TUBE,
                    _segs(bpos - cpos))
            W((x, y(bpos), z2), (x, y(lend), z2), DIA_TUBE, _segs(lend - bpos))
            # C strap: 30" tube inboard end -> long tube inboard end
            W((x, y(cpos), z1), (x, y(cpos), z2), DIA_TUBE, 1)
            # tip, split at the B strap
            tp1 = W((x, y(tip_in), H), (x, y(bpos), H), DIA_TIP,
                    _segs(bpos - tip_in))
            W((x, y(bpos), H), (x, y(tip_end), H), DIA_TIP,
              max(1, _segs(tip_end - bpos)))
            if topo != "tipser":
                # B strap: long tube -> tip
                W((x, y(bpos), z2), (x, y(bpos), H), DIA_TUBE, 1)

            cnet = c10 * C15_PF / (c10 + C15_PF) * cap_scale
            plong = (caps_y - cpos) / (bpos - cpos) * 100.0
            pmain = (50.0 + sgn * min(caps_y, main_end - 0.05)
                     / main_end * 50.0) if name != "FD" else 97.0
            if topo == "same":
                p2 = (caps_y + 8 * IN - cpos) / (bpos - cpos) * 100.0
                series_c(tl1, plong, tl1, p2, cnet)
            elif topo == "cross":
                p30 = min(97.0, (caps_y - cpos) / (main_end - cpos) * 100.0)
                series_c(t30, p30, tl1, plong, cnet)
            elif topo == "elem":
                if name == "FD":
                    series_c(wl if sgn < 0 else wr,
                             3.0 if sgn < 0 else 97.0, tl1, plong, cnet)
                else:
                    series_c(centre, pmain, tl1, plong, cnet)
            elif topo == "tipser":
                pb_long = (bpos - cpos) / (bpos - cpos) * 100.0 - 2.0
                series_c(t30, 97.0, tl1, plong, c10 * cap_scale)
                series_c(tl1, pb_long, tp1, 98.0, C15_PF * cap_scale)
        return centre

    if single:
        centre = element(single)
        m.sources = [ezfile.Source(centre, 50.0, 1.0, 0.0, "V")]
        return m

    centres = {}
    for name in ("R", "RD", "FD", "D1", "D3"):
        centres[name] = element(name)
    # D2: plain full-size 10m director
    x2 = D2_X * IN
    W((x2, -D2_HALF * IN, H), (x2, D2_HALF * IN, H), DIA_MAIN,
      _segs(2 * D2_HALF * IN, odd=True))

    fd, rd = centres["FD"], centres["RD"]
    xfd = DIMS["FD"][0] * IN
    bar = bar_in * IN
    off = rod_gap_in * IN
    rods = W((xfd - off, -bar, H), (xfd - off, bar, H), 0.0127,
             _segs(2 * bar, odd=True))
    W((xfd - off, -bar, H), (xfd, -bar, H), 0.0127, 1)
    W((xfd - off, bar, H), (xfd, bar, H), 0.0127, 1)
    if feed == "rod":
        m.sources = [ezfile.Source(rods, 50.0, 1.0, 0.0, "V")]
    elif feed == "direct":
        m.sources = [ezfile.Source(fd, 50.0, 1.0, 0.0, "V")]
    else:
        W((10000.0, 0.0, 0.0), (10000.0, 0.0, 0.005), 0.0005, 1)
        fw = len(m.wires)
        m.sources = [ezfile.Source(fw, 50.0, 1.0, 0.0, "V")]
        m.transformers = [ezfile.Transformer(fw, 50.0, rods, 50.0, 50.0, 200.0)]

    m.tlines = [ezfile.TransLine(rd, 50.0, fd, 50.0, tl_z0, tl_len_in * IN,
                                 None, 1.0, True)]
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
        cells = "  ".join(f"{f:g}: {z.real:6.1f}{z.imag:+7.1f}j SWR{s:6.2f}"
                          for f, z, s in rows)
        print(f"  {band}: {cells}")


if __name__ == "__main__":
    raw = sys.argv[1:]
    feed, topo, single = "balun", "cross", None
    for a in list(raw):
        if a in ("balun", "rod", "direct"):
            feed = a; raw.remove(a)
        elif a.startswith("topo="):
            topo = a[5:]; raw.remove(a)
        elif a.startswith("single="):
            single = a[7:]; raw.remove(a)
    args = [float(a) for a in raw]
    m = build(args[0] if len(args) > 0 else 3.0,
              args[1] if len(args) > 1 else 5.5,
              args[2] if len(args) > 2 else 1.0,
              args[3] if len(args) > 3 else 26.0,
              args[4] if len(args) > 4 else 4.5,
              args[5] if len(args) > 5 else 435.0,
              args[6] if len(args) > 6 else 57.0,
              feed,
              args[7] if len(args) > 7 else 1.0,
              topo, single)
    print(f"{len(m.wires)} wires, {sum(w.segments for w in m.wires)} segments, "
          f"{len(m.lnets)} cap bridges")
    for w in engine.geometry_warnings(m):
        print("warn:", w)
    show(band_swr(m))
