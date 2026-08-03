# engine/ — ezcalc computation core

NEC-2 method-of-moments engine forked from nec2c (GPL-2, commit 55be1e0,
https://github.com/KJ7LNW/nec2c — Neoklis Kyriazis's C translation of the
public-domain LLNL NEC-2 Fortran, including the SOMNEC Sommerfeld ground code).

Changes from upstream so far:
- Crout LU (`factr`/`solve` in `src/matrix.c`) replaced with LAPACK
  `zgetrf`/`zgetrs` via OpenBLAS (threaded solve). The historical "fill
  transposed, un-transpose in factr" layout is preserved because `network.c`
  shares these routines for the network matrix.
- OpenMP-parallel matrix fill: one parallel region spans cmset's wire-source
  loop; per-source setup runs redundantly per thread (writes only
  threadprivate state), trio/segj and load modifications run in `single`
  sections, cmww's observation loop is an orphaned worksharing `for`.
  The legacy COMMON-heritage scratch (`dataj`, `gwav`, `incom`, `tmi`, the
  `tmh` file static, `intrp`'s interpolation cache) is `omp threadprivate`.
  Two pitfalls encoded here, do not regress them:
  1. `gwav.u/u2` and `dataj.rkh/iexk` are set during *serial* setup, so each
     thread re-seeds them at region start (else worker threads compute NaNs
     on Sommerfeld models).
  2. GOMP's default active spin-wait costs ~10× wall time at the fill
     barriers; main() re-execs once with OMP_WAIT_POLICY=passive if unset.
- Fixed-size 81-char file name buffers enlarged (upstream aborts on long paths).

Benchmarks (16-core E5-2670, vs serial upstream nec2c, identical output):
- 2100-segment free-space array: 11.4 s → 1.12 s (~10×)
- 840-segment array over Sommerfeld ground: 2.04 s → 0.38 s (~5×)

Build:
```
cmake -S engine -B engine/build -G Ninja && ninja -C engine/build
```

Known upstream oddity (preserved, not fixed): the transposed-fill-to-`cw`
branch in cmww indexes `cw[jx*obs*nw]` where `jx+obs*nw` looks intended;
only reachable via symmetry cases we don't exercise yet — investigate
before enabling symmetry.

Planned next (see PROJECT_OUTLINE.md Phase 1):
- Library API + JSON I/O alongside the NEC-deck CLI
- EZNEC feature extensions: MININEC-type ground, virtual segments,
  transformers/L-networks, TL loss model, stepped-diameter (Leeson) correction
