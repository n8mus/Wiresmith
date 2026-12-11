# 160 m horizontal loop — Saginaw, MI (2026-12-09)

Site limits: at most 160 ft east-west × 135 ft north-south (smaller is
fine), corners at most 60 ft, fed with 75 Ω RG-11 (`docs/station.md`).
Goal: best 160 + 80 m antenna for local (overhead) and DX — Europe ~50°,
VK/ZL ~255° — and the US, with low SWR and a wide 2:1 range.

`tools/loop160.py` searches (differential evolution, ~2600 runs per balun)
E-W length, N-S length, height and the feed point anywhere on the
perimeter, for each balun ratio; SWR is referenced to 75 Ω × ratio.
Score per band (1.85 and 3.853 MHz): gain at 20° toward EU and VK/ZL,
half the overhead gain, a little of the weakest gain at 30°, worst SWR at
±50 kHz (160) / ±100 kHz (80), and SWR at target over 1.5.

| balun | loop at 60 ft, north-side feed | 160 m best / 2:1 | 80 m best / 2:1 | 80 m 20° EU / VK-ZL |
|---|---|---|---|---|
| 1:1 | 159 × 104 ft | 1.35 @ 1.905 / 1.875–1.930 | 1.76 @ 3.825 / 3.812–3.850 | −0.5 / −1.1 dBi |
| 1.5:1 | 160 × 102 ft | 1.01 @ 1.905 / 1.865–1.940 | 1.41 @ 3.837 / 3.800–3.875 | +0.6 / +0.7 |
| **2:1** | 160 × 103 ft | 1.29 @ 1.900 / 1.855–1.940 | 1.25 @ 3.825 / 3.750–3.875 | +0.2 / +1.2 |
| 2.5:1 | 160 × 103 ft | 1.60 @ 1.900 / 1.865–1.930 | 1.09 @ 3.812 / 3.725–3.875 | −0.1 / +1.4 |
| 4:1 | 160 × 101 ft | 2.50 (never 2:1) | 1.35 @ 3.812 / 3.725–3.900 | −1.4 / +1.9 |

**Pick (2:1):** `antenna models/160m Horizontal Loop - 160x103ft at 60ft,
2to1 balun, RG-11.ez` — 159.8 ft E-W × 102.7 ft N-S, corners at 60 ft,
525 ft of #12; feed on the north side 109 ft west of the NE corner.
160 m: 6.8 dBi straight up (NVIS — 60 ft is 0.11 λ), −5 to −7 dBi at 20°.
80 m (2 λ around): almost nothing overhead (−9.5 dBi), lobes 7.3 dBi at
55°, +0.2 / +1.2 dBi at 20° toward EU / VK-ZL.

Physics that no balun or feed point changes: the 160 and 80 m sweet spots
move together (160 best near 1.90 puts 80 near 3.83; 1.85 on 160 puts 80
near 3.73), each band's 2:1 range is ~80–125 kHz (tuner beyond), and on
80 m this loop is the DX antenna while the 60 ft super loop
(3.853 version) covers 80 m overhead/local work.

**Alternative (2.5:1):** same wire (160.0 × 102.7 ft, feed 104 ft west of
the NE corner) — better on 80 m (1.09, 150 kHz at 2:1), worse on 160 m
(1.60, 65 kHz). Scores marginally higher; the 2:1 is the more even of the
two. File: `... 2.5to1 balun, RG-11.ez`.

Not yet done: EZNEC cross-check.

## Alternative: 160 m end-fed half wave on the operator's 64:1 (2026-12-10)
RG-11 × 64 = 4800 Ω. Best layout: **inverted-L** fed from the west side —
transformer ~6 ft up at the NW corner, 17 ft counterpoise down the west
side, wire up to 60 ft, east 160 ft along the north side, then ~43 ft down
the east side: **257 ft of #14** in all. (All-horizontal at 60 ft matched
worse: 1.64, 35 kHz.)

| | 160 m | 80 m |
|---|---|---|
| with 175 pF across the coax side | 1.33 @ 1.850, 2:1 1.823–1.877 | 1.31 @ 3.80, 2:1 3.775–3.855 |
| no capacitor | 1.49 @ 1.855 | 1.11 @ 3.825, 2:1 3.790–3.875 |
| overhead | 5.1 dBi | −3.1 dBi |
| 20° / 30° EU, ZL, VK | −4.5/−1.4, −3.4/−1.0, −3.8/−1.5 | +1.6/3.7, +2.5/4.1, +1.8/3.5 |

