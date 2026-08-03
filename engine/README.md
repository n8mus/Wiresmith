# engine/ — ezcalc computation core

NEC-2 method-of-moments engine forked from nec2c (GPL-2, commit 55be1e0,
https://github.com/KJ7LNW/nec2c — Neoklis Kyriazis's C translation of the
public-domain LLNL NEC-2 Fortran, including the SOMNEC Sommerfeld ground code).

Changes from upstream so far:
- Crout LU (`factr`/`solve` in `src/matrix.c`) replaced with LAPACK
  `zgetrf`/`zgetrs` via OpenBLAS — threaded solve, ~3.3× faster at 2100
  segments, identical results (validated by `tests/test_engine.py`).
  The historical "fill transposed, un-transpose in factr" layout is preserved
  because `network.c` shares these routines for the network matrix.
- Fixed-size 81-char file name buffers enlarged (upstream aborts on long paths).

Build:
```
cmake -S engine -B engine/build -G Ninja && ninja -C engine/build
```

Planned next (see PROJECT_OUTLINE.md Phase 1):
- OpenMP-parallel matrix fill (now the dominant cost; needs threadprivate
  treatment of the `dataj`-heritage scratch globals in `shared.c`)
- Library API + JSON I/O alongside the NEC-deck CLI
- EZNEC feature extensions: MININEC-type ground, virtual segments,
  transformers/L-networks, TL loss model, stepped-diameter (Leeson) correction
