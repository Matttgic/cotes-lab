from __future__ import annotations

from lab.modeles.markov_tennis import (
    calibrer_markov_tennis,
    proba_jeu,
    proba_over_jeux,
    proba_tiebreak,
    stats_match,
)


def test_symetrie_jeu_et_tiebreak():
    assert abs(proba_jeu(0.5) - 0.5) < 1e-9
    assert proba_jeu(0.65) > proba_jeu(0.60)
    assert abs(proba_tiebreak(0.64, 0.64) - 0.5) < 1e-6


def test_distribution_sets_match():
    st = stats_match(0.65, 0.60, best_of=3)
    somme_scores = sum(st["scores_sets"].values())
    assert abs(somme_scores - 1.0) < 1e-4
    assert abs(st["p_tiebreak_oui"] + st["p_tiebreak_non"] - 1.0) < 1e-6
    assert st["p_a_gagne_1_set"] > st["p_win_a"]


def test_calibration_markov():
    fit = calibrer_markov_tennis(0.68, 22.5, 0.52, best_of=3)
    assert fit is not None
    assert abs(fit["p_win_a"] - 0.68) < 0.02
    assert abs(proba_over_jeux(fit["dist_jeux"], 22.5) - 0.52) < 0.03
