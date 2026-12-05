from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone

from lab.correspondance import cle_joueur
from lab.modeles.dixon_coles import probas_derivees
from lab.pedagogie import enrichir_pari
from lab.sources.betclic import parser_offres_betclic
from lab.sources.betconstruct import parser_marches_betconstruct
from lab.sources.winamax import parser_detail_match_winamax
from lab.strategies import (
    combo_freebets_outrights,
    derives_modeles,
    live_pauses,
    regles_speciales,
    sgp_correlation,
)


def _futur(h: int = 4) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=h)).isoformat()


def test_cle_joueur_nom_virgule_prenom():
    assert cle_joueur("Akinwande, Okiki") == "akinwande|o|"
    assert cle_joueur("Okiki Akinwande") == "akinwande|o|"
    assert cle_joueur("Mbappé, Kylian") == "mbappe|k|"


def test_parser_marches_betconstruct_et_live_pause():
    ts = int((datetime.now(timezone.utc) + timedelta(hours=3)).timestamp())
    game = {"id": 9901, "team1_name": "Lyon", "team2_name": "Nice", "start_ts": ts}
    mkts = {
        "m1": {"type": "P1XP2", "event": {"1": {"type": "W1", "price": 2.1}, "2": {"type": "X", "price": 3.4}, "3": {"type": "W2", "price": 3.6}}},
        "m2": {"type": "MatchResultEP", "event": {"1": {"name": "W1", "price": 2.05}, "2": {"name": "W2", "price": 3.45}}},
        "m3": {"type": "OverUnder", "base": 2.5, "event": {"1": {"type": "Over", "price": 1.9}, "2": {"type": "Under", "price": 1.9}}},
        "m4": {"type": "BothTeamsToScore", "event": {"1": {"type": "Yes", "price": 1.75}, "2": {"type": "No", "price": 2.05}}},
        "m5": {"type": "Team1ToWinToNil", "event": {"1": {"type": "Yes", "price": 3.4}}},
        "m6": {"type": "OutcomeandBothTeamToScore", "event": {"1": {"type": "W1And(BothToScore-Yes)", "name": "Lyon et Oui", "price": 4.2}}},
        "m7": {"type": "OutcomeAndTotal25", "event": {"1": {"type": "W1Over", "name": "Lyon et +2.5", "price": 3.1}}},
        "m8": {"type": "DoubleChanceAndBothTeamToScore", "event": {"1": {"name": "Lyon ou Nul & Oui", "price": 2.35}}},
        "m9": {"type": "CorrectScore", "event": {"1": {"name": "2:1", "price": 9.5}}},
    }
    lignes, sgps = parser_marches_betconstruct(
        "Vbet", "football", game, mkts, ligue="Ligue 1", is_live=True, pause_statut="Mi-temps", score_live="1-0",
    )
    marches = {l["marche"] for l in lignes}
    assert {
        "RESULTAT_1N2", "EARLY_PAYOUT_2BUTS_BOOK", "TOTAL", "BOTH_TEAMS_TO_SCORE",
        "WIN_TO_NIL", "RESULTAT_BTTS", "RESULTAT_OVER25", "DC_BTTS", "CORRECT_SCORE",
    }.issubset(marches)
    ep = [l for l in lignes if l["marche"] == "EARLY_PAYOUT_2BUTS_BOOK"]
    assert ep[0]["bookmaker"] == "Vbet (EP +2)" and ep[0]["ep_inclus"] is True
    assert all(l["pause_statut"] == "Mi-temps" and l["is_live"] is True for l in lignes)
    assert {s["marche"] for s in sgps} == {"SGP_RESULT_BTTS", "SGP_RESULT_OVER25"}


