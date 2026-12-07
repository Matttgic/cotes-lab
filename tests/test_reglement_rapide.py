"""Tests du règlement accéléré (PMU Turf 5 min, fallback LiveScore, joueurs Out ESPN, cadence 10 min)."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from lab.sources import resultats

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import relancer_cycle  # noqa: E402


class FauxHttp:
    """Client HTTP factice 100 % hors-ligne pour les tests de règlement."""

    def __init__(self, handler):
        self._handler = handler
        self.appels: list[tuple[str, dict | None]] = []

    def get_json(self, url: str, params=None, headers=None, timeout: float = 10.0):
        self.appels.append((url, dict(params) if isinstance(params, dict) else params))
        return self._handler(url, params or {})


def _debut_il_y_a(secondes: int) -> tuple[str, str]:
    dt = datetime.now(timezone.utc) - timedelta(seconds=secondes)
    return dt.isoformat(timespec="seconds"), dt.strftime("%Y%m%d%H%M%S")


# ----------------------------------------------------------------------
# 1. PMU Turf rapide + garde-fou table vide
# ----------------------------------------------------------------------


def test_pmu_turf_attente_3min_puis_table_vide_puis_gagne(monkeypatch):
    deb_3m, _ = _debut_il_y_a(180)
    deb_6m, _ = _debut_il_y_a(360)

    pari_base = {
        "id": "mutualise_pmu_turf|07122026|R2C6|5|SG",
        "strategie": "mutualise_pmu_turf",
        "type_pari": "pmu_turf",
        "sport": "hippisme",
        "date_pmu": "07122026",
        "reunion": 2,
        "course": 6,
        "cheval_num": 5,
        "marche": "SIMPLE_GAGNANT",
        "mise": 15.0,
        "statut": "en_cours",
        "profit": None,
    }

    pmu_appels: list[tuple[str, int, int]] = []
    rapport_courant = {"simple_gagnant": {}, "simple_place": {}, "rembourse": False}

    def fake_lire_rapports(_client, date_pmu, r, c):
        pmu_appels.append((date_pmu, r, c))
        return rapport_courant

    monkeypatch.setattr(resultats, "lire_rapports_definitifs", fake_lire_rapports)
    http = FauxHttp(lambda _url, _params: (200, {}, {}, None))

    # T+3 min (< 300 s) -> reste en_cours sans interroger PMU
    p_3m = [{**pari_base, "debut": deb_3m}]
    res_3m, nb_3m = resultats.regler_paris(p_3m, http=http)
    assert nb_3m == 0
    assert res_3m[0]["statut"] == "en_cours"
    assert pmu_appels == []

    # T+6 min (> 300 s) mais table vide -> reste en_cours (jamais perdu)
    p_6m = [{**pari_base, "debut": deb_6m}]
    res_vide, nb_vide = resultats.regler_paris(p_6m, http=http)
    assert len(pmu_appels) == 1
    assert nb_vide == 0
    assert res_vide[0]["statut"] == "en_cours"

    # T+6 min avec rapport publié -> réglé gagné immédiatement
    rapport_courant = {"simple_gagnant": {"5": 1.8}, "simple_place": {"5": 1.4}, "rembourse": False}
    res_ok, nb_ok = resultats.regler_paris(p_6m, http=http)
    assert nb_ok == 1
    assert res_ok[0]["statut"] == "gagne"
    assert res_ok[0]["cote_cloture"] == 1.8
    assert res_ok[0]["profit"] == 12.0


# ----------------------------------------------------------------------
# 2. Fallback LiveScore multi-ligues
# ----------------------------------------------------------------------


def test_livescore_football_secondaire_et_aet_temps_reglementaire():
    deb_2h, esd_2h = _debut_il_y_a(7200)

    def handler(url: str, _params: dict):
        if "site.api.espn.com" in url:
            return 200, {"events": []}, {}, None
        if "prod-public-api.livescore.com/v1/api/app/date/soccer/" in url:
            return 200, {
                "Stages": [{
                    "Events": [
                        {
                            "Eid": "ls1",
                            "Esd": esd_2h,
                            "Eps": "FT",
                            "Tr1": "3",
                            "Tr2": "2",
                            "T1": [{"Nm": "Radnicki Nis"}],
                            "T2": [{"Nm": "FK IMT Beograd"}],
                        },
                        {
                            "Eid": "ls2",
                            "Esd": esd_2h,
                            "Eps": "AET",
                            "Tr1": "3",
                            "Tr2": "2",
                            "Tr1OR": "2",
                            "Tr2OR": "2",
                            "T1": [{"Nm": "Crewe Alexandra"}],
                            "T2": [{"Nm": "Plymouth Argyle"}],
                        },
                    ]
                }]
            }, {}, None
        return 404, None, {}, "HTTP 404"

    paris = [
        {
            "id": "combo_freebets_outrights|radnicki|0-0",
            "strategie": "combo_freebets_outrights",
            "type_pari": "simple",
            "sport": "football",
            "domicile": "Radnicki Nis",
            "exterieur": "FK Imt",
            "debut": deb_2h,
            "marche": "CORRECT_SCORE",
            "issue": "0-0",
            "cote": 11.0,
            "mise": 10.0,
            "statut": "en_cours",
            "profit": None,
        },
        {
            "id": "derives|crewe|nul",
            "strategie": "derives_modeles",
            "type_pari": "simple",
            "sport": "football",
            "domicile": "Crewe Alexandra",
            "exterieur": "Plymouth Argyle",
            "debut": deb_2h,
            "marche": "RESULTAT_1N2",
            "issue": "NUL",
            "cote": 3.4,
            "mise": 10.0,
            "statut": "en_cours",
            "profit": None,
        },
    ]
    res, nb = resultats.regler_paris(paris, http=FauxHttp(handler))
    assert nb == 2
    assert res[0]["statut"] == "perdu"
    assert res[0]["profit"] == -10.0
    assert res[1]["statut"] == "gagne"
    assert res[1]["profit"] == 24.0


def test_livescore_combo_basket_europeen_ot():
    deb_3h, esd_3h = _debut_il_y_a(10800)

    def handler(url: str, _params: dict):
        if "site.api.espn.com" in url:
            return 200, {"events": []}, {}, None
        if "prod-public-api.livescore.com/v1/api/app/date/basketball/" in url:
            return 200, {
                "Stages": [{
                    "Events": [
                        {
                            "Eid": "b1",
                            "Esd": esd_3h,
                            "Eps": "OT",
                            "Tr1": "96",
                            "Tr2": "89",
                            "Tr1OR": "79",
                            "Tr2OR": "79",
                            "T1": [{"Nm": "Pistoia Basket"}],
                            "T2": [{"Nm": "Rimini Crabs"}],
                        },
                        {
                            "Eid": "b2",
                            "Esd": esd_3h,
                            "Eps": "FT",
                            "Tr1": "82",
                            "Tr2": "83",
                            "T1": [{"Nm": "Lucentum Alicante"}],
                            "T2": [{"Nm": "Palencia"}],
                        },
                    ]
                }]
            }, {}, None
        return 404, None, {}, "HTTP 404"

    combo = {
        "id": "combo|basket_eu",
        "strategie": "combo_freebets_outrights",
        "type_pari": "combo",
        "mise": 10.0,
        "bonus_pct": 0.05,
        "statut": "en_cours",
        "profit": None,
        "legs": [
            {
                "sport": "basket",
                "domicile": "Pistoia Basket",
                "exterieur": "Rimini Crabs",
                "debut": deb_3h,
                "marche": "VAINQUEUR",
                "issue": "DOM",
                "cote": 1.80,
            },
            {
                "sport": "basket",
                "domicile": "Lucentum Alicante",
                "exterieur": "Palencia",
                "debut": deb_3h,
                "marche": "VAINQUEUR",
                "issue": "EXT",
                "cote": 2.00,
            },
        ],
    }
    res, nb = resultats.regler_paris([combo], http=FauxHttp(handler))
    assert nb == 1
    assert res[0]["statut"] == "gagne"
    assert res[0]["profit"] > 20.0


def test_livescore_hockey_ot_1n2_vs_vainqueur():
    deb_3h, esd_3h = _debut_il_y_a(10800)

    def handler(url: str, _params: dict):
        if "site.api.espn.com" in url:
            return 200, {"events": []}, {}, None
        if "prod-public-api.livescore.com/v1/api/app/date/hockey/" in url:
            return 200, {
                "Stages": [{
                    "Events": [{
                        "Eid": "h1",
                        "Esd": esd_3h,
                        "Eps": "OT",
                        "Tr1": "4",
                        "Tr2": "3",
                        "Tr1OR": "3",
                        "Tr2OR": "3",
                        "T1": [{"Nm": "Carolina Hurricanes"}],
                        "T2": [{"Nm": "Toronto Maple Leafs"}],
                    }]
                }]
            }, {}, None
        return 404, None, {}, "HTTP 404"

    paris = [
        {
            "id": "h|1n2",
            "strategie": "steam_tardif",
            "type_pari": "simple",
            "sport": "hockey",
            "domicile": "Carolina Hurricanes",
            "exterieur": "Toronto Maple Leafs",
            "debut": deb_3h,
            "marche": "RESULTAT_1N2",
            "issue": "NUL",
            "cote": 4.2,
            "mise": 10.0,
            "statut": "en_cours",
            "profit": None,
        },
        {
            "id": "h|vainqueur",
            "strategie": "steam_tardif",
            "type_pari": "simple",
            "sport": "hockey",
            "domicile": "Carolina Hurricanes",
            "exterieur": "Toronto Maple Leafs",
            "debut": deb_3h,
            "marche": "VAINQUEUR",
            "issue": "DOM",
            "cote": 1.85,
            "mise": 10.0,
            "statut": "en_cours",
            "profit": None,
        },
    ]
    res, nb = resultats.regler_paris(paris, http=FauxHttp(handler))
    assert nb == 2
    assert res[0]["statut"] == "gagne"
    assert res[1]["statut"] == "gagne"


def test_livescore_tennis_challenger_40min():
    deb_40m, esd_40m = _debut_il_y_a(2400)

    def handler(url: str, _params: dict):
        if "site.api.espn.com" in url:
            return 200, {"events": []}, {}, None
        if "prod-public-api.livescore.com/v1/api/app/date/tennis/" in url:
            return 200, {
                "Stages": [{
                    "Events": [{
                        "Eid": "t1",
                        "Esd": esd_40m,
                        "Eps": "FT",
                        "Tr1": "2",
                        "Tr2": "0",
                        "Tr1S1": "7",
                        "Tr2S1": "6",
                        "Tr1S2": "6",
                        "Tr2S2": "3",
                        "T1": [{"Nm": "Valerio Aboian"}],
                        "T2": [{"Nm": "Stefan Kozlov"}],
                    }]
                }]
            }, {}, None
        return 404, None, {}, "HTTP 404"

    paris = [
        {
            "id": "ten|tb",
            "strategie": "derives_modeles",
            "type_pari": "simple",
            "sport": "tennis",
            "domicile": "Valerio Aboian",
            "exterieur": "Stefan Kozlov",
            "debut": deb_40m,
            "marche": "TENNIS_TIEBREAK",
            "issue": "YES",
            "cote": 2.4,
            "mise": 10.0,
            "statut": "en_cours",
            "profit": None,
        },
        {
            "id": "ten|sets",
            "strategie": "derives_modeles",
            "type_pari": "simple",
            "sport": "tennis",
            "domicile": "Valerio Aboian",
            "exterieur": "Stefan Kozlov",
            "debut": deb_40m,
            "marche": "TENNIS_SETS_EXACT",
            "issue": "2-0",
            "cote": 2.1,
            "mise": 10.0,
            "statut": "en_cours",
            "profit": None,
        },
    ]
    res, nb = resultats.regler_paris(paris, http=FauxHttp(handler))
    assert nb == 2
    assert res[0]["statut"] == "gagne"
    assert res[1]["statut"] == "gagne"


def test_livescore_early_payout_2buts():
    deb_2h, esd_2h = _debut_il_y_a(7200)

    def handler(url: str, _params: dict):
        if "site.api.espn.com" in url:
            return 200, {"events": []}, {}, None
        if "prod-public-api.livescore.com/v1/api/app/date/soccer/" in url:
            return 200, {
                "Stages": [{
                    "Events": [{
                        "Eid": "ls_ep_999",
                        "Esd": esd_2h,
                        "Eps": "FT",
                        "Tr1": "2",
                        "Tr2": "1",
                        "T1": [{"Nm": "FC Alpha"}],
                        "T2": [{"Nm": "FC Beta"}],
                    }]
                }]
            }, {}, None
        return 404, None, {}, "HTTP 404"

    http = FauxHttp(handler)
    paris = [
        {
            "id": "ep|ext",
            "strategie": "regles_speciales",
            "type_pari": "simple",
            "sport": "football",
            "domicile": "FC Alpha",
            "exterieur": "FC Beta",
            "debut": deb_2h,
            "marche": "EARLY_PAYOUT_2BUTS",
            "issue": "EXT",
            "cote": 3.5,
            "mise": 10.0,
            "statut": "en_cours",
            "profit": None,
        },
        {
            "id": "ep|dom",
            "strategie": "regles_speciales",
            "type_pari": "simple",
            "sport": "football",
            "domicile": "FC Alpha",
            "exterieur": "FC Beta",
            "debut": deb_2h,
            "marche": "EARLY_PAYOUT_2BUTS",
            "issue": "DOM",
            "cote": 1.8,
            "mise": 10.0,
            "statut": "en_cours",
            "profit": None,
        },
    ]
    res, nb = resultats.regler_paris(paris, http=http)
    assert nb == 1
    assert res[0]["statut"] == "en_cours"
    assert res[1]["statut"] == "gagne"
    assert all("/summary" not in u for u, _ in http.appels)


# ----------------------------------------------------------------------
# 3. Joueur NBA Inactive / Out absent du boxscore ESPN
# ----------------------------------------------------------------------


def _espn_nba_scoreboard_knicks(deb_iso: str) -> dict:
    return {
        "events": [{
            "id": "401937099",
            "date": deb_iso,
            "competitions": [{
                "status": {"type": {"name": "STATUS_FINAL", "completed": True}},
                "competitors": [
                    {"homeAway": "home", "team": {"displayName": "New York Knicks"}, "score": "112"},
                    {"homeAway": "away", "team": {"displayName": "Washington Wizards"}, "score": "115"},
                ],
            }],
        }]
    }


def _athletes_equipe(prefix: str, n: int) -> list[dict]:
    return [
        {
            "athlete": {"displayName": f"{prefix} Player {i}"},
            "didNotPlay": False,
            "stats": ["30", "15", "6", "4"],
        }
        for i in range(n)
    ]


def test_nba_joueur_out_absent_boxscore_complet_vs_incomplet():
    deb_3h, _ = _debut_il_y_a(10800)

    pari_og = {
        "id": "props_us|basket|anunoby",
        "strategie": "props_us",
        "type_pari": "simple",
        "sport": "basket",
        "domicile": "New York Knicks",
        "exterieur": "Washington Wizards",
        "debut": deb_3h,
        "marche": "JOUEUR:Rebounds",
        "joueur": "OG Anunoby",
        "ligne": 7.5,
        "issue": "MOINS",
        "cote": 1.80,
        "mise": 15.0,
        "statut": "en_cours",
        "profit": None,
    }

    # Cas 1 : boxscore complet (>= 5 joueurs avec stats par équipe, 2 équipes) sans OG Anunoby -> remboursé
    summary_complet = {
        "boxscore": {
            "players": [
                {"statistics": [{"labels": ["MIN", "PTS", "REB", "AST"], "athletes": _athletes_equipe("NYK", 5)}]},
                {"statistics": [{"labels": ["MIN", "PTS", "REB", "AST"], "athletes": _athletes_equipe("WAS", 5)}]},
            ]
        }
    }

    def handler_complet(url: str, _params: dict):
        if "/basketball/nba/scoreboard" in url:
            return 200, _espn_nba_scoreboard_knicks(deb_3h), {}, None
        if "/basketball/nba/summary" in url:
            return 200, summary_complet, {}, None
        return 200, {"events": []}, {}, None

    res_ok, nb_ok = resultats.regler_paris([pari_og], http=FauxHttp(handler_complet))
    assert nb_ok == 1
    assert res_ok[0]["statut"] == "rembourse"
    assert res_ok[0]["profit"] == 0.0

    # Cas 2 : boxscore vide/incomplet -> reste en_cours
    summary_incomplet = {"boxscore": {"players": []}}

    def handler_incomplet(url: str, _params: dict):
        if "/basketball/nba/scoreboard" in url:
            return 200, _espn_nba_scoreboard_knicks(deb_3h), {}, None
        if "/basketball/nba/summary" in url:
            return 200, summary_incomplet, {}, None
        return 200, {"events": []}, {}, None

    res_inc, nb_inc = resultats.regler_paris([pari_og], http=FauxHttp(handler_incomplet))
    assert nb_inc == 0
    assert res_inc[0]["statut"] == "en_cours"


# ----------------------------------------------------------------------
# 4. Cadence 10 min
# ----------------------------------------------------------------------


def test_cadence_auto_relance_10_min():
    assert relancer_cycle.INTERVALLE_DEFAUT_S == 600
