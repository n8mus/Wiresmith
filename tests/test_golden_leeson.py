"""Golden validation of the Leeson stepped-diameter correction against EZNEC.

Fixtures (harvested from EZNEC Pro/2+ v7 under Wine, see docs/leeson.md):
- tests/golden/lastz/yagi_geom.nec       EZNEC's own NEC export of 20m5elya.ez
  (ARRL Antenna Book 520-40.YAG, 5-el 20 m Yagi, telescoping elements)
- tests/golden/openpf/Yagi20m5el_uncorrected.PF   EZNEC with SDC "Always off"
- tests/golden/openpf/Yagi20m5el_corrected.PF     EZNEC with SDC on (default)

Two claims are tested:
1. ezcalc raw == EZNEC uncorrected (engine + geometry parity on a real Yagi).
2. ezcalc + our Leeson correction recovers most of EZNEC's correction:
   gain within 0.1 dB; F/B recovers the bulk of the 10.7 dB correction
   (documented deviation: EZNEC's exact substitution recipe differs slightly;
   see docs/leeson.md for the refinement plan).
"""

import re
import pathlib
import subprocess

import pytest

from wiresmith import necout, openpf
from wiresmith.leeson import Section, correct_symmetric_element

ROOT = pathlib.Path(__file__).resolve().parents[1]
EZCALC = ROOT / "engine/build/ezcalc"
DECK = ROOT / "tests/golden/lastz/yagi_geom.nec"
GOLDEN = ROOT / "tests/golden/openpf"
needs_ezcalc = pytest.mark.skipif(not EZCALC.exists(), reason="ezcalc not built")

RP_2D = "RP 0 1 73 1000 90 0 0 5"


def eznec_metrics(pf_name: str) -> tuple[float, float]:
    _, cuts = openpf.parse(str(GOLDEN / pf_name))
    tot = next(c for c in cuts if c.kind == "total")
    v = list(tot.values)
    pk = max(range(len(v)), key=lambda i: v[i])
    return v[pk], v[pk] - v[(pk + len(v) // 2) % len(v)]


def run_metrics(deck: str, tmp_path: pathlib.Path) -> tuple[float, float]:
    p = tmp_path / "m.nec"
    p.write_text(deck)
    subprocess.run([str(EZCALC), "-i", str(p), "-o", "m.out"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=180)
    ff = necout.parse_far_field((tmp_path / "m.out").read_text())[0]
    v = [pt.total_db for pt in ff]
    pk = max(range(len(v)), key=lambda i: v[i])
    return v[pk], v[pk] - v[(pk + len(v) // 2) % len(v)]


def parse_elements() -> dict[float, list[dict]]:
    elems: dict[float, list[dict]] = {}
    for m in re.finditer(r"^GW ([\d.,\-Ee+]+)$", DECK.read_text(), re.M):
        f = [float(v) for v in m.group(1).split(",")]
        w = dict(tag=int(f[0]), x=f[2], y1=f[3], y2=f[6], r=f[8])
        if w["tag"] == 56:
            continue
        elems.setdefault(round(w["x"], 4), []).append(w)
    return elems


def half_sections(ws: list[dict]) -> list[Section]:
    centre = next(w for w in ws if abs(w["y1"] + w["y2"]) < 1e-6)
    half = [Section(centre["y2"], centre["r"])]
    plus = sorted((w for w in ws if w is not centre and (w["y1"] + w["y2"]) > 0),
                  key=lambda w: min(w["y1"], w["y2"]))
    half += [Section(abs(w["y2"] - w["y1"]), w["r"]) for w in plus]
    return half


@needs_ezcalc
def test_raw_matches_eznec_uncorrected(tmp_path):
    g_ez, fb_ez = eznec_metrics("Yagi20m5el_uncorrected.PF")
    deck = DECK.read_text().replace("RP 0,37,73,1001,0.,0.,5.,5.,0.", RP_2D)
    g, fb = run_metrics(deck, tmp_path)
    assert abs(g - g_ez) < 0.05, f"gain {g} vs {g_ez}"
    assert abs(fb - fb_ez) < 0.5, f"F/B {fb} vs {fb_ez}"


@needs_ezcalc
def test_leeson_recovers_most_of_correction(tmp_path):
    g_corr, fb_corr = eznec_metrics("Yagi20m5el_corrected.PF")
    _, fb_raw = eznec_metrics("Yagi20m5el_uncorrected.PF")

    elems = parse_elements()
    new_gw, de_tag, tag = [], None, 0
    for x in sorted(elems):
        tag += 1
        full_len, a_eq = correct_symmetric_element(half_sections(elems[x]), 14.2)
        if abs(x) < 1e-9:
            de_tag = tag
        hl = full_len / 2
        new_gw.append(f"GW {tag} 19 {x:.6f} {-hl:.6f} 0 {x:.6f} {hl:.6f} 0 {a_eq:.6f}")
    vtag = tag + 1
    deck = ("CE leeson\n" + "\n".join(new_gw) + "\n"
            + f"GW {vtag} 3 2111.214 2111.214 2111.214 2111.278 2111.278 2111.278 .00211121\n"
            + "GE 0\nFR 0 1 0 0 14.2 0\nGN -1\n"
            + f"EX 0 {vtag} 2 0 0. 1.414214\n"
            + f"NT {vtag} 2 {de_tag} 10 0. 0. 0. 1. 0. 0.\n"
            + RP_2D + "\nEN\n")
    g, fb = run_metrics(deck, tmp_path)

    assert abs(g - g_corr) < 0.1, f"gain {g} vs EZNEC corrected {g_corr}"
    # F/B: recover at least 60% of EZNEC's correction (deviation documented)
    assert fb - fb_raw > 0.6 * (fb_corr - fb_raw), (
        f"F/B {fb}: recovered {fb - fb_raw:.1f} of {fb_corr - fb_raw:.1f} dB"
    )
