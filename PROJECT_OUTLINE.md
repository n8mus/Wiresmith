# EZNEC-for-Linux — Deep Dive & Project Outline

Goal: a native Linux (Arch) application with full functional parity with EZNEC Pro/2+ v7.0,
followed by an AI-driven design-automation layer. Name: **Wiresmith** (chosen 2026-08-04 —
EZNEC® is a registered trademark of Roy W. Lewallen; a shipped version needs a distinct name
and a "not affiliated" notice).

---

## 1. Deep-dive findings: what EZNEC actually is

### 1.1 Status and licensing
- Current release: **EZNEC Pro/2+ v7.0.4** (the former $200 top-tier edition, minus NEC-4).
  Free since Roy Lewallen (W7EL) retired; support discontinued.
- License (from the v7 manual, p. 215): *"EZNEC Pro/2+ is offered to the public free of charge.
  It may be freely copied and distributed... may be freely copied and used for any purpose,
  individual or commercial, without charge."* The manual is likewise freely copyable.
- **Not open source.** ~80,000 lines of Visual Basic 6 (GUI) + Fortran (engines). Source never released.
- EZNEC Pro/4+ (NEC-4.2 engine) requires an LLNL license — out of scope. NEC-5 is a separate
  ~$110 LLNL license usable as an external engine — optional future support via its documented
  file interface.
- Legal footing for this project: clean-room reimplementation. The physics core (NEC-2) is
  **public domain** U.S. government code. We copy no EZNEC code, only replicate behavior and
  file formats (interoperability). We do not redistribute EZNEC binaries (though its license
  would even permit that).

### 1.2 Program anatomy (from extracting the Inno Setup installer — see `reference/install/`)
```
EZWpro2+.exe        2.9 MB  VB6 GUI ("Control Center" + all windows), 32-bit, needs MSVBVM60.DLL
EZCalc_70.exe       7.0 MB  Internal NEC-2 engine, single precision, 32-bit   ┐ Intel Fortran,
EZCalcD_70.exe      6.3 MB  Internal NEC-2 engine, double precision, 32-bit   │ Intel MKL PARDISO
x64/EZCalc(D)_70_x64.exe    Same engines, 64-bit                              ┘ + OpenMP (libiomp5md)
EZWf17/27/37.dll            Fortran helper DLLs (compute support for GUI)
Catenary.dll, CSi.dll, ScintillaEZ.dll, PrintPRO3.dll, unzip32.dll  (helpers)
EZW70.CHM                   Help file (= the 239-page manual)
Desc1.zip                   54 example models (.ez + .txt descriptions) → reference/examples/
```
- GUI ⇄ engine IPC is **file-based**: GUI writes `EZCalcIN.dat`, engine writes progress and
  `EZCalcOT.dat` / `TMP.TMP` → `LAST.TMP`; external engines are driven by writing a **NEC card
  deck** and parsing `NEC.OUT` / `NEC5.OUT`. Also emits `LastZ.txt` and `LastZ.s1p` (Touchstone).
- The "highly modified, much faster than original NEC-2" claim is explained by MKL (PARDISO
  strings present) + OpenMP threading + Intel Fortran. Nothing exotic — we can match this with
  OpenBLAS/LAPACK + OpenMP.
- Segment limit 45,000; single/double precision engine choice; multiple program instances.

