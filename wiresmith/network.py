"""EZNEC two-port insertion objects as NEC NT (Y-parameter) networks.

EZNEC's transmission lines (with velocity factor and loss), transformers, and
L-networks are all two-port networks. NEC's TL card is a *lossless* line only;
its NT card, however, carries an arbitrary complex admittance (Y) matrix. So we
express every EZNEC two-port as a computed NT card — the ezcalc engine consumes
these natively, no engine changes needed. This keeps the engine pure-NEC and the
EZNEC-specific behaviour here at the Python boundary.

A reciprocal two-port has Y21 = Y12, so an NT card is (Y11, Y12, Y22) each complex.
Port current convention (NEC): I = Y·V into each port.

Speed of light for electrical-length must match the engine's CVEL (299.8 m·MHz,
nec2c.h) so our computed lines agree with NEC's native TL card to full precision.
"""

from __future__ import annotations

import cmath
import math
from dataclasses import dataclass

C_M_MHZ = 299.8  # metres * MHz; matches the engine's CVEL (nec2c.h)
NEPERS_PER_DB = math.log(10.0) / 20.0  # dB -> nepers


@dataclass(frozen=True)
class NTCard:
    """A NEC NT card's admittance parameters (Y21 == Y12, reciprocal)."""

    y11: complex
    y12: complex
    y22: complex

    def input_impedance(self, load: complex) -> complex:
        """Z looking into port 1 with `load` (ohms) terminating port 2.

        From I2 = -V2/load and I = Y·V:  Zin = 1 / (Y11 - Y12^2/(Y22 + 1/load)).
        Exact for the network alone (no wire self-impedance).
        """
        return 1.0 / (self.y11 - self.y12 * self.y12 / (self.y22 + 1.0 / load))

    def card(self, tag1: int, seg1: int, tag2: int, seg2: int) -> str:
        return (
            f"NT {tag1} {seg1} {tag2} {seg2} "
            f"{self.y11.real:.10g} {self.y11.imag:.10g} "
            f"{self.y12.real:.10g} {self.y12.imag:.10g} "
            f"{self.y22.real:.10g} {self.y22.imag:.10g}"
        )


@dataclass(frozen=True)
class TransmissionLine:
    """EZNEC transmission line: characteristic impedance, physical length,
    velocity factor, and the EZNEC loss model.

    Loss is `loss_db` dB per `loss_per` metres (EZNEC enters dB/100 ft or m;
    convert to per-metre before constructing). At `loss_freq` MHz the stated
    loss applies; elsewhere it scales as sqrt(f/loss_freq) (an idealized
    skin-effect line). loss_freq = 0 applies the loss at all frequencies.
    """

    z0: float                 # nominal characteristic impedance, ohms
    length_m: float           # physical length, metres
    velocity_factor: float = 1.0
    loss_db_per_m: float = 0.0
    loss_freq_mhz: float = 0.0
    reversed: bool = False     # reverse (crossed) connection flips Y12 sign

    def yparams(self, freq_mhz: float) -> NTCard:
        lambda0 = C_M_MHZ / freq_mhz
        theta = 2.0 * math.pi * self.length_m / (self.velocity_factor * lambda0)

        loss_db = self.loss_db_per_m * self.length_m
        if self.loss_freq_mhz > 0.0:
            loss_db *= math.sqrt(freq_mhz / self.loss_freq_mhz)
        alpha = loss_db * NEPERS_PER_DB  # total attenuation over the line, nepers

        # Low-loss idealized line: complex Z0 with a small capacitive part.
        z0c = self.z0 * (1.0 - 1j * alpha / theta) if theta != 0.0 else complex(self.z0)
        gamma_l = complex(alpha, theta)
        y0 = 1.0 / z0c

        y11 = y0 / cmath.tanh(gamma_l)          # Y0 * coth(gamma*l)
        y12 = -y0 / cmath.sinh(gamma_l)          # -Y0 * csch(gamma*l)
        if self.reversed:
            y12 = -y12
        return NTCard(y11, y12, y11)


