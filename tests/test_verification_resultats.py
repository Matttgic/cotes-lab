"""Non-régression des erreurs de règlement trouvées à l'audit du 10/12/2026 + preuves et libellés."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from lab import correspondance, libelles
from lab.sources import fdj_grilles, resultats


class FauxHttp:
    def __init__(self, handler):
        self._handler = handler

    def get_json(self, url: str, params=None, headers=None, timeout: float = 10.0):
        return self._handler(url, params or {})


def _il_y_a(secondes: int) -> tuple[str, str]:
    dt = datetime.now(timezone.utc) - timedelta(seconds=secondes)
    return dt.isoformat(timespec="seconds"), dt.strftime("%Y%m%d%H%M%S")


def _pari(**kw) -> dict:
    base = {
        "id": "t",
        "strategie": "live_pauses",
        "type_pari": "simple",
        "cote": 2.0,
        "mise": 10.0,
        "statut": "en_cours",
        "profit": None,
        "periode": "MATCH",
        "ligne": None,
    }
    base.update(kw)
    return base


def _ls(sport_ls: str, events: list[dict], stage: dict | None = None):
    def handler(url: str, _params: dict):
        if "site.api.espn.com" in url:
            return 200, {"events": []}, {}, None
        if f"livescore.com/v1/api/app/date/{sport_ls}/" in url:
            return 200, {"Stages": [{**(stage or {}), "Events": events}]}, {}, None
        return 404, None, {}, "HTTP 404"

    return FauxHttp(handler)


# ----------------------------------------------------------------------
# 1. Match U19 terminé pris à la place du match senior encore en cours
# ----------------------------------------------------------------------


def test_u19_termine_ne_regle_pas_le_match_senior_en_cours():
    debut, esd = _il_y_a(5400)
    events = [
        {"Eid": "u19", "Esd": esd, "Eps": "FT", "Epr": 2, "Tr1": "2", "Tr2": "2",
         "T1": [{"Nm": "VfB Stuttgart U19"}], "T2": [{"Nm": "Lille U19"}]},
        {"Eid": "senior", "Esd": esd, "Eps": "HT", "Epr": 1, "Tr1": "0", "Tr2": "1",
         "T1": [{"Nm": "VfB Stuttgart"}], "T2": [{"Nm": "Lille"}]},
    ]
    p = _pari(sport="football", domicile="VfB Stuttgart", exterieur="Lille", debut=debut,
              marche="TOTAL", issue="PLUS", ligne=3.5)
    res, nb = resultats.regler_paris([p], http=_ls("soccer", events))
    assert nb == 0 and res[0]["statut"] == "en_cours"

    events[1].update({"Eps": "FT", "Epr": 2})
    res, nb = resultats.regler_paris([p], http=_ls("soccer", events))
    assert nb == 1 and res[0]["statut"] == "perdu"
    assert res[0]["resultat"]["score"] == "0-1"
    assert res[0]["resultat"]["source"] == "LiveScore"
    assert res[0]["resultat"]["url"].startswith("https://www.livescore.com/")


def test_categories_equipes_jeunes_feminines_reserves():
    assert correspondance.categorie_equipe("Real Betis U19") != correspondance.categorie_equipe("Real Betis")
    assert correspondance.ressemblance_equipe("Real Betis", "Real Betis U19") < resultats.SEUIL_APPARIEMENT
    assert correspondance.ressemblance_equipe("Lyon", "Lyon (W)") < resultats.SEUIL_APPARIEMENT
    assert correspondance.ressemblance_equipe("Barcelona", "Barcelona B") < resultats.SEUIL_APPARIEMENT


def test_homonymes_de_ville_non_confondus():
    s = resultats.SEUIL_APPARIEMENT
    assert correspondance.ressemblance_equipe("Manchester United", "Manchester City") < s
    assert correspondance.ressemblance_equipe("Inter", "AC Milan") < s
    assert correspondance.ressemblance_equipe("Paris SG", "Paris FC") < s
    assert correspondance.ressemblance_equipe("Slovan Bratislava", "Inter Bratislava") < s
    assert correspondance.ressemblance_equipe("LA Lakers", "LA Clippers") < s
    assert correspondance.ressemblance_equipe("CHI Bulls", "South Florida Bulls") < s
    # … mais les vrais équivalents passent toujours
    assert correspondance.ressemblance_equipe("Man Utd", "Manchester United") >= s
    assert correspondance.ressemblance_equipe("Atl. Madrid", "Atletico Madrid") >= s
    assert correspondance.ressemblance_equipe("CHI Bulls", "Chicago Bulls") >= s


# ----------------------------------------------------------------------
# 2. « OT » LiveScore = prolongation EN COURS tant que Epr != 2
# ----------------------------------------------------------------------


def test_hockey_ot_en_cours_puis_termine():
    debut, esd = _il_y_a(9000)
    ev = {"Eid": "h1", "Esd": esd, "Eps": "OT", "Epr": 1, "Tr1": "3", "Tr2": "3",
          "T1": [{"Nm": "Ontario Reign"}], "T2": [{"Nm": "San Jose Barracuda"}]}
    p = _pari(sport="hockey", domicile="Ontario Reign", exterieur="San Jose Barracuda", debut=debut,
              marche="VAINQUEUR", issue="EXT", cote=2.56)
    res, nb = resultats.regler_paris([p], http=_ls("hockey", [ev]))
    assert nb == 0 and res[0]["statut"] == "en_cours"  # avant : « remboursé » à 3-3

    ev.update({"Epr": 2, "Tr2": "4", "Tr1OR": "3", "Tr2OR": "3"})
    res, nb = resultats.regler_paris([p], http=_ls("hockey", [ev]))
    assert res[0]["statut"] == "gagne" and res[0]["profit"] == 15.6
    assert "prolongation" in res[0]["resultat"]["detail"]


# ----------------------------------------------------------------------
# 3. Tennis : ESPN groupings + tie-break au format Next Gen (4-3)
# ----------------------------------------------------------------------


def test_espn_tennis_groupings_tiebreak_4_3():
    debut, _ = _il_y_a(7200)

    def cp(nom, sets, winner, tbs=None):
        return {
            "athlete": {"displayName": nom},
            "winner": winner,
            "linescores": [
                {"value": v, **({"tiebreak": tbs[i]} if tbs and tbs[i] is not None else {})}
                for i, v in enumerate(sets)
            ],
        }

    scoreboard = {"events": [{
        "id": "865-2026",
        "name": "Next Gen ATP Finals",
        "groupings": [{"competitions": [{
            "id": "m1",
            "date": debut,
            "status": {"type": {"name": "STATUS_FINAL", "completed": True}},
            "competitors": [
                cp("Federico Cina", [4, 2, 2, 3], False, [None, None, None, 5]),
                cp("Darwin Blanch", [2, 4, 4, 4], True, [None, None, None, 7]),
            ],
        }]}],
    }]}

    def handler(url, _params):
        if "tennis/atp/scoreboard" in url:
            return 200, scoreboard, {}, None
        if "site.api.espn.com" in url:
            return 200, {"events": []}, {}, None
        return 200, {"Stages": []}, {}, None

    p = _pari(sport="tennis", domicile="Federico Cina", exterieur="Darwin Blanch", debut=debut,
              marche="TENNIS_TIEBREAK", issue="NO", strategie="derives_modeles")
    res, nb = resultats.regler_paris([p], http=FauxHttp(handler))
    assert nb == 1 and res[0]["statut"] == "perdu"
    assert res[0]["resultat"]["source"] == "ESPN"
    assert "1 tie-break" in res[0]["resultat"]["detail"]


def test_est_tie_break():
    assert resultats.est_tie_break(7, 6, None, None)
    assert resultats.est_tie_break(4, 3, None, None)  # format Next Gen
    assert resultats.est_tie_break(6, 7, 5, 7)
    assert not resultats.est_tie_break(6, 4, None, None)
    assert not resultats.est_tie_break(2, 1, None, None)


# ----------------------------------------------------------------------
# 4. PMU : non-partant remboursé, remboursement d'un autre pari ignoré
# ----------------------------------------------------------------------


def _pmu_handler(rapports: list, participants: list):
    def handler(url, _params):
        if url.endswith("/rapports-definitifs"):
            return 200, rapports, {}, None
        if url.endswith("/participants"):
            return 200, {"participants": participants}, {}, None
        return 404, None, {}, "HTTP 404"

    return FauxHttp(handler)


def _pari_turf(**kw):
    debut, _ = _il_y_a(1800)
    base = {"id": "turf", "strategie": "mutualise_pmu_turf", "type_pari": "pmu_turf", "sport": "hippisme",
            "date_pmu": "10122026", "reunion": 3, "course": 3, "cheval_num": 4, "marche": "SIMPLE_GAGNANT",
            "ligue": "CHANTILLY (FRA)", "domicile": "CHANTILLY", "exterieur": "PRIX DE TEST",
            "selection": "#4 MAXIMILIEN (Simple Gagnant)", "debut": debut, "cote": 4.4, "mise": 10.0,
            "statut": "en_cours", "profit": None}
    base.update(kw)
    return base


def test_pmu_non_partant_rembourse_et_preuve():
    rapports = [{"typePari": "E_SIMPLE_GAGNANT", "rapports": [{"combinaison": "6", "dividendePourUnEuro": 300}]}]
    partants = [
        {"numPmu": 4, "nom": "MAXIMILIEN", "statut": "NON_PARTANT"},
        {"numPmu": 6, "nom": "AUTRE", "statut": "PARTANT", "ordreArrivee": 1},
    ]
    res, nb = resultats.regler_paris([_pari_turf()], http=_pmu_handler(rapports, partants))
    assert nb == 1 and res[0]["statut"] == "rembourse" and res[0]["profit"] == 0.0
    assert "non-partant" in res[0]["resultat"]["score"]
    assert res[0]["resultat"]["url"] == "https://www.pmu.fr/turf/10122026/R3/C3/"


def test_pmu_remboursement_quinte_ne_rembourse_pas_le_simple():
    rapports = [
        {"typePari": "E_SIMPLE_GAGNANT", "rapports": [{"combinaison": "6", "dividendePourUnEuro": 300}]},
        {"typePari": "E_QUINTE_PLUS", "rembourse": True, "rapports": []},
    ]
    partants = [
        {"numPmu": 4, "nom": "MAXIMILIEN", "statut": "PARTANT", "ordreArrivee": 2},
        {"numPmu": 6, "nom": "AUTRE", "statut": "PARTANT", "ordreArrivee": 1},
    ]
    res, _ = resultats.regler_paris([_pari_turf()], http=_pmu_handler(rapports, partants))
    assert res[0]["statut"] == "perdu" and res[0]["profit"] == -10.0
    assert res[0]["resultat"]["score"] == "n°4 MAXIMILIEN 2e"
    assert "Arrivée officielle : 6-4" in res[0]["resultat"]["detail"]


# ----------------------------------------------------------------------
# 5. Re-vérification : correction tracée
# ----------------------------------------------------------------------


def test_reverifier_corrige_et_trace():
    debut, esd = _il_y_a(9000)
    events = [{"Eid": "s", "Esd": esd, "Eps": "FT", "Epr": 2, "Tr1": "0", "Tr2": "1",
               "T1": [{"Nm": "VfB Stuttgart"}], "T2": [{"Nm": "Lille"}]}]
    p = _pari(sport="football", domicile="VfB Stuttgart", exterieur="Lille", debut=debut,
              marche="TOTAL", issue="PLUS", ligne=3.5, statut="gagne", profit=10.0,
              regle_le=datetime.now(timezone.utc).isoformat())
    res, rap = resultats.reverifier_paris([p], http=_ls("soccer", events))
    assert rap["corriges"] == 1 and rap["verifies"] == 1
    assert res[0]["statut"] == "perdu" and res[0]["profit"] == -10.0
    corr = res[0]["correction"]
    assert corr["ancien_statut"] == "gagne" and corr["nouveau_statut"] == "perdu"
    c = rap["corrections"][0]
    assert c["libelle"] == "Plus de 3,5 buts dans le match" and c["url"]

    # déjà prouvé -> plus relu sans « forcer »
    res2, rap2 = resultats.reverifier_paris(res, http=_ls("soccer", events))
    assert rap2["verifies"] == 0 and res2[0]["statut"] == "perdu"


# ----------------------------------------------------------------------
# 6. Noms et libellés lisibles
# ----------------------------------------------------------------------


def test_noms_affichage_et_fdj():
    assert correspondance.nom_affichage_equipe("CHI Bulls") == "Chicago Bulls"
    assert correspondance.nom_affichage_equipe("POR TBlazers") == "Portland Trail Blazers"
    assert correspondance.nom_affichage_equipe("M&s;Gladbach") == "M'Gladbach"
    etat = '{&q;gridsResolver&q;:{&q;grids&q;:[{&q;events&q;:[{&q;opponents&q;:[&q;M&s;Gladbach&q;,&q;Mainz&q;]}]}]}}'
    html = f'<script id="serverApp-state" type="application/json">{etat}</script>'
    grilles = fdj_grilles.extraire_grilles_html(html)
    assert grilles and grilles[0]["events"][0]["opponents"][0] == "M'Gladbach"


def test_libelles_paris():
    L = libelles.libelle_pari
    foot = {"sport": "football", "domicile": "Liverpool", "exterieur": "FC Porto"}
    assert L({**foot, "marche": "TOTAL", "issue": "PLUS", "ligne": 3.5}) == "Plus de 3,5 buts dans le match"
    assert L({**foot, "marche": "HANDICAP", "issue": "DOM", "ligne": -1.5}) == \
        "Liverpool gagne par 2 buts d'écart ou plus (handicap −1,5)"
    assert L({**foot, "marche": "HANDICAP", "issue": "EXT", "ligne": -1.0}).startswith(
        "FC Porto gagne ou fait match nul (handicap +1, remboursé si défaite de 1 but")
    assert L({**foot, "marche": "CORRECT_SCORE", "issue": "0-0"}) == "Score exact : Liverpool 0-0 FC Porto"
    hockey = {"sport": "hockey", "domicile": "Ontario Reign", "exterieur": "San Jose Barracuda"}
    assert L({**hockey, "marche": "VAINQUEUR", "issue": "EXT"}) == \
        "San Jose Barracuda gagne (prolongation et tirs au but inclus)"
    assert "prolongation exclue" in L({**hockey, "marche": "RESULTAT_1N2", "issue": "EXT", "periode": "TEMPS_REG"})
    assert L({"sport": "tennis", "marche": "TENNIS_TIEBREAK", "issue": "NO"}) == "Aucun tie-break dans le match"
    assert L({"sport": "basket", "marche": "JOUEUR:Rebounds", "issue": "MOINS", "ligne": 5.5,
              "joueur": "Aaron Wiggins"}) == "Aaron Wiggins : moins de 5,5 rebonds"
    turf = {"marche": "SIMPLE_PLACE", "selection": "#4 MAXIMILIEN (Simple Placé · Top 2)", "places_payees": 2}
    assert L(turf) == "n°4 MAXIMILIEN termine dans les 2 premiers"
    assert libelles.evenement_pari({"type_pari": "simple", "domicile": "CHI Bulls", "exterieur": "BKN Nets"}) == \
        "Chicago Bulls – Brooklyn Nets"
    assert libelles.evenement_pari({"type_pari": "pmu_turf", "reunion": 3, "course": 3,
                                    "domicile": "CHANTILLY", "exterieur": "PRIX DE L'ARC"}) == \
        "R3C3 Chantilly · Prix de l'Arc"
