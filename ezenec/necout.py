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


_FF_ROW = re.compile(
    r"^\s*(-?\d+\.\d+)\s+(-?\d+\.\d+)"  # theta, phi
    r"\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)"  # vert, horiz, total dB
)


@dataclass(frozen=True)
class FarFieldPoint:
    """One row of a RADIATION PATTERNS block (angles in degrees, gains in dBi)."""

    theta: float
    phi: float
    vert_db: float
    horiz_db: float
    total_db: float


def parse_far_field(text: str) -> list[list[FarFieldPoint]]:
    """Return far-field rows for each RADIATION PATTERNS block."""
    blocks: list[list[FarFieldPoint]] = []
    rows: list[FarFieldPoint] | None = None
    for line in text.splitlines():
        if "RADIATION PATTERNS" in line:
            rows = []
            blocks.append(rows)
            continue
        if rows is None:
            continue
        m = _FF_ROW.match(line)
        if m:
            t, p, v, h, tot = (float(x) for x in m.groups())
            rows.append(FarFieldPoint(t, p, v, h, tot))
        elif rows and line.strip() and not any(
            k in line for k in ("ANGLES", "THETA", "DEGREES", "POWER GAINS")
        ):
            rows = None
    return [b for b in blocks if b]


def input_impedance(text: str) -> complex:
    """Impedance of the first source in the first block (common single-source case)."""
    blocks = parse_source_data(text)
    if not blocks:
        raise ValueError("no ANTENNA INPUT PARAMETERS block found in output")
    return blocks[0][0].impedance


_CUR_ROW = re.compile(
    r"^\s*(\d+)\s+(\d+)"                         # seg, tag
    r"\s+-?\d+\.\d+\s+-?\d+\.\d+\s+-?\d+\.\d+"   # x, y, z
    r"\s+\d+\.\d+"                                # length
    r"\s+([-+]?\d+\.\d+E[-+]\d+)\s+([-+]?\d+\.\d+E[-+]\d+)"  # cur real, imag
)


@dataclass(frozen=True)
class SegmentCurrent:
    seg: int
    tag: int
    current: complex   # amps (peak convention)


def parse_currents(text: str) -> list[SegmentCurrent]:
    """Segment currents from the CURRENTS AND LOCATION table."""
    rows: list[SegmentCurrent] = []
    in_block = False
    for line in text.splitlines():
        if "CURRENTS AND LOCATION" in line:
            in_block = True
            continue
        if not in_block:
            continue
        m = _CUR_ROW.match(line)
        if m:
            rows.append(SegmentCurrent(int(m.group(1)), int(m.group(2)),
                                       complex(float(m.group(3)), float(m.group(4)))))
        elif rows and line.strip() and not any(
            k in line for k in ("SEG", "No:", "DISTANCES", "REAL")
        ):
            break
    return rows
