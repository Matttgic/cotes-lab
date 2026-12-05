"""Modèles mathématiques pour les jeux mutualisés : Harville/Stern (PMU Turf) et FDJ Loto Foot."""
from __future__ import annotations

import math


def probas_place_harville(
    probas_gagnant: list[float],
    places: int = 3,
    gamma: float = 0.85,
) -> list[float]:
    """Calcule la probabilité exacte d'être dans le Top ``places`` (2 ou 3) via Stern/Harville.

    ``gamma < 1`` corrige le biais favori-outsider en course hippique.
    """
    n = len(probas_gagnant)
    if n == 0 or places <= 0:
        return []
    if n <= places:
        return [1.0] * n

    p_brut = [max(1e-6, float(p)) ** gamma for p in probas_gagnant]
    s = sum(p_brut)
    p = [x / s for x in p_brut]

    if places == 1:
        return p

    out = [0.0] * n
    if places == 2:
        for i in range(n):
            p_2e = 0.0
            for j in range(n):
                if j == i:
                    continue
                p_2e += p[j] * (p[i] / max(1e-12, 1.0 - p[j]))
            out[i] = min(1.0, p[i] + p_2e)
        return out

    # places >= 3 (standard 3 places si >= 8 partants)
    for i in range(n):
        p_2e = 0.0
        p_3e = 0.0
        for j in range(n):
            if j == i:
                continue
            rem_j = max(1e-12, 1.0 - p[j])
            p_2e += p[j] * (p[i] / rem_j)
            for k in range(n):
                if k == i or k == j:
                    continue
                rem_jk = max(1e-12, rem_j - p[k])
                p_3e += p[j] * (p[k] / rem_j) * (p[i] / rem_jk)
        out[i] = min(1.0, p[i] + p_2e + p_3e)
    return out


def esperance_combinaison_fdj(
    p_combo: float,
    q_public: float,
    cagnotte_rang1: float,
    nb_grilles_estime: float,
    taux_redistribution_rang1: float = 0.35,
) -> float:
    """Espérance de gain brut (pour 1 € misé) d'une combinaison exacte au rang 1 FDJ.

    Modélise le nombre de gagnants concurrents comme une loi de Poisson de moyenne
    ``lam = nb_grilles_estime * q_public``. Le facteur d'espérance conditionnel
    ``E[1 / (1 + K)] = (1 - exp(-lam)) / lam``.
    """
    if p_combo <= 0.0 or q_public <= 0.0 or nb_grilles_estime <= 0.0:
        return 0.0
    pool = max(cagnotte_rang1, nb_grilles_estime * taux_redistribution_rang1)
    lam = nb_grilles_estime * q_public
    if lam < 1e-6:
        part_moyenne = 1.0
    else:
        part_moyenne = (1.0 - math.exp(-lam)) / lam
    return p_combo * pool * part_moyenne
