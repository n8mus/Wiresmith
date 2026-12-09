# The wiresmith application

A working EZNEC-style antenna modeler over the ezcalc engine.

```
.venv/bin/wiresmith [model.ez]        # or  python -m wiresmith.app
```

## Layers
- `wiresmith/ezfile.py` — .EZ model read/write (the file layer).
- `wiresmith/necdeck.py` — Model → NEC-2 deck with EZNEC conventions.
- `wiresmith/engine.py` — run a Model through ezcalc, return a `Result`
  (impedance, SWR, far-field cut, per-segment currents in RMS). This is the
  library boundary the GUI and any AI-automation layer call:
  ```python
  from wiresmith import ezfile, engine
  m = ezfile.read("dipole.ez")
  r = engine.calculate(m)
  print(r.impedance, r.swr50, r.far_field.peak_dbi, r.far_field.front_to_back())
  sweep = engine.swr_sweep(m, 13.5, 14.5, 21)   # [(f, Z, SWR), ...]
  ```
- `wiresmith/app.py` — PySide6 Control Center.
- `wiresmith/units.py` — display-unit conversion (model stores metres).

## Control Center
The main window mirrors EZNEC's: a model-summary table (double-click a row to
edit it) plus action buttons.
- **Open / Save / Save As** — .EZ models. **Save (Ctrl+S)** overwrites the
  current file; Save As (Ctrl+Shift+S) picks a new one. Any edit marks the
  model modified — an asterisk appears on the title bar and the File row —
  and closing with unsaved changes prompts Save/Discard/Cancel.
- **Import NEC deck… / Export NEC deck…** — round-trip .nec card decks.
  Import handles CM/CE, GW, GS scaling, GE, GN (incl. our GN 3 MININEC
  extension), FR, EX (peak→RMS ÷√2), LD 0/1/4/5, TL, and recognizes EZNEC's
  current-source idiom (gyrator NT + distant host wire → an I-type source).
  Cards that would silently change the physics if dropped (GM/GR/GX
  transforms, patches, incident-wave EX, general NT) refuse with a clear
  message; benign compromises (multi-frequency FR, whole-wire loads) import
  with a notes dialog. See `wiresmith/necimport.py`.
- **Src Dat** — feedpoint impedance and SWR at the model frequency.
- **FF Plot** — 2D polar pattern (QPainter) with dB rings, F/B, and a live
  mouse cursor readout.
- **FF 3D** — rotatable 3D far-field surface (software-rendered, no OpenGL
  needed): radius and colour follow gain over a 40 dB range, with a colour bar,
  X/Y/Z axes, and a green marker on the peak direction. The readout gives
  **peak gain and its elevation angle** (e.g. "Peak 7.09 dBi @ azimuth 0°,
  elevation 35°"). Drag to rotate, scroll to zoom. Hemisphere over ground,
  full sphere in free space.
- **SWR** — SWR-vs-frequency sweep built for iterative tuning. The range,
  step count and reference Z0 are asked once, then **remembered** (persisted via
  QSettings, so they survive restarts). The window stays open with **Re-run
  sweep** (or F5): adjust the antenna, hit it again, and the new trace is drawn
  over the previous one (older traces fade to grey) so the effect of the change
  is immediate. Shows the min and max SWR each with its frequency, plus the 2:1 bandwidth, dashed 2:1/3:1
  reference lines, and a marker at the model frequency. **Settings…** changes
  the range; **Clear history** drops the old traces. Edit ▸ SWR Sweep Setup
  reaches the same dialog.
- **SWR views** — the sweep window's *Show* box switches between SWR,
  **R & X**, **|Z| & phase** and a **Smith chart** normalised to the sweep's
  reference Z0 (2:1 and 3:1 circles dashed, start green, stop red). Hover any
  view for the nearest point's frequency, R ± jX, |Z|∠, and SWR. The choice
  is remembered.
- **Bands** — multi-band summary (`engine.band_summary`): tick bands (US
  ham bands, each with its own analysis frequency), set the SWR reference Z0
  and a "low angle"; one engine run per band gives R, X, SWR, best SWR across
  the band (11-point sweep), peak gain, takeoff angle (1° steps), its azimuth
  (5° steps) and the gain at the low angle toward that azimuth. *Copy table*
  puts it on the clipboard as tab-separated text.
- **Currents** — per-segment current magnitude (mA, RMS) and phase.
- **Wires / Sources / Loads** — editable tables in the model's display units.
- **Trans Lines / Networks** — table editors for transmission lines
  (Z0, physical length or "90d" electrical degrees or A = actual distance,
  VF, matched loss in dB/100 ft @ MHz, reversed/crossed, S/O stub ends),
  ideal transformers (per-port Z0; negative P2 reverses polarity), and R+jX
  L networks (series branch port1→port2, shunt across port 2; RLC-type
  networks in a file are preserved untouched).
- **Edit menu** — **Frequency…** with EZNEC's *Rescale* box (every wire
  end about the origin, non-gauge diameters and physical line lengths ×
  f_old/f_new; the SWR sweep range moves along), **Scale Wires…** (a factor
  or percentage on chosen wires, along chosen axes, about a chosen centre —
  "Centre on the antenna's highest point" keeps a mast-hung top in place —
  optionally diameters and line lengths; loose ends are reported;
  `wiresmith/scale.py`), and **Ground…**: type (free space / perfect /
  real high-accuracy / real MININEC) plus conductivity and dielectric
  constant, with the usual soil presets (salt water … extremely poor;
  average = 0.005 S/m, εr 13). The summary row names the soil.
  **Segmentation Check…** lists EZNEC's rules (`wiresmith/segcheck.py`):
  segments under 0.001 λ at the lowest frequency, over 0.1 λ at the highest,
  shorter than 4× the radius, and a source/load/network port whose adjacent
  segment differs in length by more than 1.5×. **Taper Segments at Ports**
  fixes the last one the way EZNEC's length tapering does: the neighbouring
  wire is split so its segments start at the port's length and grow by 1.5×,
  and every source/load/network reference is renumbered. **Antenna Height…** shifts the whole
  antenna vertically (sets the height of its lowest point, in display
  units) — distant virtual-segment wires are left untouched
  (`Model.raise_to`). Switching a free-space model to a ground type
  automatically offers this dialog when the antenna sits at Z ≤ 0. The MCP
  tools accept the same as what-if overrides (`evaluate_ez`/`sweep_ez`
  `height_m=`, `ground=`) without modifying the file.

