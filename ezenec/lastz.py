"""Parser for EZNEC's LastZ.txt — the impedance/SWR file written on every
frequency or SWR sweep.

Format (comma-delimited, quoted header lines):
    "EZNEC Pro/2+ ver. 7.0"
    "<title>","<date time>"
    "Alt Z0: ",<z0>
    "Freq MHz","Src #","R","X","SWR (50 ohms)","SWR (alt. Z0)"
    <freq>,<src>,<R>,<X>,<swr50>,<swr_alt>
    ...

This is our golden impedance channel: EZNEC's own source R+jX at each
frequency, for cross-validating ezcalc's computed feedpoint impedance.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass


@dataclass(frozen=True)
class ZRow:
    freq_mhz: float
    source: int
    impedance: complex
    swr_50: float
    swr_alt: float


def parse(text: str) -> list[ZRow]:
    rows: list[ZRow] = []
    seen_header = False
    for fields in csv.reader(text.splitlines()):
        if not fields:
            continue
        if fields[0].strip() == "Freq MHz":
            seen_header = True
            continue
        if not seen_header:
            continue
        try:
            rows.append(ZRow(
                freq_mhz=float(fields[0]),
                source=int(fields[1]),
                impedance=complex(float(fields[2]), float(fields[3])),
                swr_50=float(fields[4]),
                swr_alt=float(fields[5]),
            ))
        except (ValueError, IndexError):
            continue
    return rows
