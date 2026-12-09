"""Run one .EZ model through EZNEC (under Wine) and WireSmith; compare per band.

For each frequency: feedpoint Z and SWR (EZNEC's LastZ.txt via a file-driven
sweep vs engine.impedance_at) and the elevation cut through a chosen azimuth
(EZNEC's OpenPF 2D file vs an ezcalc elevation cut): peak gain and takeoff.

Needs EZNEC running (see docs/golden-data.md):
    Xvfb :99 -screen 0 1400x1050x24 &
    DISPLAY=:99 WINEPREFIX=~/.wine-eznec wine "EZWpro2+.exe" &
Usage:
    python tools/compare_eznec.py <model.ez> [--az 90] [--z0 200] f1 f2 ...
"""

from __future__ import annotations

import argparse
import copy
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import ezdrive  # noqa: E402
from wiresmith import engine, ezfile, lastz, openpf  # noqa: E402

WIN_ANT = "C:\\EZNEC 7.0\\Docs\\Ant\\"
WIN_DOCS = "C:\\EZNEC 7.0\\Docs\\"


def wait_for_eznec(timeout: float = 90.0):
    t0 = time.time()
    while True:
        try:
            req, resp = ezdrive.read_hwnds()
            if ezdrive.msg(req, resp, "99", timeout=20) == "9999":
                return req, resp
        except Exception:
            pass
        if time.time() - t0 > timeout:
            raise SystemExit("EZNEC didn't answer the AutoEZ ping")
        time.sleep(2)


def eznec_impedances(req, resp, m: ezfile.Model, freqs: list[float], tag: str):
    name = f"_cmp_{tag}_sweep.ez"
    m = copy.deepcopy(m)
    m.ptype, m.pangle, m.pstep = "E", 90.0, 1.0   # azimuth @ 0 deg pops a modal
    ezfile.write(m, str(ezdrive.ANT / name),
                 sweep_paths=(WIN_DOCS + "$Freqs$.txt", WIN_DOCS + "$Sweep$.txt"))
    ezdrive.FREQS.write_bytes("".join(f"{f}\r\n" for f in freqs).encode())  # VB6 Line Input needs CRLF
    if ezdrive.msg(req, resp, f"1|{WIN_ANT}{name}") != "0":
        raise RuntimeError("EZNEC could not open " + name)
    ezdrive.msg(req, resp, f"4|{ezdrive.FLAGS_FARFIELD}")
    r = ezdrive.msg(req, resp, "3|&H2|&H1", timeout=600)
    if r == "3":                                   # AutoEZ priming handshake
        r = ezdrive.msg(req, resp, "3|&H2|&H1", timeout=600)
    if r != "0":
        raise RuntimeError(f"EZNEC sweep failed: {r!r}")
    time.sleep(0.5)
    rows = lastz.parse(ezdrive.LASTZ.read_text())
    return {round(row.freq_mhz, 6): row for row in rows}


def eznec_elevation(req, resp, m: ezfile.Model, f: float, az: float, tag: str):
    mm = copy.deepcopy(m)
    mm.freq_mhz, mm.ptype, mm.pangle, mm.pstep = f, "E", az, 1.0
    name = f"_cmp_{tag}_{f:g}.ez"
    ezfile.write(mm, str(ezdrive.ANT / name))
    if ezdrive.msg(req, resp, f"1|{WIN_ANT}{name}") != "0":
        raise RuntimeError("EZNEC could not open " + name)
    if ezdrive.msg(req, resp, "4|&H2134", timeout=600) != "0":
        raise RuntimeError("EZNEC far-field calculation failed")
    pf = f"_cmp_{tag}_{f:g}.PF"
    if ezdrive.msg(req, resp, f"6|1|{WIN_DOCS}{pf}") != "0":
        raise RuntimeError("EZNEC could not write the OpenPF file")
    _h, cuts = openpf.parse(str(ezdrive.DOCS / pf))
    c = next(c for c in cuts if c.kind == "total")
    ang = c.angles()
    i = max(range(len(c.values)), key=lambda k: c.values[k])
    el = 90.0 - abs(ang[i])          # EZNEC writes zenith angles, +90 = horizon
    return c.values[i], el


def ours_elevation(m: ezfile.Model, f: float, az: float):
    mm = copy.deepcopy(m)
    mm.freq_mhz = f
    r = engine.calculate(mm, want_currents=False, cut="elevation", at_angle=az)
    ff = r.far_field
    i = max(range(len(ff.total_db)), key=lambda k: ff.total_db[k])
    return ff.total_db[i], 90.0 - ff.theta[i]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("freqs", nargs="+", type=float)
    ap.add_argument("--az", type=float, default=90.0)
    ap.add_argument("--z0", type=float, default=200.0)
    a = ap.parse_args()
    m = ezfile.read(a.model)
    tag = pathlib.Path(a.model).stem.replace(" ", "_").replace("(", "").replace(")", "")
    req, resp = wait_for_eznec()
    print("EZNEC", ezdrive.msg(req, resp, "9"), "—", pathlib.Path(a.model).name,
          f"(elevation cut at azimuth {a.az:g}°, SWR re {a.z0:g} Ω)")
    ez = eznec_impedances(req, resp, m, a.freqs, tag)
    print(f"{'MHz':>8} | {'EZNEC Z':>22} {'SWR':>6} | {'WireSmith Z':>22} {'SWR':>6} | "
          f"{'ΔZ %':>6} | {'EZ dBi':>6} {'el':>3} | {'WS dBi':>6} {'el':>3} | {'ΔdB':>5}")
    for f in a.freqs:
        zr = ez.get(round(f, 6)) or min(ez.values(), key=lambda r: abs(r.freq_mhz - f))
        ze = zr.impedance
        zo = engine.impedance_at(m, f)
        ge, ele = eznec_elevation(req, resp, m, f, a.az, tag)
        go, elo = ours_elevation(m, f, a.az)
        dz = abs(zo - ze) / abs(ze) * 100
        print(f"{f:8.4f} | {ze.real:9.2f} {ze.imag:+10.2f}j {engine.swr(ze, a.z0):6.2f} | "
              f"{zo.real:9.2f} {zo.imag:+10.2f}j {engine.swr(zo, a.z0):6.2f} | {dz:6.2f} | "
              f"{ge:6.2f} {ele:3.0f} | {go:6.2f} {elo:3.0f} | {go - ge:+5.2f}")


if __name__ == "__main__":
    main()
