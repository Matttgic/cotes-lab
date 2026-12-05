from __future__ import annotations

from lab.modeles.dixon_coles import (
    calibrer_dixon_coles,
    matrice_scores,
    proba_early_payout_2buts,
    probas_derivees,
)


def test_matrice_normalisee():
    mat = matrice_scores(1.6, 1.1, -0.05)
    total = sum(p for row in mat for p in row)
    assert abs(total - 1.0) < 1e-9


def test_calibration_et_identites_derivees():
    # Génère d'abord des cibles cohérentes depuis un vrai modèle DC
    ref = probas_derivees(1.75, 1.05, -0.06)
    fit = calibrer_dixon_coles(
        ref["dom"], ref["nul"], ref["ext"], [(2.5, ref["over_25"])], p_btts=ref["btts_yes"]
    )
    assert fit is not None
    assert fit["mae"] < 0.005
    der = probas_derivees(fit["lam_h"], fit["lam_a"], fit["rho"])
    assert abs((der["dom"] + der["nul"] + der["ext"]) - 1.0) < 1e-6
    assert abs((der["win_to_nil_dom"] + der["dom_and_btts_yes"]) - der["dom"]) < 1e-6
    assert abs(der["dom_and_btts_yes"] - ref["dom_and_btts_yes"]) < 0.01


def test_early_payout_2buts_strictement_superieur():
    der = probas_derivees(1.8, 1.2, -0.04)
    p_ep2 = proba_early_payout_2buts(1.8, 1.2, -0.04, equipe="DOM")
    assert p_ep2 > der["dom"] + 0.015
    assert p_ep2 < 1.0