### 1.3 Complete feature inventory (from the 239-page manual, `reference/EZW70_User_Manual.pdf`)
**Modeling:** wires table (end coords, diameter, segments, loss/conductivity, insulation);
auto-segmentation; segment-length tapering; segmentation check + geometry check; wire creation
helpers (catenary, helix, loop, radials, wire grid, meander); group modify; rescale; combine
descriptions; undo/redo.
**Insertion objects** (on segments or **virtual segments** V1–V999): sources (voltage, current,
split voltage/current), loads (R+jX, series/parallel RLC, Laplace rational function), transmission
lines (Z0, length or d-spec, VF, loss dB/100ft@MHz, normal/reversed, shorted/open stubs),
transformers (ideal, turns ratio incl. reversed), L-networks (two-branch reactive), Y-parameter
networks (Pro).
**Excitation:** conventional sources or plane wave (linear/RH/LH circular polarization).
**Ground:** free space; perfect; **MININEC-type** (perfect ground for currents/Z, real-ground
Fresnel reflection for pattern; grounded verticals, zero-ohm connection, add lumped R for ground
system loss); **High Accuracy** (NEC Sommerfeld-Norton, GN2); two ground media with radial or
linear boundary; NEC radial-screen approximation; ground wave analysis (surface wave at finite
distance).
**Outputs:** currents table (mag/phase), source data (Z, SWR, power), load data (loss), FF table,
NF table (E/H), 2D polar plots (elevation/azimuth slice, cursor readout, beamwidth, F/B, F/R,
sidelobe data, primary/secondary traces, TraceView overlays), 3D pattern (with 2D slice link),
View Antenna (3D geometry, current magnitude/phase overlay, insertion objects, virtual-segment
connections), SWR sweep graph (SWR/R/X/Z, reference Z0), average gain test, antenna efficiency,
frequency sweep (incl. sweep-file driven), OpenPF plot files, IONCAP/VOACAP export, printing.
**Interop:** reads/writes **NEC card decks** (documented card list: CE CM CW EK EN EX FR GA GC GD
GE GH GM GN GR GS GW GX IS LD NE NH NT NX RP TL WG XQ, with EZNEC-specific interpretations, RMS vs
peak source convention — magnitudes ÷ √2 on import); reads all older .EZ versions; wire-coordinate
import (two documented text formats); documented frequency-sweep input file format.
**Corrections:** **Stepped-diameter correction** (Leeson equivalent-element substitution for
telescoping-tubing elements; applied only when documented criteria met — collinear group, ≥2 wires,
open/grounded ends, near resonance, centered source; v6 added undocumented extended heuristics for
loaded elements); extended thin-wire kernel auto-enabled by diameter/segment ratio.

### 1.4 File formats
| Format | Status | Plan |
|---|---|---|
| `.EZ` model | Undocumented binary. Recon from 54 specimens: little-endian, int16 header/version fields, `R`-prefixed float32 frequency, 30-byte space-padded title, fixed-size records, single-char enums (units `MFT`, plot type, ground type…) | Reverse-engineer importer (v5–v7 priority); EZNEC-under-Wine generates controlled specimens to diff |
| NEC deck `.nec` | Documented in manual (card subset + quirks) | Full import/export — also our bridge to xnec2c/nec2c cross-validation |
| OpenPF plot file | **Fully documented** in manual (p. 203–208) | Implement read/write |
| Sweep input, wire-coordinate files | Documented formats | Implement |
| `LastZ.txt` / `LastZ.s1p` | Simple text/Touchstone | Implement |
| Native format | — | New human-readable JSON (`.ezx`), lossless superset |

---

## 2. The algorithms (what the engine must implement)

Primary references: *NEC-2 Part I: Theory* (Burke & Poggio, LLNL UCID-18834, 1981) — public
domain, complete equations; the public-domain NEC-2 Fortran + SOMNEC source; Leeson, *Physical
Design of Yagi Antennas* (ARRL 1992); EZNEC v7 manual.

1. **Method of Moments, thin-wire EFIE.** Wires → segments; current expanded in NEC's 3-term
   basis (constant + sine + cosine per segment) with current/charge continuity at junctions and
   ends; point matching (collocation) at segment centers; thin-wire kernel with **extended
   thin-wire kernel** option for thick segments.
