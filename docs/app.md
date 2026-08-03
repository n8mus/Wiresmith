# The ezenec application

A working EZNEC-style antenna modeler over the ezcalc engine.

```
.venv/bin/ezenec [model.ez]        # or  python -m ezenec.app
```

## Layers
- `ezenec/ezfile.py` — .EZ model read/write (the file layer).
- `ezenec/necdeck.py` — Model → NEC-2 deck with EZNEC conventions.
- `ezenec/engine.py` — run a Model through ezcalc, return a `Result`
  (impedance, SWR, far-field cut, per-segment currents in RMS). This is the
  library boundary the GUI and any AI-automation layer call:
  ```python
  from ezenec import ezfile, engine
  m = ezfile.read("dipole.ez")
  r = engine.calculate(m)
  print(r.impedance, r.swr50, r.far_field.peak_dbi, r.far_field.front_to_back())
  sweep = engine.swr_sweep(m, 13.5, 14.5, 21)   # [(f, Z, SWR), ...]
  ```
- `ezenec/app.py` — PySide6 Control Center.
- `ezenec/units.py` — display-unit conversion (model stores metres).

## Control Center
The main window mirrors EZNEC's: a model-summary table (double-click a row to
edit it) plus action buttons.
- **Open / Save As** — .EZ models; **Export NEC deck** for the ezcalc deck.
- **Src Dat** — feedpoint impedance and SWR at the model frequency.
- **FF Plot** — 2D polar pattern (QPainter) with dB rings, F/B, and a live
  mouse cursor readout.
- **SWR** — SWR-vs-frequency sweep (prompts start/stop), rectangular plot.
- **Currents** — per-segment current magnitude (mA, RMS) and phase.
- **Wires / Sources** — editable tables in the model's display units.
- **Edit menu** — frequency and ground type (free space / perfect / real
  high-accuracy / real MININEC).

## Validation
`tests/test_app.py` runs the GUI headless (Qt offscreen): opens models,
summarises them, drives a calculation, and paints both plot widgets. Visual
check: the 5-el Yagi (20m5elya.ez) renders a proper forward lobe with peak
9.09 dBi and F/B 16.07 dB, matching the golden uncorrected numbers exactly.

## Not yet in the GUI
Loads/TL/transformer/L-network editors (the model layer supports them and they
compute; only their table editors are pending), 3D pattern, near field,
frequency-sweep pattern overlays, and stepped-diameter correction toggle. The
engine/file layers already cover these — see PROJECT_OUTLINE.md phases 4–5.
