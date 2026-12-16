"""Collecteur PMU Kambi (API publique pmusportsfr).

Collecte :
1. Matchs pré-match (Football, Tennis, Basket NBA, Hockey NHL, Rugby)
2. Offres détaillées (``betoffer/event/{id}.json``) pour les dérivés foot/tennis,
   buteurs, props joueurs et SGP pré-construits
3. Matchs Live (``event/live/open.json``) avec détection précise de l'état de PAUSE
   (horloge arrêtée / mi-temps / inter-tiers / fin de set)
4. Outrights / Long terme (Ligue des Champions, Premier League, Ligue 1, NBA, Grands Chelems)
"""
from __future__ import annotations

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

from ..correspondance import instant_utc, normaliser_nom
from ..http import HttpClient

logger = logging.getLogger(__name__)

BASE = "https://eu1.offering-api.kambicdn.com/offering/v2018/pmusportsfr"
PARAMS = {"lang": "fr_FR", "market": "FR", "client_id": "2", "channel_id": "1"}

LIST_ENDPOINTS = {
    "football": [
        "listView/football/england/premier_league.json",
        "listView/football/france/ligue_1.json",
        "listView/football/spain/la_liga.json",
        "listView/football/germany/bundesliga.json",
        "listView/football/italy/serie_a.json",
        "listView/football/champions_league.json",
        "listView/football/europa_league.json",
        "listView/football.json",
    ],
    "tennis": ["listView/tennis.json"],
    "basket": ["listView/basketball/nba.json", "listView/basketball.json"],
    "hockey": ["listView/ice_hockey/nhl.json", "listView/ice_hockey.json"],
    "rugby": ["listView/rugby_union.json"],
}

OUTRIGHT_ENDPOINTS = [
    ("football", "listView/football/champions_league/all/all/competitions.json"),
    ("football", "listView/football/england/premier_league/all/all/competitions.json"),
    ("football", "listView/football/france/ligue_1/all/all/competitions.json"),
    ("football", "listView/football/spain/la_liga/all/all/competitions.json"),
    ("basket", "listView/basketball/nba/all/all/competitions.json"),
]

_MOTS_PAUSE = ("mi-temps", "half time", "halftime", "pause", "intermission", "break", "fin du", "fin de")


def _cote_kambi(odds_val) -> float | None:
    if isinstance(odds_val, bool) or not isinstance(odds_val, (int, float)):
        return None
    c = float(odds_val) / 1000.0
    return round(c, 4) if c > 1.0 else None


def _ligne_kambi(line_val) -> float | None:
    if isinstance(line_val, bool) or not isinstance(line_val, (int, float)):
        return None
    return round(float(line_val) / 1000.0, 3)


_MOTS_PERIODE_PROP = (
    "quart temps", "quart", "mi temps", "tiers", "periode",
    "quarter", "half", "period",
    "1er", "2e", "3e", "4e", "1ere", "2eme", "1st", "2nd", "3rd", "4th",
)

_MOTS_EXCLURE_PROP = (
    "double", "triple", "contre", "interception", "block", "steal",
    "turnover", "perte", "faute", "offensif", "defensif",
    "offensive", "defensive", "premier", "dernier", "first", "last",
    "lancer franc", "free throw",
)


