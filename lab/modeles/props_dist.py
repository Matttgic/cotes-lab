"""Distribution Binomiale Négative / Poisson pour interpolation de props joueurs."""
from __future__ import annotations

import math


# Facteurs de sur-dispersion empiriques (Variance / Moyenne) par statistique
DISPERSION_PAR_STAT: dict[str, float] = {
    "Points": 1.45,
    "Rebounds": 1.15,
    "Assists": 1.15,
    "ThreePoints": 1.08,
    "ShotsOnGoal": 1.08,
    "HockeyPoints": 1.05,
    "HockeyAssists": 1.05,
    "Goals": 1.02,
}


def pmf_negbin(k: int, mu: float, dispersion: float = 1.0) -> float:
    """Probabilité P(X = k) sous Poisson (d <= 1.01) ou Binomiale Négative (Var = d * mu)."""
    if k < 0 or mu <= 0.0:
        return 1.0 if (k == 0 and mu <= 0.0) else 0.0
    if dispersion <= 1.01:
        return math.exp(-mu + k * math.log(mu) - math.lgamma(k + 1))
    # r = mu / (d - 1), p = 1 / d => mean = r*(1-p)/p = mu, var = mu * d
    r = mu / (dispersion - 1.0)
    p = 1.0 / dispersion
    log_pmf = (
        math.lgamma(k + r)
        - math.lgamma(r)
        - math.lgamma(k + 1)
        + r * math.log(p)
        + k * math.log(1.0 - p)
    )
    return math.exp(log_pmf)


def proba_over(ligne: float, mu: float, dispersion: float = 1.0) -> float:
    """Calcule P(X > ligne). Pour une ligne entière (ex. 20.0), P(X > 20) avec renormalisation sans push."""
    seuil = int(math.floor(ligne + 1e-9))
    est_entier = abs(ligne - round(ligne)) < 1e-6
    cdf = 0.0
    for k in range(seuil + 1):
        cdf += pmf_negbin(k, mu, dispersion)
    p_push = pmf_negbin(seuil, mu, dispersion) if est_entier else 0.0
    p_over = max(0.0, min(1.0, 1.0 - cdf))
    if est_entier and p_push < 0.99:
        return p_over / (1.0 - p_push)
    return p_over


def inverser_mu(ligne_ref: float, proba_over_ref: float, dispersion: float = 1.0) -> float | None:
    """Trouve par dichotomie la moyenne ``mu`` telle que P(X > ligne_ref) = proba_over_ref."""
    if not (0.02 < proba_over_ref < 0.98) or ligne_ref < 0.0:
        return None
    bas, haut = 0.05, max(12.0, ligne_ref * 3.5 + 15.0)
    for _ in range(50):
        mid = 0.5 * (bas + haut)
        if proba_over(ligne_ref, mid, dispersion) < proba_over_ref:
            bas = mid
        else:
            haut = mid
    return 0.5 * (bas + haut)


def interpoler_prop(
    ligne_ref: float,
    proba_over_ref: float,
    ligne_cible: float,
    stat: str = "",
    dispersion: float | None = None,
) -> tuple[float, float] | None:
    """Extrapole (proba_over_cible, proba_under_cible) depuis une ligne de référence US/Pinnacle."""
    disp = dispersion if dispersion is not None else DISPERSION_PAR_STAT.get(stat, 1.2)
    mu = inverser_mu(ligne_ref, proba_over_ref, disp)
    if mu is None:
        return None
    p_over = proba_over(ligne_cible, mu, disp)
    return p_over, 1.0 - p_over
