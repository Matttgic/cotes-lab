from __future__ import annotations

from lab.modeles.props_dist import interpoler_prop, pmf_negbin, proba_over


def test_negbin_moments():
    mu, disp = 12.0, 1.45
    probs = [pmf_negbin(k, mu, disp) for k in range(80)]
    assert abs(sum(probs) - 1.0) < 1e-5
    mean = sum(k * p for k, p in enumerate(probs))
    var = sum((k - mean) ** 2 * p for k, p in enumerate(probs))
    assert abs(mean - mu) < 0.05
    assert abs((var / mean) - disp) < 0.05


def test_interpolation_monotone_et_coherente():
    res_meme = interpoler_prop(24.5, 0.54, 24.5, stat="Points")
    assert res_meme is not None
    assert abs(res_meme[0] - 0.54) < 1e-4
    assert abs(res_meme[0] + res_meme[1] - 1.0) < 1e-6

    res_haut = interpoler_prop(24.5, 0.54, 26.5, stat="Points")
    res_bas = interpoler_prop(24.5, 0.54, 22.5, stat="Points")
    assert res_haut is not None and res_bas is not None
    assert res_haut[0] < 0.54 < res_bas[0]

    # Ligne entière (ex: 20.0) sans push
    p_entier = proba_over(20.0, 20.0, dispersion=1.3)
    assert 0.40 < p_entier < 0.60
