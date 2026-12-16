"""Collecteur Props US (FanDuel + DraftKings) et miroir optionnel props cotes-value."""
from __future__ import annotations

import logging
import os
import re
import time
from datetime import datetime, timezone

from ..correspondance import cle_joueur, instant_utc
from ..http import HttpClient
from ..marge import marge, proba_justes

logger = logging.getLogger(__name__)

FD_HOST = "https://sbapi.oh.sportsbook.fanduel.com/api"
FD_AK = "FhMFpcPWXMeyZxOx"
FD_PAGES = {"basket": "nba", "hockey": "nhl"}
FD_ONGLETS = {
    "basket": ("player-points", "player-rebounds", "player-assists", "player-threes"),
    "hockey": ("player-shots", "player-points", "player-goals"),
}

DK_HOST = "https://sportsbook-nash.draftkings.com/api/sportscontent/dkusnj/v1"
DK_PROPS = {
    "basket": ((42648, 1215, 12488, "Points"), (42648, 1216, 12492, "Rebounds"),
               (42648, 1217, 12495, "Assists"), (42648, 1218, 12497, "ThreePoints")),
    "hockey": ((42133, 1189, 12040, "ShotsOnGoal"), (42133, 1675, 16213, "HockeyPoints"),
               (42133, 1676, 16215, "HockeyAssists")),
}

URL_PROPS_COTES_VALUE = "https://raw.githubusercontent.com/Matttgic/cotes-value/donnees/props_joueurs.json"


def _americaine_vers_dec(p) -> float | None:
    try:
        v = float(p)
    except (TypeError, ValueError):
        return None
    if v == 0:
        return None
    c = 1.0 + v / 100.0 if v > 0 else 1.0 + 100.0 / abs(v)
    return round(c, 4) if c > 1.0 else None


def _stat_fd(texte: str, sport: str) -> str | None:
    brut = str(texte or "")
    if "&" in brut or "+" in brut or "/" in brut:
        return None
    bas = re.sub(r"[^a-z0-9]+", " ", brut.lower()).strip()
    mots = set(bas.split())
    if mots & {
        "1st", "2nd", "3rd", "4th", "quarter", "half", "period",
        "pra", "double", "triple", "steal", "steals", "block", "blocks", "blocked",
        "turnover", "turnovers", "save", "saves", "offensive", "defensive",
        "first", "last",
    }:
        return None
    if "field goal" in bas or "free throw" in bas:
        return None
    familles: list[str] = []
    if "three" in bas or "3 pointer" in bas or "made threes" in bas or "3pt" in mots:
        familles.append("ThreePoints")
    if "rebound" in bas or "reb" in mots or "rebs" in mots:
        familles.append("Rebounds")
    if "assist" in bas or "ast" in mots or "asts" in mots:
        familles.append("HockeyAssists" if sport == "hockey" else "Assists")
    if "shot" in bas or "sog" in mots:
        familles.append("ShotsOnGoal")
    bas_sans_sog = re.sub(r"\bshots?\s+on\s+goals?\b", "", bas)
    if "goal" in bas_sans_sog:
        familles.append("Goals")
    bas_sans_3pt = re.sub(r"\b3\s*pointers?\b|\bthree\s*pointers?\b|\bmade\s*threes\b|\b3\s*pts?\b", "", bas)
    if "point" in bas_sans_3pt or "pts" in bas_sans_3pt.split():
        familles.append("HockeyPoints" if sport == "hockey" else "Points")
    if len(familles) != 1:
        return None
    return familles[0]


def _equipes_us(nom: str) -> tuple[str, str] | None:
    if " @ " in nom:
        ext, dom = nom.split(" @ ", 1)
        return dom.strip(), ext.strip()
    for sep in (" vs ", " v "):
        if sep in nom.lower():
            idx = nom.lower().index(sep)
            return nom[:idx].strip(), nom[idx + len(sep):].strip()
    return None


