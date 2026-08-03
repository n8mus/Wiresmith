# .EZ file format — reverse engineering notes

Working notes from binary analysis of the 54-model corpus in `reference/examples/`
(EZNEC-shipped examples, saved by various EZNEC versions 1996–2022). All values
little-endian. Confirmed = holds across the whole corpus; hypothesis = needs
save-diff testing against real EZNEC under Wine.

## Header (confirmed)
| Offset | Type | Meaning | Evidence |
|---|---|---|---|
| 0x00 | int16 | **Wire count** | Vert1=1, W8jk=2, Logper=24, Elevrad2=44, 20m5elya=55 |
| 0x02 | int16 | 0 or 1 — hypothesis: ground present (0=free space) | Dipole1/Vhfgp/Logper/20m5elya=0 (free space), Vert1/15mquad/4-squares=1 (over ground) |
| 0x04 | char | `R` (record/units marker?) | `R` in all 28 checked |
| 0x05 | f32 | **Frequency, MHz** | 7.0 Vert1, 299.7925 Dipole1, 21.2 15mquad, 146.0 Vhfgp |
| 0x09 | ? | 9 bytes incl. f32 1.0 at 0x0e | |
| 0x12 | char[30] | **Title**, space-padded | matches all descriptions |

## Observed fields in Vert1.ez (1 wire, 40 m resonant vertical, average ground)
| Offset | Value | Interpretation |
|---|---|---|
| 0x041 | `MFT` chars | units flags (M=meters / FT=feet?) — appears in every file |
| 0x044 | f32 1304.0 | same value in Dipole1 — some default (plot scale?) |
| 0x04c | f32 180.0 | 360.0 in Dipole1 — plot range degrees? (elev vs az slice) |
| 0x06e | f32 75.0 | alt SWR Z0 default 75 Ω? |
| 0x0aa | f32 0.005 | **ground conductivity S/m** (EZNEC "average" default) |
| 0x0ae | f32 13.0 | **ground rel. permittivity** (average default) |
| 0x0ce | f32 10.3 | wire end coordinate — 10.3 m vertical height |
| 0x0d2 | f32 0.04 | wire diameter field? (units TBD) |
| 0x152 | f32 197.0 | ? |
| 0x155 | `EC` chars | section marker? |

## Observed fields in Dipole1.ez (1 wire, 0.5 m free-space dipole, 11 seg)
Confirms wire geometry is stored as float32 endpoint coords + diameter:
| Offset | Value | Interpretation |
|---|---|---|
| 0x005 | f32 299.7925 | frequency MHz |
| 0x06e | f32 75.0 | Alt SWR Z0 default |
| 0x0be | f32 -0.25 | wire End1 Z (m) |
| 0x0ca | f32 0.25 | wire End2 Z (m) — 0.5 m dipole on z-axis |
| 0x0d2 | f32 0.001 | wire diameter (m) → NEC radius 0.0005 |
| 0x0dc | f32 50.0 | source Z0 / SWR ref |
This deck (`GW 1 11 0 0 -.25 0 0 .25 .0005`) run through ezcalc gives peak gain
2.160 dBi vs EZNEC's 2.161 dBi (see docs/golden-data.md) — the geometry decode
is correct.

## Structure hypotheses
- Fixed-size records per object type (wire/source/load/TL): W8jk and Cardioid both
  2 wires and both exactly 850 bytes. File size grows ~170 B/wire on big files.
- Single-char enums throughout (`R`, `M`/`FT`, `Z`, `EC`, `PA`, `IZ`, `AH` observed).
- v7 can *read* every corpus file, so implementing the newest write-variant plus
  version-gated readers should be guided by the header int16s (0x00/0x02 differ
  between 1996 saves and 2021+ saves in second field usage — verify).

## Systematic decode plan (once EZNEC runs under Wine)
1. Save a minimal 1-wire model; change ONE field at a time in the GUI; save-as; binary
   diff each pair → exact offset map, field by field.
2. Confirm units handling (m/ft/wavelength), per-wire record layout, source/load/TL
   record layouts, insertion-object addressing (wire #, % along wire).
3. Encode findings as a `construct`/struct-based parser `ezenec/ezfile.py` with the
   54-file corpus as its regression suite (parse → re-serialize → byte-compare where
   version matches; parse → model → NEC deck → engine → compare results otherwise).
