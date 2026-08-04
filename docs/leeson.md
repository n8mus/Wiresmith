# Leeson stepped-diameter correction

NEC-2 mis-models elements whose connected wires have different diameters
(telescoping Yagi tubing). EZNEC corrects this with Leeson's equivalent-element
method ("Physical Design of Yagi Antennas", ARRL 1992). Ours is in
`wiresmith/leeson.py`; applicability rules per the EZNEC manual are enforced
(collinear ≥2-wire group, ≥2 diameters, open or grounded ends, within ~15% of
half/quarter-wave resonance).

## Model
Schelkunoff transmission-line model of a cylindrical antenna, per half-element
(centre → tip): each tubing section is a line with Z_i = 60·(ln(2h/a_i) − 1);
the open tip is transformed inward through the cascade; the equivalent uniform
element takes the length-weighted average impedance (→ a_eq) and the half-length
h_eq that reproduces the cascade's input reactance at the operating frequency.
A uniform element is an exact fixed point (tests). Variant B (match the model
*resonant frequency* instead of the reactance at f) is nearly identical
(slightly better F/B on the golden Yagi).

## Golden validation (ARRL 520-40.YAG, 5-el 20 m Yagi = 20m5elya.ez)
EZNEC's SDC toggle (Options → Stepped Diameter Correction) gives both sides;
patterns harvested via the protocol + OpenPF, geometry via EZNEC's NEC export
(`tests/golden/lastz/yagi_geom.nec`). Numbers at 14.2 MHz, free space:

|                       | peak dBi | F/B dB | avg gain |
|-----------------------|---------|--------|----------|
| EZNEC uncorrected     | 9.089   | 16.03  | 1.038    |
| ezcalc raw            | 9.090   | 16.07  |          |
| EZNEC corrected       | 9.839   | 26.70  | 0.997    |
| ezcalc + Leeson (A)   | 9.800   | 23.41  |          |
| ezcalc + Leeson (B)   | 9.800   | 24.29  |          |

- Raw-vs-raw agreement (0.001 dB / 0.04 dB) proves engine + geometry parity.
- Our correction recovers the gain to 0.04 dB and ~70% of the 10.7 dB F/B
  correction. **Documented deviation:** EZNEC's exact substituted dimensions
  differ slightly from the textbook model (F/B is hyper-sensitive to element
  length); the equivalent-element h_eq values differ at the ~0.1–0.5% level.

## Probe results (tools/leeson_probe.py)
Now that the .EZ writer embeds sweep config, the probe runs fully programmatically:
generate 2-section stepped dipoles as .ez, harvest EZNEC's *corrected* feedpoint
Z, and backsolve in ezcalc for the equivalent uniform (h_eq, a_eq) reproducing
that Z (two observables R,X → two unknowns; backsolve matches EZNEC to <0.01 Ω).
Recovered substitutions for four geometries are in
`tests/golden/leeson_substitutions.csv`. Findings:

- **Equivalent length**: our reactance-matched h_eq is 0.4–1.7% *longer* than
  EZNEC's (the residual TL-model-vs-NEC end-effect, which grows with taper).
- **Equivalent radius**: our length-weighted a_eq is ~7% *smaller* than EZNEC's
  for strong tapers (0.7% for mild). A light current-weighting (∝|cos(ky)|^0.2)
  cuts that to ~3% RMS — physically sensible (favour the high-current fat
  centre) — but it is a 4-point fit, so we do NOT bake it into the recipe.
- **What actually drives Yagi F/B**: length, not radius. On the golden 5-el
  Yagi, changing the radius formula moves F/B by <0.03 dB, but F/B is
  *pathologically* sensitive to element length — a 0.5% h_eq reduction takes
  F/B from 23.4 → 26.9 dB (matching EZNEC's 26.70) and 1% overshoots to 34 dB.

Conclusion: our recipe already matches EZNEC's gain to 0.04 dB; the F/B gap is a
sub-1% length-tuning difference that a simple closed-form formula can't hit to
the ~0.2% precision F/B demands without overfitting. Reaching EZNEC-exact needs
the full per-section Leeson formulation from the book (position-dependent local
impedance + end-effect term); the recovered-substitution CSV is the reference
data for that work. The Wires-window "Show Stepped Dia Correction" display would
show EZNEC's dimensions directly but that VB6 window doesn't render under Wine
(same unmapped-form bug as the Transmission Lines window).

## Notes
- EZNEC's own NEC export of the Yagi confirms two of our reverse-engineered
  conventions verbatim: the current source is a distant tiny wire + NT card
  (virtual segment), and the EX amplitude is 1.414214 = √2 (RMS → peak).
- The v6 "extended" corrections for loaded/trapped elements remain out of
  scope (undocumented upstream); we raise NotApplicable for those groups.
