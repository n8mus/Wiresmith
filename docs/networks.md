# EZNEC two-port insertion objects (transmission lines, transformers, L-networks)

Implemented in `ezenec/network.py` as computed NEC **NT** (Y-parameter) cards.
NEC's native TL card is lossless only, but its NT card carries an arbitrary
complex admittance matrix, and the ezcalc engine already consumes NT natively
(network.c) — so every EZNEC two-port becomes a computed NT card with **no engine
change**. This keeps the engine pure-NEC and the EZNEC semantics at the Python
boundary (same split as the RMS convention).

## Transmission line (with velocity factor + EZNEC loss model)
Reciprocal two-port with Y11 = Y22 = Y0·coth(γl), Y12 = −Y0·csch(γl):
- electrical length θ = 2π·l / (VF·λ0), λ0 = CVEL/f (CVEL = 299.8, matching the
  engine so our lines agree with the native TL card to full precision)
- EZNEC loss model: stated dB/100 units at a reference "Loss Freq", scaled by
  √(f/f_loss) elsewhere (skin-effect idealization), or constant if f_loss = 0
- complex characteristic impedance Z0·(1 − j·α/θ) (low-loss idealized line,
  resistive/skin-effect loss, no dielectric loss — per the manual)
- reverse connection flips the sign of Y12

## Transformer
Ideal-ish, specified by two port impedances: turns ratio t = √(z1/z2), so a load
z2 on port 2 presents z1 on port 1 (Zin = t²·Zload + r). A small series
resistance r regularizes the otherwise-singular ideal-transformer Y-matrix, as
the EZNEC manual describes ("small resistance in series with each winding").

## Validation (`tests/test_network.py`)
- **Analytic** (authoritative — this is the exact model EZNEC uses):
  NT-card Zin equals the loaded-line `Z0(ZL+Z0·tanh γl)/(Z0+ZL·tanh γl)` formula
  for lossless and lossy lines; quarter-wave line inverts impedance; transformer
  presents z1·Zload/z2.
- **Engine cross-check**: ezcalc reads our computed lossless NT card identically
  (<1e-6) to its native `TL` card in the same two-wire topology — proves the NT
  path is correct end to end.
- **Loss**: matched-line power decays as the stated one-way dB (exp(−2α)).

Pending: a direct numerical cross-check of the *lossy* case against real EZNEC
awaits the impedance-harvest fix (docs/golden-data.md); the analytic model is the
same one EZNEC implements, so agreement is expected. L-networks (the third EZNEC
two-port) are not yet implemented — the RLC-branch Y-matrix is straightforward
and slots in the same way.
