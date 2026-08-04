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
          tip_scale: float = 1.0, tmatch: bool = True,
          bar_in: float = 23.0, rod_gap_in: float = 4.0,
          tl_z0: float = 390.0, tl_len_in: float = 57.0,
          feed: str = "balun", comp_c_pf: float = 0.0,
          comp_fr_mhz: float = 0.0, dl15_drv_uh: float = 0.0,
          dpos15_drv_in: float = 0.0, c10_scale: float = 1.0) -> ezfile.Model:
    """feed: 'balun' = T-match + 4:1 (the real antenna); 'rod' = source
    directly on the T-rod centre, no transformer (reference 200 ohm);
    'direct' = source at the element centre, no T-match at all.

    comp_c_pf/comp_fr_mhz: series parallel-LC compensator at the T feed —
    capacitive above comp_fr, standing in for the reactance the real
    linear-loading cell presents to the T (my trap equivalent under-rotates
    it on 20 m). dl15_drv/dpos15_drv: 15 m trap offsets applied to the two
    driven elements only (their factory dimensions differ from the
    parasitics for the same reason)."""
    if feed == "direct":
        tmatch = False
    m = ezfile.Model(title="KLM KT-34XA 32ft boom", freq_mhz=14.175,
                     ground="F", units="F")
    m.wires, m.sources, m.loads, m.tlines = [], [], [], []

    def _load(w, pct, c_pf, l_uh):
        m.loads.append(ezfile.Load(w, pct, "RLC", r=0.0, l=l_uh * 1e-6,
                                   c=c_pf * 1e-12, rlc_config="P"))

    def add_element(name, segs=31, split_at_in=None):
        """One wire per element — unless split_at_in is given, then three
        collinear wires so strap junctions land on real wire ends (NEC only
        connects wires at shared endpoints). Returns the centre wire number."""
        x = BOOM_POS[name] * IN
        half = HALF[name] * IN * (tip_scale if name != "D2" else 1.0)
        c10v = C10.get(name)
        loading = ((pos10_in, c10v * c10_scale if c10v else c10v, l10_uh),
                   (pos15_in, C15, l15_uh))
        if name in ("FD", "RD"):         # driven-cell-specific 15m tuning
            loading = (loading[0],
                       (loading[1][0] + dpos15_drv_in, loading[1][1],
                        loading[1][2] + dl15_drv_uh))
        if split_at_in is None:
            m.wires.append(ezfile.Wire((x, -half, H), (x, half, H), 0.022, segs))
            w = len(m.wires)
            if name != "D2":
                for pct_off in (+1, -1):
                    for pos_in, c_pf, l_uh_ in loading:
                        pct = 50.0 + pct_off * (pos_in / HALF[name]) * 50.0
                        _load(w, pct, c_pf, l_uh_)
            return w
        bar = split_at_in * IN
        seg_len = 2 * half / segs
        outer_segs = max(3, round((half - bar) / seg_len))
        mid_segs = max(3, round(2 * bar / seg_len)) | 1
        m.wires.append(ezfile.Wire((x, -half, H), (x, -bar, H), 0.022, outer_segs))
        wl = len(m.wires)
        m.wires.append(ezfile.Wire((x, -bar, H), (x, bar, H), 0.022, mid_segs))
        wc = len(m.wires)
        m.wires.append(ezfile.Wire((x, bar, H), (x, half, H), 0.022, outer_segs))
        wr = len(m.wires)
        for pos_in, c_pf, l_uh_ in loading:      # loads sit outboard of the bars
            d = pos_in * IN
            _load(wl, (half - d) / (half - bar) * 100.0, c_pf, l_uh_)
            _load(wr, (d - bar) / (half - bar) * 100.0, c_pf, l_uh_)
        return wc

    for name in ("R", "RD", "FD", "D1", "D2", "D3"):
        w = add_element(name, split_at_in=bar_in if (tmatch and name == "FD")
                        else None)
        if name == "FD":
            fd = w
        elif name == "RD":
            rd = w

    if not tmatch:
        m.sources = [ezfile.Source(fd, 50.0, 1.0, 0.0, "V")]
    else:
        # Physical T-match on the unbroken front driven element: the two
        # 1/2" x 23-1/2" T-feed rods as one wire offset toward the front of
        # the boom, shorting straps at the factory bar positions, and the
        # 4:1 balun as an ideal 200->50 ohm transformer fed from a distant
        # 1-seg source wire (negligible radiator, EZNEC virtual-wire style).
        xfd = BOOM_POS["FD"] * IN
        bar = bar_in * IN
        off = rod_gap_in * IN
        # rod segment count mirrors the element centre section so the
        # parallel wires stay segment-aligned
        seg_el = 2 * HALF["FD"] * IN * tip_scale / 31
        rod_segs = max(3, round(2 * bar / seg_el)) | 1
        m.wires.append(ezfile.Wire((xfd - off, -bar, H), (xfd - off, bar, H),
                                   0.0127, rod_segs))
        rods = len(m.wires)
        for s in (-bar, bar):            # shorting straps rod -> element ends
            m.wires.append(ezfile.Wire((xfd - off, s, H), (xfd, s, H),
                                       0.0127, 1))
        if comp_c_pf > 0 and comp_fr_mhz > 0:
            comp_l = 1.0 / ((2 * math.pi * comp_fr_mhz * 1e6) ** 2
                            * comp_c_pf * 1e-12)
            m.loads.append(ezfile.Load(rods, 50.0, "RLC", r=0.0, l=comp_l,
                                       c=comp_c_pf * 1e-12, rlc_config="P"))
        if feed == "rod":                # no balun: source on the rod centre
            m.sources = [ezfile.Source(rods, 50.0, 1.0, 0.0, "V")]
        else:
            # validated virtual-node geometry (see wiresmith/virtualseg.py):
            # 5 mm 1-seg wire 10 km out — clean node, negligible radiation
            m.wires.append(ezfile.Wire((10000.0, 0.0, 0.0),
                                       (10000.0, 0.0, 0.005), 0.0005, 1))
            fw = len(m.wires)
            m.sources = [ezfile.Source(fw, 50.0, 1.0, 0.0, "V")]
            m.transformers = [ezfile.Transformer(fw, 50.0, rods, 50.0,
                                                 50.0, 200.0)]

    # crossed phasing lines: two 3/8" tubes between the driven elements
    m.tlines = [ezfile.TransLine(rd, 50.0, fd, 50.0, tl_z0, tl_len_in * IN,
                                 None, 1.0, True)]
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
    # final tuned configuration (three workflow sweeps, 96 engine evals):
    # traps 1.45/1.45 uH at 91"/112", tips x0.985; T-match bars at 26",
    # rods 4.5" off the element, phasing line 435 ohm x 57"
    # comp=200,11: series parallel-LC at the T feed (capacitive across all
    # three bands, steepest on 20m) — cancels the T-match inductance the way
    # the real linear-loading cell does; found by workflow sweep, took 20m
    # from SWR 2.7 to 1.5-1.6 with 10m intact
    raw = sys.argv[1:]
    feed, comp_c, comp_fr, dl15, dpos15, c10s = "balun", 200.0, 11.0, 0.0, 0.0, 1.0
    for a in list(raw):
        if a in ("balun", "rod", "direct"):
            feed = a; raw.remove(a)
        elif a.startswith("comp="):      # comp=C_pF,fr_MHz
            comp_c, comp_fr = (float(x) for x in a[5:].split(",")); raw.remove(a)
        elif a.startswith("drv="):       # drv=dL15_uH,dpos15_in
            dl15, dpos15 = (float(x) for x in a[4:].split(",")); raw.remove(a)
        elif a.startswith("c10s="):      # scale factory C10 (keeps trap fr with lower L)
            c10s = float(a[5:]); raw.remove(a)
    args = [float(a) for a in raw] or [1.45, 1.45, 91.0, 112.0, 0.985]
    m = build(args[0], args[1], args[2], args[3],
              args[4] if len(args) > 4 else 0.985, True,
              args[5] if len(args) > 5 else 26.0,
              args[6] if len(args) > 6 else 4.5,
              args[7] if len(args) > 7 else 435.0,
              args[8] if len(args) > 8 else 57.0,
              feed, comp_c, comp_fr, dl15, dpos15, c10s)
    warns = engine.geometry_warnings(m)
    for w in warns:
        print("warn:", w)
    show(band_swr(m))