## Validation
`tests/test_app.py` runs the GUI headless (Qt offscreen): opens models,
summarises them, drives a calculation, and paints both plot widgets. Visual
check: the 5-el Yagi (20m5elya.ez) renders a proper forward lobe with peak
9.09 dBi and F/B 16.07 dB, matching the golden uncorrected numbers exactly.

## Field-test fixes (from real use)
- **Current-source feedpoint impedance.** EZNEC current sources are driven via a
  gyrator NT on a distant host wire, so NEC reports the *host port* impedance —
  a backyard-dipole model showed SWR ~4900. An ideal gyrator inverts, so
  `engine.source_impedances()` returns 1/Z_host for current sources; verified
  identical (0.0006 Ω) to the equivalent voltage-source model.
- **Wire loss UI.** Wire Loss editor with material presets (copper, aluminium,
  silver, brass, steel…) or user resistivity/permeability; the summary row names
  the material. The engine already emitted NEC `LD 5` cards from `wire_rho`.
- **Antenna view axes.** View Antenna now labels the projected axes (X/Y/Z with
  the model's display units), draws a dimensioned grid, marks the origin, shows
  a ground line for over-ground models, numbers the wires, and offers X–Y / X–Z /
  Y–Z plane selection.
- **Pattern cuts.** Over real ground an azimuth cut at 0° elevation has no sky
  wave (it returned −999.99 dBi). `calculate()` now takes `cut="azimuth"`
  (defaulting to the model's plot angle, or 20° over ground) or
  `cut="elevation"`; FF Plot asks which, and an elevation slice defaults to the
  azimuth of maximum radiation.

## Model checks & error reporting
Before any calculation the app runs `engine.geometry_warnings()`: over real (or
perfect) ground it flags a horizontal wire lying in the ground plane (Z = 0) or
wires buried below it, with a plain-language hint to raise the antenna — the
usual mistake when switching a free-space model to real ground. A grounded
vertical (base at Z = 0, extending upward) is *not* flagged. If NEC still
rejects a model, its actual diagnostic (e.g. "SEGMENT 1 LIES IN GROUND PLANE")
is shown via `engine.EngineError`, instead of a silent failure.

- **Create menu** — **Loop…** (square, rectangle, triangle or regular
  polygon; horizontal or vertical in X–Z / Y–Z; by perimeter or width ×
  depth; height of the lowest wire; fed at the middle of a chosen side) and
  **Wire Path…** (paste X Y Z points, one per line, in display units; each
  pair becomes a wire, optionally closed). Both segment at N per wavelength
  at the highest frequency of use (default 40), give a fed wire an odd count,
  and either replace the model's wires or append. Library: `wiresmith/shapes.py`.

## Not yet in the GUI
Near field, frequency-sweep pattern overlays, stepped-diameter correction
toggle. The engine/file layers already
cover these — see PROJECT_OUTLINE.md phases 4–5.

## Desktop integration
`scripts/install-launcher.sh` installs, per-user (no root):
- `~/.local/share/applications/wiresmith.desktop` — menu entry under
  Science/Engineering/Electronics/HamRadio; `Exec` is resolved at install time
  to the repo's venv entry point, and takes an optional file argument (`%f`).
- `~/.local/share/icons/hicolor/scalable/apps/wiresmith.svg` — the app icon.
- `~/.local/share/mime/packages/wiresmith-mime.xml` — registers
  `application/x-wiresmith-model` for `*.ez`/`*.EZ` and makes wiresmith its default
  handler, so double-clicking a model in the file manager opens it.
Sources live in `packaging/`. Uninstall with `--uninstall`. The desktop entry
passes `desktop-file-validate`.
