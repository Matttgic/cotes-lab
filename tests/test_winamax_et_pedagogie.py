from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from lab.config import STRATEGIES_META
from lab.modeles.dixon_coles import probas_derivees
from lab.pedagogie import FICHES_STRATEGIES, GUIDE_FRANCE_ANJ, enrichir_pari
from lab.site import construire_site
from lab.sources import resultats
from lab.sources.winamax import (
    calculer_repartition_winamax,
    decoder_bitmask_grille,
    normaliser_grille_winamax,
    parser_reponses_winamax,
)
from lab.strategies import mutualise_fdj, regles_speciales


def test_parser_winamax_1n2_et_garantie_ep():
    maintenant = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    ts_ok = int((maintenant + timedelta(hours=6)).timestamp())
    ts_loin = int((maintenant + timedelta(hours=72)).timestamp())

    doc = {
        "matches": {
            "101": {
                "matchId": 101,
                "competitor1Name": "Lens",
                "competitor2Name": "Marseille",
                "matchStart": ts_ok,
                "status": "PREMATCH",
                "mainBetId": 9001,
            },
            "102": {
                "matchId": 102,
                "competitor1Name": "Club A",
                "competitor2Name": "Club B",
                "matchStart": ts_ok,
                "status": "LIVE",
                "mainBetId": 9002,
            },
            "103": {
                "matchId": 103,
                "competitor1Name": "Club C",
                "competitor2Name": "Club D",
                "matchStart": ts_loin,
                "status": "PREMATCH",
                "mainBetId": 9003,
            },
        },
        "bets": {
            "9001": {
                "betId": 9001,
                "matchId": 101,
                "marketId": 1,
                "available": True,
                "betTypeIsLive": False,
                "eligibleGuarantee": "TWO_GOALS_AHEAD_GUARANTEE",
                "outcomes": [11, 12, 13],
            },
            "9002": {"betId": 9002, "matchId": 102, "marketId": 1, "available": True, "outcomes": [21, 22, 23]},
            "9003": {"betId": 9003, "matchId": 103, "marketId": 1, "available": True, "outcomes": [31, 32, 33]},
        },
        "outcomes": {
            "11": {"code": "1", "available": True},
            "12": {"code": "x", "available": True},
            "13": {"code": "2", "available": True},
        },
        "odds": {"11": 2.45, "12": 3.30, "13": 2.85},
    }

    matchs, lignes = parser_reponses_winamax(
        doc,
        sport="football",
        garantie_attendue="TWO_GOALS_AHEAD_GUARANTEE",
        horizon_heures=48.0,
        maintenant=maintenant,
    )
    assert len(matchs) == 1
    assert matchs[0]["ep_inclus"] is True
    assert len(lignes) == 3
    issues = {l["issue"]: l["cote"] for l in lignes}
    assert issues == {"DOM": 2.45, "NUL": 3.30, "EXT": 2.85}


