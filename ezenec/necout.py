"""Parsers for NEC-2 style output files (nec2c now, ezcalc later).

The classic NEC output is fixed-layout Fortran text. These parsers are the
foundation of the golden-data pipeline: the same functions read reference
nec2c output and, later, our own engine's compatibility output.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_ROW = re.compile(
    r"^\s*(\d+)\s+(\d+)"  # tag, seg
    r"((?:\s+[-+]?\d+\.\d+E[-+]\d+){9})\s*$"  # V.re V.im I.re I.im Z.re Z.im Y.re Y.im P
)


@dataclass(frozen=True)
class SourceData:
    """One row of an ANTENNA INPUT PARAMETERS block."""

    tag: int
    seg: int
    voltage: complex
    current: complex
    impedance: complex
    power: float


def parse_source_data(text: str) -> list[list[SourceData]]:
    """Return source data rows for each ANTENNA INPUT PARAMETERS block.

    One outer list entry per block (multiple blocks appear in frequency
    sweeps or multi-excitation runs).
    """
    blocks: list[list[SourceData]] = []
    rows: list[SourceData] | None = None
    for line in text.splitlines():
        if "ANTENNA INPUT PARAMETERS" in line:
            rows = []
            blocks.append(rows)
            continue
        if rows is None:
            continue
        m = _ROW.match(line)
        if m:
            v = [float(x) for x in m.group(3).split()]
            rows.append(
                SourceData(
                    tag=int(m.group(1)),
                    seg=int(m.group(2)),
                    voltage=complex(v[0], v[1]),
                    current=complex(v[2], v[3]),
                    impedance=complex(v[4], v[5]),
                    power=v[8],
                )
            )
        elif rows and line.strip() and "VOLTAGE" not in line and "No:" not in line and "REAL" not in line:
            rows = None  # block ended
    return [b for b in blocks if b]


def input_impedance(text: str) -> complex:
    """Impedance of the first source in the first block (common single-source case)."""
    blocks = parse_source_data(text)
    if not blocks:
        raise ValueError("no ANTENNA INPUT PARAMETERS block found in output")
    return blocks[0][0].impedance
