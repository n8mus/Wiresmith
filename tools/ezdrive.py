#!/usr/bin/env python3
"""ezdrive — drive a headless EZNEC (under Wine/Xvfb) to harvest golden data.

Reverse-engineered from the AutoEZ (ac6la.com) VBA interface. EZNEC exposes a
hidden Request/Response textbox pair whose HWNDs it publishes in the Wine
registry under Software\\VB and VBA Program Settings\\EZNEC\\AutoEZ. Writing a
"command|args" string to Request (WM_SETTEXT) makes EZNEC execute it
synchronously; the result is read back from Response (WM_GETTEXT). Our small
ezmsg.exe helper does one such round-trip.

Commands used here (from the VBA):
  99                 ping            -> "9999" when ready
  9                  program version -> e.g. "070000004"
  1|<path.ez>        open model      -> "0" ok
  4|<hexflags>       configure sweep (far field = &H2125)
  3|&H2|&H1          run sweep       -> "0" ok, "3" = priming handshake

The sweep reads frequencies from  <OFPath>\\$Freqs$.txt  and always writes
impedance/SWR to  <OFPath>\\LastZ.txt  (comma-delimited), regardless of the
Data File output setting. The "3" response is handled with AutoEZ's retry:
rewrite $Freqs$ with the frequency (and freq+0.1), re-issue, and read again.
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import time

WINEPREFIX = os.path.expanduser("~/.wine-eznec")
DISPLAY = os.environ.get("EZ_DISPLAY", ":99")
EZMSG = pathlib.Path(__file__).with_name("ezmsg.exe")
DOCS = pathlib.Path(WINEPREFIX) / "drive_c/EZNEC 7.0/Docs"  # OFPath and ENPath\\Ant
ANT = DOCS / "Ant"
FREQS = DOCS / "$Freqs$.txt"
LASTZ = DOCS / "LastZ.txt"
FLAGS_FARFIELD = "&H2125"


def _env():
    e = dict(os.environ)
    e["WINEPREFIX"] = WINEPREFIX
    e["DISPLAY"] = DISPLAY
    e["WINEDEBUG"] = "-all"
    return e


def read_hwnds() -> tuple[str, str]:
    out = subprocess.run(
        ["wine", "reg", "query",
         r"HKCU\Software\VB and VBA Program Settings\EZNEC\AutoEZ"],
        env=_env(), capture_output=True, text=True, timeout=30).stdout
    req = resp = None
    for line in out.splitlines():
        p = line.split()
        if len(p) >= 3 and p[0] == "Request":
            req = p[-1]
        elif len(p) >= 3 and p[0] == "Response":
            resp = p[-1]
    if not (req and resp):
        raise RuntimeError("EZNEC AutoEZ HWNDs not in registry; is EZNEC running?")
    return req, resp


def msg(req: str, resp: str, command: str, timeout: int = 120) -> str:
    r = subprocess.run([str(EZMSG), req, resp, command],
                       env=_env(), capture_output=True, text=True, timeout=timeout)
    return r.stdout.strip()


def calc_impedance(req: str, resp: str, ez_path_win: str, freq_mhz: float) -> str:
    """Open a model, run a one-point sweep, return LastZ.txt contents.

    IMPORTANT: the model must already have its frequency sweep configured to
    read frequencies from $Freqs$.txt (set once via the GUI Select dialog and
    saved into the .ez, as AutoEZ does). Do NOT touch $Freqs$.txt or LastZ.txt
    while the sweep runs — EZNEC holds them open and a concurrent read/write on
    our side trips its "unable to write to the file" modal (this was the whole
    reason impedance harvesting looked blocked). Write $Freqs$ before the run,
    then leave EZNEC's files alone until it returns.
    """
    FREQS.write_text(f"{freq_mhz}\n")
    r = msg(req, resp, f"1|{ez_path_win}")
    if r != "0":
        raise RuntimeError(f"open failed for {ez_path_win}: response {r!r}")

    msg(req, resp, f"4|{FLAGS_FARFIELD}")
    r = msg(req, resp, "3|&H2|&H1")
    if r != "0":
        raise RuntimeError(f"sweep failed: response {r!r} (freqs configured in the .ez?)")
    time.sleep(0.5)
    return LASTZ.read_text() if LASTZ.exists() else ""


if __name__ == "__main__":
    req, resp = read_hwnds()
    if msg(req, resp, "99") != "9999":
        sys.exit("EZNEC not responding to ping")
    print("version:", msg(req, resp, "9"))
    name = sys.argv[1] if len(sys.argv) > 1 else "Dipole1.ez"
    freq = float(sys.argv[2]) if len(sys.argv) > 2 else 299.7925
    win = r"C:\EZNEC 7.0\Docs\Ant\\" + name
    print(f"--- {name} @ {freq} MHz ---")
    print(calc_impedance(req, resp, win, freq))