def test_regles_speciales_ep2_strictement_winamax():
    der = probas_derivees(1.75, 1.15, -0.05)
    deb = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()
    pin_fb = [
        {"match_id": "pin|9", "sport": "football", "ligue": "Ligue 1", "domicile": "Nice", "exterieur": "Lille", "debut": deb,
         "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM", "proba_juste": der["dom"]},
        {"match_id": "pin|9", "sport": "football", "ligue": "Ligue 1", "domicile": "Nice", "exterieur": "Lille", "debut": deb,
         "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "NUL", "proba_juste": der["nul"]},
        {"match_id": "pin|9", "sport": "football", "ligue": "Ligue 1", "domicile": "Nice", "exterieur": "Lille", "debut": deb,
         "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "EXT", "proba_juste": der["ext"]},
        {"match_id": "pin|9", "sport": "football", "ligue": "Ligue 1", "domicile": "Nice", "exterieur": "Lille", "debut": deb,
         "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS", "proba_juste": der["over_25"]},
    ]
    pmu_only_fb = [
        {"match_id": "pmu|9", "sport": "football", "ligue": "Ligue 1", "domicile": "Nice", "exterieur": "Lille", "debut": deb,
         "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(1.03 / der["dom"], 2)},
    ]

    # Contexte sans Winamax : le 1N2 PMU standard ne doit JAMAIS déclencher EP+2
    res_sans_wina = regles_speciales.detecter({
        "pinnacle": {"prematch": pin_fb, "live": [], "props": []},
        "kambi_pmu": {"prematch": pmu_only_fb, "props": [], "sgps": [], "live_pauses": [], "outrights": []},
        "winamax": {"matchs": [], "lignes": []},
    })
    assert not any(p["marche"] == "EARLY_PAYOUT_2BUTS" for p in res_sans_wina)

    # Contexte avec Winamax 1N2 éligible EP+2 : doit détecter Winamax
    wina_fb = [
        {"match_id": "wina|9", "sport": "football", "ligue": "Ligue 1", "domicile": "Nice", "exterieur": "Lille", "debut": deb,
         "bookmaker": "Winamax", "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM",
         "cote": round(1.03 / der["dom"], 2), "ep_inclus": True},
        {"match_id": "wina|9", "sport": "football", "ligue": "Ligue 1", "domicile": "Nice", "exterieur": "Lille", "debut": deb,
         "bookmaker": "Winamax", "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "NUL",
         "cote": round(0.95 / der["nul"], 2), "ep_inclus": True},
        {"match_id": "wina|9", "sport": "football", "ligue": "Ligue 1", "domicile": "Nice", "exterieur": "Lille", "debut": deb,
         "bookmaker": "Winamax", "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "EXT",
         "cote": round(0.95 / der["ext"], 2), "ep_inclus": True},
    ]
    res_wina = regles_speciales.detecter({
        "pinnacle": {"prematch": pin_fb, "live": [], "props": []},
        "kambi_pmu": {"prematch": [], "props": [], "sgps": [], "live_pauses": [], "outrights": []},
        "winamax": {"matchs": [], "lignes": wina_fb},
    })
    ep_bets = [p for p in res_wina if p["marche"] == "EARLY_PAYOUT_2BUTS"]
    assert len(ep_bets) >= 1
    assert "Winamax" in ep_bets[0]["bookmaker"]
    assert ep_bets[0]["p_ep2"] > ep_bets[0]["p_win"]


def test_fdj_events_detail_et_pedagogie_et_site(tmp_path):
    deb = (datetime.now(timezone.utc) + timedelta(hours=8)).isoformat()
    pin_lines = []
    events = []
    for i in range(1, 8):
        dom, ext = f"TeamH{i}", f"TeamA{i}"
        p1, pn, p2 = (0.50, 0.25, 0.25) if i <= 3 else (0.30, 0.35, 0.35)
        for iss, pr in (("DOM", p1), ("NUL", pn), ("EXT", p2)):
            pin_lines.append({
                "match_id": f"pm{i}", "sport": "football", "domicile": dom, "exterieur": ext, "debut": deb,
                "marche": "RESULTAT_1N2", "periode": "MATCH", "issue": iss, "proba_juste": pr,
            })
        events.append({
            "event_id": i, "domicile": dom, "exterieur": ext, "debut": deb, "handicap": 0,
            "repartition_public": {"1": 0.72, "N": 0.16, "2": 0.12} if i > 3 else {"1": 0.45, "N": 0.28, "2": 0.27},
        })

    res_fdj = mutualise_fdj.detecter({
        "pinnacle": {"prematch": pin_lines},
        "fdj": {"ouvertes": [{"grid_number": 999, "produit": "Loto Foot 7", "sport": "football",
                              "fin_validation": deb, "pactole_eur": 100000.0, "events": events}]},
    })
    assert len(res_fdj) >= 1
    assert len(res_fdj[0]["events_detail"]) == 7
    assert res_fdj[0]["events_detail"][0]["domicile"] == "TeamH1"
    assert res_fdj[0]["events_detail"][0]["choix"] in ("1", "N", "2")
    assert res_fdj[0]["events_detail"][0]["ratio_choix"] > 0

    assert set(FICHES_STRATEGIES.keys()) == set(STRATEGIES_META.keys())
    assert len(GUIDE_FRANCE_ANJ["matrice_bookmakers"]) >= 9
    enr = enrichir_pari(res_fdj[0])
    assert enr["explication_simple"]
    assert enr["comment_jouer"]

    donnees = tmp_path / "donnees"
    sortie = tmp_path / "site"
    donnees.mkdir()
    (donnees / "paris_papier.json").write_text(json.dumps(res_fdj[:1]), encoding="utf-8")
    (donnees / "opportunites_actuelles.json").write_text(json.dumps(res_fdj[:1]), encoding="utf-8")
    (donnees / "grilles_fdj.json").write_text(json.dumps([{"grid_number": 999, "produit": "Loto Foot 7", "events": events}]), encoding="utf-8")
    (donnees / "grilles_winamax.json").write_text("[]", encoding="utf-8")
    construire_site(donnees, sortie)
    html = (sortie / "index.html").read_text(encoding="utf-8")
    assert "COTES·LAB" in html
    assert "Winamax" in html
    assert "Unibet" in html


def test_decoder_bitmask_winamax_reel():
    # Véritable strPoolResult relevé sur Grille 7 n°4286 : [1, N, 1, 1, 1, N, N]
    res = decoder_bitmask_grille("010010100100100010100", 7)
    assert [r[0] for r in res] == ["1", "N", "1", "1", "1", "N", "N"]
    assert decoder_bitmask_grille("0", 7) == []
    multi = decoder_bitmask_grille("111110100", 3)
    assert multi == [["1"], ["1", "N"], ["1", "N", "2"]]


def test_grilles_winamax_collecte_detection_et_reglement():
    deb_dt = datetime.now(timezone.utc) + timedelta(hours=10)
    deb_ts = int(deb_dt.timestamp())
    deb_iso = deb_dt.isoformat()

    clubs = [
        ("Arsenal", "Chelsea"), ("Lyon", "Brest"), ("Inter", "Roma"), ("Ajax", "PSV"),
        ("Porto", "Braga"), ("Lille", "Rennes"), ("Milan", "Napoli"), ("Bordeaux", "Metz"),
        ("Valence", "Betis"), ("Seville", "Getafe"), ("Celtic", "Rangers"), ("Leipzig", "Bochum"),
    ]
    mids = [1000 + i for i in range(12)]
    matches_map = {}
    pin_lines = []
    for i, mid in enumerate(mids):
        dom, ext = clubs[i]
        matches_map[str(mid)] = {
            "matchId": mid,
            "status": "PREMATCH",
            "matchStart": deb_ts,
            "competitor1Name": dom,
            "competitor2Name": ext,
            "odds1": 1.85,
            "oddsX": 3.5,
            "odds2": 3.6,
        }
        p1, pn, p2 = (0.35, 0.35, 0.30) if i >= 7 else (0.52, 0.26, 0.22)
        for iss, pr in (("DOM", p1), ("NUL", pn), ("EXT", p2)):
            pin_lines.append({
                "match_id": f"pinw{i}", "sport": "football", "domicile": dom, "exterieur": ext, "debut": deb_iso,
                "marche": "RESULTAT_1N2", "periode": "MATCH", "issue": iss, "proba_juste": pr,
            })

    # 20 grilles publiques unanimes sur '1' pour créer un gros biais sur les matchs 8..12
    sel_tous_1 = "100" * 12
    pub_grids = {
        f"G{k}": {"strGridSelection": sel_tous_1, "allBetAmount": 5}
        for k in range(20)
    }
    pool_open = {
        "poolId": 12000417,
        "poolStatus": "OPEN",
        "poolTitle": "Grille 12 n°417",
        "nbMatches": 12,
        "poolEnd": deb_ts,
        "guaranteedAmount": 10000,
        "netStakes": 4800.0,
        "addedAmount": 3942.3,
        "matches": mids,
        "nbPublicGrids": 20,
    }
    norm = normaliser_grille_winamax(pool_open, matches_map, public_grids=pub_grids)
    assert norm is not None
    assert norm["operateur"] == "Winamax"
    assert norm["nb_grilles_pub"] == 20
    assert norm["report_eur"] == 3942.3
    assert "20 grilles collectives" in norm["source_tendance"]

    opps = mutualise_fdj.detecter({
        "pinnacle": {"prematch": pin_lines},
        "winamax": {"grilles_ouvertes": [norm]},
    })
    assert len(opps) >= 1
    opp = opps[0]
    assert opp["type_pari"] == "grille_winamax"
    assert opp["bookmaker"] == "Winamax Grilles"
    assert opp["pool_id"] == 12000417
    assert len(opp["events_detail"]) == 12

    enr = enrichir_pari(opp)
    assert "Winamax" in enr["comment_jouer"]

    # Règlement exact via strPoolResult correspondant exactement à opp["pronos"]
    bits_gagnants = "".join(
        {"1": "100", "N": "010", "2": "001"}[ch]
        for ch in reversed(opp["pronos"])
    )
    pool_closed = {
        **pool_open,
        "poolStatus": "CLOSED",
        "strPoolResult": bits_gagnants,
        "payout": [{"nbCorrectResults": 12, "winningGrids": 1, "winningsPerGrid": 1250.50}],
    }
    norm_closed = normaliser_grille_winamax(pool_closed, matches_map)
    regles, nb = resultats.regler_paris([opp], winamax_terminees=[norm_closed])
    assert nb == 1
    assert regles[0]["statut"] == "gagne"
    assert regles[0]["bonnes_reponses"] == 12
    assert regles[0]["profit"] == 1249.50

