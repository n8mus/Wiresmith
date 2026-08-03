"""EZNEC RMS ⇄ NEC peak amplitude convention.

NEC-2 (and therefore the ezcalc engine) uses the *peak* phasor convention:
a source amplitude of 1.0 is 1 V (or A) peak, and power is
P = ½·Re(V·I*). EZNEC presents everything to the user in the *RMS*
convention: a source amplitude of 1.0 is 1 V RMS, and P = Re(V·I*).

Because a peak amplitude a corresponds to an RMS amplitude a/√2, the two
conventions relate by a single factor:

    nec_peak = eznec_rms · √2
    eznec_rms = nec_peak / √2

The EZNEC v7 manual (Working With NEC Format Files) states this directly:
on NEC import "the magnitudes of all sources are divided by the square root
of two ... so that powers reported by the programs will agree."

Convention-invariants (verified in tests):
  * Impedance  Z = V/I is identical — the √2 cancels.
  * Real power is identical — ½·Re(V_peak·I_peak*) = Re(V_rms·I_rms*).
  * Power gain (dBi) is identical — it is normalized to input power.
Only reported voltage/current/field *magnitudes* differ by √2.

The engine stays pure-NEC; these helpers live at the EZNEC-facing boundary
(model→deck source amplitudes, and deck-output→model currents/fields).
"""

from __future__ import annotations

import math

SQRT2 = math.sqrt(2.0)


def rms_to_peak(amplitude: float) -> float:
    """EZNEC RMS source amplitude → NEC EX (peak) amplitude for the deck."""
    return amplitude * SQRT2


def peak_to_rms(value: float) -> float:
    """NEC (peak) current/voltage/field magnitude → EZNEC RMS for display."""
    return value / SQRT2