def _collecter_fanduel(client: HttpClient, maintenant_dt: datetime) -> tuple[list[dict], list[str]]:
    lignes: list[dict] = []
    erreurs: list[str] = []
    moment = maintenant_dt.isoformat(timespec="seconds")

    for sport, page_id in FD_PAGES.items():
        code, doc, _h, err = client.get_json(
            f"{FD_HOST}/content-managed-page",
            params={"page": "CUSTOM", "customPageId": page_id, "_ak": FD_AK, "timezone": "America/New_York"},
            timeout=10.0,
        )
        if err or code != 200 or not isinstance(doc, dict):
            erreurs.append(f"FanDuel {page_id}: {err or code}")
            continue

        # Extrait événements à venir
        events: dict[str, dict] = {}
        stack = [doc]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                eid = cur.get("eventId")
                nm = str(cur.get("name") or cur.get("eventName") or "").strip()
                if eid is not None and nm and ("@" in nm or " v " in nm.lower()):
                    if "(" not in nm and not any(w in nm.lower() for w in ("winner", "champion", "futures")):
                        eq = _equipes_us(nm)
                        deb = instant_utc(cur.get("openDate") or cur.get("startTime"))
                        if eq and deb and deb > maintenant_dt:
                            events[str(eid)] = {"domicile": eq[0], "exterieur": eq[1], "debut": deb.isoformat()}
                stack.extend(cur.values())
            elif isinstance(cur, list):
                stack.extend(cur)

        for eid, ev_info in list(events.items())[:8]:
            for tab in FD_ONGLETS[sport]:
                c_ev, d_ev, _he, _ee = client.get_json(
                    f"{FD_HOST}/event-page",
                    params={"_ak": FD_AK, "eventId": eid, "tab": tab},
                    timeout=8.0,
                )
                if c_ev != 200 or not isinstance(d_ev, dict):
                    continue
                mkts = ((d_ev.get("attachments") or {}).get("markets") or {})
                mkt_list = list(mkts.values()) if isinstance(mkts, dict) else (mkts if isinstance(mkts, list) else [])
                for m in mkt_list:
                    if not isinstance(m, dict):
                        continue
                    titre = str(m.get("marketName") or "").strip()
                    if " - " not in titre:
                        continue
                    joueur, stat_txt = [p.strip() for p in titre.split(" - ", 1)]
                    joueur = re.sub(r"\s*\([^)]*\)\s*$", "", joueur).strip()
                    stat = _stat_fd(stat_txt, sport)
                    if not joueur or not stat or not cle_joueur(joueur):
                        continue
                    paire: dict[str, tuple[float, float]] = {}
                    for r in m.get("runners") or []:
                        if not isinstance(r, dict):
                            continue
                        rn = str(r.get("runnerName") or "").strip().lower()
                        rt = str((r.get("result") or {}).get("type") or "").upper()
                        iss = "PLUS" if (rn.startswith("over") or rt == "OVER") else (
                            "MOINS" if (rn.startswith("under") or rt == "UNDER") else None
                        )
                        if not iss:
                            continue
                        w = r.get("winRunnerOdds") or {}
                        dec = (w.get("decimalDisplayOdds") or {}).get("decimalOdds") or (
                            (w.get("trueOdds") or {}).get("decimalOdds") or {}
                        ).get("decimalOdds")
                        cote = float(dec) if isinstance(dec, (int, float)) and dec > 1.0 else _americaine_vers_dec(
                            (w.get("americanDisplayOdds") or {}).get("americanOdds")
                        )
                        lg = r.get("handicap") if r.get("handicap") is not None else m.get("handicap")
                        try:
                            lg_f = float(lg)
                        except (TypeError, ValueError):
                            lg_f = None
                        if cote and lg_f is not None:
                            paire[iss] = (lg_f, cote)
                    if set(paire) != {"PLUS", "MOINS"} or round(paire["PLUS"][0], 2) != round(paire["MOINS"][0], 2):
                        continue
                    probs = proba_justes([paire["PLUS"][1], paire["MOINS"][1]], complet=True)
                    if not probs:
                        continue
                    for iss, pi in zip(("PLUS", "MOINS"), probs):
                        lg_f, cote = paire[iss]
                        lignes.append({
                            "source": "fanduel",
                            "sport": sport,
                            "match_id": f"fanduel|{eid}",
                            "domicile": ev_info["domicile"],
                            "exterieur": ev_info["exterieur"],
                            "debut": ev_info["debut"],
                            "marche": f"JOUEUR:{stat}",
                            "joueur": joueur,
                            "cle_joueur": cle_joueur(joueur),
                            "ligne": lg_f,
                            "issue": iss,
                            "cote": round(cote, 4),
                            "proba_juste": round(pi, 6),
                            "cote_juste": round(1.0 / pi, 4),
                            "collecte": moment,
                        })
    return lignes, erreurs