On 160 m it is 1–3.5 dB better than the loop at 20° (the vertical leg),
1.7 dB less overhead. 40 m and 20 m are 12–16:1 (the bent wire's
harmonics miss the bands). Model assumes an ideal transformer; a real
64:1's leakage inductance changes the best capacitor (expect ~100–200 pF).
File: `160m End-Fed Half Wave - inverted-L 257ft, 60ft top, 64to1, RG-11.ez`
(SWR reference 4800 Ω; the capacitor is not in the file).

## Alternative: magnetic loop, 72 ft of 3" copper strap (2026-12-10)
Octagon, 9 ft sides (~22 ft across), vertical, plane aimed 50°/230°;
tunes 160 m at ~300 pF and 80 m at ~54 pF — the 2–500 pF vacuum variable
alone. Figures with copper loss (strap as 1.5" round, ρ × 1.5 for edge
crowding; free-space R 0.139 Ω at 1.85 MHz, hand calculation 0.146):

| 160 m (1.85) | R Ω | 3 dB BW | 20° EU / VK | overhead |
|---|---|---|---|---|
| bottom 6 ft (top 28) | 0.59 | 8.1 kHz | −5.5 / −6.5 | −4.5 |
| bottom 18.6 ft (top 40, VK4AMZ's 2 m over a shed) | 0.26 | 3.6 kHz | −2.1 / −3.1 | −1.9 |
| bottom 38 ft (top 60) | 0.18 | 2.4 kHz | −0.8 / −1.8 | −2.3 |
| top 60, edges 10 ft from 2 pines | 0.29 | 3.9 kHz | −2.8 / −3.8 | −4.4 |
| top 60, edges 20 ft from 2 pines | 0.23 | 3.2 kHz | −1.9 / −3.0 | −3.5 |
| top 60, FACE toward 2 pines 10 ft (trees on its axis) | 0.18 | 2.4 kHz | −0.8 / −1.8 | −2.3 |
| top 60, 12 pines 15–70 ft around | 0.26 | 3.6 kHz | −2.5 / −3.8 | −3.9 |

Pines: 80 ft trunks, 18", wood 0.01 S/m (0.003–0.03 changes < 0.4 dB).
On 80 m trees cost more (an 80 ft trunk is ~1/3 λ): edges 10 ft from two
pines −3.6 dB, 20 ft −1.8 dB, the stand ~−2.8 dB. A trunk on the loop's
axis couples nothing (symmetry), so hang it FACE-on to the support trees.
A floating metal shed roof under it changes < 0.1 dB; a grounded one costs
~1.4 dB at 2 ft over the ridge, ~0.7 dB at 2 m. A 12 ft helical winding of
the same strap is ~9 dB down on 160 m (radiation resistance goes with area²).

WireSmith fix found here: wire loss (LD 5) was dropped whenever a model
also had a series load (NEC clears loads when LD cards are split) —
`tests/test_wireloss_loads.py`. Earlier mag-loop figures were ~2.4 dB
optimistic; KT34XA.ez (trap loads + aluminium) was the one saved model hit.

## Best 160 m addition: shunt-feed the tower (2026-12-10)
Lot 180 ft N-S × 620 ft E-W (road on the west); tower in the clearing
~300 ft behind the house: Wilson MT-61 crank-up, 53 ft, mast to ~61 ft,
KLM KT34XA (~55 ft) + M2 6M5X (mast top). Modelled as a vertical with the
beams as top hat (elements bonded to the booms; ground loss as typical
measured values by radial count):

| 160 m @ 1.85 | Rrad | 20° gain, all directions, 16 / 32 / 60×130 ft radials |
|---|---|---|
| tower + KT34XA + 6M5X | 13.3 Ω (−j55, near resonance) | −2.3 / −1.3 / +0.3 dBi |
| tower + boom only | 8.1 Ω | −3.6 / −2.5 / −0.3 |
| bare tower to 61 ft | 5.4 Ω | −4.9 / −3.6 / −0.9 |
| 43 ft vertical (compare) | 2.7 Ω | −8.1 / −6.9 / −4.5 |

Gamma feed (tools/shuntfed_tower.py, saved model in antenna models/):
the MT-61 is tubular (sections nest — nothing clamps mid-tower) and the
WHOLE tower turns on its base rotator, so the gamma wire hangs from the
KT34XA boom at 54 ft, **~2.2 ft out from the mast**, straight down to a
bracket at the base; the beam stays on one heading on 160 m and the wire is
stored otherwise. Series C **~145 pF** at its foot → SWR 1.02 on RG-11 at
1.850 (32 radials; 16 → 145 pF, 60 → 141 pF). Distance out the boom sets
the resistance (1.5 ft 42 Ω, 2 ft 65 Ω, 2.5 ft 90 Ω, 3 ft 115 Ω) — slide
the clamp to trim. Wire size is electrically irrelevant (#14 141 pF … #8
150 pF) — #12 or #10 copper for strength. The side it hangs on moves the
pattern ≤0.3 dB. Fixed C: 2:1 ≈ 1.83–1.88; re-tuned C: 1.800 1.62 (161
pF) / 1.825 1.26 / 1.875 1.34 / 1.900 1.77 (127 pF) / 1.950 3.1. Capacitor
at 1.5 kW: ~4.5 A, Xc ≈ 600 Ω → ~2.7 kV RMS. KT34XA elements bonded to
the boom (KLM: no effect on the beam). **Model −0.9 dBi at 20°** with 32
radials (ground loss in one lead from the base bus to earth). Converged:
the feed Z needed ≥3× the usual segment density (a first pass at 1× read
5 ft out as the match — wrong); 3× and 4× agree within ~5 %. Crank-up: bond every
section joint, run it at one fixed height (tuning shifts when cranked).
Bond beam coax shields to the tower top and bottom (they carry 160 m
current). On 80 m the hat makes it 205+j389 Ω — a separate match/tap.
Receive: a reversible Beverage on the lot's SW→NE diagonal (~640 ft,
74°/254°: Europe 24° off, VK/ZL ~10° off) or a ~225 ft BOG / K9AY away
from the tower — the largest 160 m DX gain on receive.

