"""Generate a NEC-2 card deck (for ezcalc) from an ezfile.Model.

Follows EZNEC's own conventions, several confirmed verbatim from its NEC
export of 20m5elya.ez:
- RMS → peak: source magnitudes are multiplied by √2 on the EX card.
- Current sources: a distant tiny 3-segment wire carries the EX voltage
  source, coupled to the target segment by the gyrator NT card
  (Y11=Y22=0, Y12=j1), which forces I(target) = j·V(source-port).
- MININEC-type ground uses our GN 3 engine extension; High-accuracy is GN 2.
- Loads are emitted as LD 4 (fixed Z) evaluated at the deck's frequency via
  network.Branch — exact per frequency; parallel-connected loads become
  shunt NT self-loops (network.shunt_load).
- Lossless lines map to native TL cards (length divided by VF for electrical
  length; negative Z0 = crossed/reversed, NEC's own convention); lossy lines
  become computed NT cards (network.TransmissionLine).

- Stub lines (one end shorted/open) become a one-port NT self-loop carrying
  the stub's input admittance — in series with the wire when alone on the
  segment, in parallel with a source or other network there (EZNEC's rule:
  a line is in parallel with every insertion object but a series load).

Limitations (v1, flagged with NotImplementedError): split sources, Laplace
loads, two ground media (medium 1 is used).
"""

from __future__ import annotations

import math

from .convention import rms_to_peak
from .ezfile import Model, _seg_for_pct
from .network import (Branch, LNetwork, NTCard, TransmissionLine, Transformer,
                      shunt_load)

AWG_BASE_M = 0.005 * 0.0254  # AWG 36 reference diameter in inches -> m formula


def awg_diameter_m(gauge: int) -> float:
    return AWG_BASE_M * 92.0 ** ((36 - gauge) / 39.0)


# distant location for the current-source wire (EZNEC uses ~2111 m on each axis)
_ISRC_POS = 2111.214
_ISRC_LEN = 0.064


