"""EZNEC virtual segments — phantom nodes for connecting insertion objects.

NEC requires every insertion object (source, transmission line, transformer,
network, parallel load) to sit on a wire segment. EZNEC's virtual segments let
you connect such objects to each other in parallel at a node that touches no
antenna wire — e.g. a source feeding a transmission line that feeds the antenna,
or the internal nodes of a phased-array feed system.

EZNEC's own NEC export represents each virtual segment as a segment on a distant
isolated wire, and so do we: each virtual number (1-999) gets its own tiny,
far-away, one-segment wire. Such a segment barely radiates, so the nodes are
mutually isolated and negligibly coupled to the antenna — a dipole fed through a
line on a virtual segment reproduces the direct-fed impedance to <0.01% (verified
against the analytic transmission-line transform, tests/test_virtualseg.py).

Objects that reference the same virtual number resolve to the same (tag, seg) and
are therefore connected in parallel at that node.
"""

from __future__ import annotations

# A short segment has a high (mostly capacitive) self-impedance, i.e. a low
# self-admittance, so it behaves as a nearly-open node that doesn't shunt the
# connected objects. 0.005 m gives ~0.007% node error at HF and is numerically
# stable; radius keeps a safe length/radius ratio of 20.
SEG_LENGTH_M = 0.005
SEG_RADIUS_M = SEG_LENGTH_M / 20.0
BASE_DIST_M = 1.0e4   # first virtual wire this far from the origin
SPACING_M = 1.0e3     # each subsequent virtual wire this much further out


class VirtualSegments:
    """Allocates distant isolated wires for a model's virtual segments.

    Construct with the first free NEC tag number (after the antenna wires).
    Call resolve(vnum) wherever an insertion object references virtual segment
    `vnum`; it returns the (tag, seg) to use in the NEC card and registers the
    node on first use. After translating all objects, gw_cards() gives the GW
    cards to prepend to the deck's geometry.
    """

    def __init__(self, first_tag: int):
        if first_tag < 1:
            raise ValueError("first_tag must be >= 1")
        self._first_tag = first_tag
        self._order: list[int] = []  # virtual numbers, in first-seen order

    def resolve(self, vnum: int) -> tuple[int, int]:
        if not (1 <= vnum <= 999):
            raise ValueError(f"virtual segment number {vnum} out of range 1..999")
        if vnum not in self._order:
            self._order.append(vnum)
        return (self._first_tag + self._order.index(vnum), 1)

    def gw_cards(self) -> list[str]:
        cards = []
        for idx in range(len(self._order)):
            tag = self._first_tag + idx
            x = BASE_DIST_M + idx * SPACING_M
            cards.append(
                f"GW {tag} 1 {x:g} 0 0 {x:g} 0 {SEG_LENGTH_M:g} {SEG_RADIUS_M:g}"
            )
        return cards

    @property
    def count(self) -> int:
        return len(self._order)
