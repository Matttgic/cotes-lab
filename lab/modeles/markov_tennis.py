"""Chaîne de Markov exacte pour le tennis ancrée sur Pinnacle.

À partir de la probabilité de victoire du match (Vainqueur) et d'une ligne
de total de jeux Pinnacle ``(ligne, p_over)``, calibre les probabilités de
tenue de service (s_A, s_B) en comparant la VRAIE distribution bimodale
du total de jeux (pas seulement l'espérance, car la médiane est inférieure
à la moyenne sur un format 2/3 sets) et calcule exactement :
- Probabilité de tie-break dans le match (Oui / Non)
- Score exact en sets (2-0, 2-1, 0-2, 1-2 en Bo3 ; 3-0..2-3 en Bo5)
- Gagne au moins 1 set (Oui / Non)
- Total de jeux au 1er set (> 9.5 / > 10.5)
"""
from __future__ import annotations

from functools import lru_cache


def proba_jeu(s: float) -> float:
    """Probabilité exacte pour un serveur de remporter son jeu (proba de gagner un point = s)."""
    s = max(0.05, min(0.95, float(s)))
    q = 1.0 - s
    denom = 1.0 - 2.0 * s * q
    deuce_win = (s * s) / denom if denom > 1e-12 else 0.5
    p_avant = s**4 * (1.0 + 4.0 * q + 10.0 * q * q)
    p_deuce = 20.0 * (s**3) * (q**3) * deuce_win
    return p_avant + p_deuce