### Radial plan for the shunt-fed tower (2026-12-10)
Rrad ≈ 13 Ω (tower + beams), so every ohm of ground loss counts. Number and
length go up TOGETHER — many short or a few long radials waste wire.

| Radial field | Wire | ground loss (typical) | 160 m @ 20° |
|---|---|---|---|
| 16 × 50 ft | 800 ft | ~18 Ω | ~−1.8 dBi |
| **32 × 60–70 ft** | **~2,000 ft** | **~11 Ω** | **~−0.8 dBi** |
| 60 × 130 ft | 7,800 ft | ~4 Ω | ~+0.7 dBi |

Plan: start with **32 × 60–70 ft** (two 1,000 ft spools); grow toward
**60 × 100+ ft** where the lot allows — past ~60 × 130 ft gains little.
- Wire: any cheap copper #14–#18, insulated lasts longer; on the surface
  (grass grows over it) or slit in 1–2".
- Unequal / bent lengths are fine: N-S runs are short (lot is 180 ft N-S),
  E-W can run long; keep them spread evenly round the tower, bend around
  trees as needed.
- At the tower: all radials to a copper ring/strap round the base, bonded
  to the tower, the ground rods and the coax shield (the ground-bus point).
- Same field cuts 80 m loss and is the tower's lightning ground.
- As radials go in, feed R falls a little: slide the gamma clamp slightly
  out the boom to stay at 1:1 (model: ~0.1 ft between 32 and 60 radials).

Feed hookup: coax center → vacuum cap → bottom of gamma wire (on an
insulator — hot, a few kV at legal limit); gamma top clamped to bare boom
2.2 ft out; coax shield → ground bus (tower base + radials); common-mode
choke at the feed box; shield grounded again at the house entry.

### 80 m on the same tower — crank height + the same gamma (2026-12-10)
`build(..., tower_ft=H)` moves tower top / KT34XA (H+1) / 6M5X (H+8).
80 m ground loss ~5 Ω (32 × 65 ft radials are ~λ/4 there).

Every crank height matches on 80 m (hang point + C); height trades
bandwidth for gain:

| tower | hang point out the boom | C @ 3.8 | SWR ±50 kHz, C fixed | 20° |
|---|---|---|---|---|
| 21 ft (nested, beam 22) | 3.4 ft | 242 pF | 1.27 | −1.1 dBi |
| 32 ft | 5.5 ft | 98 pF | 1.33 | −0.4 |
| 42 ft | 3.3 ft | 58 pF | 1.57 | −0.1 |
| **47 ft** | **2.2 ft — the 160 m clamp spot** | **46 pF** | 1.88 | **0.0** |
| 53 ft | 1.3 ft | 33 pF | 3.0 | +0.2 |