def test_parser_detail_match_winamax_complet():
    meta = {
        "raw_match_id": "777",
        "match_id": "wina:777",
        "domicile": "PSG",
        "exterieur": "Marseille",
        "ligue": "Ligue 1",
        "debut": _futur(5),
    }
    doc = {
        "bets": {
            "1": {"marketId": 29, "outcomes": [101, 102]},
            "2": {"marketId": 35, "outcomes": [103, 104]},
            "3": {"marketId": 37, "specialBetValue": "total=2.5", "outcomes": [105]},
            "4": {"marketId": 546, "outcomes": [106]},
            "5": {"marketId": 547, "specialBetValue": "total=2.5", "outcomes": [107]},
            "6": {"marketId": 199, "outcomes": [108]},
            "7": {"marketId": 40, "eligibleGuarantee": "BIG_GOALSCORER_GUARANTEE", "outcomes": [109]},
        },
        "outcomes": {
            "101": {"code": "74", "label": "Oui"},
            "102": {"code": "76", "label": "Non"},
            "103": {"code": "78", "label": "PSG & Oui"},
            "104": {"code": "80", "label": "PSG sans encaisser"},
            "105": {"code": "796", "label": "PSG & +2.5"},
            "106": {"code": "1718", "label": "1X & Oui"},
            "107": {"code": "1727", "label": "1X & +2.5"},
            "108": {"code": "2:1", "label": "2 - 1"},
            "109": {"label": "Dembélé, Ousmane"},
        },
        "odds": {
            "101": 1.65, "102": 2.15, "103": 3.10, "104": 2.85,
            "105": 2.25, "106": 2.05, "107": 1.85, "108": 8.50, "109": 2.60,
        },
    }
    lignes, sgps, props = parser_detail_match_winamax(doc, meta)
    assert {l["marche"] for l in lignes} == {
        "BOTH_TEAMS_TO_SCORE", "RESULTAT_BTTS", "WIN_TO_NIL",
        "RESULTAT_OVER25", "DC_BTTS", "DC_OVER25", "CORRECT_SCORE",
    }
    assert {s["marche"] for s in sgps} == {"SGP_RESULT_BTTS", "SGP_RESULT_OVER25"}
    assert len(props) == 1
    assert props[0]["cle_joueur"] == "dembele|o|"
    assert props[0]["regle_super_sub"] is True


def test_parser_offres_betclic_slash_et_exclusion_equipe():
    match = {"id": 555, "sport": "football", "domicile": "Chelsea", "exterieur": "Liverpool", "debut": _futur(4), "competition": "Premier League"}
    offres = [
        {"nom": "L'équipe possède 2 buts d'avance ou gagne (t. rég)", "selections": [{"nom": "Liverpool", "cote": 2.75}]},
        {"nom": "Résultat du match (t. rég)", "selections": [{"nom": "Chelsea", "cote": 2.5}, {"nom": "Nul", "cote": 3.5}, {"nom": "Liverpool", "cote": 2.8}]},
        {"nom": "Total de buts (t. rég) - Chelsea", "selections": [{"nom": "+ de 2,5", "cote": 4.9}]},
        {"nom": "Nombre total de buts (t. rég)", "selections": [{"nom": "+ de 2,5", "cote": 1.72}, {"nom": "- de 2,5", "cote": 2.10}]},
        {"nom": "Résultat & les 2 équipes marquent", "selections": [{"nom": "Chelsea / Oui", "cote": 4.4}, {"nom": "Chelsea / Non", "cote": 4.8}]},
        {"nom": "Résultat & Nombre total de buts", "selections": [{"nom": "Liverpool & + de 2,5", "cote": 3.9}]},
        {"nom": "Double chance & les deux équipes marquent", "selections": [{"nom": "Chelsea / Nul & Oui", "cote": 2.25}]},
        {"nom": "Score exact (t. rég)", "selections": [{"nom": "2 - 1", "cote": 9.8}]},
    ]
    lignes, sgps = parser_offres_betclic(match, offres)
    marches = {l["marche"] for l in lignes}
    assert {
        "EARLY_PAYOUT_2BUTS_BOOK", "RESULTAT_1N2", "TOTAL",
        "RESULTAT_BTTS", "WIN_TO_NIL", "RESULTAT_OVER25", "DC_BTTS", "CORRECT_SCORE",
    }.issubset(marches)
    # Le total d'équipe Chelsea @ 4.90 ne doit pas contaminer TOTAL match
    assert [l["cote"] for l in lignes if l["marche"] == "TOTAL" and l["ligne"] == 2.5 and l["issue"] == "PLUS"] == [1.72]
    assert {s["marche"] for s in sgps} == {"SGP_RESULT_BTTS", "SGP_RESULT_OVER25"}


