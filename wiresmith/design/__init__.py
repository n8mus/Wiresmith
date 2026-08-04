"""wiresmith.design — goal-driven antenna design automation.

Turn a structured Goal ("20 m dipole at 30 ft over average ground, SWR ≤ 2
across the band") into a finished, engine-validated Model:

    goal      — the Goal spec (what "good" means for this project)
    templates — parametric antenna builders (params -> Model)
    optimize  — resonate() and tune() loops over the real engine
    match     — analytic L-network matching from the computed feedpoint Z
    report    — run everything and produce a DesignResult with honest numbers

Every figure in a report comes from wiresmith.engine (the same ezcalc runs the
GUI uses) — nothing is estimated or invented.
"""

from .goal import Goal, GROUNDS
from .templates import TEMPLATES, build
from .optimize import resonate, tune
from .match import l_match
from .report import DesignResult, design

__all__ = ["Goal", "GROUNDS", "TEMPLATES", "build", "resonate", "tune",
           "l_match", "DesignResult", "design"]
