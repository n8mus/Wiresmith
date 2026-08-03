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

## L network
A series branch between the ports and a shunt branch across port 2, so
Zin = Zseries + (Zshunt ∥ Zload):  Y11 = Ys, Y12 = Y21 = −Ys, Y22 = Ys + Ysh.
Each branch (`Branch`) is a frequency-dependent impedance in one of EZNEC's load
forms — fixed R+jX, series RLC, parallel RLC, or trap (C ∥ lossy L) — with the
EZNEC "0 = component missing" rule (short in a series branch, open in a parallel
branch). The same `Branch` model will drive EZNEC loads in Phase 5.
Validated: NT-card Zin equals the analytic series+(shunt∥load); a lowpass L
(series L, shunt C) matches 100 → 25 ohm exactly; ezcalc consumes the L-network
NT card.

## Validation (`tests/test_network.py`)
- **Analytic** (authoritative — this is the exact model EZNEC uses):
  NT-card Zin equals the loaded-line `Z0(ZL+Z0·tanh γl)/(Z0+ZL·tanh γl)` formula
  for lossless and lossy lines; quarter-wave line inverts impedance; transformer
  presents z1·Zload/z2.
- **Engine cross-check**: ezcalc reads our computed lossless NT card identically
  (<1e-6) to its native `TL` card in the same two-wire topology — proves the NT
  path is correct end to end.
- **Loss**: matched-line power decays as the stated one-way dB (exp(−2α)).

## Cross-engine validation against real EZNEC (impedance)
A controlled two-wire + transmission-line model (`tests/golden/lastz/tltest.nec`:
source wire -> 50 ohm 30 m line -> 100 ohm load) run in EZNEC gives feedpoint
Z = 0.022 + j71.814 ohm at 14 MHz (`TLtest_lossless_LastZ.txt`). ezcalc's native
TL card reproduces it to 0.05 %, and — the loop-closing check — our computed NT
card (`ezenec.network.TransmissionLine`) reproduces it in the same topology to
the same tolerance (`tests/test_golden_impedance.py`). The residual reactance gap
is EZNEC's c = 299.7925 vs the engine's CVEL = 299.8.

RESOLVED — lossy TL cross-checked against EZNEC to 0.18% (see docs/ez-format.md):
the Phase-2 .EZ writer embeds the TL loss (block 14) and sweep config (block 11)
directly, bypassing the broken Transmission Lines window entirely. Historical
note on the Wine bug kept below for reference. EZNEC's loss is
entered only in its Transmission Lines window, and that window will not render
under Wine. Root cause (diagnosed with xwininfo): EZNEC creates the form but Wine
leaves it `IsUnMapped` (it reports as a ~135x17 title-bar stub); force-mapping it
with `xdotool windowmap` makes it `IsViewable` but the client area stays blank —
EZNEC never paints the grid, and resize/move/click repaint triggers don't help.
This reproduces identically on a real X server (:0) and headless Xvfb (:99), so
it is a Wine bug with this specific VB6 form, not a display issue.

The lossless impedance match above still confirms the TL two-port formulation
against EZNEC, and the loss terms are validated analytically against the exact
`tanh(gamma*l)` model EZNEC implements — so the lossy case is well supported;
only EZNEC's specific dB->alpha number remains unpinned. Alternatives to get it
later: (a) decode the TL-loss field in the .EZ binary and write a lossy .ez
directly (needs the .EZ writer, Phase 2), or (b) find a shipped example whose TL
already carries loss, open it (protocol handles .ez), and read its LastZ.

L-networks (the third EZNEC two-port) are not yet implemented — the RLC-branch
Y-matrix is straightforward and slots in the same way.
