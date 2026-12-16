"""Collecteur Pinnacle Guest API (pré-match, spéciaux, props joueurs et live).

Lit la clé publique sur ``https://www.pinnacle.com/config/app.json`` avec repli
sur la clé guest connue. Supporte l'option ``PINNACLE_PROXY_URL`` si définie.
"""
from __future__ import annotations

import logging
import math
import os
import re
import time
from datetime import datetime, timedelta, timezone

from ..correspondance import instant_utc
from ..http import HttpClient
from ..marge import marge, proba_justes

logger = logging.getLogger(__name__)

BASE = "https://guest.api.arcadia.pinnacle.com/0.1"
URL_CONFIG = "https://www.pinnacle.com/config/app.json"
CLE_GUEST_DEFAUT = "CmX2KcMrXuFmNg6YFbmTxE0y9CIrOi0R"

SPORTS = {
    29: "football",
    33: "tennis",
    4: "basket",
    19: "hockey",
    27: "rugby",
}
SPORTS_LIVE = (29, 33, 4, 19)

PERIODES = {
    "football": {0: "MATCH", 1: "MT1"},
    "basket": {0: "MATCH", 1: "MT1", 2: "MT2", 3: "QT1", 4: "QT2", 5: "QT3", 6: "QT4"},
    "hockey": {0: "MATCH", 6: "TEMPS_REG", 1: "P1", 2: "P2", 3: "P3"},
    "tennis": {0: "MATCH", 1: "SET1", 2: "SET2"},
    "rugby": {0: "MATCH", 1: "MT1"},
}
UNITES = {"Corners": "CORNERS_", "Bookings": "CARTONS_", "Games": "JEUX_", "Points": "POINTS_"}


def _base_api() -> str:
    brut = os.environ.get("PINNACLE_PROXY_URL", "").strip().rstrip("/")
    if brut.startswith(("http://", "https://")):
        return brut
    return BASE


def _lire_cle(http: HttpClient) -> str:
    env_cle = os.environ.get("PINNACLE_API_KEY", "").strip()
    if env_cle:
        return env_cle
    code, doc, _hdrs, _err = http.get_json(URL_CONFIG, timeout=6.0)
    if code == 200 and isinstance(doc, dict):
        cle = ((doc.get("api") or {}).get("haywire") or {}).get("apiKey")
        if isinstance(cle, str) and cle.strip():
            return cle.strip()
    return CLE_GUEST_DEFAUT


def americaine_vers_decimale(p) -> float | None:
    if isinstance(p, bool) or p is None:
        return None
    try:
        val = float(p)
    except (TypeError, ValueError):
        return None
    if val == 0 or not math.isfinite(val):
        return None
    cote = 1.0 + val / 100.0 if val > 0 else 1.0 + 100.0 / abs(val)
    return round(cote, 4) if math.isfinite(cote) and cote > 1.0 else None


def _equipes(mu: dict) -> tuple[str | None, str | None]:
    parts = {
        p.get("alignment"): str(p.get("name") or "").strip()
        for p in (mu.get("participants") or [])
        if isinstance(p, dict)
    }
    return parts.get("home") or None, parts.get("away") or None


_MOTS_EXCLURE_PINNACLE = {
    "1st", "2nd", "3rd", "4th", "quarter", "half", "period",
    "pra", "double", "triple", "steal", "steals", "block", "blocks", "blocked",
    "turnover", "turnovers", "save", "saves", "offensive", "defensive",
    "first", "last",
}


