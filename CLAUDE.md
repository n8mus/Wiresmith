# wiresmith — EZNEC-for-Linux rebuild

Full plan, algorithm deep-dive, and phase list: **PROJECT_OUTLINE.md** (authoritative).
Target: functional parity with EZNEC Pro/2+ v7.0.4, then AI design automation (Phase 7).

## Commands
- Tests: `.venv/bin/pytest` (engine battery skips unless both binaries below exist)
- Engine build: `cmake -S engine -B engine/build -G Ninja && ninja -C engine/build`
- Reference nec2c build (for comparison tests): `cd reference/upstream/nec2c && gcc -O2 -march=native -DPACKAGE_STRING='"nec2c local"' -o nec2c calculations.c fields.c geometry.c ground.c input.c main.c matrix.c misc.c network.c radiation.c shared.c somnec.c -lm`
  (exclude `nec2c.c` — duplicate `main`; upstream aborts on long output paths — run with `cwd=` and relative `-o`)

## Key facts
- Real EZNEC anatomy: VB6 GUI (`EZWpro2+.exe`) + Fortran engines (`EZCalc(D)_70.exe`,
  MKL PARDISO + OpenMP), file IPC (`EZCalcIN.dat`/`EZCalcOT.dat`), external engines via NEC decks.
- Reference materials: `reference/` (manual PDF p.203+ documents OpenPF format; NEC card
  subset documented at manual "Working With NEC Format Files"). 54 example .ez models in
  `reference/examples/` — the .EZ reverse-engineering corpus AND golden-test models.
- .EZ format recon: little-endian, int16 header fields, `R` + float32 frequency, 30-byte
  space-padded title, fixed-size records, single-char enums (`MFT` units, ground/plot types).
- EZNEC source convention is RMS (NEC decks are peak): divide EX magnitudes by √2 on import.
- Golden tolerance policy: gain ±0.05 dB, |Z| ±0.5% vs EZNEC-under-Wine fixtures.
- Wine prefix (once set up): `WINEPREFIX=~/.wine-eznec`, 32-bit, vb6run installed.

## Conventions
- Engine: C, GPL-2, double precision; no GUI deps in `engine/`.
- Python: `wiresmith/` package drives everything; GUI code imports model layer, never engine directly
  (always through the CLI/JSON boundary so the AI layer gets the same interface).
- Task list tracks phase progress; update statuses as work lands.
