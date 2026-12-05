from __future__ import annotations

from datetime import datetime, timedelta, timezone

from lab.modeles.dixon_coles import probas_derivees
from lab.strategies import (
    combo_freebets_outrights,
    derives_modeles,
    live_pauses,
    mutualise_fdj,
    mutualise_pmu_turf,
    news_shocks,
    props_us,
    regles_speciales,
    sgp_correlation,
)


def _futur(h: int = 4) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=h)).isoformat()


def _ctx_base() -> dict:
    der = probas_derivees(1.85, 1.05, -0.05)
    deb = _futur(4)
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
    pmu_fb = [
        {"match_id": "pmu|1", "sport": "football", "ligue": "Ligue 1", "domicile": "Paris SG", "exterieur": "Olympique Lyonnais", "debut": deb,
         "marche": "WIN_TO_NIL", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(1.22 / der["win_to_nil_dom"], 2), "critere": "PSG gagne sans concéder"},
        {"match_id": "pmu|1", "sport": "football", "ligue": "Ligue 1", "domicile": "Paris SG", "exterieur": "Olympique Lyonnais", "debut": deb,
         "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(1.03 / der["dom"], 2)},
        {"match_id": "pmu|1", "sport": "football", "ligue": "Ligue 1", "domicile": "Paris SG", "exterieur": "Olympique Lyonnais", "debut": deb,
         "marche": "BOTH_TEAMS_TO_SCORE", "periode": "MATCH", "ligne": None, "issue": "YES", "cote": round(0.95 / der["btts_yes"], 2)},
        {"match_id": "pmu|1", "sport": "football", "ligue": "Ligue 1", "domicile": "Paris SG", "exterieur": "Olympique Lyonnais", "debut": deb,
         "marche": "CORRECT_SCORE", "periode": "MATCH", "ligne": None, "issue": "2-1", "cote": 12.0},
    ]
    sgps = [
        {"match_id": "pmu|1", "sport": "football", "ligue": "Ligue 1", "domicile": "Paris SG", "exterieur": "Olympique Lyonnais", "debut": deb,
         "marche": "SGP_RESULT_BTTS", "issue": "DOM", "cote": round(1.18 / der["dom_and_btts_yes"], 2), "critere": "PSG gagne et BTTS"},
    ]
    wina_fb = [
        {"match_id": "wina|1", "sport": "football", "ligue": "Ligue 1", "domicile": "Paris SG", "exterieur": "Olympique Lyonnais", "debut": deb,
         "bookmaker": "Winamax", "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": round(1.03 / der["dom"], 2), "ep_inclus": True},
        {"match_id": "wina|1", "sport": "football", "ligue": "Ligue 1", "domicile": "Paris SG", "exterieur": "Olympique Lyonnais", "debut": deb,
         "bookmaker": "Winamax", "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "NUL", "cote": round(0.95 / der["nul"], 2), "ep_inclus": True},
        {"match_id": "wina|1", "sport": "football", "ligue": "Ligue 1", "domicile": "Paris SG", "exterieur": "Olympique Lyonnais", "debut": deb,
         "bookmaker": "Winamax", "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "EXT", "cote": round(1.03 / der["ext"], 2), "ep_inclus": True},
    ]
    return {
        "pinnacle": {"prematch": pin_fb, "live": [], "props": []},
        "kambi_pmu": {"prematch": pmu_fb, "props": [], "sgps": sgps, "live_pauses": [], "outrights": []},
        "winamax": {"matchs": [], "lignes": wina_fb},
    }


def test_derives_regles_sgp_freebets():
    ctx = _ctx_base()
    assert len(derives_modeles.detecter(ctx)) >= 1
    assert len(regles_speciales.detecter(ctx)) >= 1
    assert len(sgp_correlation.detecter(ctx)) >= 1
    assert len(combo_freebets_outrights.detecter(ctx)) >= 1


def test_props_us_interpolation():
    deb = _futur(5)
    ctx = {
        "pinnacle": {"props": []},
        "fanduel_dk": {
            "us_refs": [{
                "source": "fanduel", "sport": "basket", "domicile": "Boston Celtics", "exterieur": "Miami Heat",
                "debut": deb, "marche": "JOUEUR:Points", "joueur": "Jayson Tatum", "cle_joueur": "tatum|j|",
                "ligne": 25.5, "issue": "PLUS", "proba_juste": 0.58,
            }],
            "fr_cotes_value": [],
        },
        "kambi_pmu": {
            "props": [{
                "bookmaker": "PMU", "sport": "basket", "domicile": "Boston Celtics", "exterieur": "Miami Heat",
                "debut": deb, "marche": "JOUEUR:Points", "joueur": "Jayson Tatum", "cle_joueur": "tatum|j|",
                "ligne": 26.5, "issue": "PLUS", "cote": 2.25,
            }],
        },
    }
    res = props_us.detecter(ctx)
    assert len(res) == 1
    assert "Interpolé" in res[0]["note"]


def test_live_pauses_et_turf_et_fdj():
    deb = _futur(1)
    ctx_live = {
        "kambi_pmu": {"live_pauses": [{
            "match_id": "pmu|L1", "sport": "football", "domicile": "Arsenal", "exterieur": "Chelsea",
            "debut": deb, "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS",
            "cote": 2.15, "pause_statut": "Mi-temps", "score_live": "0-0",
        }]},
        "pinnacle": {"live": [{
            "match_id": "pin|L1", "sport": "football", "domicile": "Arsenal", "exterieur": "Chelsea",
            "debut": deb, "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS",
            "proba_juste": 0.54,
        }]},
    }
    assert len(live_pauses.detecter(ctx_live)) == 1

    ctx_turf = {
        "pmu_turf": {
            "courses": [{
                "date_pmu": "05122026", "reunion": 1, "course": 2, "pays": "FRA",
                "hippodrome": "VINCENNES", "libelle": "PRIX TEST", "depart": deb,
                "minutes_avant_depart": 12.0, "nb_partants": 8,
                "partants": [
                    {"num": 1, "nom": "CHEVAL A", "cote_direct": 4.0, "cote_ref": 6.5, "grosse_prise": True},
                    {"num": 2, "nom": "CHEVAL B", "cote_direct": 3.2, "cote_ref": 3.1, "grosse_prise": False},
                    {"num": 3, "nom": "CHEVAL C", "cote_direct": 5.5, "cote_ref": 5.4, "grosse_prise": False},
                    {"num": 4, "nom": "CHEVAL D", "cote_direct": 8.0, "cote_ref": 7.8, "grosse_prise": False},
                    {"num": 5, "nom": "CHEVAL E", "cote_direct": 12.0, "cote_ref": 11.5, "grosse_prise": False},
                ],
            }],
            "betfair_turf": [],
        }
    }
    assert len(mutualise_pmu_turf.detecter(ctx_turf)) >= 1


def test_news_shocks_transition(tmp_path):
    deb = _futur(3)
    etat_path = tmp_path / "news_etat.json"
    etat_path.write_text('{"nba": {"Boston Celtics|Jaylen Brown": "Questionable"}, "nhl": {}}', encoding="utf-8")
    ctx = {
        "donnees_dir": str(tmp_path),
        "news": {
            "nba_injuries": [{"equipe": "Boston Celtics", "joueur": "Jaylen Brown", "statut": "Out"}],
            "nhl_goalies": [],
        },
        "fanduel_dk": {
            "us_refs": [{
                "source": "fanduel", "sport": "basket", "domicile": "Boston Celtics", "exterieur": "New York Knicks",
                "debut": deb, "marche": "JOUEUR:Points", "joueur": "Jayson Tatum", "cle_joueur": "tatum|j|",
                "ligne": 27.5, "issue": "PLUS", "proba_juste": 0.56,
            }],
            "fr_cotes_value": [],
        },
        "kambi_pmu": {
            "props": [{
                "bookmaker": "PMU", "sport": "basket", "domicile": "Boston Celtics", "exterieur": "New York Knicks",
                "debut": deb, "marche": "JOUEUR:Points", "joueur": "Jayson Tatum", "cle_joueur": "tatum|j|",
                "ligne": 27.5, "issue": "PLUS", "cote": 1.92,
            }],
            "prematch": [],
        },
        "pinnacle": {"prematch": []},
    }
    res = news_shocks.detecter(ctx)
    assert len(res) == 1
    assert "CHOC FRAIS" in res[0]["selection"]


def test_non_regression_cska_et_fdj_et_outrights():
    from lab.correspondance import memes_matchs
    deb = _futur(4)
    # 1. Clubs distincts partageant un préfixe et une ville ne doivent pas être confondus
    ok, _inv = memes_matchs("CSKA 1948 Sofia", "Lokomotiv Sofia", deb, "CSKA Sofia", "FK Septemvri Sofia", deb)
    assert ok is False

    # 2. FDJ Loto Foot avec handicap=0 accepté et générant des grilles +EV
    deb2 = _futur(10)
    pin_lignes = []
    q_list = [
        ("Marseille", "Nice", (0.48, 0.24, 0.28), (0.55, 0.25, 0.20)),
        ("Troyes", "Lyon", (0.26, 0.25, 0.49), (0.12, 0.16, 0.72)),
        ("Juventus", "Udinese", (0.65, 0.21, 0.14), (0.90, 0.07, 0.03)),
        ("Milan", "Parme", (0.78, 0.14, 0.08), (0.88, 0.08, 0.04)),
        ("Lazio", "Atalanta", (0.45, 0.25, 0.30), (0.68, 0.20, 0.12)),
        ("Bilbao", "Real Madrid", (0.18, 0.20, 0.62), (0.10, 0.15, 0.75)),
        ("Tottenham", "Arsenal", (0.25, 0.26, 0.49), (0.18, 0.25, 0.57)),
    ]
    events = []
    for i, (d, e, p_t, q_t) in enumerate(q_list):
        events.append({
            "domicile": d, "exterieur": e, "handicap": 0, "debut": deb2,
            "repartition_public": {"1": q_t[0], "N": q_t[1], "2": q_t[2]},
        })
        for iss, prob in zip(("DOM", "NUL", "EXT"), p_t):
            pin_lignes.append({
                "match_id": f"pin|{i}", "sport": "football", "domicile": d, "exterieur": e,
                "debut": deb2, "marche": "RESULTAT_1N2", "periode": "MATCH", "issue": iss, "proba_juste": prob,
            })
    ctx_fdj = {
        "pinnacle": {"prematch": pin_lignes},
        "fdj": {"ouvertes": [{
            "grid_number": 151, "produit": "Loto Foot 7", "sport": "football",
            "fin_validation": deb2, "pactole_eur": 100000.0, "events": events,
        }]},
    }
    grilles = mutualise_fdj.detecter(ctx_fdj)
    assert len(grilles) >= 1

    # 3. Outrights NBA Championship ne doit croiser ni Playoffs ni Eastern Conf, mais oui Champion
    ctx_out = {
        "pinnacle": {"prematch": []},
        "kambi_pmu": {"prematch": [], "outrights": [{
            "sport": "basket", "competition": "NBA Championship 2026/2027",
            "critere": "Classement final", "selection": "Boston Celtics", "cote": 9.0,
        }]},
        "polymarket": {"outrights": [
            {"competition": "NBA: Team to Make Playoffs", "selection": "Boston Celtics", "proba_juste": 0.95, "liquidite": 20000, "fin": deb2},
            {"competition": "NBA: 2027 Eastern Conference Champion", "selection": "Boston Celtics", "proba_juste": 0.25, "liquidite": 50000, "fin": deb2},
            {"competition": "NBA: 2027 Champion", "selection": "Boston Celtics", "proba_juste": 0.14, "liquidite": 80000, "fin": deb2},
        ]},
    }
    out_res = combo_freebets_outrights.detecter(ctx_out)
    assert len(out_res) == 1
    assert abs(out_res[0]["proba_juste"] - 0.14) < 1e-6

