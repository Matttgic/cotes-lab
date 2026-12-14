"""Tests dédiés aux améliorations majeures des 9 stratégies actives."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from lab.modeles.props_dist import DISPERSION_PAR_STAT
from lab.sources import pinnacle, pmu_turf
from lab.strategies import (
    STRATEGIES,
    combo_freebets_outrights,
    mutualise_fdj,
    mutualise_pmu_place,
    mutualise_pmu_turf,
    props_us,
    regles_speciales,
    steam_tardif,
)


def _iso_offset(heures: float = 0.0, minutes: float = 0.0) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=heures, minutes=minutes)).isoformat(timespec="seconds")


def test_roster_9_strategies_remplacees():
    from lab.config import STRATEGIES_META
    from lab.strategies import STRATEGIES_TOUTES

    ids_actifs = [m.ID for m in STRATEGIES]
    ids_tous = [m.ID for m in STRATEGIES_TOUTES]
    assert len(ids_tous) == 14
    assert set(ids_tous) == set(STRATEGIES_META.keys())
    assert len(ids_actifs) == 10
    assert set(ids_actifs) == {sid for sid, m in STRATEGIES_META.items() if m.active}

    archivees = {sid for sid, m in STRATEGIES_META.items() if not m.active}
    assert archivees == {"mutualise_fdj", "mutualise_pmu_turf", "mutualise_pmu_place", "live_pauses"}
    for sid in archivees:
        assert STRATEGIES_META[sid].remplacee_par in ids_actifs
        assert sid not in ids_actifs
    # props_us V1 gagnante reste active en duel face à props_us_v2
    assert "props_us" in ids_actifs
    assert "props_us_v2" in ids_actifs
    assert "steam_tardif" in ids_actifs
    assert "sgp_correlation" not in ids_tous
    assert "news_shocks" not in ids_tous


def test_pinnacle_collecter_matchups_live(monkeypatch):
    monkeypatch.setattr(pinnacle, "_lire_cle", lambda _client: "test-key")
    monkeypatch.setattr(pinnacle, "SPORTS", {29: "football"})

    deb_futur = _iso_offset(heures=4)
    deb_live = _iso_offset(minutes=-35)

    class _FakeHttp:
        def get_json(self, url: str, headers=None, timeout=10.0):
            if url.endswith("/sports/29/matchups?withSpecials=true"):
                return 200, [
                    {
                        "id": 1001,
                        "type": "matchup",
                        "isLive": False,
                        "status": "open",
                        "league": {"name": "Ligue 1"},
                        "participants": [{"name": "PSG", "alignment": "home"}, {"name": "Nice", "alignment": "away"}],
                        "startTime": deb_futur,
                    }
                ], {}, None
            if url.endswith("/sports/29/markets/straight?primaryOnly=false&withSpecials=true"):
                return 200, [
                    {
                        "type": "moneyline",
                        "matchupId": 1001,
                        "period": 0,
                        "status": "open",
                        "prices": [
                            {"designation": "home", "price": -150},
                            {"designation": "draw", "price": 320},
                            {"designation": "away", "price": 450},
                        ],
                    }
                ], {}, None
            if url.endswith("/sports/29/matchups/live"):
                return 200, [
                    {
                        "id": 9002,
                        "type": "matchup",
                        "parentId": 9001,
                        "units": "Regular",
                        "isLive": True,
                        "status": "started",
                        "league": {"name": "Ligue 1"},
                        "participants": [{"name": "Lyon", "alignment": "home"}, {"name": "Marseille", "alignment": "away"}],
                        "startTime": deb_live,
                        "parent": {
                            "id": 9001,
                            "participants": [{"name": "Lyon", "alignment": "home"}, {"name": "Marseille", "alignment": "away"}],
                            "startTime": deb_live,
                            "league": None,
                        },
                    }
                ], {}, None
            if url.endswith("/sports/29/markets/live/straight"):
                return 200, [
                    {
                        "type": "moneyline",
                        "matchupId": 9002,
                        "period": 0,
                        "status": "open",
                        "prices": [
                            {"designation": "home", "price": 120},
                            {"designation": "draw", "price": 230},
                            {"designation": "away", "price": 220},
                        ],
                    }
                ], {}, None
            return 404, None, {}, "not mocked"

    res = pinnacle.collecter(http=_FakeHttp(), inclure_live=True)
    assert len(res["prematch"]) == 3
    assert len(res["live"]) == 3
    assert all(l["match_id"] == "pinnacle|9001" for l in res["live"])
    assert all(l["ligue"] == "Ligue 1" for l in res["live"])


def test_betfair_parser_win_et_place():
    doc = {
        "eventTypes": [{
            "eventNodes": [{
                "eventId": "ev-turf-1",
                "event": {"venue": "Vincennes", "countryCode": "FR", "openDate": "2026-12-06T16:00:00Z"},
                "marketNodes": [
                    {
                        "marketId": "1.100",
                        "state": {"status": "OPEN", "inplay": False, "numberOfWinners": 1, "totalMatched": 1500.0},
                        "description": {"marketName": "Winner", "marketType": "WIN", "marketTime": "2026-12-06T16:00:00Z"},
                        "runners": [
                            {"selectionId": 1, "description": {"runnerName": "Alpha Du Pont"}, "state": {"status": "ACTIVE"},
                             "exchange": {"availableToBack": [{"price": 2.4}], "availableToLay": [{"price": 2.44}]}},
                            {"selectionId": 2, "description": {"runnerName": "Bravo Star"}, "state": {"status": "ACTIVE"},
                             "exchange": {"availableToBack": [{"price": 3.8}], "availableToLay": [{"price": 3.9}]}},
                            {"selectionId": 3, "description": {"runnerName": "Charlie Flash"}, "state": {"status": "ACTIVE"},
                             "exchange": {"availableToBack": [{"price": 3.0}], "availableToLay": [{"price": 3.1}]}},
                        ],
                    },
                    {
                        "marketId": "1.101",
                        "state": {"status": "OPEN", "inplay": False, "numberOfWinners": 3, "totalMatched": 420.0},
                        "description": {"marketName": "To Be Placed", "marketType": "PLACE", "marketTime": "2026-12-06T16:00:00Z"},
                        "runners": [
                            {"selectionId": 1, "description": {"runnerName": "Alpha Du Pont"}, "state": {"status": "ACTIVE"},
                             "exchange": {"availableToBack": [{"price": 1.32}], "availableToLay": [{"price": 1.36}]}},
                            {"selectionId": 2, "description": {"runnerName": "Bravo Star"}, "state": {"status": "ACTIVE"},
                             "exchange": {"availableToBack": [{"price": 1.48}], "availableToLay": [{"price": 1.52}]}},
                            {"selectionId": 3, "description": {"runnerName": "Charlie Flash"}, "state": {"status": "ACTIVE"},
                             "exchange": {"availableToBack": [{"price": 1.38}], "availableToLay": [{"price": 1.42}]}},
                            {"selectionId": 4, "description": {"runnerName": "Delta Fox"}, "state": {"status": "ACTIVE"},
                             "exchange": {"availableToBack": [{"price": 1.78}], "availableToLay": [{"price": 1.82}]}},
                        ],
                    },
                ],
            }]
        }]
    }
    mkts = pmu_turf.parser_bymarket_betfair_turf(doc)
    by_type = {m["market_type"]: m for m in mkts}
    assert set(by_type) == {"WIN", "PLACE"}
    assert abs(sum(r["proba_juste"] for r in by_type["WIN"]["runners"]) - 1.0) < 0.02
    assert abs(sum(r["proba_juste"] for r in by_type["PLACE"]["runners"]) - 3.0) < 0.05


def _course_turf(reunion: int, mins: float, runners: list[tuple[int, str, float, float, bool]]):
    dep_iso = _iso_offset(minutes=mins)
    return {
        "date_pmu": "06122026",
        "reunion": reunion,
        "course": 3,
        "hippodrome": "VINCENNES",
        "pays": "FRA",
        "libelle": f"PRIX TEST R{reunion}",
        "depart": dep_iso,
        "minutes_avant_depart": mins,
        "partants": [
            {"num": num, "nom": nom, "cote_direct": c_dir, "cote_ref": c_ref, "grosse_prise": gp}
            for num, nom, c_dir, c_ref, gp in runners
        ],
    }


def test_mutualise_pmu_turf_filtres_liquides_et_betfair():
    runners_chute = [
        (1, "Cheval Un", 4.5, 8.0, True),
        (2, "Cheval Deux", 3.4, 3.4, False),
        (3, "Cheval Trois", 5.0, 5.0, False),
        (4, "Cheval Quatre", 7.0, 7.0, False),
        (5, "Cheval Cinq", 9.0, 9.0, False),
    ]
    # R9 régionale -> chute ignorée ; R2 à T-25m -> ignorée ; R2 à cote 10.0 -> ignorée ; R2 à T-10m cote 4.5 -> prise
    c_r9 = _course_turf(9, 10.0, runners_chute)
    c_r2_loin = _course_turf(2, 25.0, runners_chute)
    c_r2_grosse_cote = _course_turf(2, 10.0, [(1, "Longshot", 10.0, 15.0, True)] + runners_chute[1:])
    c_r2_ok = _course_turf(2, 10.0, runners_chute)

    assert mutualise_pmu_turf.detecter({"pmu_turf": {"courses": [c_r9, c_r2_loin, c_r2_grosse_cote], "betfair_turf": []}}) == []

    ok_res = mutualise_pmu_turf.detecter({"pmu_turf": {"courses": [c_r2_ok], "betfair_turf": []}})
    assert len(ok_res) == 1
    assert ok_res[0]["sous_signal"] == "chute_pmu"

    # R9 acceptée si appuyée par Betfair Exchange WIN (liq >= 250)
    runners_bf = [
        (1, "Cheval Un", 6.0, 5.5, False),
        (2, "Cheval Deux", 3.2, 3.2, False),
        (3, "Cheval Trois", 4.5, 4.5, False),
        (4, "Cheval Quatre", 6.5, 6.5, False),
        (5, "Cheval Cinq", 8.0, 8.0, False),
    ]
    c_r9_bf = _course_turf(9, 12.0, runners_bf)
    bf_mkt = {
        "market_type": "WIN",
        "venue": "Vincennes",
        "start_time": c_r9_bf["depart"],
        "total_matched": 620.0,
        "runners": [
            {"nom": "Cheval Un", "proba_juste": 0.23},
            {"nom": "Cheval Deux", "proba_juste": 0.30},
            {"nom": "Cheval Trois", "proba_juste": 0.22},
            {"nom": "Cheval Quatre", "proba_juste": 0.15},
            {"nom": "Cheval Cinq", "proba_juste": 0.10},
        ],
    }
    bf_res = mutualise_pmu_turf.detecter({"pmu_turf": {"courses": [c_r9_bf], "betfair_turf": [bf_mkt]}})
    assert len(bf_res) == 1
    assert bf_res[0]["sous_signal"] == "betfair_exchange"
    assert bf_res[0]["cheval_num"] == 1


def test_mutualise_pmu_place_trois_signaux():
    runners_8 = [
        (1, "Alpha", 4.2, 4.2, False),
        (2, "Bravo", 6.8, 6.8, False),
        (3, "Charlie", 5.5, 5.5, False),
        (4, "Delta", 7.0, 7.0, False),
        (5, "Echo", 9.0, 9.0, False),
        (6, "Foxtrot", 11.0, 11.0, False),
        (7, "Golf", 14.0, 14.0, False),
        (8, "Hotel", 16.0, 16.0, False),
    ]
    c8 = _course_turf(4, 18.0, runners_8)

    # Signal 1 : Betfair PLACE direct (liq >= 150, Top 3 payés)
    bf_place = {
        "market_type": "PLACE",
        "number_of_winners": 3,
        "venue": "Vincennes",
        "start_time": c8["depart"],
        "total_matched": 350.0,
        "runners": [
            {"nom": "Alpha", "proba_juste": 0.55},
            {"nom": "Bravo", "proba_juste": 0.62},  # forte surcote vs Harville PMU (~0.41 -> cote ~2.05)
            {"nom": "Charlie", "proba_juste": 0.48},
            {"nom": "Delta", "proba_juste": 0.40},
        ],
    }
    res1 = mutualise_pmu_place.detecter({"pmu_turf": {"courses": [c8], "betfair_turf": [bf_place]}})
    assert any(p["cheval_num"] == 2 and p["id"].endswith("|SP") and p["sous_signal"] == "betfair_exchange" for p in res1)

    # Signal 2 : Repli Betfair WIN -> Harville (sans marché PLACE)
    bf_win = {
        "market_type": "WIN",
        "venue": "Vincennes",
        "start_time": c8["depart"],
        "total_matched": 800.0,
        "runners": [
            {"nom": "Alpha", "proba_juste": 0.16},
            {"nom": "Bravo", "proba_juste": 0.25},  # bien plus fort que PMU (~0.12)
            {"nom": "Charlie", "proba_juste": 0.15},
            {"nom": "Delta", "proba_juste": 0.12},
            {"nom": "Echo", "proba_juste": 0.10},
        ],
    }
    res2 = mutualise_pmu_place.detecter({"pmu_turf": {"courses": [c8], "betfair_turf": [bf_win]}})
    assert any(p["cheval_num"] == 2 and p["marche"] == "SIMPLE_PLACE" and p["sous_signal"] == "betfair_exchange" for p in res2)

    # Signal 3 : Chute tardive R2 <= 15m (vs R9 refusée)
    runners_chute = [
        (1, "Alpha", 3.4, 3.4, False),
        (2, "Bravo", 5.8, 9.2, True),
        (3, "Charlie", 5.2, 5.2, False),
        (4, "Delta", 7.0, 7.0, False),
        (5, "Echo", 8.5, 8.5, False),
        (6, "Foxtrot", 10.5, 10.5, False),
        (7, "Golf", 13.0, 13.0, False),
        (8, "Hotel", 15.0, 15.0, False),
    ]
    c_r2 = _course_turf(2, 10.0, runners_chute)
    c_r9 = _course_turf(9, 10.0, runners_chute)
    assert mutualise_pmu_place.detecter({"pmu_turf": {"courses": [c_r9], "betfair_turf": []}}) == []
    res3 = mutualise_pmu_place.detecter({"pmu_turf": {"courses": [c_r2], "betfair_turf": []}})
    assert any(p["cheval_num"] == 2 and p["sous_signal"] == "chute_pmu" for p in res3)


def test_regles_speciales_sans_super_sub_et_seuil_ep2():
    deb = _iso_offset(heures=5)
    base_fr = {"sport": "football", "ligue": "Ligue 1", "domicile": "Nice", "exterieur": "Lens", "debut": deb, "periode": "MATCH"}
    pin_lines = [
        {"match_id": "pin1", **base_fr, "marche": "RESULTAT_1N2", "issue": "DOM", "proba_juste": 0.45},
        {"match_id": "pin1", **base_fr, "marche": "RESULTAT_1N2", "issue": "NUL", "proba_juste": 0.26},
        {"match_id": "pin1", **base_fr, "marche": "RESULTAT_1N2", "issue": "EXT", "proba_juste": 0.29},
        {"match_id": "pin1", **base_fr, "marche": "TOTAL", "ligne": 2.5, "issue": "PLUS", "proba_juste": 0.62},
    ]
    # Uniquement un prop Super Sub buteur sans EP+2 ni abandon -> doit retourner []
    ctx_ss = {
        "pinnacle": {"prematch": pin_lines},
        "kambi_pmu": {
            "prematch": [{"match_id": "pmu1", **base_fr, "bookmaker": "PMU", "marche": "RESULTAT_1N2", "issue": "DOM", "cote": 2.05}],
            "props": [{"match_id": "pmu1", **base_fr, "bookmaker": "PMU", "marche": "JOUEUR:But", "joueur": "Terem Moffi", "cote": 2.65}],
        },
        "winamax": {
            "lignes": [],
            "props": [{"match_id": "wina1", **base_fr, "bookmaker": "Winamax", "marche": "JOUEUR:But", "joueur": "Terem Moffi", "cote": 2.85}],
        },
    }
    assert regles_speciales.detecter(ctx_ss) == []

    # Early Payout +2 avec EV ~ +2.6% (dans la nouvelle bande [2.0%, ...]) doit passer
    # p_dom ~0.45 + bonus_ep ~0.018 => p_ep2 ~0.468. Cote 2.20 => EV ~ 2.20 * 0.468 - 1 = +3.0%
    ctx_ep = {
        "pinnacle": {"prematch": pin_lines},
        "winamax": {
            "lignes": [{
                "match_id": "wina1", **base_fr, "bookmaker": "Winamax",
                "marche": "RESULTAT_1N2", "issue": "DOM", "cote": 2.20, "ep_inclus": True,
            }],
        },
    }
    res_ep = regles_speciales.detecter(ctx_ep)
    assert len(res_ep) == 1
    assert res_ep[0]["marche"] == "EARLY_PAYOUT_2BUTS"
    assert res_ep[0]["ev"] >= 0.02


def test_props_us_dispersion_dedup_et_choc_nba():
    assert DISPERSION_PAR_STAT["Points"] == 1.75
    assert DISPERSION_PAR_STAT["Rebounds"] == 1.40
    assert DISPERSION_PAR_STAT["Assists"] == 1.35
    assert DISPERSION_PAR_STAT["ThreePoints"] == 1.20

    deb = _iso_offset(heures=4)
    common = {"sport": "basket", "ligue": "NBA", "domicile": "LA Lakers", "exterieur": "Boston Celtics", "debut": deb}

    # 1) Interpolation > 2.0 unités (ligne 5.5 US vs 8.5 FR = écart 3.0) rejetée
    ctx_trop_loin = {
        "fanduel_dk": {
            "us_refs": [{"source": "fanduel", **common, "joueur": "LeBron James", "marche": "JOUEUR:Rebounds", "ligne": 5.5, "issue": "PLUS", "proba_juste": 0.56}],
            "fr_cotes_value": [{"bookmaker": "Winamax", **common, "joueur": "LeBron James", "marche": "JOUEUR:Rebounds", "ligne": 8.5, "issue": "MOINS", "cote": 1.65}],
        },
    }
    assert props_us.detecter(ctx_trop_loin) == []

    # 2) Intra-cycle dedup (8.5 MOINS et 7.5 MOINS sur le même joueur/stat -> 1 seul pari) + tag [Choc NBA]
    ctx_multi = {
        "news": {"nba_injuries": [{"equipe": "Los Angeles Lakers", "joueur": "Anthony Davis", "statut": "Out"}]},
        "fanduel_dk": {
            "us_refs": [
                {"source": "fanduel", **common, "joueur": "LeBron James", "marche": "JOUEUR:Rebounds", "ligne": 8.5, "issue": "MOINS", "proba_juste": 0.55},
                {"source": "fanduel", **common, "joueur": "LeBron James", "marche": "JOUEUR:Rebounds", "ligne": 8.5, "issue": "PLUS", "proba_juste": 0.45},
                {"source": "fanduel", **common, "joueur": "LeBron James", "marche": "JOUEUR:Points", "ligne": 25.5, "issue": "PLUS", "proba_juste": 0.54},
            ],
            "fr_cotes_value": [
                {"bookmaker": "Winamax", **common, "joueur": "LeBron James", "marche": "JOUEUR:Rebounds", "ligne": 8.5, "issue": "MOINS", "cote": 2.02},
                {"bookmaker": "Betclic", **common, "joueur": "LeBron James", "marche": "JOUEUR:Rebounds", "ligne": 9.5, "issue": "MOINS", "cote": 1.62},
                {"bookmaker": "Winamax", **common, "joueur": "LeBron James", "marche": "JOUEUR:Points", "ligne": 25.5, "issue": "PLUS", "cote": 2.08},
            ],
        },
    }
    res_multi = props_us.detecter(ctx_multi)
    reb = [p for p in res_multi if p["marche"] == "JOUEUR:Rebounds"]
    pts = [p for p in res_multi if p["marche"] == "JOUEUR:Points"]
    assert len(reb) == 1
    assert len(pts) == 1
    assert "[Choc NBA]" in pts[0]["selection"]

    # 3) Inter-cycle dedup : si un pari Rebounds est déjà en_cours sur ce joueur/match, aucun autre palier n'est émis
    ctx_inter = {**ctx_multi, "paris_existants": [reb[0]]}
    res_inter = props_us.detecter(ctx_inter)
    assert [p for p in res_inter if p["marche"] == "JOUEUR:Rebounds"] == []
    assert len([p for p in res_inter if p["marche"] == "JOUEUR:Points"]) == 1


def test_combo_dedup_et_fdj_filtrage():
    deb = _iso_offset(heures=8)
    clubs = [("Lyon", "Brest"), ("Lens", "Rennes"), ("Lille", "Nice"), ("Nantes", "Metz"), ("Monaco", "Toulouse")]
    pin_lines = []
    wina_lines = []
    for i, (d, e) in enumerate(clubs):
        pin_lines.extend([
            {"match_id": f"pin|{i}", "sport": "football", "ligue": "Ligue 1", "domicile": d, "exterieur": e, "debut": deb, "periode": "MATCH", "marche": "RESULTAT_1N2", "issue": "DOM", "proba_juste": 0.72},
            {"match_id": f"pin|{i}", "sport": "football", "ligue": "Ligue 1", "domicile": d, "exterieur": e, "debut": deb, "periode": "MATCH", "marche": "RESULTAT_1N2", "issue": "NUL", "proba_juste": 0.18},
            {"match_id": f"pin|{i}", "sport": "football", "ligue": "Ligue 1", "domicile": d, "exterieur": e, "debut": deb, "periode": "MATCH", "marche": "RESULTAT_1N2", "issue": "EXT", "proba_juste": 0.10},
        ])
        wina_lines.append({"match_id": f"wina|{i}", "sport": "football", "ligue": "Ligue 1", "domicile": d, "exterieur": e, "debut": deb, "bookmaker": "Winamax", "periode": "MATCH", "marche": "RESULTAT_1N2", "issue": "DOM", "cote": 1.40})

    ctx_c = {"pinnacle": {"prematch": pin_lines}, "winamax": {"lignes": wina_lines}}
    res_c1 = combo_freebets_outrights.detecter(ctx_c)
    combos_1 = [p for p in res_c1 if p["marche"] == "COMBO_BOOSTER"]
    assert len(combos_1) >= 1

    # Si 2 des matchs sont déjà pris dans un COMBO_BOOSTER en cours, seuls 3 restent dispos (< 4) -> aucun doublon émis
    deja_pris = {"id": "cb_ex", "strategie": "combo_freebets_outrights", "statut": "en_cours", "marche": "COMBO_BOOSTER",
                 "legs": [{"pin_match_id": "pin|0"}, {"pin_match_id": "pin|1"}]}
    res_c2 = combo_freebets_outrights.detecter({**ctx_c, "paris_existants": [deja_pris]})
    assert [p for p in res_c2 if p["marche"] == "COMBO_BOOSTER"] == []

    # FDJ + Winamax grilles : une grille Winamax minuscule (garanti 200, report 0, overlay 0.5) doit être filtrée
    res_fdj = mutualise_fdj.detecter({
        "pinnacle": {"prematch": pin_lines},
        "winamax": {
            "grilles_ouvertes": [{
                "grid_number": 9999,
                "pool_id": 9999,
                "produit": "Grille 7",
                "nb_events": 5,
                "fin_validation": deb,
                "guaranteed": 200.0,
                "report": 0.0,
                "overlay_ratio": 0.5,
                "nb_grilles_pub": 5,
                "events": [
                    {
                        "domicile": d,
                        "exterieur": e,
                        "debut": deb,
                        "repartition_public": {"1": 0.85, "N": 0.08, "2": 0.07} if idx == 0 else {"1": 0.55, "N": 0.25, "2": 0.20},
                    }
                    for idx, (d, e) in enumerate(clubs)
                ],
            }],
        },
    })
    assert res_fdj == []


def test_steam_tardif_deux_cycles(tmp_path):
    t0 = datetime.now(timezone.utc).replace(microsecond=0)
    t1 = t0 + timedelta(minutes=25)
    deb_dt = t0 + timedelta(minutes=65)
    deb_iso = deb_dt.isoformat()

    common = {"sport": "football", "ligue": "Ligue 1", "domicile": "Monaco", "exterieur": "Lille", "debut": deb_iso, "periode": "MATCH"}
    ctx_1 = {
        "donnees_dir": str(tmp_path),
        "maintenant": t0.isoformat(),
        "pinnacle": {"prematch": [
            {"match_id": "pin|st1", **common, "marche": "RESULTAT_1N2", "issue": "DOM", "cote": 2.50, "proba_juste": 0.40},
        ]},
        "kambi_pmu": {"prematch": [
            {"match_id": "pmu|st1", **common, "bookmaker": "PMU", "marche": "RESULTAT_1N2", "issue": "DOM", "cote": 2.28},
        ]},
        "winamax": {"lignes": [
            {"match_id": "wina|st1", **common, "bookmaker": "Winamax", "marche": "RESULTAT_1N2", "issue": "DOM", "cote": 2.38},
        ]},
    }
    assert steam_tardif.detecter(ctx_1) == []
    assert (tmp_path / "pinnacle_histo.json").exists()

    # Cycle 2 (+25 min) : Pinnacle chute de 2.50 (40%) à 2.10 (47.6%), FR est resté en retard -> Winamax 2.38 > PMU 2.28
    ctx_2 = {
        "donnees_dir": str(tmp_path),
        "maintenant": t1.isoformat(),
        "pinnacle": {"prematch": [
            {"match_id": "pin|st1", **common, "marche": "RESULTAT_1N2", "issue": "DOM", "cote": 2.10, "proba_juste": 0.476},
        ]},
        "kambi_pmu": ctx_1["kambi_pmu"],
        "winamax": ctx_1["winamax"],
    }
    res_2 = steam_tardif.detecter(ctx_2, bankroll=1000.0)
    assert len(res_2) == 1
    p = res_2[0]
    assert p["strategie"] == "steam_tardif"
    assert p["bookmaker"] == "Winamax"
    assert p["cote"] == 2.38
    assert p["steam_ratio"] >= 1.07
    assert len(p["comparaison_books"]) == 2