def test_dedoublonnage_multi_books_et_comparateur():
    der = probas_derivees(1.85, 1.05, -0.05)
    deb = _futur(6)
    pin_fb = [
        {"match_id": "pin|1", "sport": "football", "ligue": "Ligue 1", "domicile": "PSG", "exterieur": "Lyon", "debut": deb,
         "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM", "proba_juste": der["dom"], "cote_juste": 1/der["dom"]},
        {"match_id": "pin|1", "sport": "football", "ligue": "Ligue 1", "domicile": "PSG", "exterieur": "Lyon", "debut": deb,
         "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "NUL", "proba_juste": der["nul"], "cote_juste": 1/der["nul"]},
        {"match_id": "pin|1", "sport": "football", "ligue": "Ligue 1", "domicile": "PSG", "exterieur": "Lyon", "debut": deb,
         "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "EXT", "proba_juste": der["ext"], "cote_juste": 1/der["ext"]},
        {"match_id": "pin|1", "sport": "football", "ligue": "Ligue 1", "domicile": "PSG", "exterieur": "Lyon", "debut": deb,
         "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS", "proba_juste": der["over_25"], "cote_juste": 1/der["over_25"]},
        {"match_id": "pin|1", "sport": "football", "ligue": "Ligue 1", "domicile": "PSG", "exterieur": "Lyon", "debut": deb,
         "marche": "BOTH_TEAMS_TO_SCORE", "periode": "MATCH", "ligne": None, "issue": "YES", "proba_juste": der["btts_yes"], "cote_juste": 1/der["btts_yes"]},
    ]
    c_fair_wtn = 1.0 / der["win_to_nil_dom"]
    c_fair_sgp = 1.0 / der["dom_and_btts_yes"]
    c_fair_dom = 1.0 / der["dom"]

    ctx = {
        "pinnacle": {"prematch": pin_fb, "live": [], "props": []},
        "kambi_pmu": {
            "prematch": [
                {"match_id": "pmu|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "marche": "WIN_TO_NIL", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(c_fair_wtn * 0.96, 2)},
                # 1N2 PMU sans ep_inclus : ne doit jamais déclencher EP+2 même avec grosse cote
                {"match_id": "pmu|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(c_fair_dom * 1.15, 2)},
                {"match_id": "pmu|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "marche": "CORRECT_SCORE", "periode": "MATCH", "ligne": None, "issue": "2-1", "cote": 10.5},
            ],
            "sgps": [
                {"match_id": "pmu|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "marche": "SGP_RESULT_BTTS", "issue": "DOM", "cote": round(c_fair_sgp * 1.02, 2)},
            ],
            "props": [], "live_pauses": [], "outrights": [],
        },
        "winamax": {
            "lignes": [
                {"match_id": "wina:1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "bookmaker": "Winamax", "marche": "WIN_TO_NIL", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(c_fair_wtn * 1.08, 2)},
                {"match_id": "wina:1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "bookmaker": "Winamax", "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(c_fair_dom * 1.02, 2), "ep_inclus": True},
            ],
            "sgps": [
                {"match_id": "wina:1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "bookmaker": "Winamax", "marche": "SGP_RESULT_BTTS", "issue": "DOM", "cote": round(c_fair_sgp * 1.07, 2)},
            ],
            "props": [],
        },
        "betclic": {
            "lignes": [
                {"match_id": "betclic|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "bookmaker": "Betclic", "marche": "WIN_TO_NIL", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(c_fair_wtn * 1.05, 2)},
                {"match_id": "betclic|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "bookmaker": "Betclic (EarlyWin +2)", "marche": "EARLY_PAYOUT_2BUTS_BOOK", "periode": "MATCH", "ligne": 2.0, "issue": "DOM", "cote": round(c_fair_dom * 1.05, 2), "ep_inclus": True},
            ],
            "sgps": [
                {"match_id": "betclic|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "bookmaker": "Betclic", "marche": "SGP_RESULT_BTTS", "issue": "DOM", "cote": round(c_fair_sgp * 1.15, 2), "critere": "PSG & Oui"},
            ],
        },
        "olybet": {
            "lignes": [
                {"match_id": "olybet|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "bookmaker": "OlyBet", "marche": "WIN_TO_NIL", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(c_fair_wtn * 1.22, 2)},
                {"match_id": "olybet|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "bookmaker": "OlyBet", "marche": "CORRECT_SCORE", "periode": "MATCH", "ligne": None, "issue": "2-1", "cote": 13.0},
            ],
            "sgps": [], "live_pauses": [],
        },
        "vbet": {
            "lignes": [
                {"match_id": "vbet|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "bookmaker": "Vbet", "marche": "WIN_TO_NIL", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(c_fair_wtn * 0.98, 2)},
                {"match_id": "vbet|1", "sport": "football", "domicile": "Paris SG", "exterieur": "Lyon", "debut": deb,
                 "bookmaker": "Vbet (EP +2)", "marche": "EARLY_PAYOUT_2BUTS_BOOK", "periode": "MATCH", "ligne": 2.0, "issue": "DOM", "cote": round(c_fair_dom * 1.03, 2), "ep_inclus": True},
            ],
            "sgps": [], "live_pauses": [],
        },
    }

    # 1. Dérivés : 1 seul pari (OlyBet bat Winamax/Betclic/Vbet/PMU) + comparateur à 5 books
    res_der = derives_modeles.detecter(ctx)
    wtn = [p for p in res_der if p["marche"] == "WIN_TO_NIL" and p["issue"] == "DOM"]
    assert len(wtn) == 1
    assert wtn[0]["bookmaker"] == "OlyBet"
    assert len(wtn[0]["comparaison_books"]) == 5
    cotes_comp = [c["cote"] for c in wtn[0]["comparaison_books"]]
    assert cotes_comp == sorted(cotes_comp, reverse=True)

    # 2. SGP : 1 seul pari (Betclic MyCombi bat Winamax MyMatch et PMU BetBuilder)
    res_sgp = sgp_correlation.detecter(ctx)
    assert len(res_sgp) == 1
    assert res_sgp[0]["bookmaker"] == "Betclic MyCombi"
    assert [c["bookmaker"] for c in res_sgp[0]["comparaison_books"]] == [
        "Betclic MyCombi", "Winamax MyMatch", "PMU BetBuilder",
    ]

    # 3. Règles spéciales EP+2 : Betclic (EarlyWin +2) gagne face à Vbet (EP +2) et Winamax, PMU 1N2 standard ignoré
    res_reg = regles_speciales.detecter(ctx)
    ep = [p for p in res_reg if p["marche"] == "EARLY_PAYOUT_2BUTS"]
    assert len(ep) == 1
    assert ep[0]["bookmaker"] == "Betclic (EarlyWin +2)"
    assert len(ep[0]["comparaison_books"]) == 3
    ep_enrichi = enrichir_pari(ep[0])
    assert "Comparé sur 3 books" in ep_enrichi["comment_jouer"]

    # 4. Freebets CS : OlyBet 13.0 bat PMU 10.5 avec 1 seul pari
    res_fb = [p for p in combo_freebets_outrights.detecter(ctx) if p["marche"] == "CORRECT_SCORE"]
    assert len(res_fb) == 1
    assert res_fb[0]["bookmaker"] == "OlyBet (Freebet)"
    assert res_fb[0]["cote"] == 13.0
    assert len(res_fb[0]["comparaison_books"]) == 2


def test_combo_booster_multi_books():
    deb = _futur(6)
    pin_lines = []
    win_lines = []
    bet_lines = []
    paires_eq = [("Lyon", "Nice"), ("Lens", "Lille"), ("Rennes", "Nantes"), ("Monaco", "Brest")]
    for i, (dom, ext) in enumerate(paires_eq, start=1):
        mid_pin = f"pin|{i}"
        for iss, pr in (("DOM", 0.68), ("NUL", 0.18), ("EXT", 0.14)):
            pin_lines.append({
                "match_id": mid_pin, "sport": "football", "domicile": dom, "exterieur": ext, "debut": deb,
                "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": iss, "proba_juste": pr,
            })
        win_lines.append({
            "match_id": f"wina:{i}", "sport": "football", "domicile": dom, "exterieur": ext, "debut": deb,
            "bookmaker": "Winamax", "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": 1.50,
        })
        bet_lines.append({
            "match_id": f"betclic|{i}", "sport": "football", "domicile": dom, "exterieur": ext, "debut": deb,
            "bookmaker": "Betclic", "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": 1.55,
        })
    res = combo_freebets_outrights.detecter({
        "pinnacle": {"prematch": pin_lines, "live": [], "props": []},
        "kambi_pmu": {"prematch": [], "props": [], "sgps": [], "live_pauses": [], "outrights": []},
        "winamax": {"lignes": win_lines},
        "betclic": {"lignes": bet_lines},
    })
    cb = [p for p in res if p["marche"] == "COMBO_BOOSTER"]
    assert len(cb) == 1
    assert cb[0]["bookmaker"] == "Betclic (Combo Booster)"
    assert [c["bookmaker"] for c in cb[0]["comparaison_books"]] == [
        "Betclic (Combo Booster)", "Winamax (Combo Booster)",
    ]


def test_live_pauses_multi_books_et_purete_stdlib():
    deb = _futur(1)
    ctx_live = {
        "pinnacle": {"live": [{
            "match_id": "pin|L9", "sport": "football", "domicile": "Arsenal", "exterieur": "Chelsea",
            "debut": deb, "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS", "proba_juste": 0.54,
        }]},
        "kambi_pmu": {"live_pauses": [{
            "match_id": "pmu|L9", "sport": "football", "domicile": "Arsenal", "exterieur": "Chelsea",
            "debut": deb, "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS",
            "cote": 1.98, "pause_statut": "Mi-temps", "score_live": "0-0",
        }]},
        "olybet": {"live_pauses": [{
            "match_id": "olybet|L9", "bookmaker": "OlyBet Live", "sport": "football", "domicile": "Arsenal", "exterieur": "Chelsea",
            "debut": deb, "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS",
            "cote": 2.15, "pause_statut": "Mi-temps", "score_live": "0-0",
        }]},
        "vbet": {"live_pauses": []},
    }
    res = live_pauses.detecter(ctx_live)
    assert len(res) == 1
    assert res[0]["bookmaker"] == "OlyBet Live"
    assert res[0]["cote"] == 2.15
    assert [c["bookmaker"] for c in res[0]["comparaison_books"]] == ["OlyBet Live", "PMU Live"]

    # Vérifie l'absence totale de dépendance tierce dans lab.site / pedagogie / config / stats
    code = (
        "import sys\n"
        "sys.modules['requests'] = None\n"
        "sys.modules['curl_cffi'] = None\n"
        "import lab.site, lab.pedagogie, lab.config, lab.stats, lab.stockage\n"
        "print('OK')\n"
    )
    out = subprocess.check_output([sys.executable, "-c", code], text=True).strip()
    assert out == "OK"