2. **Matrix fill** — O(N²) interaction integrals (the dominant cost; parallelize with OpenMP).
3. **Solve** — dense complex LU (LAPACK `zgetrf/zgetrs` via OpenBLAS ≈ EZNEC's MKL). Double
   precision default (EZCalcD), single as speed option.
4. **Sources:** delta-gap voltage source; split source (two half-sources on adjacent segments);
   current source (network-transformed); plane-wave excitation (3 polarizations) for RX/NF work.
5. **Loads:** lumped Z(f) from R+jX, series/parallel RLC, Laplace s-polynomial ratio;
   **distributed wire loss** via surface impedance (skin effect, conductivity); **wire insulation**
   (dielectric sheath → distributed reactive loading).
6. **Networks:** transmission lines as lossless/lossy two-port admittance constraints between
   segments (NEC TL treatment) + EZNEC extensions: loss with √f scaling, stubs, reversal;
   transformers / L-networks / Y-param networks as NT-style admittance networks; **virtual
   segments** = phantom connection nodes.
7. **Ground models:**
   - Perfect: image theory.
   - MININEC-type: perfect-ground images for the matrix; far-field multiplied by Fresnel
     reflection coefficients of the real ground (fast; correct for grounded verticals).
   - High Accuracy: **Sommerfeld-Norton** — exact lossy-half-space field of each segment via
     precomputed Sommerfeld-integral interpolation grid (port SOMNEC; nec2c has a C port).
   - Two media (radial/linear boundary) applied to far-field reflection; radial-screen
     equivalent-impedance approximation.
8. **Far field:** radiation integral over current distribution; theta/phi components, total/axial
   ratio (circular polarization support), power gain vs dBi; ground-reflected ray for real
   grounds; **average gain test** = radiated/input power integral (model quality metric);
   efficiency; RDF. **Ground wave:** space + Norton surface wave at specified distance.
9. **Near field:** direct E and H evaluation on user grids.
10. **SWR/impedance sweep:** Z(f) at sources → VSWR vs user Z0, Smith-chart-ready s1p export.
11. **EZNEC value-adds to replicate:** auto-segmentation (conservative/minimum λ rules),
    segment-length tapering (geometric progression toward ends), segmentation/geometry checks
    (min/max seg length vs λ, length/diameter ratio, acute-angle and spacing warnings, connection
    validation), **stepped-diameter (Leeson) correction** with EZNEC's applicability rules,
    frequency-dependent TL loss model, RMS conventions, "last run" caching.

---

## 3. Existing open source to leverage

| Project | What it is | Use to us |
|---|---|---|
| NEC-2 Fortran + SOMNEC | Public domain original | Authoritative algorithm reference |
| `nec2c` (N. Kyriazis) | Faithful C translation, single binary | **Engine base candidate** (GPL) |
| `xnec2c` (KJ7LNW, active ≥2025) | Multithreaded GTK GUI on nec2c core | Cross-validation oracle; proof Linux NEC is viable; *not* EZNEC-like UX |
| `necpp` / PyNEC (T. Molteno) | C++ rewrite, unit tests, C/Python API | Engine base candidate; its test suite |
| 4nec2 (Windows freeware) | Alternate GUI, imports .EZ | Secondary .EZ-format oracle under Wine |

Strategy: **do not rewrite the physics from scratch.** Fork the `nec2c` lineage (or necpp) into
our engine library, then modernize: double precision throughout, LAPACK solve, OpenMP fill,
library API + JSON I/O, EZNEC feature extensions (virtual segments, transformers/L-networks, TL
loss, MININEC ground, insulation, Leeson correction — most are pre/post-processing layers around
the NEC core). License consequence: GPL-2 for the whole app (acceptable; confirm).

---

## 4. Proposed architecture

```
┌────────────────────────────  GUI (PySide6/Qt6, Python)  ───────────────────────────┐
│ Control Center · Wires/Sources/Loads/TL/Transformer/L-Net/Media windows            │
│ View-Antenna 3D (OpenGL) · 2D polar plots · 3D pattern · SWR graph · tables        │
└──────────────────────────────┬─────────────────────────────────────────────────────┘
                               │  Python model layer (geometry, objects, validation,
                               │  .ez/.nec/.ezx/OpenPF/s1p I/O, sweeps, Leeson corr.)
┌──────────────────────────────┴─────────────────────────────────────────────────────┐
│ libezcalc (C, from nec2c lineage): MoM fill (OpenMP) · LU (OpenBLAS) · SOMNEC      │
│ grounds · networks/TL · sources/loads · far/near fields — plus `ezcalc` CLI        │
│ (NEC deck or JSON in → JSON/tables out) usable headless = the future AI interface  │
└────────────────────────────────────────────────────────────────────────────────────┘
```
- Engine speaks files/JSON exactly like EZNEC's engine does → clean separation, testable, and the
  AI-automation phase gets a ready-made headless interface.
- Alternatives considered: all-C++/Qt (single binary, slower to build out), Rust (rewrite risk on
  validated numerics), Electron (no). Python GUI + C engine is the fastest route to parity and
  the best substrate for AI scripting; engine performance is native either way.

## 5. Verification strategy (the credibility backbone)
1. **EZNEC itself on this box** under Wine (32-bit VB6 → needs multilib wine + `winetricks vb6run`);
   fallback: Windows VM via QEMU/KVM (`/dev/kvm` present; needs a Windows ISO).
2. **Golden fixtures:** for each of the 54 shipped examples (+ new targeted models): source Z,
   gain, F/B, full FF tables, currents, SWR sweeps exported from EZNEC → committed; our engine
   must match within tolerance (target: gain ±0.05 dB, |Z| ±0.5%; deviations documented).
3. **Analytic sanity tests:** thin half-wave dipole (73 + j42.5 Ω), quarter-wave monopole over
   perfect ground, small loop, reciprocity, average gain = 1.000 lossless free space.
4. **Cross-validation:** same NEC decks through xnec2c/nec2c/necpp.
5. `.EZ` importer proven by: import → compute → matches EZNEC's own results for the corpus.

## 6. Phases
- **Phase 0 — Setup** (needs your sudo password once): install wine(+multilib), winetricks,
  qt6/PySide6, openblas, innoextract (already built from source in scratchpad); EZNEC running
  under Wine; repo scaffold + test harness. *Deliverable: EZNEC live on Arch; golden-data pipeline.*
- **Phase 1 — Engine:** libezcalc from nec2c lineage; double precision + LAPACK + OpenMP; SOMNEC;
  CLI; analytic + golden tests green for wires/sources/loads/perfect+Sommerfeld ground/FF/NF.
  *Deliverable: headless engine matching EZNEC on core examples.*
- **Phase 2 — Model & files:** model schema; NEC deck import/export per manual card list; `.EZ`
  importer (v5–v7); native `.ezx`; LastZ/s1p. *Deliverable: your existing .EZ files load.*
- **Phase 3 — Core GUI:** Control Center; Wires/Sources/Loads/TL windows; View Antenna with
  currents; run pipeline; data tables. *Deliverable: usable daily-driver for basic modeling.*
- **Phase 4 — Analysis UI:** 2D polar with cursor/stats/overlay traces, 3D pattern, SWR
  sweep/graph, average gain, OpenPF, printing/export.
- **Phase 5 — Full parity:** transformers, L/Y networks, virtual segments, Leeson correction,
  insulation, tapering, checks, plane wave, near field, ground wave, two media, wire-creation
  helpers, group modify/rescale, undo/redo, editor, IONCAP export, multi-instance.
- **Phase 6 — Ship:** docs, PKGBUILD/AUR, name + trademark hygiene.
- **Phase 7 — AI automation (design together after parity):** goal-spec schema (band, gain, F/B,
  SWR bandwidth, size/height/material constraints) → parametric template library (dipole, vertical,
  Yagi, quad, loop, LPDA, phased arrays) → optimizer loop (Nelder-Mead/differential evolution/CMA-ES
  driving the CLI engine) → auto-report. Exposed as an **MCP server** (create/edit/simulate/
  optimize tools) so Claude can run the whole design conversation-driven.

## 7. Risks
| Risk | Mitigation |
|---|---|
| .EZ format full fidelity across old versions | Focus v5–v7; NEC-deck path + EZNEC-under-Wine as converter for stragglers; 54-file corpus + generated specimens |
| Sommerfeld ground subtleties | Port proven SOMNEC, don't re-derive; xnec2c cross-check |
| v6 "extended" stepped-dia heuristics undocumented | Ship exact Leeson + rule detection; flag models needing the undocumented path; empirically fit later |
| Bit-exact parity impossible (Roy's private mods) | Tolerance-based parity, documented deviations |
| VB6 UI behavioral minutiae | Replicate workflows/semantics, not quirks |
| Wine breaks on EZNEC | KVM Windows VM fallback (user supplies ISO) |

## 8. Open decisions (need your input before Phase 0)
1. Stack: **C engine + Python/PySide6 GUI** (recommended) vs all-C++/Qt vs Rust.
2. License: GPL-2 (forced if we base on nec2c/xnec2c code) — OK?
3. Sudo moment for package installs when we start.
4. Do you own an NEC-4.2 or NEC-5 license? (If yes: external-engine support moves up.)
5. App name (EZNEC® is trademarked; "wiresmith" working title).

## Reference materials in this repo (`reference/`)
- `EZW70_User_Manual.pdf` (239 pp) + extracted `manual.txt`
- `EZNEC_Pro2plus_v7_setup.exe` (v7.0.4 installer, from eznec.com)
- `install/` — extracted installer payload (GUI, engines, help, DLLs)
- `examples/` — 54 example models (.ez + .txt)

Sources: [eznec.com](https://www.eznec.com/) · [v7 manual](https://eznec.com/misc/EZNEC_Printable_Manual/7.0/EZW70_User_Manual.pdf) · [FAQ](https://eznec.com/ez70faq.htm) · [xnec2c](https://github.com/KJ7LNW/xnec2c) · [necpp](https://tmolteno.github.io/necpp/index.html) · [NEC background](https://en.wikipedia.org/wiki/Numerical_Electromagnetics_Code)
