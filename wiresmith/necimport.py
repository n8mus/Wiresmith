"""Import a NEC-2 card deck as an ezfile.Model.

The inverse of necdeck.generate, following the same EZNEC conventions:
- EX magnitudes are peak; divide by √2 for the model's RMS convention.
- EZNEC current sources appear as a gyrator NT (Y11=Y22=0, Y12=±j1) driven by
  an EX on a distant host wire: recognized and folded back into an I-type
  source, host wire removed (so our own exports round-trip).
- GW radius (metres) becomes diameter; GS scales the geometry defined so far.
- GN 1 = perfect, GN 0/2 = real/Sommerfeld, GN 3 = real/MININEC (our engine
  extension); GE 1 with no GN card = perfect ground.

read() returns (model, warnings). Cards that would silently change the physics
if dropped (geometry transforms, surface patches, arbitrary NT networks,
incident-wave excitations) raise NecImportError instead.
"""

from __future__ import annotations

import math
import re

from .ezfile import Load, Medium, Model, Source, TransLine, Wire

_UNSUPPORTED = {"GM", "GR", "GX", "GA", "GH", "GC", "SP", "SM", "SC", "GF"}
_IGNORED = {"RP", "XQ", "EN", "PT", "PQ", "KH", "EK", "NE", "NH", "CP", "WG", "NX"}


class NecImportError(ValueError):
    pass


def _fields(line: str) -> list[float]:
    return [float(x) for x in re.split(r"[\s,]+", line.strip()) if x]


def _pct_for_seg(seg: int, nsegs: int) -> float:
    """Centre of segment `seg` as EZNEC '% from End 1' (inverse of _seg_for_pct)."""
    return (seg - 0.5) / nsegs * 100.0


def read(path: str) -> tuple[Model, list[str]]:
    return parse(open(path, encoding="latin-1").read())


def parse(text: str) -> tuple[Model, list[str]]:
    m = Model(title="", wires=[], sources=[], loads=[])
    warnings: list[str] = []
    tags: dict[int, int] = {}          # NEC tag -> 1-based model wire index
    ex_cards: list[tuple[int, int, float, float]] = []   # tag, seg, re, im (peak)
    nt_cards: list[list[float]] = []
    saw_gn = False
    ge_ground = False

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        card = line[:2].upper()
        body = line[2:]
        if card in ("CM", "CE"):
            if not m.title:
                m.title = body.strip()[:30]
            continue
        if card in _IGNORED:
            continue
        if card in _UNSUPPORTED:
            raise NecImportError(
                f"{card} cards are not supported by the importer yet — this deck "
                "needs geometry transforms/patches the model layer can't hold.")

        try:
            f = _fields(body)
        except ValueError:
            raise NecImportError(f"unparseable {card} card: {line!r}")

        if card == "GW":
            tag, ns = int(f[0]), int(f[1])
            if len(f) < 9 or f[8] <= 0:
                raise NecImportError(
                    f"GW tag {tag}: zero radius (tapered GC wires not supported)")
            m.wires.append(Wire(tuple(f[2:5]), tuple(f[5:8]), 2.0 * f[8], ns))
            tags[tag] = len(m.wires)
        elif card == "GS":
            k = f[2] if len(f) > 2 else f[0]
            m.wires = [Wire(tuple(c * k for c in w.end1), tuple(c * k for c in w.end2),
                            w.diameter_m * k, w.segments, w.gauge) for w in m.wires]
        elif card == "GE":
            ge_ground = int(f[0]) != 0 if f else False
        elif card == "GN":
            saw_gn = True
            t = int(f[0])
            if t == -1:
                m.ground = "F"
            elif t == 1:
                m.ground = "P"
            elif t in (0, 2, 3):
                m.ground = "R"
                m.ganal = "M" if t == 3 else "H"
                eps = f[4] if len(f) > 4 else 13.0
                sig = f[5] if len(f) > 5 else 0.005
                m.media = [Medium(sig, eps)]
                if t == 0:
                    warnings.append("GN 0 (reflection-coefficient ground) imported "
                                    "as real/Sommerfeld")
            else:
                raise NecImportError(f"GN type {t} not supported")
        elif card == "FR":
            nfrq = int(f[1]) if len(f) > 1 else 1
            m.freq_mhz = f[4] if len(f) > 4 and f[4] > 0 else m.freq_mhz
            if nfrq > 1:
                warnings.append(f"FR requests {nfrq} frequencies; using the first "
                                f"({m.freq_mhz:g} MHz) — set up a sweep in the app")
        elif card == "EX":
            t = int(f[0])
            if t in (0, 5):
                ex_cards.append((int(f[1]), int(f[2]), f[4], f[5]))
            else:
                raise NecImportError(
                    f"EX type {t} (incident wave) has no model equivalent")
        elif card == "TL":
            t1, s1, t2, s2 = (int(x) for x in f[0:4])
            z0, ln = f[4], f[5]
            if len(f) > 6 and any(abs(x) > 0 for x in f[6:]):
                warnings.append("TL shunt admittances (stub ends) dropped")
            w1, w2 = tags.get(t1), tags.get(t2)
            if w1 is None or w2 is None:
                raise NecImportError(f"TL references unknown tag {t1 if w1 is None else t2}")
            n1 = m.wires[w1 - 1].segments
            n2 = m.wires[w2 - 1].segments
            m.tlines.append(TransLine(
                w1, _pct_for_seg(s1, n1), w2, _pct_for_seg(s2, n2),
                abs(z0), ln if ln > 0 else None, None, 1.0, z0 < 0))
        elif card == "NT":
            nt_cards.append(f)
        elif card == "LD":
            _load(m, f, tags, warnings)
        else:
            warnings.append(f"unrecognized card {card} ignored")

    if m.ground == "F" and ge_ground and not saw_gn:
        m.ground = "P"

    _sources(m, ex_cards, nt_cards, tags, warnings)
    if not m.wires:
        raise NecImportError("no GW wire cards found")
    if not m.title:
        m.title = "Imported NEC deck"
    return m, warnings