def _collecter_draftkings(client: HttpClient, maintenant_dt: datetime) -> tuple[list[dict], list[str]]:
    if os.environ.get("SOURCE_DRAFTKINGS", "oui").lower() in ("off", "non", "0"):
        return [], []
    dk_client = HttpClient(timeout=4.0, retries=0)
    lignes: list[dict] = []
    erreurs: list[str] = []
    moment = maintenant_dt.isoformat(timespec="seconds")

    for sport, cats in DK_PROPS.items():
        for ligue_id, cat_id, sub_id, stat in cats:
            code, doc, _h, err = dk_client.get_json(
                f"{DK_HOST}/leagues/{ligue_id}/categories/{cat_id}/subcategories/{sub_id}",
                timeout=4.0,
                use_cffi=True,
            )
            if err or code != 200 or not isinstance(doc, dict):
                erreurs.append(f"DK {stat}: {err or code}")
                return lignes, erreurs
            events = {}
            for ev in doc.get("events") or []:
                roles = {p.get("venueRole"): str(p.get("name") or "").strip() for p in (ev.get("participants") or [])}
                deb = instant_utc(ev.get("startEventDate"))
                if roles.get("Home") and roles.get("Away") and deb and deb > maintenant_dt:
                    events[str(ev["id"])] = {
                        "domicile": roles["Home"],
                        "exterieur": roles["Away"],
                        "debut": deb.isoformat(),
                    }
            par_mkt: dict[str, list[dict]] = {}
            for s in doc.get("selections") or []:
                if isinstance(s, dict) and s.get("marketId") is not None:
                    par_mkt.setdefault(str(s["marketId"]), []).append(s)
            for m in doc.get("markets") or []:
                eid = str(m.get("eventId") or "")
                if eid not in events:
                    continue
                sels = par_mkt.get(str(m.get("id")), [])
                if len(sels) != 2:
                    continue
                by_role = {s.get("outcomeType"): s for s in sels}
                if set(by_role) != {"Over", "Under"}:
                    continue
                ov, un = by_role["Over"], by_role["Under"]
                c_ov, c_un = ov.get("trueOdds"), un.get("trueOdds")
                pts = ov.get("points")
                if not isinstance(c_ov, (int, float)) or not isinstance(c_un, (int, float)) or pts != un.get("points"):
                    continue
                joueurs = [p.get("name") for p in (ov.get("participants") or []) if p.get("type") == "Player"]
                if not joueurs or pts is None:
                    continue
                joueur = str(joueurs[0]).strip()
                probs = proba_justes([float(c_ov), float(c_un)], complet=True)
                if not probs:
                    continue
                ev_info = events[eid]
                for iss, c, pi in zip(("PLUS", "MOINS"), (float(c_ov), float(c_un)), probs):
                    lignes.append({
                        "source": "draftkings",
                        "sport": sport,
                        "match_id": f"draftkings|{eid}",
                        "domicile": ev_info["domicile"],
                        "exterieur": ev_info["exterieur"],
                        "debut": ev_info["debut"],
                        "marche": f"JOUEUR:{stat}",
                        "joueur": joueur,
                        "cle_joueur": cle_joueur(joueur),
                        "ligne": float(pts),
                        "issue": iss,
                        "cote": round(c, 4),
                        "proba_juste": round(pi, 6),
                        "cote_juste": round(1.0 / pi, 4),
                        "collecte": moment,
                    })
    return lignes, erreurs


def _collecter_cotes_value_props(client: HttpClient) -> list[dict]:
    """Lit optionnellement les props français (Winamax/Unibet) déjà collectés sur cotes-value/donnees."""
    code, doc, _h, err = client.get_json(URL_PROPS_COTES_VALUE, timeout=6.0)
    if err or code != 200 or not isinstance(doc, dict):
        return []
    out = []
    for l in doc.get("lignes") or []:
        if not isinstance(l, dict):
            continue
        if l.get("bookmaker") in ("Winamax", "Unibet", "Betclic", "NetBet") and l.get("cote"):
            out.append(l)
    return out


def collecter(http: HttpClient | None = None) -> dict:
    t0 = time.monotonic()
    client = http or HttpClient(timeout=10.0)
    maintenant_dt = datetime.now(timezone.utc)

    fd_lignes, fd_err = _collecter_fanduel(client, maintenant_dt)
    dk_lignes, dk_err = _collecter_draftkings(client, maintenant_dt)
    cv_fr_props = _collecter_cotes_value_props(client)

    return {
        "us_refs": fd_lignes + dk_lignes,
        "fr_cotes_value": cv_fr_props,
        "sante": {
            "source": "Props US (FD/DK)",
            "ok": len(fd_lignes) > 0 or len(dk_lignes) > 0,
            "nb_items": len(fd_lignes) + len(dk_lignes),
            "details": f"FanDuel={len(fd_lignes)}, DraftKings={len(dk_lignes)}, FR(cotes-value)={len(cv_fr_props)}",
            "erreurs": (fd_err + dk_err)[:6],
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