def _stat_prop_fr(label: str, sport: str, english_label: str = "") -> str | None:
    """Identifie une statistique joueur UNIQUE sur match entier (rejette combos et quart-temps)."""
    brut = f"{label or ''} {english_label or ''}"
    # Rejette tout marché combiné (« Points & rebonds », « Rebonds & passes ») ou palier (« 5+ rebonds »)
    if "&" in brut or "+" in brut:
        return None
    bas = normaliser_nom(label)
    bas_en = normaliser_nom(english_label)
    if not bas:
        return None
    # Rejette quart-temps, mi-temps et périodes partielles
    for mot in _MOTS_PERIODE_PROP:
        if re.search(rf"\b{re.escape(mot)}\b", bas) or (bas_en and re.search(rf"\b{re.escape(mot)}\b", bas_en)):
            return None
    # Rejette stats non suivies (contres, interceptions, double-double, rebonds off/def)
    for mot in _MOTS_EXCLURE_PROP:
        if mot in bas or (bas_en and mot in bas_en):
            return None

    familles: list[str] = []
    if any(k in bas for k in ("3 point", "trois point", "panier a 3", "3 pts")):
        familles.append("ThreePoints")
    if "rebond" in bas:
        familles.append("Rebounds")
    if "passe decisive" in bas or "passes decisives" in bas:
        familles.append("Assists" if sport != "hockey" else "HockeyAssists")
    if "tirs cadres" in bas or "tirs au but" in bas:
        familles.append("ShotsOnGoal")
    if bas == "marque" or "buteur" in bas:
        familles.append("Goals")
    bas_sans_3pt = re.sub(
        r"\bpaniers?\s+a\s+(?:3|trois)\s+points?\b|\b(?:3|trois)\s+points?\b|\b3\s+pts?\b",
        "",
        bas,
    )
    if (
        "point" in bas_sans_3pt
        and (
            "marque" in bas_sans_3pt
            or "nombre de points" in bas_sans_3pt
            or "total de points" in bas_sans_3pt
            or "points" in bas_sans_3pt
        )
    ):
        familles.append("Points" if sport != "hockey" else "HockeyPoints")

    # Refuse toute ambiguïté (ex. « Points, rebonds » sans '&')
    if len(familles) != 1:
        return None
    return familles[0]


