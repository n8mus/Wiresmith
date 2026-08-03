# Leeson stepped-diameter correction

NEC-2 mis-models elements whose connected wires have different diameters
(telescoping Yagi tubing). EZNEC corrects this with Leeson's equivalent-element
method ("Physical Design of Yagi Antennas", ARRL 1992). Ours is in
`ezenec/leeson.py`; applicability rules per the EZNEC manual are enforced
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

## Refinement plan (to reach EZNEC-exact substitution)
Probe EZNEC with simple 2-section stepped dipoles: harvest the *corrected
feedpoint impedance* (LastZ), then solve in ezcalc for the (h_eq, a_eq) that
reproduce that Z — two observables (R, X), two unknowns, exact recovery of
EZNEC's substitution per case. A few cases across taper ratios/frequencies
identify Roy's precise recipe (e.g. per-section log arguments, slope matching,
end-effect terms). Alternatively the Wires-window "Show Stepped Dia Correction"
display shows the substitution directly, if that VB6 window renders under Wine.

## Notes
- EZNEC's own NEC export of the Yagi confirms two of our reverse-engineered
  conventions verbatim: the current source is a distant tiny wire + NT card
  (virtual segment), and the EX amplitude is 1.414214 = √2 (RMS → peak).
- The v6 "extended" corrections for loaded/trapped elements remain out of
  scope (undocumented upstream); we raise NotApplicable for those groups.