def _load(m: Model, f: list[float], tags: dict[int, int], warnings: list[str]):
    t = int(f[0])
    if t == -1:
        m.loads = []
        m.wire_rho = 0.0
        return
    tag, sf, st = int(f[1]), int(f[2]), int(f[3])
    p = f[4:] + [0.0] * (3 - len(f[4:]))
    if t == 5:
        if p[0] > 0:
            rho = 1.0 / p[0]
            if m.wire_rho and abs(m.wire_rho - rho) > 1e-12:
                warnings.append("mixed LD 5 conductivities; using the last one "
                                "for all wires")
            m.wire_rho = rho
        return
    w = tags.get(tag)
    if w is None:
        raise NecImportError(f"LD references unknown tag {tag}")
    nsegs = m.wires[w - 1].segments
    if sf == 0:
        segs = range(1, nsegs + 1)
        warnings.append(f"LD on all of tag {tag}: expanded to one load per segment")
    else:
        segs = range(sf, max(st, sf) + 1)
    for s in segs:
        pct = _pct_for_seg(s, nsegs)
        if t == 4:
            m.loads.append(Load(w, pct, "Z", z=complex(p[0], p[1])))
        elif t in (0, 1):
            m.loads.append(Load(w, pct, "RLC", r=p[0], l=p[1], c=p[2],
                                rlc_config="S" if t == 0 else "P"))
        else:
            raise NecImportError(f"LD type {t} (per-metre loading) not supported")


def _sources(m: Model, ex_cards, nt_cards, tags: dict[int, int], warnings: list[str]):
    """EX → V sources; gyrator NT + its EX host → an I source (EZNEC style)."""
    gyrators = {}                       # host tag -> (target tag, target seg)
    for f in nt_cards:
        y = f[4:] + [0.0] * (6 - len(f[4:]))
        if (all(abs(v) < 1e-9 for v in (y[0], y[1], y[2], y[4], y[5]))
                and abs(abs(y[3]) - 1.0) < 1e-9):
            gyrators[int(f[0])] = (int(f[2]), int(f[3]))
        else:
            warnings.append("general NT network card dropped — re-enter it as a "
                            "transformer or L network in the app")

    hosts_used: list[int] = []
    for tag, seg, re_, im_ in ex_cards:
        mag = math.hypot(re_, im_) / math.sqrt(2.0)          # peak -> RMS
        ph = math.degrees(math.atan2(im_, re_))
        if tag in gyrators:
            ttag, tseg = gyrators[tag]
            w = tags.get(ttag)
            if w is None:
                raise NecImportError(f"NT gyrator targets unknown tag {ttag}")
            n = m.wires[w - 1].segments
            m.sources.append(Source(w, _pct_for_seg(tseg, n), mag, ph, "I"))
            hosts_used.append(tag)
        else:
            w = tags.get(tag)
            if w is None:
                raise NecImportError(f"EX references unknown tag {tag}")
            n = m.wires[w - 1].segments
            m.sources.append(Source(w, _pct_for_seg(seg, n), mag, ph, "V"))

    # Drop gyrator host wires when they are trailing wires nothing else uses
    # (that is where our own exporter puts them); renumbering stays trivial.
    for tag in sorted(hosts_used, reverse=True):
        w = tags[tag]
        if w == len(m.wires) and not any(
                s.wire == w for s in m.sources) and not any(
                ld.wire == w for ld in m.loads) and not any(
                w in (t.wnr1, t.wnr2) for t in m.tlines):
            m.wires.pop()
        else:
            warnings.append(f"current-source host wire (tag {tag}) kept in the "
                            "geometry — it is referenced elsewhere")