def proba_tiebreak(s_a: float, s_b: float, serveur_initial: int = 0) -> float:
    """Probabilité exacte que le joueur A gagne un tie-break (jusqu'à 7 pts, 2 pts d'écart)."""
    p_egalite_a = (s_a * (1.0 - s_b)) / max(1e-12, s_a * (1.0 - s_b) + (1.0 - s_a) * s_b)

    @lru_cache(maxsize=None)
    def dp(pa: int, pb: int) -> float:
        if pa >= 7 and pa - pb >= 2:
            return 1.0
        if pb >= 7 and pb - pa >= 2:
            return 0.0
        if pa == 6 and pb == 6:
            return p_egalite_a
        k = pa + pb
        srv = serveur_initial if k == 0 else (serveur_initial ^ (((k + 1) // 2) % 2))
        p_pt_a = s_a if srv == 0 else (1.0 - s_b)
        return p_pt_a * dp(pa + 1, pb) + (1.0 - p_pt_a) * dp(pa, pb + 1)

    return dp(0, 0)


def stats_set(s_a: float, s_b: float, serveur_initial: int = 0) -> dict:
    """Distribution exacte d'un set sur les états terminaux (a_gagne, nb_jeux, flip, p_tb)."""
    g_a = proba_jeu(s_a)
    g_b = proba_jeu(s_b)
    p_tb_a = proba_tiebreak(s_a, s_b, serveur_initial)

    @lru_cache(maxsize=None)
    def dp(ga: int, gb: int) -> dict[tuple[bool, int, int, bool], float]:
        # clé : (a_gagne_set, nb_jeux_total, flip_serveur, a_eu_tiebreak)
        if (ga >= 6 or gb >= 6) and abs(ga - gb) >= 2:
            tot = ga + gb
            return {(ga > gb, tot, tot % 2, False): 1.0}
        if ga == 6 and gb == 6:
            # 13 jeux comptés pour l'alternance du 1er serveur au set suivant
            return {
                (True, 13, 1, True): p_tb_a,
                (False, 13, 1, True): 1.0 - p_tb_a,
            }
        srv = serveur_initial ^ ((ga + gb) % 2)
        p_win_game_a = g_a if srv == 0 else (1.0 - g_b)
        d1 = dp(ga + 1, gb)
        d2 = dp(ga, gb + 1)
        out: dict[tuple[bool, int, int, bool], float] = {}
        for k, v in d1.items():
            out[k] = out.get(k, 0.0) + p_win_game_a * v
        for k, v in d2.items():
            out[k] = out.get(k, 0.0) + (1.0 - p_win_game_a) * v
        return out

    dist = dp(0, 0)
    p_win_a = sum(v for (ag, _, _, _), v in dist.items() if ag)
    p_tb = sum(v for (_, _, _, tb), v in dist.items() if tb)
    esp_j = sum(nb * v for (_, nb, _, _), v in dist.items())
    p_o95 = sum(v for (_, nb, _, _), v in dist.items() if nb > 9.5)
    p_o105 = sum(v for (_, nb, _, _), v in dist.items() if nb > 10.5)
    return {
        "dist": dist,
        "p_win_a": p_win_a,
        "p_tb": p_tb,
        "esp_jeux": esp_j,
        "p_over_95": p_o95,
        "p_over_105": p_o105,
    }


def stats_match(s_a: float, s_b: float, best_of: int = 3) -> dict:
    """Distribution exacte du match (Bo3 ou Bo5) : victoire, distribution total jeux, tie-break, sets."""
    sets_requis = (best_of + 1) // 2
    st0 = stats_set(s_a, s_b, 0)
    st1 = stats_set(s_a, s_b, 1)

    # Agrège les transitions d'un set par (a_gagne, next_srv) tout en gardant la dist de jeux
    def transitions(srv: int):
        st = st0 if srv == 0 else st1
        # (a_gagne, next_srv, nb_jeux, tb) -> prob
        return [
            (ag, srv ^ flip, nb, tb, prob)
            for (ag, nb, flip, tb), prob in st["dist"].items()
            if prob > 0.0
        ]

    tr_by_srv = (transitions(0), transitions(1))

    # Propagation directe sur la grille (sa, sb, srv) -> dict[(total_jeux, any_tb)] = prob
    etats: dict[tuple[int, int, int], dict[tuple[int, bool], float]] = {
        (0, 0, 0): {(0, False): 0.5},
        (0, 0, 1): {(0, False): 0.5},
    }
    terminaux: dict[tuple[int, int], dict[tuple[int, bool], float]] = {}

    for _ in range(best_of):
        suivants: dict[tuple[int, int, int], dict[tuple[int, bool], float]] = {}
        for (sa, sb, srv), dist_jb in etats.items():
            for ag, next_srv, nb_j, tb, p_tr in tr_by_srv[srv]:
                nsa, nsb = (sa + 1, sb) if ag else (sa, sb + 1)
                fini = nsa == sets_requis or nsb == sets_requis
                for (j_cum, tb_cum), p_cur in dist_jb.items():
                    p_new = p_cur * p_tr
                    if p_new < 1e-12:
                        continue
                    cle_jb = (j_cum + nb_j, tb_cum or tb)
                    if fini:
                        t_dist = terminaux.setdefault((nsa, nsb), {})
                        t_dist[cle_jb] = t_dist.get(cle_jb, 0.0) + p_new
                    else:
                        s_dist = suivants.setdefault((nsa, nsb, next_srv), {})
                        s_dist[cle_jb] = s_dist.get(cle_jb, 0.0) + p_new
        etats = suivants
        if not etats:
            break

    p_win_a = 0.0
    p_tb_oui = 0.0
    esp_j = 0.0
    dist_jeux: dict[int, float] = {}
    scores_sets: dict[str, float] = {}

    for (sa, sb), dist_jb in terminaux.items():
        p_sc = sum(dist_jb.values())
        scores_sets[f"{sa}-{sb}"] = round(p_sc, 6)
        if sa > sb:
            p_win_a += p_sc
        for (tot_j, any_tb), prob in dist_jb.items():
            if any_tb:
                p_tb_oui += prob
            esp_j += tot_j * prob
            dist_jeux[tot_j] = dist_jeux.get(tot_j, 0.0) + prob

    return {
        "p_win_a": p_win_a,
        "p_win_b": 1.0 - p_win_a,
        "esp_jeux": esp_j,
        "dist_jeux": dist_jeux,
        "p_tiebreak_oui": p_tb_oui,
        "p_tiebreak_non": max(0.0, 1.0 - p_tb_oui),
        "p_set1_over_95": 0.5 * (st0["p_over_95"] + st1["p_over_95"]),
        "p_set1_over_105": 0.5 * (st0["p_over_105"] + st1["p_over_105"]),
        "p_a_gagne_1_set": 1.0 - scores_sets.get(f"0-{sets_requis}", 0.0),
        "p_b_gagne_1_set": 1.0 - scores_sets.get(f"{sets_requis}-0", 0.0),
        "scores_sets": scores_sets,
    }


def proba_over_jeux(dist_jeux: dict[int, float], ligne: float) -> float:
    """Calcule P(total jeux > ligne) en gérant lignes demi et entières."""
    est_entier = abs(ligne - round(ligne)) < 1e-6
    p_over = sum(p for j, p in dist_jeux.items() if j > ligne + 1e-6)
    if est_entier:
        p_push = sum(p for j, p in dist_jeux.items() if abs(j - ligne) < 1e-6)
        if p_push < 0.99:
            return p_over / (1.0 - p_push)
    return p_over


def calibrer_markov_tennis(
    p_win_a: float,
    ligne_jeux: float,
    p_over_jeux_cible: float = 0.5,
    best_of: int = 3,
) -> dict | None:
    """Calibre (s_A, s_B) sur la probabilité de victoire Pinnacle et ``P(total jeux > ligne)``."""
    if not (0.03 < p_win_a < 0.97) or not (12.0 <= ligne_jeux <= 55.0):
        return None
    if not (0.05 < p_over_jeux_cible < 0.95):
        return None

    meilleur = None
    meilleure_err = 1e9
    for sa in (0.53, 0.58, 0.63, 0.68, 0.73, 0.78):
        for sb in (0.50, 0.55, 0.60, 0.65, 0.70, 0.75):
            st = stats_match(sa, sb, best_of=best_of)
            po = proba_over_jeux(st["dist_jeux"], ligne_jeux)
            err = (st["p_win_a"] - p_win_a) ** 2 + (po - p_over_jeux_cible) ** 2
            if err < meilleure_err:
                meilleure_err = err
                meilleur = (sa, sb)

    assert meilleur is not None
    sa, sb = meilleur
    pas = 0.025
    for _ in range(12):
        ameliore = True
        while ameliore:
            ameliore = False
            for da, db in ((pas, 0), (-pas, 0), (0, pas), (0, -pas), (pas, pas), (-pas, -pas)):
                na = max(0.50, min(0.86, sa + da))
                nb = max(0.48, min(0.86, sb + db))
                st = stats_match(na, nb, best_of=best_of)
                po = proba_over_jeux(st["dist_jeux"], ligne_jeux)
                err = (st["p_win_a"] - p_win_a) ** 2 + (po - p_over_jeux_cible) ** 2
                if err + 1e-12 < meilleure_err:
                    meilleure_err = err
                    sa, sb = na, nb
                    ameliore = True
        pas *= 0.5

    st_final = stats_match(sa, sb, best_of=best_of)
    po_final = proba_over_jeux(st_final["dist_jeux"], ligne_jeux)
    if abs(st_final["p_win_a"] - p_win_a) > 0.025 or abs(po_final - p_over_jeux_cible) > 0.06:
        return None
    return {
        "s_a": round(sa, 5),
        "s_b": round(sb, 5),
        **st_final,
    }
