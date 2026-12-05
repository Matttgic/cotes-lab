"""Calculs de retrait de marge (méthode power) et dimensionnement Kelly."""
from __future__ import annotations

import math


def proba_justes(cotes: list[float], complet: bool = True) -> list[float] | None:
    """Retire la marge d'un marché par la méthode « power » (p_i = (1/o_i)^k, sum(p_i)=1).

    Si ``complet=False`` et sum(1/o_i) < 1, conserve les probabilités implicites brutes.
    """
    if len(cotes) < 2 or any((c is None) or isinstance(c, bool) or not math.isfinite(c) or c <= 1.0 for c in cotes):
        return None
    inv = [1.0 / float(c) for c in cotes]
    s_inv = sum(inv)
    if s_inv < 1.0:
        if not complet:
            return inv
        return [x / s_inv for x in inv]
    k = 1.0
    for _ in range(100):
        xk = [x ** k for x in inv]
        f = sum(xk) - 1.0
        fp = sum(v * math.log(x) for v, x in zip(xk, inv))
        if fp == 0.0:
            break
        pas = f / fp
        k = min(max(k - pas, 0.2), 5.0)
        if abs(pas) < 1e-12:
            break
    p = [x ** k for x in inv]
    s = sum(p)
    return [x / s for x in p]


def marge(cotes: list[float]) -> float | None:
    """Overround (somme des 1/cote - 1)."""
    if not cotes or any((c is None) or isinstance(c, bool) or c <= 1.0 for c in cotes):
        return None
    return sum(1.0 / float(c) for c in cotes) - 1.0


def esperance(cote: float, proba_juste: float) -> float:
    """EV relative = cote * proba_juste - 1."""
    return float(cote) * float(proba_juste) - 1.0


def mise_kelly(
    cote: float,
    proba_juste: float,
    bankroll: float = 1000.0,
    fraction: float = 0.125,
    plafond_pct: float = 0.03,
    min_mise: float = 2.0,
) -> float:
    """Calcule la mise fractionnaire de Kelly en euros, bornée par ``plafond_pct``."""
    if cote <= 1.0 or not (0.0 < proba_juste < 1.0) or bankroll <= 0:
        return 0.0
    b = cote - 1.0
    ev = cote * proba_juste - 1.0
    if ev <= 0.0:
        return 0.0
    f_plein = ev / b
    f = min(plafond_pct, max(0.0, f_plein * fraction))
    mise = round(bankroll * f, 2)
    return mise if mise >= min_mise else 0.0