def _parser_betoffers(
    ev: dict,
    bet_offers: list[dict],
    sport: str,
    maintenant: str,
    is_live: bool = False,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Retourne (lignes_standard_et_derivees, props_joueurs, sgp_preconstruits)."""
    dom = str(ev.get("homeName") or "").strip()
    ext = str(ev.get("awayName") or "").strip()
    if not dom or not ext:
        return [], [], []
    dom_n, ext_n = normaliser_nom(dom), normaliser_nom(ext)
    eid = f"pmu|{ev['id']}"
    debut_dt = instant_utc(ev.get("start"))
    debut_iso = debut_dt.isoformat() if debut_dt else None
    ligue = str(ev.get("group") or "")

    standard: list[dict] = []
    props: list[dict] = []
    sgps: list[dict] = []

    def add_line(lst, marche: str, issue: str, cote: float, ligne: float | None = None,
                 periode: str = "MATCH", joueur: str | None = None, extra: dict | None = None):
        row = {
            "source": "PMU",
            "bookmaker": "PMU",
            "sport": sport,
            "ligue": ligue,
            "match_id": eid,
            "domicile": dom,
            "exterieur": ext,
            "debut": debut_iso,
            "is_live": is_live,
            "marche": marche,
            "periode": periode,
            "ligne": ligne,
            "issue": issue,
            "joueur": joueur,
            "cote": cote,
            "collecte": maintenant,
        }
        if extra:
            row.update(extra)
        lst.append(row)

    for bo in bet_offers or []:
        if not isinstance(bo, dict) or bo.get("suspended"):
            continue
        crit_obj = bo.get("criterion") or {}
        crit = str(crit_obj.get("label") or "").strip()
        crit_en = str(crit_obj.get("englishLabel") or "").strip()
        crit_n = normaliser_nom(crit)
        bo_type = str((bo.get("betOfferType") or {}).get("name") or "")
        outcomes = bo.get("outcomes") or []

        # 1. Props joueurs & Buteurs
        if bo_type == "Player Occurrence Line" or "marque" == crit_n or "passe decisive" in crit_n:
            for o in outcomes:
                cote = _cote_kambi(o.get("odds"))
                if cote is None:
                    continue
                participant = str(o.get("participant") or "").strip()
                if not participant:
                    continue
                otype = o.get("type")
                ligne = _ligne_kambi(o.get("line"))
                # Buteur match entier ("Marque")
                if crit_n == "marque" and otype == "OT_YES":
                    add_line(props, "JOUEUR:But", "YES", cote, ligne=0.5, joueur=participant,
                             extra={"critere": crit, "regle_super_sub": True})
                    continue
                stat = _stat_prop_fr(crit, sport, english_label=crit_en)
                if stat and ligne is not None and otype in ("OT_OVER", "OT_UNDER"):
                    issue = "PLUS" if otype == "OT_OVER" else "MOINS"
                    add_line(props, f"JOUEUR:{stat}", issue, cote, ligne=ligne, joueur=participant,
                             extra={"critere": crit})
            continue

        # 2. Football 1N2 / Vainqueur / Double Chance / Handicap / Totaux / BTTS
        if crit_n in ("temps reglementaire", "resultat du match", "match", "vainqueur du match", "vainqueur"):
            if bo_type == "Match" and len(outcomes) in (2, 3):
                m_nom = "RESULTAT_1N2" if len(outcomes) == 3 else "VAINQUEUR"
                per = "TEMPS_REG" if (sport == "hockey" and len(outcomes) == 3) else "MATCH"
                for o in outcomes:
                    c = _cote_kambi(o.get("odds"))
                    iss = {"OT_ONE": "DOM", "OT_CROSS": "NUL", "OT_TWO": "EXT"}.get(o.get("type"))
                    if c and iss:
                        add_line(standard, m_nom, iss, c, periode=per)
            continue

        if crit_n == "les deux equipes marquent":
            for o in outcomes:
                c = _cote_kambi(o.get("odds"))
                iss = {"OT_YES": "YES", "OT_NO": "NO"}.get(o.get("type"))
                if c and iss:
                    add_line(standard, "BOTH_TEAMS_TO_SCORE", iss, c)
            continue

        if crit_n in ("nombre total de buts", "nombre total de points", "total de points", "nombre total de jeux"):
            unite = "JEUX_" if "jeux" in crit_n else ""
            for o in outcomes:
                c = _cote_kambi(o.get("odds"))
                lg = _ligne_kambi(o.get("line"))
                iss = {"OT_OVER": "PLUS", "OT_UNDER": "MOINS"}.get(o.get("type"))
                if c and lg is not None and iss:
                    add_line(standard, unite + "TOTAL", iss, c, ligne=lg)
            continue

        if crit_n == "handicap":
            for o in outcomes:
                c = _cote_kambi(o.get("odds"))
                lg = _ligne_kambi(o.get("line"))
                iss = {"OT_ONE": "DOM", "OT_TWO": "EXT"}.get(o.get("type"))
                if c and lg is not None and iss:
                    # Kambi exprime la ligne relative à l'issue ; on normalise pour DOM
                    ligne_dom = lg if iss == "DOM" else -lg
                    add_line(standard, "HANDICAP", iss, c, ligne=ligne_dom)
            continue

        # 3. Marchés dérivés Football (Dixon-Coles + SGP pré-construits)
        if sport == "football":
            if "gagne sans conceder de but" in crit_n:
                side = "DOM" if dom_n in crit_n else ("EXT" if ext_n in crit_n else None)
                if side:
                    for o in outcomes:
                        c = _cote_kambi(o.get("odds"))
                        if c and o.get("type") == "OT_YES":
                            add_line(standard, "WIN_TO_NIL", side, c, extra={"critere": crit})
                continue

            if "gagne et les deux equipes marquent" in crit_n:
                side = "DOM" if dom_n in crit_n else ("EXT" if ext_n in crit_n else ("ANY_WIN" if "l une des equipes" in crit_n else None))
                if side:
                    for o in outcomes:
                        c = _cote_kambi(o.get("odds"))
                        if c and o.get("type") == "OT_YES":
                            add_line(standard, "RESULTAT_BTTS", f"{side}_YES", c, extra={"critere": crit})
                            if side in ("DOM", "EXT"):
                                add_line(sgps, "SGP_RESULT_BTTS", side, c, extra={"critere": crit})
                continue

            if "gagne ou match nul et les deux equipes marquent" in crit_n:
                side = "DC_1X" if dom_n in crit_n else ("DC_X2" if ext_n in crit_n else None)
                if side:
                    for o in outcomes:
                        c = _cote_kambi(o.get("odds"))
                        if c and o.get("type") == "OT_YES":
                            add_line(standard, "DC_BTTS", f"{side}_YES", c, extra={"critere": crit})
                continue

            if "gagne et plus de 2 5 buts" in crit_n:
                side = "DOM" if dom_n in crit_n else ("EXT" if ext_n in crit_n else ("ANY_WIN" if "l une des equipes" in crit_n else None))
                if side:
                    for o in outcomes:
                        c = _cote_kambi(o.get("odds"))
                        if c and o.get("type") == "OT_YES":
                            add_line(standard, "RESULTAT_OVER25", f"{side}_OVER25", c, extra={"critere": crit})
                            if side in ("DOM", "EXT"):
                                add_line(sgps, "SGP_RESULT_OVER25", side, c, extra={"critere": crit})
                continue

            if "gagne ou match nul et plus de 2 5 buts" in crit_n:
                side = "DC_1X" if dom_n in crit_n else ("DC_X2" if ext_n in crit_n else None)
                if side:
                    for o in outcomes:
                        c = _cote_kambi(o.get("odds"))
                        if c and o.get("type") == "OT_YES":
                            add_line(standard, "DC_OVER25", f"{side}_OVER25", c, extra={"critere": crit})
                continue

            if crit_n == "score exact":
                for o in outcomes:
                    c = _cote_kambi(o.get("odds"))
                    lbl = str(o.get("label") or "").strip()
                    if c and re.match(r"^\d+-\d+$", lbl):
                        add_line(standard, "CORRECT_SCORE", lbl, c)
                continue

        # 4. Marchés dérivés Tennis (Markov)
        if sport == "tennis":
            if "tie break" in crit_n or "jeu decisif" in crit_n:
                if "1er set" not in crit_n and "2e set" not in crit_n:
                    for o in outcomes:
                        c = _cote_kambi(o.get("odds"))
                        iss = {"OT_YES": "YES", "OT_NO": "NO"}.get(o.get("type"))
                        if c and iss:
                            add_line(standard, "TENNIS_TIEBREAK", iss, c)
                continue

            if crit_n == "resultat en sets" or crit_n == "score exact en sets":
                for o in outcomes:
                    c = _cote_kambi(o.get("odds"))
                    lbl = str(o.get("label") or "").strip()
                    if c and re.match(r"^\d+-\d+$", lbl):
                        add_line(standard, "TENNIS_SETS_EXACT", lbl, c)
                continue

            if "gagne au moins un set" in crit_n or "remporte au moins 1 set" in crit_n:
                side = "DOM" if dom_n in crit_n else ("EXT" if ext_n in crit_n else None)
                if side:
                    for o in outcomes:
                        c = _cote_kambi(o.get("odds"))
                        if c and o.get("type") == "OT_YES":
                            add_line(standard, "TENNIS_GAGNE_SET", side, c)
                continue

            if "nombre total de jeux" in crit_n and "1er set" in crit_n:
                for o in outcomes:
                    c = _cote_kambi(o.get("odds"))
                    lg = _ligne_kambi(o.get("line"))
                    iss = {"OT_OVER": "PLUS", "OT_UNDER": "MOINS"}.get(o.get("type"))
                    if c and lg is not None and iss:
                        add_line(standard, "JEUX_TOTAL", iss, c, ligne=lg, periode="SET1")
                continue

    return standard, props, sgps


def est_en_pause(live_data: dict, sport: str) -> tuple[bool, str]:
    """Détermine si un match live Kambi est actuellement dans une pause de jeu sûre."""
    clock = (live_data or {}).get("matchClock") or {}
    period_id = str(clock.get("periodId") or "").upper()
    period_lbl = str(clock.get("period") or "").strip()
    running = clock.get("running")
    bas = normaliser_nom(period_lbl)

    if any(k in period_id for k in ("HALF_TIME", "INTERMISSION", "BREAK", "PAUSE", "END_OF")):
        return True, period_lbl or period_id
    if any(m in bas for m in _MOTS_PAUSE):
        return True, period_lbl
    if running is False and period_lbl:
        if sport in ("football", "basket", "hockey", "rugby") and clock.get("minute") in (0, 15, 20, 40, 45, 90):
            return True, period_lbl
        if sport == "tennis" and "set" in bas:
            return True, period_lbl
    return False, period_lbl


def collecter(
    http: HttpClient | None = None,
    *,
    horizon_heures: float = 48.0,
    max_details_foot: int = 24,
    max_details_autres: int = 12,
) -> dict:
    """Collecte pré-match, détails dérivés, props, live aux pauses et outrights PMU Kambi."""
    t0 = time.monotonic()
    client = http or HttpClient(timeout=12.0)
    maintenant_dt = datetime.now(timezone.utc)
    maintenant = maintenant_dt.isoformat(timespec="seconds")
    limite_futur = maintenant_dt + timedelta(hours=horizon_heures)

    events_by_id: dict[int, tuple[str, dict]] = {}
    outrights: list[dict] = []
    erreurs: list[str] = []

    # 1. ListViews pré-match
    for sport, paths in LIST_ENDPOINTS.items():
        for path in paths:
            code, doc, _h, err = client.get_json(f"{BASE}/{path}", params=PARAMS, timeout=10.0)
            if err or not isinstance(doc, dict):
                if code == 429:
                    erreurs.append("PMU Kambi 429")
                    break
                continue
            for item in doc.get("events") or []:
                ev = item.get("event") or {}
                eid = ev.get("id")
                if not eid or ev.get("type") == "ET_COMPETITION":
                    # Capture outright éventuel (tennis notamment)
                    if ev.get("type") == "ET_COMPETITION" and item.get("betOffers"):
                        for bo in item.get("betOffers") or []:
                            crit = str((bo.get("criterion") or {}).get("label") or "")
                            for o in bo.get("outcomes") or []:
                                c = _cote_kambi(o.get("odds"))
                                lbl = str(o.get("label") or "").strip()
                                if c and lbl:
                                    outrights.append({
                                        "source": "PMU",
                                        "sport": sport,
                                        "competition": str(ev.get("name") or ""),
                                        "critere": crit,
                                        "selection": lbl,
                                        "cote": c,
                                        "collecte": maintenant,
                                    })
                    continue
                if not ev.get("homeName") or not ev.get("awayName"):
                    continue
                debut_dt = instant_utc(ev.get("start"))
                if debut_dt and (debut_dt < maintenant_dt - timedelta(minutes=10) or debut_dt > limite_futur):
                    continue
                if eid not in events_by_id:
                    events_by_id[eid] = (sport, item)

    # 2. Outrights explicites
    for sport, path in OUTRIGHT_ENDPOINTS:
        code, doc, _h, _err = client.get_json(f"{BASE}/{path}", params=PARAMS, timeout=10.0)
        if code == 200 and isinstance(doc, dict):
            for item in doc.get("events") or []:
                ev = item.get("event") or {}
                comp = str(ev.get("name") or "")
                for bo in item.get("betOffers") or []:
                    crit = str((bo.get("criterion") or {}).get("label") or "")
                    for o in bo.get("outcomes") or []:
                        c = _cote_kambi(o.get("odds"))
                        lbl = str(o.get("label") or "").strip()
                        if c and lbl:
                            outrights.append({
                                "source": "PMU",
                                "sport": sport,
                                "competition": comp,
                                "critere": crit,
                                "selection": lbl,
                                "cote": c,
                                "collecte": maintenant,
                            })

    # 3. Détails pré-match (dérivés, props, SGP) sur les prochains matchs
    foot_ids = sorted(
        [eid for eid, (sp, _) in events_by_id.items() if sp == "football"],
        key=lambda eid: str(events_by_id[eid][1]["event"].get("start") or ""),
    )[:max_details_foot]
    autres_ids = sorted(
        [eid for eid, (sp, _) in events_by_id.items() if sp in ("tennis", "basket", "hockey", "rugby")],
        key=lambda eid: str(events_by_id[eid][1]["event"].get("start") or ""),
    )[:max_details_autres]
    cibles_details = foot_ids + autres_ids

    prematch: list[dict] = []
    props: list[dict] = []
    sgps: list[dict] = []

    # Ajoute d'abord les offres déjà présentes dans listView
    for eid, (sport, item) in events_by_id.items():
        if eid not in cibles_details:
            st, pr, sg = _parser_betoffers(item["event"], item.get("betOffers") or [], sport, maintenant, False)
            prematch.extend(st)
            props.extend(pr)
            sgps.extend(sg)

    def fetch_detail(eid: int):
        code, doc, _h, err = client.get_json(f"{BASE}/betoffer/event/{eid}.json", params=PARAMS, timeout=10.0)
        return eid, code, doc, err

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(fetch_detail, eid) for eid in cibles_details]
        for fut in as_completed(futs):
            eid, code, doc, err = fut.result()
            sport, item = events_by_id[eid]
            if code == 200 and isinstance(doc, dict):
                bos = doc.get("betOffers") or item.get("betOffers") or []
            else:
                bos = item.get("betOffers") or []
                if code == 429 and "PMU detail 429" not in erreurs:
                    erreurs.append("PMU detail 429")
            st, pr, sg = _parser_betoffers(item["event"], bos, sport, maintenant, False)
            prematch.extend(st)
            props.extend(pr)
            sgps.extend(sg)

    # 4. Live + pauses
    live_pauses: list[dict] = []
    live_events_pause = 0
    _cl, live_doc, _hl, err_l = client.get_json(f"{BASE}/event/live/open.json", params=PARAMS, timeout=10.0)
    if isinstance(live_doc, dict):
        pause_candidates = []
        for le in live_doc.get("liveEvents") or []:
            ev = le.get("event") or {}
            sport_raw = str(ev.get("sport") or "").upper()
            sport_map = {
                "FOOTBALL": "football", "TENNIS": "tennis",
                "BASKETBALL": "basket", "ICE_HOCKEY": "hockey", "RUGBY_UNION": "rugby",
            }
            sport = sport_map.get(sport_raw)
            if not sport or not ev.get("homeName") or not ev.get("awayName"):
                continue
            ld = le.get("liveData") or {}
            en_pause, lib_pause = est_en_pause(ld, sport)
            if en_pause:
                live_events_pause += 1
                pause_candidates.append((ev, sport, ld, lib_pause, le.get("mainBetOffer")))
        for ev, sport, ld, lib_pause, main_bo in pause_candidates[:12]:
            code_d, doc_d, _h, _e = client.get_json(
                f"{BASE}/betoffer/event/{ev['id']}.json", params=PARAMS, timeout=8.0
            )
            bos = (doc_d.get("betOffers") if (code_d == 200 and isinstance(doc_d, dict)) else None) or (
                [main_bo] if isinstance(main_bo, dict) else []
            )
            st, _pr, _sg = _parser_betoffers(ev, bos, sport, maintenant, is_live=True)
            score = ld.get("score") or {}
            for row in st:
                row["pause_statut"] = lib_pause
                row["score_live"] = f"{score.get('home', '?')}-{score.get('away', '?')}"
            live_pauses.extend(st)
    elif err_l:
        erreurs.append(f"live: {err_l}")

    return {
        "prematch": prematch,
        "props": props,
        "sgps": sgps,
        "live_pauses": live_pauses,
        "outrights": outrights,
        "matchs": {
            f"pmu|{eid}": {
                "sport": sp,
                "domicile": it["event"].get("homeName"),
                "exterieur": it["event"].get("awayName"),
                "debut": it["event"].get("start"),
            }
            for eid, (sp, it) in events_by_id.items()
        },
        "sante": {
            "source": "PMU Kambi",
            "ok": len(prematch) > 0,
            "nb_items": len(prematch) + len(props) + len(outrights) + len(live_pauses),
            "details": (
                f"{len(events_by_id)} matchs, {len(prematch)} lignes, {len(props)} props, "
                f"{len(outrights)} outrights, {live_events_pause} matchs en pause"
            ),
            "erreurs": erreurs[:6],
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
