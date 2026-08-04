# Golden-data harvesting from EZNEC (under Wine)

We validate ezcalc against the *real* EZNEC Pro/2+ v7 engine (Roy Lewallen's
modified NEC-2), not just stock NEC-2, by running EZNEC headless and capturing
its own output as regression fixtures.

## Environment
- Wine prefix `~/.wine-eznec` (64-bit wow64; wine 11 dropped win32 prefixes).
- MS corefonts via `winetricks -q corefonts` — EZNEC hard-requires Arial and
  aborts drawing without it (Liberation substitutes are NOT enough; EZNEC checks
  for the literal "Arial" face).
- Headless display: `Xvfb :99 -screen 0 1400x1050x24`, driven with `xdotool`,
  screenshotted with ImageMagick `import`.
- Launch: `DISPLAY=:99 WINEPREFIX=~/.wine-eznec wine EZWpro2+.exe`.

## The AutoEZ IPC protocol (reverse-engineered from ac6la.com's AutoEZ VBA)
EZNEC publishes two hidden textbox HWNDs in the Wine registry under
`HKCU\Software\VB and VBA Program Settings\EZNEC\AutoEZ` (`Request`, `Response`).
Writing `"cmd|args"` to Request (WM_SETTEXT) makes EZNEC execute it
synchronously; the result is read from Response (WM_GETTEXT). `tools/ezmsg.exe`
(winegcc-built) does one round-trip; `tools/ezdrive.py` orchestrates.

Commands confirmed working:
| cmd | meaning | result |
|---|---|---|
| `99` | ping | `9999` when ready |
| `9` | program version | e.g. `070000004` |
| `1\|<C:\path.ez>` | open model | `0` ok |
| `4\|&H2134` | configure normal far-field calc | `0` ok — **runs the engine** |
| `6\|<t>\|<C:\path>` | write OpenPF file (t=1 2D .PF, t=3 3D .PF3) | `0` ok |

## Reliable golden channel: OpenPF
`4|&H2134` then `6|1|<path>.PF` writes an **OpenPF** far-field file (documented
format, manual pp. 203-208; parser in `wiresmith/openpf.py`). Contains per-cut
relative gain in dBi for total/horizontal/vertical/circular components at every
azimuth/elevation angle. This is the validated cross-engine metric — see
`tests/test_golden_openpf.py`.

First result (Dipole1.ez, free-space 0.5 m dipole @ 299.7925 MHz):
**EZNEC peak total gain 2.161 dBi vs ezcalc 2.160 dBi — 0.001 dB agreement.**

EZNEC also emits an OpenPF vendor block (type 140) embedding the full .EZ model;
our parser skips it by its length field. That embedded copy is a useful second
specimen for the .EZ-format work (see docs/ez-format.md).

## Impedance via frequency sweep — WORKING
LastZ.txt (comma-delimited Z + SWR, parser `wiresmith/lastz.py`) is the clean
impedance channel, written on any SWR/frequency sweep. To harvest it:
1. Sweep config lives *inside* each .EZ file. On a stock example, open the
   Frequency Sweep dialog, enable "Read Frequencies From File", and set its path
   to `$Freqs$.txt` via the **Select** button (the read-only File Name fields
   can't be typed into — the manual says so; the Select file dialog *does*
   accept a chosen file). Optionally set a Data File output name via its Select
   (a Save dialog, which accepts typed text) and check "Source Data (Incl. SWR)".
2. Write `$Freqs$.txt` (one frequency per line) into the OF path *before* the run.
3. Run `4|&H2125` then `3|&H2|&H1`.

**The fix that unblocked this:** the earlier "unable to write to the file"
modal (WhyQuit 6) was NOT a Wine bug — it was our own harness racing EZNEC's
file handles. We were `rm`/`cat`/`printf`-ing `LastZ.txt` and `$Freqs$.txt`
*during* the sweep; EZNEC holds them open and reports the collision literally
("if it is open in another application, close it"). Leave EZNEC's files alone
while a calculation is in flight and the sweep completes cleanly. Diagnosed with
`WINEDEBUG=+file` tracing (no failed CreateFile once we stopped touching them).

First result (Dipole1): EZNEC Z = 81.756 + j46.031 ohm vs ezcalc
81.749 + j46.004 — 0.03 % agreement. Fixture in tests/golden/lastz/,
test in tests/test_golden_impedance.py.

## Gotchas
- Don't `rm`/`cat`/rewrite EZNEC's output files (LastZ, $Freqs$) while a
  calculation is in flight — it races EZNEC's own handle and triggers the
  write-failure modal.
- `SendMessage` is synchronous: any modal dialog EZNEC pops blocks the ezmsg
  call until dismissed. Run ezmsg with a timeout and screenshot on hang.
