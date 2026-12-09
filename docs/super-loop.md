# WD4ERM Super Mini-Loop — model notes and EZNEC cross-check (2026-12-08)

Source: the dimensions WD4ERM posted (kept on N8EM's QRZ page). Builder:
`tools/build_superloop.py`; models in `antenna models/`:
- `Super Mini-Loop (TL stub).ez` — ladder line as a shorted transmission-line
  stub (450 Ω, VF 0.91) across the B–C insulator gap. **The primary model.**
- `Super Mini-Loop (wire ladder).ez` — ladder line as two #18 wires 4″
  apart, shorted at G–H. Shows any radiation from the line, but bare wire has
  VF 1, so the line is electrically ~9% short, and 4″ spacing is ~630 Ω.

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

## 80 m versions, scaled (2026-12-08) — "model 1" files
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

Files: `antenna models/Super Mini-Loop <f> MHz model 1.ez` (model frequency
and SWR sweep ±150 kHz already set, Z0 200 Ω). Gaps scale too (4.1–4.5″).
Free reshaping (top and ladder varied independently) can reach SWR ~1.0 —
e.g. 3.921 MHz with A–B 52.0 ft / ladder 28.3 ft — a candidate "model 2".
