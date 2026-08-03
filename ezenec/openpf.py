"""Reader for OpenPF plot files (.PF / .PF3) written by EZNEC.

OpenPF is the open, documented far-field/near-field interchange format
(Beezley & Lewallen, v1.0, 1995) described in the EZNEC v7 manual pp. 203-208.
EZNEC writes 2D pattern cuts as relative far-field blocks (types 1-16) in dBi,
which is our golden-data channel for validating ezcalc against the real EZNEC
engine. All values little-endian; word = uint16, FP = IEEE-754 float32.

EZNEC also emits a program-specific block (type 140, in the 128-255 vendor
range) carrying the embedded .EZ model; parsers skip it via its length field.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

# Relative far-field block types (manual p. 205-206).
BLOCK_UNITS = {
    1: ("total", "dBi"), 2: ("horizontal", "dBi"), 3: ("vertical", "dBi"),
    4: ("rhc", "dBic"), 5: ("lhc", "dBic"), 6: ("major", "dBi"),
    7: ("minor", "dBi"), 8: ("ellipticity", "dB"),
    9: ("total_phase", "deg"), 10: ("horizontal_phase", "deg"),
    11: ("vertical_phase", "deg"), 16: ("tilt", "deg"),
}


@dataclass(frozen=True)
class Header:
    version_major: int
    version_minor: int
    source: str
    title: str
    environment: str
    notes: str
    length: int  # total header length; data blocks start here


@dataclass(frozen=True)
class FarFieldCut:
    """One relative far-field block: a planar pattern cut."""

    kind: str          # e.g. "total", "horizontal"
    units: str         # "dBi" / "dBic" / "dB" / "deg"
    frequency_mhz: float
    plane: int         # 0 = azimuth cut, per EZNEC usage
    plane_angle: float
    first_angle: float
    increment: float
    values: tuple[float, ...]

    @property
    def peak(self) -> float:
        return max(self.values)

    def angles(self) -> list[float]:
        return [self.first_angle + i * self.increment for i in range(len(self.values))]


def parse_header(d: bytes) -> Header:
    ver = d[0]
    hlen = struct.unpack_from("<H", d, 1)[0]
    if hlen < 3:
        raise ValueError(f"invalid OpenPF header length {hlen}")
    src_len, title_len, env_len = d[3], d[4], d[5]
    notes_len = struct.unpack_from("<H", d, 6)[0]
    off = 8
    def take(n):
        nonlocal off
        s = d[off:off + n].decode("latin1")
        off += n
        return s
    return Header(ver >> 4, ver & 0xF, take(src_len), take(title_len),
                  take(env_len), take(notes_len), hlen)


def parse(path: str) -> tuple[Header, list[FarFieldCut]]:
    """Parse an OpenPF file into its header and far-field cuts."""
    d = pathlib_read(path)
    hdr = parse_header(d)
    cuts: list[FarFieldCut] = []
    off = hdr.length
    while off + 3 <= len(d):
        btype = d[off]
        blen = struct.unpack_from("<H", d, off + 1)[0]
        if blen < 3:
            break
        if btype in BLOCK_UNITS:
            cuts.append(_parse_far_field(d, off, btype))
        off += blen
    return hdr, cuts


def _parse_far_field(d: bytes, off: int, btype: int) -> FarFieldCut:
    p = off + 3
    title_len = d[p]
    env_len = d[p + 1]
    notes_len = struct.unpack_from("<H", d, p + 2)[0]
    p += 4
    freq = struct.unpack_from("<f", d, p)[0]; p += 4
    plane = d[p]; p += 1
    plane_angle = struct.unpack_from("<f", d, p)[0]; p += 4
    p += 1  # symmetry byte
    npts = struct.unpack_from("<H", d, p)[0]; p += 2
    first = struct.unpack_from("<f", d, p)[0]; p += 4
    inc = struct.unpack_from("<f", d, p)[0]; p += 4
    vals = struct.unpack_from(f"<{npts}f", d, p)
    kind, units = BLOCK_UNITS[btype]
    return FarFieldCut(kind, units, freq, plane, plane_angle, first, inc, vals)


def pathlib_read(path: str) -> bytes:
    import pathlib
    return pathlib.Path(path).read_bytes()