def _stat_canonique(texte: str) -> str:
    """Identifie une stat joueur unique sur match entier ; retourne '' si combo ou non suivie."""
    brut = str(texte or "")
    if "&" in brut or "+" in brut or "/" in brut:
        return ""
    bas = re.sub(r"[^a-z0-9]+", " ", brut.lower()).strip()
    if not bas:
        return ""
    mots = set(bas.split())
    if mots & _MOTS_EXCLURE_PINNACLE:
        return ""
    if "field goal" in bas or "free throw" in bas:
        return ""

    familles: list[str] = []
    if "three" in bas or "3 point" in bas or "3pt" in mots or "3pts" in mots:
        familles.append("ThreePoints")
    if "rebound" in bas or "reb" in mots or "rebs" in mots:
        familles.append("Rebounds")
    if "assist" in bas or "ast" in mots or "asts" in mots:
        familles.append("Assists")
    if "shot" in bas or "sog" in mots:
        familles.append("ShotsOnGoal")
    bas_sans_sog = re.sub(r"\bshots?\s+on\s+goals?\b", "", bas)
    if "goal" in bas_sans_sog:
        familles.append("Goals")
    bas_sans_3pt = re.sub(r"\b(?:3|three)\s*points?(?:\s*fgs?)?\b|\bthrees?\b|\b3pts?\b", "", bas)
    if "point" in bas_sans_3pt or "pts" in bas_sans_3pt.split():
        familles.append("Points")

    if len(familles) != 1:
        return ""
    return familles[0]


def _parser_match_market(
    mu: dict,
    mk: dict,
    par_id: dict,
    sport: str,
    maintenant: str,
    est_live: bool,
) -> list[dict]:
    parent = (par_id.get(mu.get("parentId")) or mu.get("parent")) if mu.get("parentId") else mu
    if not isinstance(parent, dict):
        return []
    if mu.get("parentId") and mu.get("units") not in UNITES and not (est_live and mu.get("units") in ("Regular", None)):
        return []
    unite = UNITES.get(mu.get("units"), "") if mu.get("parentId") else ""
    periode = PERIODES.get(sport, {0: "MATCH"}).get(mk.get("period", 0))
    if periode is None:
        return []
    dom, ext = _equipes(parent)
    if not dom or not ext or dom == ext:
        return []

    typ = mk.get("type")
    prix = mk.get("prices") or []
    if not isinstance(prix, list) or len(prix) < 2:
        return []
    if sport == "tennis" and not unite and typ in ("spread", "total"):
        unite = "SETS_"

    out: list[dict] = []
    for p in prix:
        if not isinstance(p, dict):
            return []
        cote = americaine_vers_decimale(p.get("price"))
        if cote is None:
            return []
        d = p.get("designation")
        if typ == "moneyline":
            if len(prix) not in (2, 3):
                return []
            marche = "RESULTAT_1N2" if len(prix) == 3 else "VAINQUEUR"
            issue = {"home": "DOM", "away": "EXT", "draw": "NUL"}.get(d)
            ligne = None
        elif typ == "spread":
            marche = "HANDICAP"
            issue = {"home": "DOM", "away": "EXT"}.get(d)
            pts = p.get("points")
            if isinstance(pts, bool) or not isinstance(pts, (int, float)):
                return []
            ligne = float(pts) if d == "home" else -float(pts)
        elif typ == "total":
            marche = "TOTAL"
            issue = {"over": "PLUS", "under": "MOINS"}.get(d)
            pts = p.get("points")
            if isinstance(pts, bool) or not isinstance(pts, (int, float)):
                return []
            ligne = float(pts)
        elif typ == "team_total":
            cote_eq = mk.get("side")
            if cote_eq not in ("home", "away"):
                return []
            marche = "TOTAL_DOM" if cote_eq == "home" else "TOTAL_EXT"
            issue = {"over": "PLUS", "under": "MOINS"}.get(d)
            pts = p.get("points")
            if isinstance(pts, bool) or not isinstance(pts, (int, float)):
                return []
            ligne = float(pts)
        else:
            return []
        if issue is None:
            return []
        debut_dt = instant_utc(parent.get("startTime") or mu.get("startTime"))
        out.append({
            "source": "pinnacle",
            "sport": sport,
            "ligue": ((parent.get("league") or mu.get("league") or {}).get("name")),
            "match_id": f"pinnacle|{parent.get('id') or mu['id']}",
            "domicile": dom,
            "exterieur": ext,
            "debut": debut_dt.isoformat() if debut_dt else None,
            "is_live": est_live,
            "marche": unite + marche,
            "periode": periode,
            "ligne": ligne,
            "issue": issue,
            "joueur": None,
            "cote": cote,
            "collecte": maintenant,
            "cle_marche": f"{mu['id']}|{mk.get('key')}|{mk.get('side', '')}|{'L' if est_live else 'P'}",
        })
    return out


