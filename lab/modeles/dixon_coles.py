"""Modèle Dixon-Coles (Poisson bivarié corrélé sur les petits scores) ancré sur Pinnacle.

Permet de dériver les probabilités justes exactes des marchés secondaires du football :
- Victoire sans encaisser de but (Win to Nil)
- Résultat + Les deux équipes marquent (Result + BTTS)
- Résultat + Plus/Moins 2,5 buts
- Double Chance + BTTS / Double Chance + Plus 2,5 buts
- Scores exacts
- Facteur de corrélation exact pour SGP / Bet Builder
- Probabilité exacte de Paiement Anticipé +2 buts (Early Payout) par programmation dynamique
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Callable


MAX_BUTS = 10
_LGAMMA = tuple(math.lgamma(k + 1) for k in range(MAX_BUTS + 1))


def _poisson_pmf(k: int, lam: float) -> float:
    if lam <= 0.0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam + k * math.log(lam) - _LGAMMA[k])


def _tau(i: int, j: int, lam_h: float, lam_a: float, rho: float) -> float:
    if i == 0 and j == 0:
        v = 1.0 - lam_h * lam_a * rho
    elif i == 0 and j == 1:
        v = 1.0 + lam_h * rho
    elif i == 1 and j == 0:
        v = 1.0 + lam_a * rho
    elif i == 1 and j == 1:
        v = 1.0 - rho
    else:
        return 1.0
    return max(0.05, v)


def matrice_scores(lam_h: float, lam_a: float, rho: float = -0.05) -> list[list[float]]:
    """Matrice (MAX_BUTS+1) x (MAX_BUTS+1) normalisée des probabilités de scores exacts (i, j)."""
    ph = [_poisson_pmf(i, lam_h) for i in range(MAX_BUTS + 1)]
    pa = [_poisson_pmf(j, lam_a) for j in range(MAX_BUTS + 1)]
    mat = [[0.0] * (MAX_BUTS + 1) for _ in range(MAX_BUTS + 1)]
    total = 0.0
    for i in range(MAX_BUTS + 1):
        for j in range(MAX_BUTS + 1):
            p = _tau(i, j, lam_h, lam_a, rho) * ph[i] * pa[j]
            mat[i][j] = p
            total += p
    if total > 0.0:
        inv = 1.0 / total
        for i in range(MAX_BUTS + 1):
            for j in range(MAX_BUTS + 1):
                mat[i][j] *= inv
    return mat


def _proba_over_ligne(mat: list[list[float]], ligne: float) -> float:
    """Probabilité juste de « Plus de L buts » en gérant lignes demi, entières (remboursé si égal) et quart."""
    rem = round((ligne * 4) % 4)
    if rem == 1:  # quart bas, ex: 2.25 -> moyenne de 2.0 et 2.5
        return 0.5 * (_proba_over_ligne(mat, ligne - 0.25) + _proba_over_ligne(mat, ligne + 0.25))
    if rem == 3:  # quart haut, ex: 2.75 -> moyenne de 2.5 et 3.0
        return 0.5 * (_proba_over_ligne(mat, ligne - 0.25) + _proba_over_ligne(mat, ligne + 0.25))

    p_over = 0.0
    p_push = 0.0
    est_entier = abs(ligne - round(ligne)) < 1e-6
    for i, row in enumerate(mat):
        for j, p in enumerate(row):
            s = i + j
            if s > ligne + 1e-6:
                p_over += p
            elif est_entier and abs(s - ligne) < 1e-6:
                p_push += p
    if est_entier and p_push < 0.99:
        return p_over / (1.0 - p_push)
    return p_over


def _nelder_mead(
    fn: Callable[[list[float]], float],
    x0: list[float],
    steps: list[float],
    max_iter: int = 110,
) -> tuple[list[float], float]:
    n = len(x0)
    simplex = [list(x0)]
    for i in range(n):
        pt = list(x0)
        pt[i] += steps[i]
        simplex.append(pt)
    vals = [fn(p) for p in simplex]

    for _ in range(max_iter):
        order = sorted(range(n + 1), key=lambda k: vals[k])
        simplex = [simplex[k] for k in order]
        vals = [vals[k] for k in order]
        if vals[0] < 1e-7 or max(abs(vals[k] - vals[0]) for k in range(1, n + 1)) < 1e-8:
            break
        centroid = [sum(simplex[k][d] for k in range(n)) / n for d in range(n)]
        xr = [centroid[d] + 1.0 * (centroid[d] - simplex[n][d]) for d in range(n)]
        fr = fn(xr)
        if vals[0] <= fr < vals[n - 1]:
            simplex[n], vals[n] = xr, fr
            continue
        if fr < vals[0]:
            xe = [centroid[d] + 2.0 * (xr[d] - centroid[d]) for d in range(n)]
            fe = fn(xe)
            if fe < fr:
                simplex[n], vals[n] = xe, fe
            else:
                simplex[n], vals[n] = xr, fr
            continue
        xc = [centroid[d] + 0.5 * (simplex[n][d] - centroid[d]) for d in range(n)]
        fc = fn(xc)
        if fc < vals[n]:
            simplex[n], vals[n] = xc, fc
            continue
        for k in range(1, n + 1):
            simplex[k] = [simplex[0][d] + 0.5 * (simplex[k][d] - simplex[0][d]) for d in range(n)]
            vals[k] = fn(simplex[k])
    return simplex[0], vals[0]


def calibrer_dixon_coles(
    p_dom: float,
    p_nul: float,
    p_ext: float,
    totaux: list[tuple[float, float]],
    p_btts: float | None = None,
) -> dict | None:
    """Calibre (lambda_h, lambda_a, rho) sur les probabilités justes Pinnacle.

    ``totaux`` : liste de couples ``(ligne, p_over)``, ex. ``[(2.5, 0.54), (1.5, 0.78)]``.
    Retourne None si la calibration est imprécise (MAE > 0.015).
    """
    if not (0.01 < p_dom < 0.98 and 0.01 < p_ext < 0.98 and 0.01 < p_nul < 0.60):
        return None
    if not totaux and p_btts is None:
        return None

    # Estimation initiale des lambdas depuis la ligne médiane des totaux
    total_est = 2.6
    if totaux:
        ligne0, po0 = totaux[0]
        total_est = max(1.1, min(4.8, ligne0 + (po0 - 0.5) * 1.4))
    ratio = max(0.15, min(6.0, (p_dom + 0.5 * p_nul) / max(0.05, p_ext + 0.5 * p_nul)))
    lam_h0 = total_est * ratio / (1.0 + ratio)
    lam_a0 = total_est / (1.0 + ratio)

    def perte(params: list[float]) -> float:
        lh, la, rho = params
        if lh < 0.12 or lh > 5.0 or la < 0.12 or la > 5.0 or rho < -0.25 or rho > 0.25:
            return 1e6 + abs(lh) + abs(la) + abs(rho)
        mat = matrice_scores(lh, la, rho)
        q_dom = sum(mat[i][j] for i in range(MAX_BUTS + 1) for j in range(i))
        q_nul = sum(mat[i][i] for i in range(MAX_BUTS + 1))
        q_ext = 1.0 - q_dom - q_nul
        err = (q_dom - p_dom) ** 2 + (q_nul - p_nul) ** 2 + (q_ext - p_ext) ** 2
        for ligne, p_over in totaux:
            q_over = _proba_over_ligne(mat, ligne)
            err += 1.2 * (q_over - p_over) ** 2
        if p_btts is not None:
            q_btts = sum(mat[i][j] for i in range(1, MAX_BUTS + 1) for j in range(1, MAX_BUTS + 1))
            err += (q_btts - p_btts) ** 2
        # Légère régularisation de rho si peu de contraintes
        if len(totaux) <= 1 and p_btts is None:
            err += 0.02 * (rho + 0.05) ** 2
        return err

    meilleurs_p, meilleure_val = _nelder_mead(perte, [lam_h0, lam_a0, -0.05], [0.25, 0.25, 0.05])
    # Deuxième départ si erreur pas encore minuscule
    if meilleure_val > 1e-4:
        p2, v2 = _nelder_mead(perte, [lam_h0, lam_a0, 0.0], [0.3, 0.3, 0.06])
        if v2 < meilleure_val:
            meilleurs_p, meilleure_val = p2, v2

    lh, la, rho = meilleurs_p
    mat = matrice_scores(lh, la, rho)
    q_dom = sum(mat[i][j] for i in range(MAX_BUTS + 1) for j in range(i))
    q_nul = sum(mat[i][i] for i in range(MAX_BUTS + 1))
    q_ext = 1.0 - q_dom - q_nul
    ecarts = [abs(q_dom - p_dom), abs(q_nul - p_nul), abs(q_ext - p_ext)]
    for ligne, p_over in totaux:
        ecarts.append(abs(_proba_over_ligne(mat, ligne) - p_over))
    if p_btts is not None:
        q_btts = sum(mat[i][j] for i in range(1, MAX_BUTS + 1) for j in range(1, MAX_BUTS + 1))
        ecarts.append(abs(q_btts - p_btts))
    mae = sum(ecarts) / len(ecarts)
    if mae > 0.015:
        return None
    return {
        "lam_h": round(lh, 5),
        "lam_a": round(la, 5),
        "rho": round(rho, 5),
        "mae": round(mae, 6),
    }


def probas_derivees(lam_h: float, lam_a: float, rho: float = -0.05) -> dict[str, float]:
    """Calcule toutes les probabilités justes dérivées depuis (lam_h, lam_a, rho)."""
    mat = matrice_scores(lam_h, lam_a, rho)
    p = {
        "dom": 0.0, "nul": 0.0, "ext": 0.0,
        "btts_yes": 0.0, "btts_no": 0.0,
        "over_15": 0.0, "under_15": 0.0,
        "over_25": 0.0, "under_25": 0.0,
        "over_35": 0.0, "under_35": 0.0,
        "win_to_nil_dom": 0.0, "win_to_nil_ext": 0.0,
        "dom_and_btts_yes": 0.0, "dom_and_btts_no": 0.0,
        "ext_and_btts_yes": 0.0, "ext_and_btts_no": 0.0,
        "draw_and_btts_yes": 0.0, "draw_and_btts_no": 0.0,
        "dom_and_over25": 0.0, "dom_and_under25": 0.0,
        "ext_and_over25": 0.0, "ext_and_under25": 0.0,
        "draw_and_over25": 0.0, "draw_and_under25": 0.0,
        "dc_1x_and_btts_yes": 0.0, "dc_x2_and_btts_yes": 0.0,
        "dc_1x_and_over25": 0.0, "dc_x2_and_over25": 0.0,
        "any_win_and_btts_yes": 0.0, "any_win_and_over25": 0.0,
    }
    for i in range(MAX_BUTS + 1):
        for j in range(MAX_BUTS + 1):
            w = mat[i][j]
            btts = i >= 1 and j >= 1
            tot = i + j
            if tot > 1.5:
                p["over_15"] += w
            else:
                p["under_15"] += w
            if tot > 2.5:
                p["over_25"] += w
            else:
                p["under_25"] += w
            if tot > 3.5:
                p["over_35"] += w
            else:
                p["under_35"] += w
            if btts:
                p["btts_yes"] += w
            else:
                p["btts_no"] += w

            if i > j:
                p["dom"] += w
                if j == 0:
                    p["win_to_nil_dom"] += w
                if btts:
                    p["dom_and_btts_yes"] += w
                    p["dc_1x_and_btts_yes"] += w
                    p["any_win_and_btts_yes"] += w
                else:
                    p["dom_and_btts_no"] += w
                if tot > 2.5:
                    p["dom_and_over25"] += w
                    p["dc_1x_and_over25"] += w
                    p["any_win_and_over25"] += w
                else:
                    p["dom_and_under25"] += w
            elif i == j:
                p["nul"] += w
                if btts:
                    p["draw_and_btts_yes"] += w
                    p["dc_1x_and_btts_yes"] += w
                    p["dc_x2_and_btts_yes"] += w
                else:
                    p["draw_and_btts_no"] += w
                if tot > 2.5:
                    p["draw_and_over25"] += w
                    p["dc_1x_and_over25"] += w
                    p["dc_x2_and_over25"] += w
                else:
                    p["draw_and_under25"] += w
            else:
                p["ext"] += w
                if i == 0:
                    p["win_to_nil_ext"] += w
                if btts:
                    p["ext_and_btts_yes"] += w
                    p["dc_x2_and_btts_yes"] += w
                    p["any_win_and_btts_yes"] += w
                else:
                    p["ext_and_btts_no"] += w
                if tot > 2.5:
                    p["ext_and_over25"] += w
                    p["dc_x2_and_over25"] += w
                    p["any_win_and_over25"] += w
                else:
                    p["ext_and_under25"] += w
    return p


@lru_cache(maxsize=4096)
def _proba_mener_de_2_conditionnee(buts_equipe: int, buts_adversaire: int) -> float:
    """Probabilité exacte qu'une permutation aléatoire de h buts (+1) et a buts (-1) atteigne +2."""
    if buts_equipe - buts_adversaire >= 2:
        return 1.0
    if buts_equipe < 2:
        return 0.0

    @lru_cache(maxsize=None)
    def dp(rem_h: int, rem_a: int, diff: int) -> float:
        if diff >= 2:
            return 1.0
        tot = rem_h + rem_a
        if tot == 0:
            return 0.0
        res = 0.0
        if rem_h > 0:
            res += (rem_h / tot) * dp(rem_h - 1, rem_a, diff + 1)
        if rem_a > 0:
            res += (rem_a / tot) * dp(rem_h, rem_a - 1, diff - 1)
        return res

    return dp(buts_equipe, buts_adversaire, 0)


def proba_early_payout_2buts(
    lam_h: float, lam_a: float, rho: float = -0.05, equipe: str = "DOM"
) -> float:
    """Probabilité exacte que l'équipe gagne OU mène de 2 buts à un moment quelconque du match."""
    mat = matrice_scores(lam_h, lam_a, rho)
    total = 0.0
    for i in range(MAX_BUTS + 1):
        for j in range(MAX_BUTS + 1):
            w = mat[i][j]
            h, a = (i, j) if equipe == "DOM" else (j, i)
            if h > a:
                total += w
            elif h >= 2:
                total += w * _proba_mener_de_2_conditionnee(h, a)
    return min(0.999, total)
