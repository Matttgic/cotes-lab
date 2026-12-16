"""Tests exhaustifs des correctifs de l'audit S1 et des 5 stratégies challengers V2."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from lab.correspondance import categorie_match, memes_matchs
from lab.pipeline import _maj_clotures
from lab.sources import pmu_turf, resultats, winamax
from lab.stats import calculer_bilans
from lab.stockage import compacter_paris_regles
from lab.strategies import (
    derives_modeles,
    live_pauses_v2,
    mutualise_fdj_v2,
    mutualise_pmu_place_v2,
    mutualise_pmu_turf_v2,
    props_us_v2,
    steam_tardif,
)
from lab.strategies._index import _match_pin_pour_fr, est_tennis_format_non_standard


def _iso_offset(heures: float = 0.0, minutes: float = 0.0) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=heures, minutes=minutes)).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 1. Correctifs de correspondance, Winamax WS, Fast4 tennis, Steam Tardif
# ---------------------------------------------------------------------------


def test_correspondance_rejette_u19_u20_feminin_dans_la_ligue():
    assert "u19" in categorie_match("Göztepe", "Konyaspor", "Turkey - U19 Super Lig")
    assert categorie_match("Göztepe", "Konyaspor", "Turkey - Super Lig") == ()
    assert "feminin" in categorie_match("Lyon", "PSG", "France - Division 1 Women")

    t0 = _iso_offset(heures=2)
    ok_senior_vs_u19, _ = memes_matchs(
        "Göztepe", "Konyaspor", t0,
        "Göztepe", "Konyaspor", t0,
        ligue_a="Süper Lig",
        ligue_b="Turkey - U19 Super Lig",
    )
    assert not ok_senior_vs_u19

    ok_u20_hockey, _ = memes_matchs(
        "K-Espoo", "Lukko", t0,
        "K-Espoo", "Lukko", t0,
        ligue_a="Liiga",
        ligue_b="Finland - U20 SM-sarja",
    )
    assert not ok_u20_hockey

    # Deux matchs U19 peuvent bien sûr s'apparier ensemble
    ok_u19_vs_u19, _ = memes_matchs(
        "Göztepe U19", "Konyaspor U19", t0,
        "Göztepe", "Konyaspor", t0,
        ligue_a="U19",
        ligue_b="Turkey - U19 Super Lig",
    )
    assert ok_u19_vs_u19


def test_match_pin_pour_fr_choisit_horaire_le_plus_proche_et_filtre_ligue():
    t_senior = _iso_offset(heures=4)
    t_u19 = _iso_offset(heures=3, minutes=30)
    fr_m = {
        "sport": "football",
        "ligue": "Süper Lig",
        "domicile": "Goztepe",
        "exterieur": "Konyaspor",
        "debut": t_senior,
    }
    pin_par_sport = {
        "football": [
            {
                "match_id": "pin_u19",
                "sport": "football",
                "ligue": "Turkey - U19 Super Lig",
                "domicile": "Goztepe",
                "exterieur": "Konyaspor",
                "debut": t_u19,
            },
            {
                "match_id": "pin_trop_loin",
                "sport": "football",
                "ligue": "Turkey - Super Lig",
                "domicile": "Goztepe",
                "exterieur": "Konyaspor",
                "debut": _iso_offset(heures=7),  # > 1,5h
            },
            {
                "match_id": "pin_decale_40m",
                "sport": "football",
                "ligue": "Turkey - Super Lig",
                "domicile": "Goztepe",
                "exterieur": "Konyaspor",
                "debut": _iso_offset(heures=4, minutes=40),
            },
            {
                "match_id": "pin_exact",
                "sport": "football",
                "ligue": "Turkey - Super Lig",
                "domicile": "Goztepe",
                "exterieur": "Konyaspor",
                "debut": t_senior,
            },
        ]
    }
    res = _match_pin_pour_fr(fr_m, pin_par_sport)
    assert res is not None
    pm, inv = res
    assert pm["match_id"] == "pin_exact"
    assert inv is False


def test_winamax_parser_detail_filtre_match_id_etranger():
    payload = {
        "bets": {
            "10": {
                "matchId": 9999,  # autre match reçu sur le même WebSocket (ex: Ironi Kiryat Shmona)
                "marketId": 29,
                "outcomes": [101, 102],
            },
            "20": {
                "matchId": 1234,
                "marketId": 29,
                "outcomes": [201, 202],
            },
        },
        "outcomes": {
            "101": {"code": "74", "label": "Oui"},
            "102": {"code": "76", "label": "Non"},
            "201": {"code": "74", "label": "Oui"},
            "202": {"code": "76", "label": "Non"},
        },
        "odds": {"101": 8.5, "102": 1.05, "201": 1.85, "202": 1.95},
    }
    meta = {
        "raw_match_id": "1234",
        "match_id": "wina:1234",
        "sport": "football",
        "ligue": "NB I",
        "domicile": "Gyor ETO",
        "exterieur": "Paks",
        "debut": _iso_offset(heures=2),
    }
    lignes, _sgps, _props = winamax.parser_detail_match_winamax(payload, meta)
    assert len(lignes) == 2
    assert {l["cote"] for l in lignes} == {1.85, 1.95}


def test_tennis_next_gen_fast4_exclu_de_derives_modeles():
    assert est_tennis_format_non_standard("ATP - Next Gen Finals")
    assert est_tennis_format_non_standard("Fast4 Tennis Exhibition")
    assert est_tennis_format_non_standard("UTR Pro Tennis Tour")
    assert not est_tennis_format_non_standard("ATP - Marseille")

    t0 = _iso_offset(heures=3)
    pin_lignes = [
        {
            "match_id": "pin_ng", "sport": "tennis", "ligue": "ATP - Next Gen Finals",
            "domicile": "Learner Tien", "exterieur": "Arthur Fils", "debut": t0,
            "marche": "VAINQUEUR", "periode": "MATCH", "ligne": None, "issue": "DOM",
            "cote": 2.10, "proba_juste": 0.48,
        },
        {
            "match_id": "pin_ng", "sport": "tennis", "ligue": "ATP - Next Gen Finals",
            "domicile": "Learner Tien", "exterieur": "Arthur Fils", "debut": t0,
            "marche": "TOTAL", "periode": "MATCH", "ligne": 23.5, "issue": "PLUS",
            "cote": 1.90, "proba_juste": 0.50,
        },
    ]
    fr_lignes = [
        {
            "match_id": "fr_ng", "sport": "tennis", "ligue": "Next Gen ATP Finals",
            "domicile": "Learner Tien", "exterieur": "Arthur Fils", "debut": t0,
            "bookmaker": "Winamax", "marche": "TOTAL_SETS", "periode": "MATCH",
            "ligne": 2.5, "issue": "PLUS", "cote": 2.50, "selection": "Plus de 2,5 sets",
        },
    ]
    ctx = {
        "pinnacle": {"prematch": pin_lignes},
        "winamax": {"lignes": fr_lignes},
    }
    assert derives_modeles.detecter(ctx) == []


def test_steam_tardif_seuil_assoupli_et_dedoublonnage_un_pari_par_match(tmp_path):
    t_debut = _iso_offset(heures=2)
    now_dt = datetime.now(timezone.utc)
    t_avant = now_dt - timedelta(minutes=25)

    # Cycle 1 : enregistre un snapshot initial à 2.25 (p=0.444) et un total à 2.15
    pin_c1 = [
        {
            "match_id": "pinnacle|777", "sport": "football", "ligue": "Ligue 1",
            "domicile": "Rennes", "exterieur": "Lens", "debut": t_debut,
            "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM",
            "cote": 2.25, "proba_juste": 1.0 / 2.25,
        },
        {
            "match_id": "pinnacle|777", "sport": "football", "ligue": "Ligue 1",
            "domicile": "Rennes", "exterieur": "Lens", "debut": t_debut,
            "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS",
            "cote": 2.15, "proba_juste": 1.0 / 2.15,
        },
    ]
    steam_tardif.detecter({
        "pinnacle": {"prematch": pin_c1},
        "winamax": {"lignes": []},
        "donnees_dir": tmp_path,
        "maintenant": t_avant.isoformat(),
    })

    # Cycle 2 : chute modérée (-7 % sur DOM : 2.25 -> 2.10, +3.2 pts proba) + chute sur TOTAL (2.15 -> 1.95)
    pin_c2 = [
        {
            "match_id": "pinnacle|777", "sport": "football", "ligue": "Ligue 1",
            "domicile": "Rennes", "exterieur": "Lens", "debut": t_debut,
            "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM",
            "cote": 2.10, "proba_juste": 1.0 / 2.10,
        },
        {
            "match_id": "pinnacle|777", "sport": "football", "ligue": "Ligue 1",
            "domicile": "Rennes", "exterieur": "Lens", "debut": t_debut,
            "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS",
            "cote": 1.95, "proba_juste": 1.0 / 1.95,
        },
    ]
    fr_c2 = [
        {
            "match_id": "wina|777", "sport": "football", "ligue": "Ligue 1",
            "domicile": "Rennes", "exterieur": "Lens", "debut": t_debut,
            "bookmaker": "Winamax", "marche": "RESULTAT_1N2", "periode": "MATCH",
            "ligne": None, "issue": "DOM", "cote": 2.25, "selection": "Rennes",
        },
        {
            "match_id": "wina|777", "sport": "football", "ligue": "Ligue 1",
            "domicile": "Rennes", "exterieur": "Lens", "debut": t_debut,
            "bookmaker": "Winamax", "marche": "TOTAL", "periode": "MATCH",
            "ligne": 2.5, "issue": "PLUS", "cote": 2.18, "selection": "Plus de 2.5",
        },
    ]
    opps = steam_tardif.detecter({
        "pinnacle": {"prematch": pin_c2},
        "winamax": {"lignes": fr_c2},
        "donnees_dir": tmp_path,
        "maintenant": now_dt.isoformat(),
    })
    # Maximum 1 pari par match (la meilleure EV retenue)
    assert len(opps) == 1
    assert opps[0]["marche"] == "TOTAL"

    # Inter-cycle : si un pari steam_tardif est déjà en cours sur ce match, ne rien replacer
    opps_bis = steam_tardif.detecter({
        "pinnacle": {"prematch": pin_c2},
        "winamax": {"lignes": fr_c2},
        "donnees_dir": tmp_path,
        "maintenant": (now_dt + timedelta(minutes=2)).isoformat(),
        "paris_existants": opps,
    })
    assert opps_bis == []


# ---------------------------------------------------------------------------
# 2. PMU Turf : cote_depart sur chevaux perdants + compaction + clôture props
# ---------------------------------------------------------------------------


def test_pmu_turf_cote_depart_enregistree_sur_perdant():
    class _FakeClient:
        def get_json(self, url: str, params=None, timeout: float = 10.0):
            if "participants" in url:
                return 200, {
                    "participants": [
                        {
                            "numPmu": 3,
                            "nom": "PERDANT RAPIDE",
                            "statut": "PARTANT",
                            "ordreArrivee": 5,
                            "dernierRapportDirect": {"rapport": 4.2},
                        },
                        {
                            "numPmu": 7,
                            "nom": "GAGNANT",
                            "statut": "PARTANT",
                            "ordreArrivee": 1,
                            "dernierRapportDirect": {"rapport": 3.1},
                        },
                    ]
                }, {}, None
            if "rapports-definitifs" in url:
                return 200, [
                    {
                        "typePari": "E_SIMPLE_GAGNANT",
                        "rapports": [{"combinaison": "7", "dividendePourUnEuro": 310}],
                    }
                ], {}, None
            return 404, None, {}, "not found"

    client = _FakeClient()
    parts = pmu_turf.lire_participants(client, "14122026", 1, 2)
    assert parts["3"]["cote_depart"] == 4.2

    pari = {
        "id": "t_sg_perdu",
        "strategie": "mutualise_pmu_turf",
        "type_pari": "pmu_turf",
        "marche": "SIMPLE_GAGNANT",
        "date_pmu": "14122026",
        "reunion": 1,
        "course": 2,
        "cheval_num": 3,
        "cote": 5.8,
        "mise": 10.0,
        "debut": _iso_offset(minutes=-20),
    }
    res = resultats._regler_turf(pari, resultats._Contexte(client, [], []))
    assert res is not None
    assert res["statut"] == "perdu"
    assert res["profit"] == -10.0
    assert res["maj"]["cote_cloture"] == 4.2


def test_compacter_paris_regles_supprime_events_detail_uniquement_sur_regles():
    paris = [
        {
            "id": "g_regle",
            "type_pari": "grille_fdj",
            "statut": "perdu",
            "events_detail": [{"num": 1, "domicile": "A"}],
        },
        {
            "id": "g_en_cours",
            "type_pari": "grille_winamax",
            "statut": "en_cours",
            "events_detail": [{"num": 1, "domicile": "B"}],
        },
    ]
    nb = compacter_paris_regles(paris)
    assert nb == 1
    assert "events_detail" not in paris[0]
    assert "events_detail" in paris[1]


def test_maj_clotures_capture_props_us():
    debut_proche = _iso_offset(minutes=15)
    paris = [
        {
            "id": "p_prop_1",
            "strategie": "props_us_v2",
            "type_pari": "simple",
            "sport": "basketball",
            "domicile": "Boston Celtics",
            "exterieur": "Miami Heat",
            "debut": debut_proche,
            "marche": "JOUEUR:Rebounds",
            "joueur": "Jayson Tatum",
            "ligne": 8.5,
            "issue": "PLUS",
            "cote": 2.05,
            "statut": "en_cours",
        }
    ]
    us_refs = [
        {
            "sport": "basketball",
            "domicile": "Boston Celtics",
            "exterieur": "Miami Heat",
            "debut": debut_proche,
            "marche": "JOUEUR:Rebounds",
            "joueur": "Jayson Tatum",
            "ligne": 8.5,
            "issue": "PLUS",
            "proba_juste": 0.55,
        }
    ]
    nb = _maj_clotures(paris, [], us_refs)
    assert nb == 1
    assert abs(paris[0]["cote_cloture"] - (1.0 / 0.55)) < 0.01


# ---------------------------------------------------------------------------
# 3. Les 5 stratégies challengers V2
# ---------------------------------------------------------------------------


def test_mutualise_fdj_v2_fenetre_plafond_et_hamming():
    now = datetime.now(timezone.utc)
    matchs_noms = [
        ("Lyon", "Nice"), ("Lille", "Nantes"), ("Lens", "Brest"), ("Rennes", "Metz"),
        ("Monaco", "Reims"), ("Toulouse", "Angers"), ("Auxerre", "Le Havre"),
    ]
    pin_prematch = []
    events = []
    for idx, (d, e) in enumerate(matchs_noms):
        deb = (now + timedelta(hours=3 + idx * 0.1)).isoformat(timespec="seconds")
        pin_prematch.extend([
            {"match_id": f"p{idx}", "sport": "football", "domicile": d, "exterieur": e, "debut": deb, "marche": "RESULTAT_1N2", "periode": "MATCH", "issue": "DOM", "proba_juste": 0.55},
            {"match_id": f"p{idx}", "sport": "football", "domicile": d, "exterieur": e, "debut": deb, "marche": "RESULTAT_1N2", "periode": "MATCH", "issue": "NUL", "proba_juste": 0.25},
            {"match_id": f"p{idx}", "sport": "football", "domicile": d, "exterieur": e, "debut": deb, "marche": "RESULTAT_1N2", "periode": "MATCH", "issue": "EXT", "proba_juste": 0.20},
        ])
        events.append({
            "domicile": d, "exterieur": e, "debut": deb,
            "repartition_public": {"1": 0.25, "N": 0.35, "2": 0.40},
        })

    # Grille trop lointaine (12h) -> ignorée par V2
    grille_loin = {
        "grid_number": 900, "produit": "Loto Foot 7", "sport": "football",
        "fin_validation": (now + timedelta(hours=12)).isoformat(timespec="seconds"),
        "pactole_eur": 100000, "events": events,
    }
    # Grille dans la fenêtre H-4h -> acceptée, plafonnée à 4 tickets diversifiés (Hamming >= 2)
    grille_proche = {
        "grid_number": 901, "produit": "Loto Foot 7", "sport": "football",
        "fin_validation": (now + timedelta(hours=2)).isoformat(timespec="seconds"),
        "pactole_eur": 100000, "events": events,
    }
    ctx = {
        "maintenant": now.isoformat(timespec="seconds"),
        "pinnacle": {"prematch": pin_prematch},
        "fdj": {"ouvertes": [grille_loin, grille_proche]},
        "winamax_grilles": {"ouvertes": []},
        "paris_existants": [],
    }
    opps = mutualise_fdj_v2.detecter(ctx)
    assert 1 <= len(opps) <= mutualise_fdj_v2.MAX_TICKETS_PAR_GRILLE
    assert all(o["grid_number"] == 901 for o in opps)
    for i in range(len(opps)):
        for j in range(i + 1, len(opps)):
            dist = sum(a != b for a, b in zip(opps[i]["pronos"], opps[j]["pronos"]))
            assert dist >= mutualise_fdj_v2.DISTANCE_HAMMING_MIN

    # Si 4 tickets sont déjà posés en V2 sur la grille 901 -> 0 nouveau ticket
    ctx_plein = dict(ctx)
    ctx_plein["paris_existants"] = opps[:4] if len(opps) == 4 else (
        opps + [{"strategie": mutualise_fdj_v2.ID, "produit": "Loto Foot 7", "grid_number": 901, "pronos": ["1"] * 7}] * (4 - len(opps))
    )
    assert mutualise_fdj_v2.detecter(ctx_plein) == []


def test_mutualise_pmu_turf_v2_slippage_et_betfair_uniquement():
    depart_iso = _iso_offset(minutes=6)
    course = {
        "date_pmu": "14122026", "reunion": 1, "course": 3,
        "hippodrome": "VINCENNES", "pays": "FRA", "libelle": "PRIX TEST",
        "depart": depart_iso, "minutes_avant_depart": 6.0,
        "partants": [
            {"num": 1, "nom": "ALPHA", "cote_direct": 6.0, "cote_ref": 6.0},
            {"num": 2, "nom": "BETA", "cote_direct": 3.0, "cote_ref": 3.0},
            {"num": 3, "nom": "GAMMA", "cote_direct": 3.8, "cote_ref": 3.8},
            {"num": 4, "nom": "DELTA", "cote_direct": 5.0, "cote_ref": 5.0},
            {"num": 5, "nom": "EPSILON", "cote_direct": 6.5, "cote_ref": 6.5},
        ],
    }
    # Betfair donne ALPHA à 4.35 (p = 0.23). Sans slippage : 6.0*0.23 - 1 = +38%.
    # Avec slippage -22% : cote_attendue = 1 + 0.78*5 = 4.90 -> EV net = 4.90*0.23 - 1 = +12.7% (>= 8%)
    bf_win = [{
        "market_type": "WIN", "venue": "VINCENNES", "start_time": depart_iso, "total_matched": 3500.0,
        "runners": [
            {"nom": "ALPHA", "proba_juste": 0.23},
            {"nom": "BETA", "proba_juste": 0.25},
            {"nom": "GAMMA", "proba_juste": 0.22},
            {"nom": "DELTA", "proba_juste": 0.16},
            {"nom": "EPSILON", "proba_juste": 0.14},
        ],
    }]
    # Sans Betfair -> aucun signal V2 (chutes PMU seules désactivées)
    assert mutualise_pmu_turf_v2.detecter({"pmu_turf": {"courses": [course], "betfair_turf": []}}) == []

    opps = mutualise_pmu_turf_v2.detecter({"pmu_turf": {"courses": [course], "betfair_turf": bf_win}})
    assert len(opps) == 1
    assert opps[0]["strategie"] == "mutualise_pmu_turf_v2"
    assert opps[0]["cote"] == 6.0
    assert opps[0]["cote_attendue_slippage"] == 4.90
    assert abs(opps[0]["ev"] - (4.90 * 0.23 - 1.0)) < 0.005

    # À T-15 min avec faible liquidité (< 5000 €) -> filtré en V2
    course_loin = dict(course, minutes_avant_depart=15.0)
    assert mutualise_pmu_turf_v2.detecter({"pmu_turf": {"courses": [course_loin], "betfair_turf": bf_win}}) == []


def test_mutualise_pmu_place_v2_strict_delai_et_slippage():
    depart_iso = _iso_offset(minutes=5)
    partants = [
        {"num": i, "nom": f"CHEVAL{i}", "cote_direct": c, "cote_ref": c}
        for i, c in enumerate([8.0, 4.5, 5.0, 6.0, 7.0, 9.0, 12.0, 15.0], start=1)
    ]
    course = {
        "date_pmu": "14122026", "reunion": 2, "course": 4,
        "hippodrome": "CHANTILLY", "pays": "FRA", "libelle": "PRIX PLACE",
        "depart": depart_iso, "minutes_avant_depart": 5.0,
        "partants": partants,
    }
    bf_place = [{
        "market_type": "PLACE", "venue": "CHANTILLY", "start_time": depart_iso,
        "number_of_winners": 3, "total_matched": 600.0,
        "runners": [
            {"nom": "CHEVAL1", "proba_juste": 0.58},
            {"nom": "CHEVAL2", "proba_juste": 0.55},
            {"nom": "CHEVAL3", "proba_juste": 0.50},
            {"nom": "CHEVAL4", "proba_juste": 0.42},
            {"nom": "CHEVAL5", "proba_juste": 0.35},
            {"nom": "CHEVAL6", "proba_juste": 0.28},
            {"nom": "CHEVAL7", "proba_juste": 0.18},
            {"nom": "CHEVAL8", "proba_juste": 0.14},
        ],
    }]
    opps = mutualise_pmu_place_v2.detecter({"pmu_turf": {"courses": [course], "betfair_turf": bf_place}})
    assert any(o["cheval_num"] == 1 for o in opps)
    o1 = next(o for o in opps if o["cheval_num"] == 1)
    assert o1["strategie"] == "mutualise_pmu_place_v2"
    assert o1["cote_attendue_slippage"] < o1["cote"]

    # Au-delà de 10 min -> refusé en V2
    course_12m = dict(course, minutes_avant_depart=12.0)
    assert mutualise_pmu_place_v2.detecter({"pmu_turf": {"courses": [course_12m], "betfair_turf": bf_place}}) == []


def test_props_us_v2_dispersion_relevee_et_retraction():
    deb = _iso_offset(heures=4)
    ctx = {
        "fanduel_dk": {
            "us_refs": [
                {
                    "source": "FanDuel", "sport": "basketball",
                    "domicile": "Denver Nuggets", "exterieur": "Phoenix Suns", "debut": deb,
                    "marche": "JOUEUR:Rebounds", "joueur": "Nikola Jokic",
                    "ligne": 10.5, "issue": "PLUS", "proba_juste": 0.62,
                }
            ],
            "fr_cotes_value": [],
        },
        "kambi_pmu": {
            "props": [
                {
                    "bookmaker": "Unibet FR", "sport": "basketball",
                    "domicile": "Denver Nuggets", "exterieur": "Phoenix Suns", "debut": deb,
                    "marche": "JOUEUR:Rebounds", "joueur": "Nikola Jokic",
                    "ligne": 12.5, "issue": "PLUS", "cote": 2.90,
                }
            ]
        },
        "pinnacle": {"props": []},
        "paris_existants": [],
    }
    opps = props_us_v2.detecter(ctx)
    assert len(opps) == 1
    assert opps[0]["strategie"] == "props_us_v2"
    assert "V2 NegBin d=1.60" in opps[0]["note"]
    assert opps[0]["mise"] <= 15.0  # plafond Kelly 1,5 % sur 1000 €

    # Dédoublonnage inter-cycle V2
    ctx_dup = dict(ctx, paris_existants=opps)
    assert props_us_v2.detecter(ctx_dup) == []


def test_live_pauses_v2_seuil_foot_over_et_un_pari_par_match():
    deb = _iso_offset(minutes=-50)
    pin_live = [
        {
            "match_id": "pinnacle|888", "sport": "football", "ligue": "Ligue 1",
            "domicile": "Marseille", "exterieur": "Strasbourg", "debut": deb,
            "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS",
            "proba_juste": 0.50,
        },
        {
            "match_id": "pinnacle|888", "sport": "football", "ligue": "Ligue 1",
            "domicile": "Marseille", "exterieur": "Strasbourg", "debut": deb,
            "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM",
            "proba_juste": 0.50,
        },
    ]
    # Foot Over EV = 12% (< 14% requis) -> rejeté ; DOM EV = 12% (>= 10% requis) -> retenu (1 seul pari/match)
    fr_live = [
        {
            "match_id": "fr|888", "sport": "football", "ligue": "Ligue 1",
            "domicile": "Marseille", "exterieur": "Strasbourg", "debut": deb,
            "bookmaker": "OlyBet Live", "pause_statut": "Mi-temps",
            "marche": "TOTAL", "periode": "MATCH", "ligne": 2.5, "issue": "PLUS", "cote": 2.24,
        },
        {
            "match_id": "fr|888", "sport": "football", "ligue": "Ligue 1",
            "domicile": "Marseille", "exterieur": "Strasbourg", "debut": deb,
            "bookmaker": "OlyBet Live", "pause_statut": "Mi-temps",
            "marche": "RESULTAT_1N2", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": 2.24,
        },
    ]
    ctx = {
        "pinnacle": {"live": pin_live},
        "olybet": {"live_pauses": fr_live},
        "paris_existants": [],
    }
    opps = live_pauses_v2.detecter(ctx)
    assert len(opps) == 1
    assert opps[0]["strategie"] == "live_pauses_v2"
    assert opps[0]["marche"] == "RESULTAT_1N2"

    # Inter-cycle : pas de 2e pari live_pauses_v2 sur le même match
    assert live_pauses_v2.detecter(dict(ctx, paris_existants=opps)) == []


# ---------------------------------------------------------------------------
# 4. Statistiques sans biais (ROI fixe, Glissement PMU, Z-score FDJ, V1 vs V2)
# ---------------------------------------------------------------------------


def test_stats_roi_fixe_glissement_pmu_fdj_et_comparatif_v1_v2():
    paris = [
        # Turf V1 : 1 gagnant petite mise + 1 perdant grosse mise -> ROI Kelly négatif, ROI fixe positif !
        {
            "id": "turf1", "strategie": "mutualise_pmu_turf", "cote": 6.0, "cote_cloture": 4.8,
            "proba_juste": 0.25, "ev": 0.50, "mise": 5.0, "statut": "gagne", "profit": 19.0,
            "regle_le": "2026-12-10T12:00:00+00:00",
        },
        {
            "id": "turf2", "strategie": "mutualise_pmu_turf", "cote": 3.0, "cote_cloture": 2.4,
            "proba_juste": 0.40, "ev": 0.20, "mise": 25.0, "statut": "perdu", "profit": -25.0,
            "regle_le": "2026-12-10T13:00:00+00:00",
        },
        # Turf V2 : gagnant
        {
            "id": "turfv2", "strategie": "mutualise_pmu_turf_v2", "cote": 5.0, "cote_cloture": 4.0,
            "proba_juste": 0.30, "ev": 0.25, "mise": 8.0, "statut": "gagne", "profit": 24.0,
            "regle_le": "2026-12-10T14:00:00+00:00",
        },
        # FDJ multi-rangs : 2 perdus + 1 rang 2 (+8 €) -> t-stat empirique fini (non basé sur cote=120)
        {
            "id": "fdj1", "strategie": "mutualise_fdj", "cote": 120.0, "proba_juste": 0.01,
            "ev": 0.20, "mise": 1.0, "statut": "perdu", "profit": -1.0,
            "regle_le": "2026-12-10T15:00:00+00:00",
        },
        {
            "id": "fdj2", "strategie": "mutualise_fdj", "cote": 120.0, "proba_juste": 0.01,
            "ev": 0.20, "mise": 1.0, "statut": "perdu", "profit": -1.0,
            "regle_le": "2026-12-10T16:00:00+00:00",
        },
        {
            "id": "fdj3", "strategie": "mutualise_fdj", "cote": 120.0, "proba_juste": 0.01,
            "ev": 0.20, "mise": 1.0, "statut": "gagne", "profit": 8.0,
            "regle_le": "2026-12-10T17:00:00+00:00",
        },
    ]
    bilan = calculer_bilans(paris)
    par_id = {s["id"]: s for s in bilan["strategies"]}

    t1 = par_id["mutualise_pmu_turf"]
    # ROI Kelly = (-6 / 30) = -20 %, ROI fixe 10€ = ((10*(4.8-1) - 10) / 20) = +140 %
    assert t1["roi"] < 0
    assert t1["roi_fixe"] > 1.0
    # Sur Turf : jamais de CLV cote fixe inversé, mais glissement_pmu = -20 %
    assert t1["clv_moyenne"] is None
    assert abs(t1["glissement_pmu"] - (-0.20)) < 1e-4
    assert t1["nb_glissement"] == 2

    fdj = par_id["mutualise_fdj"]
    assert fdj["roi_fixe"] is None
    assert fdj["z_score"] > 0.5  # Z-score empirique (en binaire @120 il serait ~0.04)

    assert t1["statut"] == "Archivée"
    assert t1["active"] is False
    assert t1["remplacee_par"] == "mutualise_pmu_turf_v2"
    assert par_id["mutualise_pmu_turf_v2"]["active"] is True

    assert len(bilan["comparatif_v1_v2"]) == 5
    assert bilan["global_v1"]["nb_paris"] == 5
    assert bilan["global_v2"]["nb_paris"] == 1
    assert bilan["global_actives"]["nb_paris"] == 1
    assert bilan["global_archives"]["nb_paris"] == 5
    duel_turf = next(d for d in bilan["comparatif_v1_v2"] if d["base_id"] == "mutualise_pmu_turf")
    assert duel_turf["v1_active"] is False
    assert duel_turf["v2_active"] is True
    assert duel_turf["v1_gain"] == -6.0
    assert duel_turf["v2_gain"] == 24.0
    duel_props = next(d for d in bilan["comparatif_v1_v2"] if d["base_id"] == "props_us")
    assert duel_props["v1_active"] is True
    assert duel_props["v2_active"] is True


# ---------------------------------------------------------------------------
# 5. Parseurs de props joueurs : rejet strict des combos & périodes partielles
# ---------------------------------------------------------------------------


def test_kambi_pmu_stat_prop_rejette_combos_et_periodes():
    from lab.sources import kambi_pmu

    # Marchés uniques match entier -> acceptés
    assert kambi_pmu._stat_prop_fr("Rebonds du joueur - Prolongations incluses", "basket") == "Rebounds"
    assert kambi_pmu._stat_prop_fr("Points marqués par le joueur - Prolongations incluses", "basket") == "Points"
    assert kambi_pmu._stat_prop_fr("Passes décisives du joueur - Prolongations incluses", "basket") == "Assists"
    assert kambi_pmu._stat_prop_fr(
        "Paniers à 3 points du joueur - Prolongations incluses",
        "basket",
        english_label="3-point field goals made by the player - Including Overtime",
    ) == "ThreePoints"
    assert kambi_pmu._stat_prop_fr("Tirs au but du joueur", "hockey") == "ShotsOnGoal"

    # Combos, quart-temps, paliers '+' et stats non suivies -> strictement rejetés
    rejets = [
        ("Rebonds & passes décisives du joueur - Prolongations incluses", "Rebounds & Assists by the player - Including Overtime"),
        ("Points & rebonds du joueur - Prolongations incluses", "Points & Rebounds by the player - Including Overtime"),
        ("Points, rebonds & passes décisives du joueur - Prolongations incluses", "Points, rebounds & assists by the player - Including Overtime"),
        ("Points & passes décisives du joueur - Prolongations incluses", "Points & Assists by the player - Including Overtime"),
        ("Points, rebonds, passes décisives du joueur", "Points, Rebounds, Assists"),
        ("Points marqués par le joueur - 1er quart-temps", "Points Scored by the Player - Quarter 1"),
        ("Rebonds du joueur - 1ère mi-temps", "Rebounds - 1st Half"),
        ("5+ rebonds par le joueur - Prolongations incluses", "5+ Rebounds By The Player - Including Overtime"),
        ("Contres du joueur - Prolongations incluses", "Blocks by the player - Including Overtime"),
        ("Interceptions & contres du joueur - Prolongations incluses", "Steals & Blocks by the player - Including Overtime"),
        ("Effectue un double-double - Prolongations incluses", "To record a double-double - Including Overtime"),
        ("Rebonds offensifs du joueur - Prolongations incluses", "Offensive rebounds by the player"),
        ("1er buteur - Prolongations incluses", "1st Goalscorer - Including Overtime"),
    ]
    for lbl_fr, lbl_en in rejets:
        assert kambi_pmu._stat_prop_fr(lbl_fr, "basket", english_label=lbl_en) is None, lbl_fr

    # Cas réel Tristan da Silva : 4.5 Rebonds retenu, 6.5 Rebonds & passes + Q1 Points rejetés
    ev = {
        "id": 999001,
        "homeName": "Orlando Magic",
        "awayName": "Cleveland Cavaliers",
        "start": "2026-12-17T00:00:00Z",
        "group": "NBA",
    }
    bet_offers = [
        {
            "betOfferType": {"name": "Player Occurrence Line"},
            "criterion": {
                "label": "Rebonds du joueur - Prolongations incluses",
                "englishLabel": "Rebounds by the player - Including Overtime",
            },
            "outcomes": [
                {"participant": "Tristan da Silva", "type": "OT_OVER", "line": 4500, "odds": 1770},
                {"participant": "Tristan da Silva", "type": "OT_UNDER", "line": 4500, "odds": 1460},
            ],
        },
        {
            "betOfferType": {"name": "Player Occurrence Line"},
            "criterion": {
                "label": "Rebonds & passes décisives du joueur - Prolongations incluses",
                "englishLabel": "Rebounds & Assists by the player - Including Overtime",
            },
            "outcomes": [
                {"participant": "Tristan da Silva", "type": "OT_OVER", "line": 6500, "odds": 1710},
                {"participant": "Tristan da Silva", "type": "OT_UNDER", "line": 6500, "odds": 1400},
            ],
        },
        {
            "betOfferType": {"name": "Player Occurrence Line"},
            "criterion": {
                "label": "Points marqués par le joueur - 1er quart-temps",
                "englishLabel": "Points Scored by the Player - Quarter 1",
            },
            "outcomes": [
                {"participant": "Tristan da Silva", "type": "OT_OVER", "line": 4500, "odds": 1850},
                {"participant": "Tristan da Silva", "type": "OT_UNDER", "line": 4500, "odds": 1850},
            ],
        },
    ]
    _std, props, _sgp = kambi_pmu._parser_betoffers(ev, bet_offers, "basket", "2026-12-16T20:00:00+00:00")
    assert len(props) == 2
    assert all(p["marche"] == "JOUEUR:Rebounds" and p["ligne"] == 4.5 for p in props)
    assert all(p["critere"] == "Rebonds du joueur - Prolongations incluses" for p in props)


def test_pinnacle_et_fanduel_stat_prop_rejette_combos_et_periodes():
    from lab.sources import fanduel_dk, pinnacle

    # Pinnacle : simples acceptés, combos & non suivies -> ''
    assert pinnacle._stat_canonique("Points Points") == "Points"
    assert pinnacle._stat_canonique("Rebounds Rebounds") == "Rebounds"
    assert pinnacle._stat_canonique("Assists Assists") == "Assists"
    assert pinnacle._stat_canonique("Threes Made Threes Made") == "ThreePoints"
    assert pinnacle._stat_canonique("Shots On Goal Shots On Goal") == "ShotsOnGoal"
    assert pinnacle._stat_canonique("Goals Goals") == "Goals"
    for bad in (
        "Pts & Rebs & Asts Pts & Rebs & Asts",
        "Points + Rebounds",
        "Rebs + Asts",
        "Saves Saves",
        "Blocked Shots Blocked Shots",
        "1st Quarter Points",
        "Double Double",
        "Field Goals Made",
    ):
        assert pinnacle._stat_canonique(bad) == "", bad

    # _parser_special ignore proprement un prop combo Pinnacle
    parent = {
        "id": 42,
        "startTime": "2026-12-17T00:00:00Z",
        "league": {"name": "NBA"},
        "participants": [
            {"alignment": "home", "name": "Orlando Magic"},
            {"alignment": "away", "name": "Cleveland Cavaliers"},
        ],
    }
    mu_combo = {
        "id": 1001,
        "parentId": 42,
        "units": "Pts & Rebs & Asts",
        "special": {"category": "Player Props", "description": "Paolo Banchero Total Pts & Rebs & Asts"},
        "participants": [{"id": 1, "name": "Over"}, {"id": 2, "name": "Under"}],
    }
    mk = {
        "key": "s;0;ou;35.5",
        "prices": [
            {"participantId": 1, "points": 35.5, "price": -110},
            {"participantId": 2, "points": 35.5, "price": -110},
        ],
    }
    assert pinnacle._parser_special(mu_combo, mk, {42: parent}, "basket", "2026-12-16T20:00:00+00:00") == []

    # FanDuel : simples acceptés (y compris Shots on Goal sans collision Goals), combos rejetés
    assert fanduel_dk._stat_fd("Points", "basket") == "Points"
    assert fanduel_dk._stat_fd("Rebounds", "basket") == "Rebounds"
    assert fanduel_dk._stat_fd("Assists", "basket") == "Assists"
    assert fanduel_dk._stat_fd("Made Threes", "basket") == "ThreePoints"
    assert fanduel_dk._stat_fd("Shots on Goal", "hockey") == "ShotsOnGoal"
    assert fanduel_dk._stat_fd("Goals", "hockey") == "Goals"
    for bad_fd in (
        "Pts + Reb + Ast",
        "Reb + Ast",
        "Points & Rebounds",
        "Points / Assists",
        "1st Quarter Points",
        "Steals",
        "Blocks",
        "Double Double",
        "Saves",
    ):
        assert fanduel_dk._stat_fd(bad_fd, "basket") is None, bad_fd

