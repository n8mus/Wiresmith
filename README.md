# Wiresmith

Wiresmith is a native Linux antenna modeling application targeting **full functional parity with
EZNEC Pro/2+ v7.0** (Roy Lewallen W7EL's Windows antenna modeler, freeware since 2022,
closed source), followed by an AI-driven, goal-oriented design-automation layer.

**Not affiliated with or endorsed by Roy Lewallen. EZNEC® is a registered trademark of
Roy W. Lewallen.** This is an independent clean-room reimplementation built on the
public-domain NEC-2 method-of-moments code and the GPL nec2c/xnec2c lineage.

See [PROJECT_OUTLINE.md](PROJECT_OUTLINE.md) for the complete deep-dive and phase plan.

## Layout
```
engine/          C computation engine: libezcalc + ezcalc CLI (Phase 1)
wiresmith/          Python package: model layer, file I/O, GUI (PySide6)
tests/           pytest suite: analytic checks, NEC decks, golden fixtures vs real EZNEC
scripts/         setup helpers (Arch packages, Wine+EZNEC install)
reference/       EZNEC v7 manual, installer payload, 54 example models (test corpus)
```

## Setup (Arch Linux)
```
bash scripts/arch-setup-packages.sh   # one-time, needs sudo: wine, openblas, etc.
python3 -m venv .venv && .venv/bin/pip install -e . pytest
bash scripts/setup-wine-eznec.sh      # installs real EZNEC under Wine for golden data
.venv/bin/pytest                      # run tests
```

## Running the app
```
bash scripts/install-launcher.sh       # add to the desktop menu (once)
.venv/bin/wiresmith [model.ez]            # or run directly
# or: .venv/bin/python -m wiresmith.app
```
The launcher installs a menu entry (Science / Electronics, search "wiresmith"),
an icon, and a `.ez` file association so double-clicking a model opens it.
Remove with `scripts/install-launcher.sh --uninstall`.
Open an `.ez` model, edit wires/sources/frequency/ground, then Src Dat (feedpoint
impedance + SWR), FF Plot (2D pattern with cursor), SWR (frequency sweep), or
Currents. Save as `.ez` or export a NEC deck. As a library:
```python
from wiresmith import ezfile, engine
m = ezfile.read("dipole.ez")
r = engine.calculate(m)
print(r.impedance, r.far_field.peak_dbi)
```

## License
GPL-2.0 (required by the nec2c-derived engine core). See [LICENSE](LICENSE).
