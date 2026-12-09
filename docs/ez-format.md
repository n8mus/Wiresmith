# .EZ file format — authoritative layout

Implemented in `wiresmith/ezfile.py` (reader + writer). Derived from AutoEZ's VBA
(ReadWriteEZ module, ac6la.com — AutoEZ writes .ez files EZNEC reads), verified
against the 54-model corpus (28/28 distinct files parse; known models match
their documented values) and end-to-end: our writer's files are accepted and
computed by EZNEC itself.

All little-endian, VB6 packed records of 170 bytes; **all values stored in
metres** (the Units field only controls display: M/L/F/I/W = m/mm/ft/in/wl,
DiaUnits likewise; wavelength display uses c = 299.7924 m·MHz).

```
offset 0        EzType1 header (170 B)
170 + i·170     record i (EzType2, 170 B) — PARALLEL arrays: record i carries
                medium i, wire i, source i, load i and trans-line i fields;
                MaxMWSL = max(NM, Nw, NSrc, NL, NT) records total
then            EzType3 near-field (170 B), EzType4 filler (170 B)
then            typed blocks until EOF, header {type:i16, len:i32, rev:u8,
                numberOf:i32} (11 bytes; len includes the header):
                  11 sweep setup (340 B total: flags, FStart/Stop/Step and the
                     freqs-input + data-output file paths packed in a 301-char
                     FileSpecs; Flags 0x2125 = far-field sweep reading
                     frequencies from file; EndTest = 12345)
                  12 wire insulation (per wire: DielC, Thk, LTan)
                  13 wire loss (Rho, Mu)
                  14 TL loss — column-major: all Loss f32s then all
                     LossFreq f32s; Loss stored in dB per METRE
                  15 transformers  17 L networks (column-major, one dummy
                     leading entry per column)   18 virtual segments
```

Key header fields (see `_T1_FIELDS` for the full 52): counts (Nw, NSrc, NL,
NT, NM, NX, NLNet, NVirt), FMHz, Title (30 chars), ground Gtype F/P/R with
GAnal H/F = Sommerfeld else MININEC-type, wire loss WRho/WMu, **magic
Ck = 1304** at offset 63 (write also ORdb = 1304.0, VerCode = 49,
PgmVerCode = 50000200, SWRZ0 = 75).

Record fields: wire ends + diameter (WDiaGa = AWG gauge or −1 = explicit
metres) + segments; source SWNr/SWPct (% from End 1) + RMS magnitude/phase +
type V/I/W/J (voltage/current/split-V/split-I); load (LType Z or RLC S/P/T or
Laplace; LConn S/P = series/parallel-connected); trans line (wire −1 = shorted
stub, −2 = open; Z0 sign = reversed; length > 0 metres, < 0 −degrees,
0 = actual distance; VF).

Virtual segments are stored as one extra distant wire whose segments are the
nodes (header NVirt + block 18 mapping) — the same representation
`wiresmith/virtualseg.py` uses, confirmed by EZNEC's own NEC export.

## Deck generation (`wiresmith/necdeck.py`)
Model → NEC-2 deck with EZNEC's conventions, several confirmed verbatim from
EZNEC's export: RMS→peak ×√2 on EX; current sources via the gyrator NT
(Y11=Y22=0, Y12=j1) on a distant 3-seg wire; MININEC ground = our GN 3;
loads evaluated to LD 4 at the deck frequency (parallel-connected = shunt NT);
lossless lines = native TL (length/VF, negative Z0 = crossed); lossy lines =
computed NT from `wiresmith.network`; stubs (wire −1/−2) = a one-port NT
self-loop carrying the stub's input admittance (series with the wire alone,
parallel with a source on the same segment — `tests/test_stub.py`). v1
limitations raise NotImplementedError: split sources, Laplace loads, second
medium.

## Validation highlights (tests/test_ezfile.py)
- 28/28 corpus files parse; Dipole1/Vert1/DipTL1 field-level spot checks.
- Import → deck → ezcalc reproduces the golden numbers: Dipole1 Z within
  0.03% of EZNEC's LastZ; 55-wire Yagi pattern = EZNEC uncorrected to 0.001 dB.
- Writer round-trip preserves all fields (incl. block 14 TL loss).
- **Closed loop with EZNEC**: our writer's lossy-TL model (with embedded
  block-11 sweep) was opened and computed by EZNEC entirely via the automation
  protocol — no GUI — and our reader→deck→engine pipeline reproduces EZNEC's
  lossy feedpoint Z to 0.18% (tests/golden/ezfiles/lossytest.ez +
  lastz/LossyTL_LastZ.txt). This also retires the lossy-TL blocker from
  docs/networks.md and makes all future golden harvests fully programmatic.