def generate(m: Model, rp_card: str = "RP 0 1 361 1000 90 0 0 1") -> str:
    """Return a NEC-2 deck computing `m` at its analysis frequency."""
    lines = [f"CE {m.title[:70]}"]
    ntags = len(m.wires)

    for i, w in enumerate(m.wires, 1):
        dia = awg_diameter_m(w.gauge) if w.gauge >= 0 else w.diameter_m
        lines.append(
            f"GW {i} {w.segments} "
            f"{w.end1[0]:.6f} {w.end1[1]:.6f} {w.end1[2]:.6f} "
            f"{w.end2[0]:.6f} {w.end2[1]:.6f} {w.end2[2]:.6f} {dia / 2.0:.8f}"
        )

    post = []  # EX/NT/TL cards after geometry/ground/frequency
    # Every LD card goes out as ONE contiguous group: NEC-2 (ezcalc's main.c,
    # case "LD") clears all loads when an LD card follows any other card
    # type, so wire loss (LD 5) emitted apart from the series loads (LD 4)
    # was silently dropped whenever a model had both.
    ld_cards = []
    isrc_count = 0

    def isrc_wire_tag() -> int:
        """A separate distant wire per current source (parallel gyrators
        must not share a segment)."""
        nonlocal isrc_count, ntags
        ntags += 1
        isrc_count += 1
        p = _ISRC_POS + 10.0 * isrc_count
        lines.append(
            f"GW {ntags} 3 {p} {p} {p} {p + _ISRC_LEN} {p + _ISRC_LEN} "
            f"{p + _ISRC_LEN} 0.00211121"
        )
        return ntags

    for s in m.sources:
        if s.stype in ("W", "J"):
            raise NotImplementedError("split sources not yet supported")
        seg = _seg_for_pct(s.percent, m.wires[s.wire - 1].segments)
        pk = rms_to_peak(s.magnitude)
        re = pk * math.cos(math.radians(s.phase_deg))
        im = pk * math.sin(math.radians(s.phase_deg))
        if s.stype == "V":
            post.append(f"EX 0 {s.wire} {seg} 0 {re:.6f} {im:.6f}")
        else:  # current source via EZNEC's gyrator
            vt = isrc_wire_tag()
            post.append(f"EX 0 {vt} 2 0 {re:.6f} {im:.6f}")
            post.append(f"NT {vt} 2 {s.wire} {seg} 0 0 0 1 0 0")

    for ld in m.loads:
        seg = _seg_for_pct(ld.percent, m.wires[ld.wire - 1].segments)
        if ld.kind == "Z":
            z = ld.z
        elif ld.kind == "RLC":
            kind = {"S": "series", "P": "parallel", "T": "trap"}[ld.rlc_config]
            z = Branch(kind, r=ld.r, l=ld.l, c=ld.c).impedance(m.freq_mhz)
        else:
            raise NotImplementedError("Laplace loads not yet supported")
        if ld.conn == "P":
            post.append(shunt_load(z).card(ld.wire, seg, ld.wire, seg))
        else:
            ld_cards.append(f"LD 4 {ld.wire} {seg} {seg} {z.real:.6f} {z.imag:.6f}")

    lam = 299.8 / m.freq_mhz
    for t in m.tlines:
        if t.wnr1 < 0 or t.wnr2 < 0:
            post.append(_stub_card(m, t))
            continue
        s1 = _seg_for_pct(t.pct1, m.wires[t.wnr1 - 1].segments)
        s2 = _seg_for_pct(t.pct2, m.wires[t.wnr2 - 1].segments)
        if t.length_m is not None:
            phys = t.length_m
        elif t.length_deg is not None:
            phys = t.length_deg / 360.0 * lam * t.vf
        else:  # actual distance between connection points
            phys = _distance(m, t.wnr1, t.pct1, t.wnr2, t.pct2)
        if t.loss_db_per_m > 0.0:
            nt = TransmissionLine(z0=t.z0, length_m=phys, velocity_factor=t.vf,
                                  loss_db_per_m=t.loss_db_per_m,
                                  loss_freq_mhz=t.loss_freq_mhz,
                                  reversed=t.reversed).yparams(m.freq_mhz)
            post.append(nt.card(t.wnr1, s1, t.wnr2, s2))
        else:
            z0 = -t.z0 if t.reversed else t.z0
            post.append(f"TL {t.wnr1} {s1} {t.wnr2} {s2} {z0:.4f} {phys / t.vf:.6f}")

    for x in m.transformers:
        s1 = _seg_for_pct(x.p1_pct, m.wires[x.p1_wire - 1].segments)
        s2 = _seg_for_pct(x.p2_pct, m.wires[x.p2_wire - 1].segments)
        nt = Transformer(z1=x.p1_z, z2=x.p2_z).yparams()
        post.append(nt.card(x.p1_wire, s1, x.p2_wire, s2))

    for ln in m.lnets:
        s1 = _seg_for_pct(ln.p1_pct, m.wires[ln.p1_wire - 1].segments)
        s2 = _seg_for_pct(ln.p2_pct, m.wires[ln.p2_wire - 1].segments)
        cfg = {"S": "series", "P": "parallel", "T": "trap"}
        if ln.kind == "Z":
            b1 = Branch("rx", r=ln.b1_z.real, x=ln.b1_z.imag)
            b2 = Branch("rx", r=ln.b2_z.real, x=ln.b2_z.imag)
        else:
            b1 = Branch(cfg[ln.b1_cfg], r=ln.b1_r, l=ln.b1_l, c=ln.b1_c)
            b2 = Branch(cfg[ln.b2_cfg], r=ln.b2_r, l=ln.b2_l, c=ln.b2_c)
        nt = LNetwork(b1, b2).yparams(m.freq_mhz)
        post.append(nt.card(ln.p1_wire, s1, ln.p2_wire, s2))

    if m.ground == "F":
        lines.append("GE 0")
    else:
        lines.append("GE 1")
        if m.ground == "P":
            lines.append("GN 1")
        else:
            md = m.media[0] if m.media else None
            eps = md.epsr if md else 13.0
            sig = md.sigma if md else 0.005
            gtype = 2 if m.ganal in ("H", "F") else 3  # 3 = MININEC (engine ext.)
            lines.append(f"GN {gtype} 0 0 0 {eps:.6g} {sig:.6g}")

    if m.wire_rho > 0.0:
        cond = 1.0 / m.wire_rho
        lines += [f"LD 5 {i} 1 {w.segments} {cond:.6g}" for i, w in enumerate(m.wires, 1)]
    lines += ld_cards

    lines.append(f"FR 0 1 0 0 {m.freq_mhz:.6f} 0")
    lines += post
    lines.append(rp_card)
    lines.append("EN")
    return "\n".join(lines) + "\n"


def _stub_card(m: Model, t) -> str:
    """A shorted (-1) or open (-2) stub as a self-loop NT on its one real end."""
    if t.wnr1 < 0 and t.wnr2 < 0:
        raise ValueError("transmission line has no wire end (both ends are stubs)")
    if t.wnr1 < 0:
        wn, pct, end = t.wnr2, t.pct2, t.wnr1
    else:
        wn, pct, end = t.wnr1, t.pct1, t.wnr2
    if t.length_m is not None:
        phys = t.length_m
    elif t.length_deg is not None:
        phys = t.length_deg / 360.0 * (299.8 / m.freq_mhz) * t.vf
    else:
        raise ValueError("a stub's length can't be 'actual distance'")
    nt = TransmissionLine(z0=t.z0, length_m=phys, velocity_factor=t.vf,
                          loss_db_per_m=t.loss_db_per_m,
                          loss_freq_mhz=t.loss_freq_mhz).yparams(m.freq_mhz)
    if end == -1:                       # shorted: V2 = 0 -> Yin = Y11
        yin = nt.y11
    else:                               # open: I2 = 0 -> Yin = Y11 - Y12^2/Y22
        yin = nt.y11 - nt.y12 * nt.y12 / nt.y22
    seg = _seg_for_pct(pct, m.wires[wn - 1].segments)
    return NTCard(yin, 0j, 0j).card(wn, seg, wn, seg)


def _distance(m: Model, w1: int, pct1: float, w2: int, pct2: float) -> float:
    def point(wn, pct):
        w = m.wires[wn - 1]
        f = pct / 100.0
        return tuple(a + f * (b - a) for a, b in zip(w.end1, w.end2))
    p1, p2 = point(w1, pct1), point(w2, pct2)
    return math.dist(p1, p2)
