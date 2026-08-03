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