def _parser_special(mu: dict, mk: dict, par_id: dict, sport: str, maintenant: str) -> list[dict]:
    parent = par_id.get(mu.get("parentId")) or mu.get("parent")
    if not isinstance(parent, dict):
        return []
    dom, ext = _equipes(parent)
    if not dom or not ext or dom == ext:
        return []
    sp = mu.get("special") or {}
    cat, desc = str(sp.get("category") or ""), str(sp.get("description") or "")
    noms = {p.get("id"): p.get("name") for p in (mu.get("participants") or []) if isinstance(p, dict)}
    prix = mk.get("prices") or []
    if len(prix) < 2:
        return []
    debut_dt = instant_utc(parent.get("startTime"))
    debut_iso = debut_dt.isoformat() if debut_dt else None
    out: list[dict] = []

    if cat == "Player Props":
        m = re.match(r"^(.*?) Total (.*)$", desc)
        joueur = (m.group(1) if m else desc).strip()
        joueur = re.sub(r"\s*\([^)]*\)\s*$", "", joueur).strip() or joueur
        stat = _stat_canonique(f"{mu.get('units') or ''} {m.group(2) if m else desc}")
        if not stat:
            return []
        if sport == "hockey" and stat == "Points":
            stat = "HockeyPoints"
        elif sport == "hockey" and stat == "Assists":
            stat = "HockeyAssists"
        for p in prix:
            nom = str(noms.get(p.get("participantId")) or "").strip().lower()
            issue = {"over": "PLUS", "under": "MOINS"}.get(nom)
            pts = p.get("points")
            cote = americaine_vers_decimale(p.get("price"))
            if not issue or not isinstance(pts, (int, float)) or isinstance(pts, bool) or cote is None:
                return []
            out.append({
                "source": "pinnacle",
                "sport": sport,
                "ligue": (parent.get("league") or {}).get("name"),
                "match_id": f"pinnacle|{parent['id']}",
                "domicile": dom,
                "exterieur": ext,
                "debut": debut_iso,
                "is_live": False,
                "marche": f"JOUEUR:{stat}",
                "periode": "MATCH",
                "ligne": float(pts),
                "issue": issue,
                "joueur": joueur,
                "cote": cote,
                "collecte": maintenant,
                "cle_marche": f"{mu['id']}|{mk.get('key')}|{float(pts)}",
            })
        return out

    if cat in ("Team Props", "Game Props") and "Both Teams To Score" in desc:
        periode = "MT1" if "1st Half" in desc else "MATCH"
        for p in prix:
            nom = str(noms.get(p.get("participantId")) or "").strip().lower()
            issue = {"yes": "YES", "no": "NO"}.get(nom)
            cote = americaine_vers_decimale(p.get("price"))
            if not issue or cote is None:
                return []
            out.append({
                "source": "pinnacle",
                "sport": sport,
                "ligue": (parent.get("league") or {}).get("name"),
                "match_id": f"pinnacle|{parent['id']}",
                "domicile": dom,
                "exterieur": ext,
                "debut": debut_iso,
                "is_live": False,
                "marche": "BOTH_TEAMS_TO_SCORE",
                "periode": periode,
                "ligne": None,
                "issue": issue,
                "joueur": None,
                "cote": cote,
                "collecte": maintenant,
                "cle_marche": f"{mu['id']}|{mk.get('key')}",
            })
        return out
    return []


