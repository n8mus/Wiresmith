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