@dataclass(frozen=True)
class Transformer:
    """EZNEC ideal-ish transformer specified by two port impedances.

    Turns ratio t = sqrt(z1/z2), so a load z2 on port 2 presents z1 on port 1
    (Zin = t^2 * Zload + r). EZNEC notes the model carries a small series
    resistance per winding to keep it non-singular; we regularize with
    r = reg * z1, negligible when port impedances are in the right ballpark.
    """

    z1: float
    z2: float
    reversed: bool = False
    reg: float = 1e-5

    def yparams(self) -> NTCard:
        t = math.sqrt(self.z1 / self.z2)
        r = self.reg * self.z1
        # Ideal transformer (ratio t) with series r on the primary:
        #   Y11 = 1/r, Y12 = Y21 = -t/r, Y22 = t^2/r.
        y11 = complex(1.0 / r)
        y12 = complex(-t / r)
        y22 = complex(t * t / r)
        if self.reversed:
            y12 = -y12
        return NTCard(y11, y12, y22)


def shunt_load(impedance: complex) -> NTCard:
    """A parallel-connected load as a one-port shunt admittance (self-loop NT).

    EZNEC's parallel-connected load shunts a node; in NEC that is an NT card with
    both ports on the same segment carrying Y11 = 1/Z. Emit with equal tag/seg
    for both ports, e.g. ``shunt_load(z).card(tag, seg, tag, seg)``.
    """
    return NTCard(1.0 / impedance, 0j, 0j)


@dataclass(frozen=True)
class Branch:
    """One branch of an L network (or an EZNEC load), impedance vs frequency.

    kind:
      "rx"       — fixed R + jX, frequency-independent
      "series"   — R, L, C in series; a zero value shorts that component out
      "parallel" — R, L, C in parallel; a zero value opens (removes) that one
      "trap"     — capacitor in parallel with a lossy inductor (R series L)
    R, X in ohms; L in henries; C in farads. Per EZNEC, "0 means the component
    is missing", which is a short in a series branch and an open in a parallel
    branch — handled by simply omitting a zero term.
    """

    kind: str
    r: float = 0.0
    l: float = 0.0
    c: float = 0.0
    x: float = 0.0

    def impedance(self, freq_mhz: float) -> complex:
        w = 2.0 * math.pi * freq_mhz * 1e6
        if self.kind == "rx":
            return complex(self.r, self.x)
        if self.kind == "series":
            z = complex(self.r, 0.0)
            if self.l:
                z += 1j * w * self.l
            if self.c:
                z += 1.0 / (1j * w * self.c)
            return z
        if self.kind == "parallel":
            y = 0j
            if self.r:
                y += 1.0 / self.r
            if self.l:
                y += 1.0 / (1j * w * self.l)
            if self.c:
                y += 1j * w * self.c
            return complex(math.inf) if y == 0 else 1.0 / y
        if self.kind == "trap":
            z_ind = complex(self.r, w * self.l)  # lossy inductor
            y = 1j * w * self.c + (1.0 / z_ind if z_ind != 0 else 0j)
            return complex(math.inf) if y == 0 else 1.0 / y
        raise ValueError(f"unknown branch kind {self.kind!r}")


def _admittance(z: complex) -> complex:
    return 0j if cmath.isinf(z) else 1.0 / z


@dataclass(frozen=True)
class LNetwork:
    """EZNEC L network: a series branch between the two ports and a shunt branch
    across port 2. Zin(port 1) = Zseries + (Zshunt ∥ Zload):
        Y11 = Ys,  Y12 = Y21 = -Ys,  Y22 = Ys + Ysh   (Ys=1/Zseries, Ysh=1/Zshunt)
    """

    series: Branch
    shunt: Branch

    def yparams(self, freq_mhz: float) -> NTCard:
        ys = _admittance(self.series.impedance(freq_mhz))
        ysh = _admittance(self.shunt.impedance(freq_mhz))
        return NTCard(ys, -ys, ys + ysh)
