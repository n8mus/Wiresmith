"""The Goal spec: structured design intent.

Captures what the user wants (band, match target, physical constraints) so the
optimizer scores the right thing. Distances in metres, frequencies in MHz.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..necdeck import awg_diameter_m

# soil presets: name -> (sigma S/m, epsr)
GROUNDS = {
    "free": None,                      # free space
    "perfect": "P",
    "extremely-poor": (0.001, 3.0),    # city, industrial
    "poor": (0.002, 10.0),             # sandy, dry
    "average": (0.005, 13.0),          # pastoral, heavy clay
    "good": (0.0303, 20.0),            # rich soil, low hills
    "fresh-water": (0.001, 80.0),
    "salt-water": (5.0, 81.0),
}


@dataclass
class Goal:
    """What the design must achieve, and within what physical limits."""

    # electrical
    freq_mhz: float                    # design (centre) frequency
    band: tuple[float, float] | None = None   # (lo, hi) MHz; None = spot freq
    swr_target: float = 2.0            # acceptable SWR across the band
    z0: float = 50.0                   # feed system reference impedance
    # environment
    ground: str = "average"            # key into GROUNDS
    height_m: float = 10.0             # support / apex / feedpoint height
    # materials
    wire: str = "#14"                  # "#AWG" or diameter in mm, e.g. "2.0"
    copper: bool = True                # copper loss vs lossless wire
    # matching
    match: bool = True                 # design an L-network if the raw match
    #                                    misses the SWR target

    def wire_diameter_m(self) -> float:
        w = self.wire.strip()
        if w.startswith("#"):
            return awg_diameter_m(int(w[1:]))
        return float(w) / 1000.0       # mm -> m

    def wire_gauge(self) -> int:
        w = self.wire.strip()
        return int(w[1:]) if w.startswith("#") else -1

    def band_or_default(self) -> tuple[float, float]:
        if self.band:
            lo, hi = self.band
            return (min(lo, hi), max(lo, hi))
        f = self.freq_mhz
        return (f * 0.99, f * 1.01)

    def band_freqs(self, n: int = 5) -> list[float]:
        lo, hi = self.band_or_default()
        return [lo + (hi - lo) * i / (n - 1) for i in range(n)]
