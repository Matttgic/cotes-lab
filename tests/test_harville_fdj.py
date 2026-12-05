from __future__ import annotations

import json

from lab.modeles.harville import esperance_combinaison_fdj, probas_place_harville
from lab.sources.fdj_grilles import extraire_grilles_html
from lab.sources.resultats import regler_paris


def test_harville_place_somme_exacte():
    p_win = [0.35, 0.22, 0.15, 0.10, 0.08, 0.05, 0.03, 0.02]
    places3 = probas_place_harville(p_win, places=3, gamma=0.85)
    assert abs(sum(places3) - 3.0) < 1e-6
    assert all(p_p >= p_w for p_p, p_w in zip(places3, p_win))

    places2 = probas_place_harville(p_win[:6], places=2, gamma=0.85)
    assert abs(sum(places2) - 2.0) < 1e-6


def test_esperance_fdj_et_reglement():
    ev_basse = esperance_combinaison_fdj(0.001, 0.002, 50000, 100000)
    ev_haute = esperance_combinaison_fdj(0.002, 0.0005, 100000, 100000)
    assert ev_haute > ev_basse

    payload = {
        "gridsResolver": {
            "grids": [
                {
                    "gridNumber": 99,
                    "product": {"label": "Loto Foot 7"},
                    "events": [
                        {"opponents": ["A", "B"], "result": "firstOpponentWinner"},
                        {"opponents": ["C", "D"], "result": "draw"},
                        {"opponents": ["E", "F"], "result": "secondOpponentWinner"},
                    ],
                    "winranks": [{"rankNumberMarket": 3, "rankNumberGrid": 10, "rankAmount": 12500}],
                }
            ]
        }
    }
    html_fake = f'<script id="state" type="application/json">{json.dumps(payload)}</script>'
    grilles = extraire_grilles_html(html_fake)
    assert len(grilles) == 1

    paris = [
        {
            "id": "fdj|1",
            "strategie": "mutualise_fdj",
            "type_pari": "grille_fdj",
            "produit": "Loto Foot 7",
            "grid_number": 99,
            "pronos": ["1", "N", "2"],
            "mise": 1.0,
            "statut": "en_cours",
            "profit": None,
        }
    ]
    terminees = [
        {
            "produit": "Loto Foot 7",
            "grid_number": 99,
            "events": [{"result": "1"}, {"result": "N"}, {"result": "2"}],
            "winranks": [{"rang": 3, "rapport_eur": 125.0}],
        }
    ]
    regles, nb = regler_paris(paris, fdj_terminees=terminees)
    assert nb == 1
    assert regles[0]["statut"] == "gagne"
    assert regles[0]["profit"] == 124.0
