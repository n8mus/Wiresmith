"""Leeson stepped-diameter correction — equivalent uniform elements for
telescoping-tubing (tapered) Yagi elements.

NEC-2 is inaccurate when connected wires have different diameters; the error is
serious for high-Q antennas (Yagis). EZNEC corrects this with the method from
David Leeson's "Physical Design of Yagi Antennas" (ARRL 1992): replace each
stepped-diameter element with a uniform-diameter element having "essentially the
same self-impedance", derived from Schelkunoff's transmission-line model of a
cylindrical antenna.

Model, per half-element (current node at the tip, maximum at the centre):
  * A cylindrical antenna of half-length h and radius a has average
    characteristic impedance  Za = 60·(ln(2h/a) − 1).
  * Each tubing section i (length l_i, radius a_i, ordered centre→tip) is a
    transmission-line section with  Z_i = 60·(ln(2h/a_i) − 1).
  * The tip is open; transform the reactance inward through the cascade with
    the lossless-line transform  X' = Z·(X + Z·tanθ)/(Z − X·tanθ),  θ = k·l.
  * The equivalent uniform element has the length-weighted average impedance
      Z_eq = Σ l_i·Z_i / h   →   a_eq = 2h·exp(−(Z_eq/60 + 1))
    and its half-length h_eq is set so the uniform line reproduces the
    cascade's input reactance at the operating frequency:
      −Z_eq·cot(k·h_eq) = X_cascade  →  h_eq = atan2-branch near λ/4.

For a uniform element the cascade collapses exactly and h_eq == h, a_eq == a
(verified in tests). The method is only meaningful near resonance — EZNEC
requires the group within ~15% of half-wave resonance (open ends) or
quarter-wave (grounded), and we check the same window via the model itself.

EZNEC's applicability rules (manual, "Stepped Diameter Correction Overview"):
collinear group of ≥2 connected wires with ≥2 diameters, ends open (symmetric
dipole-like element) or one end grounded (monopole), near resonance, at most a
centred source/load. Geometry rules are enforced here; source/load placement is
the caller's responsibility (model layer).

EZNEC v6 added undocumented extended corrections for loaded/trapped elements;
we implement the documented Leeson method only and report inapplicability.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

C_M_MHZ = 299.8  # matches engine CVEL


@dataclass(frozen=True)
class Section:
    """One tubing section of a half-element, ordered centre → tip."""

    length_m: float
    radius_m: float


class NotApplicable(ValueError):
    """The Leeson correction's conditions are not met."""


def _z_section(h: float, a: float) -> float:
    return 60.0 * (math.log(2.0 * h / a) - 1.0)


def cascade_reactance(sections: list[Section], freq_mhz: float) -> float:
    """Input reactance (ohms) of the open-tipped section cascade at the centre."""
    h = sum(s.length_m for s in sections)
    k = 2.0 * math.pi * freq_mhz / C_M_MHZ
    x = math.inf  # open circuit at the tip
    for s in reversed(sections):  # tip → centre
        z = _z_section(h, s.radius_m)
        t = math.tan(k * s.length_m)
        if math.isinf(x):
            x = -z / t if t != 0.0 else math.inf
        else:
            denom = z - x * t
            if denom == 0.0:
                x = math.inf
            else:
                x = z * (x + z * t) / denom
    return x


def equivalent_half(sections: list[Section], freq_mhz: float,
                    resonance_window: float = 0.15) -> tuple[float, float]:
    """Equivalent uniform (half_length_m, radius_m) for a stepped half-element.

    Raises NotApplicable if the half is not within `resonance_window` of
    quarter-wave resonance in the transmission-line model (EZNEC's ~15% rule).
    """
    if len(sections) < 1:
        raise NotApplicable("empty section list")
    if any(s.length_m <= 0 or s.radius_m <= 0 for s in sections):
        raise NotApplicable("sections must have positive length and radius")

    h = sum(s.length_m for s in sections)
    k = 2.0 * math.pi * freq_mhz / C_M_MHZ

    # near-resonance check: physical half-length within window of quarter wave
    quarter = (C_M_MHZ / freq_mhz) / 4.0
    if abs(h - quarter) / quarter > resonance_window:
        raise NotApplicable(
            f"half-length {h:.3f} m is {abs(h - quarter) / quarter:.0%} from "
            f"quarter-wave resonance ({quarter:.3f} m); Leeson needs ~15%"
        )

    z_eq = sum(s.length_m * _z_section(h, s.radius_m) for s in sections) / h
    a_eq = 2.0 * h * math.exp(-(z_eq / 60.0 + 1.0))

    x = cascade_reactance(sections, freq_mhz)
    # solve  −Z_eq·cot(k·h_eq) = X  on the branch around k·h_eq = π/2
    kh = math.atan2(z_eq, -x)  # atan(Z/−X) with correct quadrant: X<0 → (0,π/2), X>0 → (π/2,π)
    h_eq = kh / k
    return h_eq, a_eq


def correct_symmetric_element(sections_half: list[Section], freq_mhz: float,
                              ) -> tuple[float, float]:
    """Equivalent (full_length_m, radius_m) for a symmetric open-ended element
    described by its centre→tip half. The centre position is unchanged; the
    caller rebuilds the wire as one uniform element of the returned full length
    and radius about the original centre.
    """
    h_eq, a_eq = equivalent_half(sections_half, freq_mhz)
    return 2.0 * h_eq, a_eq


def correct_grounded_element(sections: list[Section], freq_mhz: float,
                             ) -> tuple[float, float]:
    """Equivalent (length_m, radius_m) for a base-grounded element (monopole),
    sections ordered ground → tip. The base position is unchanged."""
    return equivalent_half(sections, freq_mhz)


def check_group_geometry(ends: list[tuple[float, float, float]],
                         radii: list[float]) -> None:
    """EZNEC geometry rules for a candidate group: ≥2 wires, ≥2 distinct
    diameters, all wires collinear. `ends` is the ordered chain of wire
    endpoints (n+1 points for n wires); `radii` the per-wire radii."""
    n = len(ends) - 1
    if n < 2:
        raise NotApplicable("group must contain at least two wires")
    if len(set(round(r, 12) for r in radii)) < 2:
        raise NotApplicable("group must contain at least two different diameters")
    ax = tuple(e - s for s, e in zip(ends[0], ends[-1]))
    norm = math.sqrt(sum(c * c for c in ax))
    if norm == 0.0:
        raise NotApplicable("degenerate group axis")
    ax = tuple(c / norm for c in ax)
    for p0, p1 in zip(ends, ends[1:]):
        v = tuple(e - s for s, e in zip(p0, p1))
        vn = math.sqrt(sum(c * c for c in v))
        dot = abs(sum(a * b for a, b in zip(ax, v))) / vn
        if dot < 1.0 - 1e-9:
            raise NotApplicable("wires in group are not collinear")