def _ajouter_probas(lignes: list[dict]) -> None:
    groupes: dict[str, list[dict]] = {}
    for l in lignes:
        groupes.setdefault(l["cle_marche"], []).append(l)
    for g in groupes.values():
        cotes = [l["cote"] for l in g]
        complet = g[0]["marche"] in (
            "RESULTAT_1N2", "VAINQUEUR", "HANDICAP", "TOTAL", "TOTAL_DOM", "TOTAL_EXT",
            "BOTH_TEAMS_TO_SCORE", "JEUX_TOTAL", "JEUX_HANDICAP", "SETS_TOTAL", "SETS_HANDICAP",
        ) or str(g[0]["marche"]).startswith("JOUEUR:")
        probs = proba_justes(cotes, complet=complet)
        m = marge(cotes)
        for l, pi in zip(g, probs or [None] * len(g)):
            l["proba_juste"] = round(pi, 6) if pi else None
            l["cote_juste"] = round(1.0 / pi, 4) if pi else None
            l["marge"] = round(m, 4) if m is not None else None


def collecter(
    http: HttpClient | None = None,
    *,
    horizon_heures: float = 48.0,
    inclure_live: bool = True,
) -> dict:
    """Collecte pré-match, props et live Pinnacle pour les sports majeurs."""
    t0 = time.monotonic()
    client = http or HttpClient(timeout=25.0)
    base = _base_api()
    cle = _lire_cle(client)
    entetes = {"X-API-Key": cle, "Referer": "https://www.pinnacle.com/"}

    maintenant_dt = datetime.now(timezone.utc)
    maintenant = maintenant_dt.isoformat(timespec="seconds")
    limite_futur = maintenant_dt + timedelta(hours=horizon_heures)

    prematch: list[dict] = []
    live: list[dict] = []
    props: list[dict] = []
    matchs: dict[str, dict] = {}
    erreurs: list[str] = []

    for sid, sport in SPORTS.items():
        code_m, matchups, _h, err_m = client.get_json(
            f"{base}/sports/{sid}/matchups?withSpecials=true",
            headers=entetes,
            timeout=25.0,
        )
        if err_m or not isinstance(matchups, list):
            # Repli sans specials si 403/erreur
            code_ms, matchups_s, _hs, err_ms = client.get_json(
                f"{base}/sports/{sid}/matchups",
                headers=entetes,
                timeout=20.0,
            )
            if err_ms or not isinstance(matchups_s, list):
                erreurs.append(f"{sport} matchups: {err_m or err_ms}")
                continue
            matchups = matchups_s

        par_id = {m["id"]: m for m in matchups if isinstance(m, dict) and m.get("id") is not None}
        for m in matchups:
            if m.get("type") == "matchup" and not m.get("parentId"):
                dom, ext = _equipes(m)
                debut_dt = instant_utc(m.get("startTime"))
                if dom and ext:
                    matchs[f"pinnacle|{m['id']}"] = {
                        "sport": sport,
                        "ligue": (m.get("league") or {}).get("name"),
                        "domicile": dom,
                        "exterieur": ext,
                        "debut": debut_dt.isoformat() if debut_dt else None,
                        "is_live": bool(m.get("isLive")),
                    }

        # Marchés pré-match (essaie plusieurs orthographes de cache si 403 Cloudflare)
        marches = None
        err_p = None
        for ortho in (
            "?primaryOnly=false&withSpecials=true",
            "?primaryOnly=false",
            "?withSpecials=true",
            "?withSpecials=true&primaryOnly=false",
            "",
        ):
            _cm, doc_m, _hm, err_m2 = client.get_json(
                f"{base}/sports/{sid}/markets/straight{ortho}",
                headers=entetes,
                timeout=25.0,
            )
            if isinstance(doc_m, list):
                marches = doc_m
                err_p = None
                break
            err_p = err_m2
        if isinstance(marches, list):
            for mk in marches:
                if not isinstance(mk, dict):
                    continue
                statut = mk.get("status")
                if statut is not None and statut != "open":
                    continue
                mu = par_id.get(mk.get("matchupId"))
                if not isinstance(mu, dict) or mu.get("isLive"):
                    continue
                parent = par_id.get(mu.get("parentId")) if mu.get("parentId") else mu
                if not isinstance(parent, dict):
                    continue
                debut_dt = instant_utc(parent.get("startTime"))
                if debut_dt is not None and (debut_dt < maintenant_dt - timedelta(minutes=15) or debut_dt > limite_futur):
                    continue
                if mu.get("type") == "matchup":
                    prematch.extend(_parser_match_market(mu, mk, par_id, sport, maintenant, False))
                elif mu.get("type") == "special":
                    spec_lignes = _parser_special(mu, mk, par_id, sport, maintenant)
                    for sl in spec_lignes:
                        if str(sl.get("marche", "")).startswith("JOUEUR:"):
                            props.append(sl)
                        else:
                            prematch.extend([sl])
        elif err_p:
            erreurs.append(f"{sport} straight: {err_p}")

        # Marchés live (récupère aussi /matchups/live car les matchs en cours ne sont pas tous dans /matchups pré-match)
        if inclure_live and sid in SPORTS_LIVE:
            _cml, matchups_live, _hml, _errml = client.get_json(
                f"{base}/sports/{sid}/matchups/live",
                headers=entetes,
                timeout=12.0,
            )
            if isinstance(matchups_live, list):
                for ml in matchups_live:
                    if not isinstance(ml, dict) or ml.get("id") is None:
                        continue
                    ml_copy = dict(ml)
                    ml_copy["isLive"] = True
                    par_id[ml["id"]] = ml_copy
                    p_obj = ml_copy.get("parent")
                    if isinstance(p_obj, dict) and p_obj.get("id") is not None and p_obj["id"] not in par_id:
                        p_copy = dict(p_obj)
                        if not p_copy.get("league") and ml_copy.get("league"):
                            p_copy["league"] = ml_copy["league"]
                        par_id[p_obj["id"]] = p_copy
                    if ml_copy.get("type") == "matchup":
                        ref_m = par_id.get(ml_copy.get("parentId")) if ml_copy.get("parentId") else ml_copy
                        if not isinstance(ref_m, dict):
                            ref_m = ml_copy
                        ref_id = ref_m.get("id") or ml["id"]
                        dom_l, ext_l = _equipes(ref_m)
                        deb_l = instant_utc(ref_m.get("startTime") or ml_copy.get("startTime"))
                        if dom_l and ext_l and f"pinnacle|{ref_id}" not in matchs:
                            matchs[f"pinnacle|{ref_id}"] = {
                                "sport": sport,
                                "ligue": ((ref_m.get("league") or ml_copy.get("league") or {}).get("name")),
                                "domicile": dom_l,
                                "exterieur": ext_l,
                                "debut": deb_l.isoformat() if deb_l else None,
                                "is_live": True,
                            }

            marches_live = None
            err_l = None
            for ortho_l in ("", "?primaryOnly=false", "?withSpecials=false"):
                _cl, doc_l, _hl, err_l2 = client.get_json(
                    f"{base}/sports/{sid}/markets/live/straight{ortho_l}",
                    headers=entetes,
                    timeout=12.0,
                )
                if isinstance(doc_l, list):
                    marches_live = doc_l
                    err_l = None
                    break
                err_l = err_l2
            if isinstance(marches_live, list):
                for mk in marches_live:
                    if not isinstance(mk, dict):
                        continue
                    if mk.get("status") not in (None, "open"):
                        continue
                    mu = par_id.get(mk.get("matchupId"))
                    if not isinstance(mu, dict) or (not mu.get("isLive") and mu.get("status") != "started"):
                        continue
                    if mu.get("type") == "matchup":
                        live.extend(_parser_match_market(mu, mk, par_id, sport, maintenant, True))
            elif err_l:
                erreurs.append(f"{sport} live: {err_l}")

    _ajouter_probas(prematch)
    _ajouter_probas(live)
    _ajouter_probas(props)

    return {
        "prematch": prematch,
        "live": live,
        "props": props,
        "matchs": matchs,
        "sante": {
            "source": "Pinnacle",
            "ok": len(prematch) > 0,
            "nb_items": len(prematch) + len(live) + len(props),
            "details": f"{len(prematch)} pré-match, {len(live)} live, {len(props)} props",
            "erreurs": erreurs[:6],
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
