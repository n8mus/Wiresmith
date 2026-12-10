# WD4ERM Super Mini-Loop — model notes and EZNEC cross-check (2026-12-08)

Source: the dimensions WD4ERM posted (kept on N8EM's QRZ page). Builder:
`tools/build_superloop.py`; models in `antenna models/`:
- `Super Mini-Loop - published, 80ft top (TL stub).ez` — ladder line as a shorted transmission-line
  stub (450 Ω, VF 0.91) across the B–C insulator gap. **The primary model.**
- `Super Mini-Loop - published, 80ft top (wire ladder).ez` — ladder line as two #18 wires 4″
  apart, shorted at G–H. Shows any radiation from the line, but bare wire has
  VF 1, so the line is electrically ~9% short, and 4″ spacing is ~630 Ω.


**Feedline (2026-12-08): 75 Ω RG-11 — see `docs/station.md`; on it, via the
4:1, the 60 ft 3.853 version is 1.31 at 3.853 and under 2:1 3.70–4.0+ MHz.**

## Files in `antenna models/`
| file | what it is |
|---|---|
| `Super Mini-Loop - published, 80ft top (TL stub).ez` | WD4ERM's published dimensions, ladder as a shorted 450 Ω stub (the reference model) |
| `Super Mini-Loop - published, 80ft top (wire ladder).ez` | same, ladder modelled as two real wires |
| `Super Mini-Loop - 80ft top, scaled for <f> MHz.ez` | published shape scaled to resonate at 3.921 / 3.853 / 3.525 |
| `Super Mini-Loop - 60ft top, optimized for <f> MHz.ez` | reshaped under the site's 60 ft limit — **3.853 is the operator's pick** |

## Geometry (one continuous #12 copper wire E-A-B-G-H-C-D-F)
| piece | length | notes |
|---|---|---|
| A–B, C–D | 49′ 9″ each | horizontal top at 80 ft, insulator between B and C |
| B–G, C–H | 29′ 10″ | ladder line hanging down, shorted at G–H (50.2 ft) |
| A–E, D–F | 59′ each | slopers to the feed |
| E–F | 4″ gap | 4:1 balun → 50 Ω coax, so SWR is referenced to **200 Ω** |

The QRZ text says the feed is "about 40 ft", but a 59′ sloper covering 49′ 9″
horizontally only drops 31.7 ft, so with an 80 ft top the feed is at
**48.3 ft**, 1.9 ft below G–H, which fits the 12–18″ cord to the balun.
Plane of the antenna = X–Z; broadside is NEC azimuth 90°/270°.

The feed and B–C gaps are 4″ because EZNEC's segmentation check requires
every segment ≥ 0.001 λ (3.4″ at 3.5 MHz); a 1″ gap fails it.

## Convergence: tapering matters
A 4″ one-segment gap (source, or stub port) between 16″ segments violates
NEC's equal-adjacent-segment rule. Untapered at 40 segments/λ, Z at 3.99 MHz
was 160 + j53 Ω; at 320/λ 190 + j3. Tapering the neighbours down to 4″
(`segcheck.taper_ports`) gives 183 + j4 at 40/λ, the converged answer. The
wire-ladder variant also needs its ladder segmented at ~ its own spacing,
with the top wires tapered at B and C (`segcheck.taper_at`). Both shipped
models pass the segmentation check from 3.5 to 18.168 MHz.

## Results (average ground 0.005 S/m, εr 13; copper; SWR re 200 Ω)
TL-stub model, Bands window:

| band | MHz | Z (Ω) | SWR | best in band | peak dBi | takeoff |
|---|---|---|---|---|---|---|
| 80 m | 3.600 | 141.5 − j369.2 | 6.79 | 2.62 @ 3.800 | 6.01 | 58° |
| 75 m | 3.990 | 182.9 + j4.0 | **1.10** | 1.11 @ 3.980 | 5.98 | 54° |
| 60 m | 5.3685 | 2357 + j3030 | 31.3 | — | 5.89 | 40° |
| 40 m | 7.150 | 198.3 − j72.9 | **1.44** | 1.15 @ 7.210 | 8.57 | 26° |
| 17 m | 18.118 | 81.0 + j205.7 | 5.30 | 4.31 @ 18.068 | 7.81 | 90° |

This agrees with WD4ERM's report: "40 meters is super, no tuner needed. On
75 meters, 3.975 to 3.999 no tuner needed." 60 m and 17 m need the tuner.

## EZNEC Pro/2+ 7.0.4 vs WireSmith (same .EZ files)
`tools/compare_eznec.py` (EZNEC under Wine/Xvfb via the AutoEZ protocol):

| model | max ΔZ | max Δ peak gain | takeoff |
|---|---|---|---|
| TL stub | 0.18 % | 0.01 dB | within 2° (EZNEC 1° steps tie on flat lobes) |
| wire ladder | 0.29 % | 0.01 dB | within 1° |

Harness notes found on the way: EZNEC reads the sweep frequency file with VB6
`Line Input`, so a multi-line `$Freqs$.txt` needs CRLF; an azimuth plot at 0°
elevation over real ground pops a modal (use an elevation plot); OpenPF
elevation cuts store zenith angles (+90 = horizon).

## Open questions for the operator
- Ladder line type: the models assume 450 Ω window line, VF 0.91. Real
  "450 Ω" window line often measures 380–400 Ω; rerun with `--z0 400`.
- Actual feed height (48.3 ft from the geometry vs "about 40 ft").
- Not modelled: the 4:1 balun's own loss/mismatch, coax loss, common-mode
  current on the coax.

## 80 m versions, scaled (2026-12-08) — "80ft top, scaled" files
The published size has its lowest SWR (1.10) at 3.990 MHz. To move it down,
`tools/scale_superloop.py` scales the whole antenna with Scale Wires in X and
Z about the middle of the top wire (top stays at 80 ft), ladder stub length
included, and searches the factor for the lowest SWR at the target. 40 m and
up are not kept — the operator asked for 80 m only; other bands get checked
afterwards.

| target | scale | A–B, C–D | ladder B–G | slopers A–E | span | feed | SWR @ target | 2:1 range |
|---|---|---|---|---|---|---|---|---|
| 3.921 | +1.67 % | 50.58 ft | 30.33 ft | 59.99 ft | 101.5 ft | 47.8 ft | 1.10 | 3.790–4.067 |
| 3.853 | +3.43 % | 51.46 ft | 30.86 ft | 61.02 ft | 103.3 ft | 47.2 ft | 1.11 | 3.725–3.995 |
| 3.525 | +12.89 % | 56.16 ft | 33.68 ft | 66.60 ft | 112.7 ft | 44.2 ft | 1.18 | 3.415–3.647 |

Files: `antenna models/Super Mini-Loop - 80ft top, scaled for <f> MHz.ez` (model frequency
and SWR sweep ±150 kHz already set, Z0 200 Ω). Gaps scale too (4.1–4.5″).
Free reshaping (top and ladder varied independently) can reach SWR ~1.0 —
e.g. 3.921 MHz with A–B 52.0 ft / ladder 28.3 ft — what the 60 ft search below does.

## 60 ft height limit — "60ft top, optimized" files (2026-12-08)
The site caps the top at 60 ft. Just lowering the 80ft scaled version to 60 ft gave (3.921):
SWR 1.41, 2:1 213 kHz, 6.34 dBi straight up, 3.28 dBi at 30°.

`tools/optimize_superloop.py` (differential evolution, ~3900 engine runs per
frequency) frees top height (<= 60), top half A–B (<= 75 ft), ladder B–G and
the feed drop (slopers follow); feed >= 1 ft under G–H and >= 8 ft up.
Objective: gain at 30° + 0.3 × peak gain − 4 × (worst SWR at ±100 kHz − 1)
− 20 × (SWR at target over 1.15). Rounded to 0.1 ft and re-measured:

| target | top | A–B, C–D | ladder B–G | slopers A–E | span | feed | SWR | 2:1 | peak (90°) | @30° | @20° |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 3.921 | 60 | 57.0 | 18.1 | 60.18 | 114.3 | 40.7 | 1.14 | 303 kHz | 6.39 | 3.62 | 0.97 |
| 3.853 | 60 | 58.3 | 17.3 | 61.41 | 116.9 | 40.7 | 1.14 | 297 kHz | 6.42 | 3.56 | 0.90 |
| 3.525 | 60 | 64.9 | 15.8 | 67.19 | 130.1 | 42.6 | 1.15 | 263 kHz | 6.57 | 3.31 | 0.58 |

The optimizer always took the full 60 ft. It trades ladder for top: a
longer, flatter loop with a short ladder and the feed ~41 ft up. At 0.23 λ
the pattern is NVIS (peak overhead) whatever the shape; the shape buys
~40 % more 2:1 bandwidth and ~0.3 dB at 30°, with R ≈ 228 Ω — a near-ideal
4:1 balun load. Files: `Super Mini-Loop - 60ft top, optimized for <f> MHz.ez`.

### Other bands — the 3.853 MHz 60 ft version (operator's pick)
SWR re 200 Ω (= 50 Ω coax after the 4:1 balun), across each band; modelled
with segmentation fine enough for 10 m.

| band | SWR across band | Z mid-band | peak | verdict |
|---|---|---|---|---|
| 160 m | 540–770 | 213+j5500 | — | no |
| 80 m 3.5–3.8 | 1.3–5.6 (2:1 from 3.71) | 188−j255 @ 3.6 | 6.4 dBi overhead | tuner below 3.71 |
| 75 m 3.8–4.0 | 1.16–1.95 | 239+j45 | 6.4 dBi overhead | no tuner |
| 60 m | 19–20 | 3007+j1684 | 6.3 dBi @ 52° | no |
| 40 m | 91–131 | 13−j556 | −0.1 dBi | no (lost at 60 ft) |
| 30 m | 7.3–7.9 | 446−j671 | 10.7 dBi @ 24° | tuner |
| 20 m | 2.2–3.0 | 480−j22 | 9.1 dBi @ 17° | easy tuner match |
| 17 m | 17–21 | 184+j789 | 7.7 dBi @ 34° | marginal |
| 15 m | 2.1–3.5 | 501+j89 | 10.1 dBi @ 11° | easy tuner match |
| 12 m | 2.8–3.0 | 72−j3 | 9.0 dBi @ 26° | easy tuner match |
| 10 m | 2.1 (28.0–28.5) to 6.8 (29.7) | 409−j87 | 9.7 dBi @ 9° | low end |
