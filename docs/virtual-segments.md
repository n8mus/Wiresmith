# Virtual segments

EZNEC's virtual segments are phantom nodes for connecting insertion objects
(sources, transmission lines, transformers, networks, parallel loads) to each
other in parallel without touching any antenna wire — e.g. a source feeding a
line that feeds the antenna, or the internal nodes of a phased-array feed system.

## Representation
NEC requires every insertion object to sit on a real segment, so — exactly as
EZNEC's own NEC export does — each virtual number (1–999) becomes a segment on a
distant isolated wire (`wiresmith/virtualseg.py`). Geometry chosen empirically
against ezcalc:
- **length 0.005 m** — short, so the segment's self-impedance is high (a nearly
  open node that doesn't shunt the connected objects); ~0.007% node error at HF,
  numerically stable. radius = length/20.
- **distant, one wire per node** — a short segment barely radiates, so nodes are
  mutually isolated and negligibly coupled to the antenna even a few hundred
  metres apart; we space them 1 km from 10 km out for margin.

Objects referencing the same virtual number resolve to the same `(tag, seg)` and
are thereby paralleled at that node. A parallel-connected load at a node is a
shunt admittance, emitted as a self-loop NT card (`network.shunt_load`).

## Validation (`tests/test_virtualseg.py`)
- A source on a virtual node feeding the dipole through a 6 m 50 Ω line
  reproduces the analytic TL-transformed feedpoint impedance to <0.01%.
- A 200 Ω parallel load on the node makes the source see 200 Ω ∥ Zin (<0.01%).
- Separate nodes stay isolated; cascading two nodes via lines equals one line.

## Notes
- Use **one wire per node**, not multiple segments on one wire: adjacent
  segments on a shared wire are physically connected, which would couple nodes
  meant to be independent.
- Coordinates stay well within double precision: each virtual wire is vertical
  at a fixed large x, so the 0.005 m length never has to be added to a huge x.
