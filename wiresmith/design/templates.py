"""Parametric antenna templates: params -> wiresmith Model.

Each template declares its tunable parameters with physics-derived start
values and bounds (fractions of the wavelength), and builds a complete Model
the engine can run. Templates are pure functions of (goal, params) — the
optimizers rebuild the model on every evaluation, so there is no mutation
state to go stale.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from ..ezfile import Medium, Model, Source, Wire
from .goal import GROUNDS, Goal

C = 299.7924


@dataclass
class Template:
    name: str
    params: list[str]                       # parameter names, optimizer order
    start: Callable[[Goal], list[float]]    # initial values
    bounds: Callable[[Goal], list[tuple[float, float]]]
    build: Callable[[Goal, list[float]], Model]
    description: str = ""


def _ground(m: Model, goal: Goal, grounded: bool = False) -> None:
    g = GROUNDS.get(goal.ground, GROUNDS["average"])
    if g is None:
        m.ground = "F"
    elif g == "P":
        m.ground = "P"
    else:
        sigma, epsr = g
        m.ground = "R"
        # grounded verticals need MININEC (zero-ohm base connection);
        # everything elevated uses high-accuracy Sommerfeld
        m.ganal = "M" if grounded else "H"
        m.media = [Medium(sigma, epsr)]
    if goal.copper:
        m.wire_rho, m.wire_mu = 1.72e-8, 1.0


def _segments(length_m: float, freq: float) -> int:
    """~20 segments per half-wave, odd so a centre segment exists."""
    lam = C / freq
    n = max(9, int(round(40 * length_m / lam)))
    return n + 1 if n % 2 == 0 else n


# --------------------------------------------------------------------------- #
def _dipole_build(goal: Goal, p: list[float]) -> Model:
    (length,) = p
    h = goal.height_m
    half = length / 2.0
    m = Model(title=f"dipole {goal.freq_mhz:g} MHz", freq_mhz=goal.freq_mhz,
              units="M", swr_z0=goal.z0)
    m.wires = [Wire((0.0, -half, h), (0.0, half, h),
                    goal.wire_diameter_m(), _segments(length, goal.freq_mhz),
                    goal.wire_gauge())]
    m.sources = [Source(1, 50.0, 1.0, 0.0, "V")]
    _ground(m, goal)
    m.pangle = 0.0
    return m


def _dipole_start(goal: Goal) -> list[float]:
    return [0.475 * C / goal.freq_mhz]      # classic ~5% short half-wave


def _dipole_bounds(goal: Goal) -> list[tuple[float, float]]:
    lam = C / goal.freq_mhz
    return [(0.40 * lam, 0.55 * lam)]


# --------------------------------------------------------------------------- #
def _invv_build(goal: Goal, p: list[float]) -> Model:
    leg, included_deg = p
    h = goal.height_m
    droop = math.radians((180.0 - included_deg) / 2.0)  # from horizontal
    gap = 0.15                                           # feed insulator half-width
    y = leg * math.cos(droop)
    z = h - leg * math.sin(droop)
    m = Model(title=f"inverted-V {goal.freq_mhz:g} MHz", freq_mhz=goal.freq_mhz,
              units="M", swr_z0=goal.z0)
    dia, ga = goal.wire_diameter_m(), goal.wire_gauge()
    segs = _segments(leg, goal.freq_mhz)
    m.wires = [
        Wire((0.0, -gap, h), (0.0, gap, h), dia, 1, ga),          # feed wire
        Wire((0.0, gap, h), (0.0, gap + y, z), dia, segs, ga),    # leg +y
        Wire((0.0, -gap, h), (0.0, -gap - y, z), dia, segs, ga),  # leg -y
    ]
    m.sources = [Source(1, 50.0, 1.0, 0.0, "V")]
    _ground(m, goal)
    return m


def _invv_start(goal: Goal) -> list[float]:
    return [0.243 * C / goal.freq_mhz, 120.0]


def _invv_bounds(goal: Goal) -> list[tuple[float, float]]:
    lam = C / goal.freq_mhz
    return [(0.20 * lam, 0.29 * lam), (90.0, 175.0)]


# --------------------------------------------------------------------------- #
def _vertical_build(goal: Goal, p: list[float]) -> Model:
    (height,) = p
    m = Model(title=f"vertical {goal.freq_mhz:g} MHz", freq_mhz=goal.freq_mhz,
              units="M", swr_z0=goal.z0)
    m.wires = [Wire((0.0, 0.0, 0.0), (0.0, 0.0, height),
                    goal.wire_diameter_m(), _segments(height, goal.freq_mhz),
                    goal.wire_gauge())]
    m.sources = [Source(1, 0.0, 1.0, 0.0, "V")]   # base fed
    _ground(m, goal, grounded=True)
    return m


def _vertical_start(goal: Goal) -> list[float]:
    return [0.238 * C / goal.freq_mhz]


def _vertical_bounds(goal: Goal) -> list[tuple[float, float]]:
    lam = C / goal.freq_mhz
    return [(0.19 * lam, 0.28 * lam)]


TEMPLATES: dict[str, Template] = {
    "dipole": Template(
        "dipole", ["length_m"], _dipole_start, _dipole_bounds, _dipole_build,
        "horizontal half-wave dipole at height"),
    "inverted-v": Template(
        "inverted-v", ["leg_m", "included_deg"], _invv_start, _invv_bounds,
        _invv_build, "inverted-V from a single centre support"),
    "vertical": Template(
        "vertical", ["height_m"], _vertical_start, _vertical_bounds,
        _vertical_build, "ground-mounted quarter-wave vertical (MININEC ground)"),
}


def build(kind: str, goal: Goal, params: list[float]) -> Model:
    return TEMPLATES[kind].build(goal, params)