**One clamp, two bands:** gamma 2.2 ft out the boom for both. 160 m: tower
up to 53 ft, C ~145 pF. 80 m: crank down to **~47 ft**, C ~46 pF (the
gamma wire takes up ~6 ft of slack). With the clamp fixed, crank height
sets the feed resistance (45–49 ft all ≤1.18 at 3.8) and C cancels the
reactance. At 47 ft, C alone covers the WHOLE band: 3.5 1.23 (63 pF) /
3.6 1.17 / 3.7 1.10 / 3.8 1.02 / 3.9 1.08 / 4.0 1.20 (37 pF). For a
perfect edge match crank too: 3.55 → 49 ft, 54 pF, 1.06; 3.95 → 45 ft,
44.5 pF, 1.06. Model "80m Shunt-Fed Tower - MT-61 cranked to 47ft …" in
antenna models/: SWR 1.02, 0.0 dBi at 20°, peak +0.1 dBi at 26°.

### Installation notes: rotating base, rotor cable, capacitor box (2026-12-10)
The whole MT-61 turns on a large thrust bearing over a base rotator, so
the tower's RF ground path would otherwise run through the bearing and the
rotator (~7–8 A base current on 160 m at legal limit: arcing, "rusty bolt"
receive noise, pitted races, a match that drifts as the tower turns).
- **Bypass strap (essential):** wide copper strap / heavy braid from the
  TURNING tower (above the bearing) to the FIXED base / ground bus (below
  the rotor), with a slack loop for a full rotation; solid clamps to bare
  metal both ends; check the loop can't snag in a full turn. The model's
  ground bus assumes this connection.
- **Rotor cable:** it is at the low-voltage end of the vertical, but in
  its near field — wind several turns through a mix-31 toroid (or
  clamp-on mix-31) at the base; bond the rotor housing to the ground bus;
  0.01 µF ceramics from each control wire to chassis at the control box;
  surge protector at the house entry, grounded with the coax.
- **Beam coaxes:** shields bonded to the tower top and base, a common-mode
  choke on each at the base; route them and the rotor cable away from the
  gamma wire.
- **Capacitor box:** 2–4 ft up on a post/bracket at the base (out of
  snow, water, the mower; electrically negligible — the model's gamma foot
  is already 2 ft up, a small C trim absorbs it). The gamma terminal and
  capacitor are HOT (a few kV on 160 m): out of reach, consider a small
  fence. Short wide strap from the box ground (coax shield) to the ground
  bus. Gamma-wire bottom on an insulator.

### 60 m on the same tower (2026-12-10)
Ground loss ~3 Ω. Matches at any crank height up to ~37 ft; above ~42 ft
tower + beams approach a half wave on 60 m and the gamma cannot match.

| tower | hang point | C | SWR ch1/ch5, C fixed | 20° |
|---|---|---|---|---|
| 21 ft (nested) | 8.1 ft | 53 pF | 1.24 | 0.0 dBi |
| 27 ft | 5.0 ft | 41 pF | 1.29 | +0.1 |
| 32 ft | 3.0 ft | 32 pF | 1.43 | +0.2 |
| **34 ft** | **2.2 ft — the 160/80 m clamp spot** | **28.7 pF** | 1.40 / 1.63 | **+0.2** |
| 37 ft | 1.6 ft | 23 pF | 1.89 | +0.4 |

**Same clamp again:** crank to ~34 ft (34–35 ft both 1.08), C per channel
29.4 / 29.0 / 28.8 / 28.5 / 27.8 pF (5330.5 … 5403.5 kHz) → SWR ≤1.11
on every channel. Peak +0.5 dBi at 27°. Model "60m Shunt-Fed Tower -
MT-61 cranked to 34ft …" in antenna models/. The gamma wire takes up
~19 ft of slack at this height. (30 m: fully nested matched with 1.4 ft
out and only 8.8 pF — not finished, the higher-height runs were cut off.)

Band summary, one 2.2 ft clamp: 160 m 53 ft ~145 pF · 80 m ~47 ft
~46 pF · 60 m ~34 ft ~29 pF.
