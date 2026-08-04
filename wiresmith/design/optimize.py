"""Optimizers that drive the real engine.

resonate() — 1-D root-find on feedpoint reactance vs the template's first
parameter (length-like): the equivalent of EZNEC's Resonate button.

tune() — Nelder-Mead over all template parameters, minimizing SWR violation
across the goal band (plus a light worst-point term). Every evaluation
rebuilds the model from the template and runs ezcalc; nothing is interpolated.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import minimize

from .. import engine
from .goal import Goal
from .templates import TEMPLATES


def _z_at(kind: str, goal: Goal, params: list[float], f: float) -> complex:
    m = TEMPLATES[kind].build(goal, params)
    return engine.impedance_at(m, f)


def resonate(kind: str, goal: Goal, params: list[float] | None = None,
             tol_ohm: float = 1.0, max_iter: int = 12) -> list[float]:
    """Adjust the first (length-like) parameter until X ~= 0 at goal.freq_mhz.

    Secant iteration on X(length); near resonance X is close to linear in
    length, so this converges in a handful of engine calls.
    """
    t = TEMPLATES[kind]
    p = list(params if params is not None else t.start(goal))
    lo, hi = t.bounds(goal)[0]

    l0 = p[0]
    x0 = _z_at(kind, goal, p, goal.freq_mhz).imag
    l1 = l0 * (0.98 if x0 > 0 else 1.02)   # inductive -> shorten
    for _ in range(max_iter):
        p[0] = min(max(l1, lo), hi)
        x1 = _z_at(kind, goal, p, goal.freq_mhz).imag
        if abs(x1) < tol_ohm:
            return p
        if x1 == x0:
            break
        l0, l1, x0 = l1, l1 - x1 * (l1 - l0) / (x1 - x0), x1
    p[0] = min(max(l1, lo), hi)
    return p


@dataclass
class TuneResult:
    params: list[float]
    cost: float
    evaluations: int
    swr_by_freq: list[tuple[float, float]] = field(default_factory=list)


def band_cost(kind: str, goal: Goal, params: list[float],
              n_freqs: int = 5) -> float:
    """Sum of squared SWR excess over the target across the band, plus a small
    worst-point term so flat-but-marginal beats peaky-but-average."""
    worst = 0.0
    total = 0.0
    for f in goal.band_freqs(n_freqs):
        z = _z_at(kind, goal, params, f)
        s = engine.swr(z, goal.z0)
        s = min(s, 50.0)
        total += max(s - goal.swr_target, 0.0) ** 2
        worst = max(worst, s)
    return total + 0.05 * worst


def tune(kind: str, goal: Goal, params: list[float] | None = None,
         max_evals: int = 120, n_freqs: int = 5) -> TuneResult:
    """Nelder-Mead over the template parameters against band_cost.

    Starts from resonate() so the simplex begins near a good design. Bounds
    are enforced by clipping inside the objective.
    """
    t = TEMPLATES[kind]
    p0 = resonate(kind, goal, params)
    bounds = t.bounds(goal)
    evals = 0

    def clip(p):
        return [min(max(v, lo), hi) for v, (lo, hi) in zip(p, bounds)]

    def objective(p):
        nonlocal evals
        evals += 1
        return band_cost(kind, goal, clip(list(p)), n_freqs)

    if len(p0) == 1:
        # 1-D: resonate already put us at the optimum length for symmetric
        # bands; do a tiny golden refinement around it
        best_p, best_c = p0, objective(p0)
        for scale in (0.995, 1.005, 0.99, 1.01):
            cand = clip([p0[0] * scale])
            c = objective(cand)
            if c < best_c:
                best_p, best_c = cand, c
        res_p, res_c = best_p, best_c
    else:
        r = minimize(objective, np.array(p0), method="Nelder-Mead",
                     options={"maxfev": max_evals, "xatol": 1e-3,
                              "fatol": 1e-4})
        res_p, res_c = clip(list(r.x)), float(r.fun)

    swr = []
    for f in goal.band_freqs(max(n_freqs, 7)):
        z = _z_at(kind, goal, res_p, f)
        swr.append((f, engine.swr(z, goal.z0)))
    return TuneResult(res_p, res_c, evals, swr)
