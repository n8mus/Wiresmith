# The design layer (`wiresmith.design`)

Goal-driven antenna design: describe *what you want* (frequency, band, ground,
height, wire, SWR target) and the layer designs the antenna with the real
ezcalc engine — no canned formulas, every number is a Method-of-Moments result.
This is the foundation of Phase 7 (AI design automation); the same Python API
will back the MCP design-agent server.

## CLI

```
wiresmith-design dipole     --freq 14.175 --band 14.0:14.35 --height 9 -o dip20.ez
wiresmith-design inverted-v --freq 7.15   --band 7.0:7.3    --height 12
wiresmith-design vertical   --freq 7.15   --ground good --wire 2.0
```

Options: `--ground` {free, perfect, average, good, poor, extremely-poor,
fresh-water, salt-water}, `--wire` `"#14"`/`"#12"` (AWG) or mm, `--z0`,
`--swr` target (default 2.0), `--no-match`, `--no-optimize` (resonate only),
`--evals`, `-o out.ez`. Output `.ez` opens directly in the GUI with the
sweep range and SWR reference Z0 already set — hit SWR Sweep and go.

## Pipeline (`design/report.py: design()`)

1. **resonate** — secant iteration on the first (length-like) parameter until
   feedpoint X ≈ 0 at the design frequency. EZNEC's Resonate button, automated.
   Typically 4–6 engine runs.
2. **tune** — for multi-parameter templates (inverted-V: leg length + included
   angle), Nelder-Mead over `band_cost` = Σ max(SWR−target,0)² across the band
   + 0.05·worst. 1-D templates get a small golden refinement around resonance.
3. **evaluate** — SWR at 7 band frequencies, resonant frequency by bisection on
   the sign change of X, full 3-D pattern (`engine.pattern_3d`) for peak gain
   and takeoff elevation.
4. **match** (if the raw worst SWR misses the target) — exact L-network solve
   (`design/match.py`): both topologies (shunt-at-load for R∥ > Z0,
   shunt-at-line for R < Z0), both ± roots, evaluated by cascading the exact
   two-port (`network.LNetwork`) against the engine's Z(f) over the band; the
   candidate with the lowest worst-case matched SWR wins. Reported as
   buildable µH / pF values.
5. **report** — `DesignResult.narrative()`: dimensions in metres *and* feet,
   feedpoint Z, resonance, band SWR vs target, pattern peak, match values, and
   honest caveats (radial losses, component Q).

## Templates (`design/templates.py`)

| kind        | params                  | notes                                            |
|-------------|-------------------------|--------------------------------------------------|
| dipole      | length_m                | flat, along y, centre-fed, ~40 segs/λ (odd)       |
| inverted-v  | leg_m, included_deg     | short apex feed wire + two sloping legs           |
| vertical    | height_m                | base-fed at ground, MININEC ground (`ganal="M"`)  |

Start values and bounds are in wavelengths, so any HF band works unchanged.
Adding a template = one entry in `TEMPLATES` (name, params, start, bounds,
build) — the optimizer, matcher, report, and CLI pick it up automatically.

## Validated results (average ground unless noted)

- 20 m dipole @ 9 m: 10.34 m total, 80+j0 Ω, SWR 1.60–1.77 over 14.0–14.35, 6.5 dBi @ 35°. ~5 s.
- 40 m inverted-V @ 12 m apex: legs 10.07 m, **optimizer found 108° included angle
  lowers the feedpoint to 60 Ω for a better 50 Ω match** — real physics discovered
  by search. SWR 1.21–1.84. ~25 s.
- 40 m quarter-wave vertical (good ground): 10.24 m, 37+j4 Ω. ~1.5 s.
- L-match check: 80 Ω dipole to 50 Ω → series 289 pF + shunt 1.16 µH,
  matched SWR 1.00 at centre (exact at f0 by construction).

Tests: `tests/test_design.py` (goal parsing, template validity, resonate
accuracy, analytic match exactness, full-pipeline + .ez round-trip, CLI smoke).

## MCP server (`wiresmith-mcp`)

The same design layer exposed to AI assistants over the Model Context
Protocol (`wiresmith/design/mcp.py`, stdio transport, `mcp>=2.0` SDK —
installed in the venv; declared as the `mcp` optional dependency). The repo's
`.mcp.json` registers it project-scoped for Claude Code: open a session in
this directory (approve the server once) and Claude designs antennas
conversationally — "design me a 40 m inverted-V for my 30-foot trees" runs
the real engine.

Tools:

| tool             | what it does                                                    |
|------------------|-----------------------------------------------------------------|
| list_options     | templates, ground presets, wire/units conventions               |
| design_antenna   | full pipeline (resonate → tune → evaluate → match → narrative); optional save_path; result kept for save_design |
| resonate_antenna | fast resonant dimensions only (~1–2 s)                          |
| evaluate_ez      | feedpoint Z / SWR per source + 3-D pattern peak of a .ez file   |
| sweep_ez         | SWR sweep of a .ez (defaults to the file's embedded sweep + Z0) |
| save_design      | write the last design_antenna result as a .ez                   |

Tests: `tests/test_mcp.py` — tool functions directly plus a live stdio
round-trip (spawn the real server, initialize, list tools, run an
engine-backed resonate through the protocol).
