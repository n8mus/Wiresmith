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
format, manual pp. 203-208; parser in `ezenec/openpf.py`). Contains per-cut
relative gain in dBi for total/horizontal/vertical/circular components at every
azimuth/elevation angle. This is the validated cross-engine metric — see
`tests/test_golden_openpf.py`.

First result (Dipole1.ez, free-space 0.5 m dipole @ 299.7925 MHz):
**EZNEC peak total gain 2.161 dBi vs ezcalc 2.160 dBi — 0.001 dB agreement.**

EZNEC also emits an OpenPF vendor block (type 140) embedding the full .EZ model;
our parser skips it by its length field. That embedded copy is a useful second
specimen for the .EZ-format work (see docs/ez-format.md).

## Known blocker: impedance via frequency sweep
LastZ.txt (comma-delimited Z + SWR) is the clean impedance channel, written on
any SWR/frequency sweep. Driving the sweep headless is mostly solved:
- Sweep config lives *inside* each .EZ file; opening a stock example resets it,
  leaving "Read Frequencies From File" enabled with an empty path (→ modal
  "frequency file not found"). AutoEZ avoids this by baking the `$Freqs$.txt`
  path into its temp .ez.
- The read-only File Name fields must be set via the **Select** button's file
  dialog (the manual says so explicitly); typing into them is ignored.
- After configuring read-from-file=`$Freqs$.txt` and a Data File output, the
  far-field sweep still returns WhyQuit code 6 with a "unable to write to the
  file" modal — a Wine-specific write failure in EZNEC's sweep output path,
  still under investigation.

Impedance can meanwhile be taken from ezcalc directly (its source Z already
matches stock NEC-2 to 1e-6), and EZNEC's Z is recoverable by decoding the
OpenPF type-140 / PF3 result block. Prefer finishing the sweep path or the
PF3 decode before trusting cross-engine Z comparisons.

## Gotchas
- Don't `rm`/`cat`/rewrite EZNEC's output files (LastZ, $Freqs$) while a
  calculation is in flight — it races EZNEC's own handle and triggers the
  write-failure modal.
- `SendMessage` is synchronous: any modal dialog EZNEC pops blocks the ezmsg
  call until dismissed. Run ezmsg with a timeout and screenshot on hang.
