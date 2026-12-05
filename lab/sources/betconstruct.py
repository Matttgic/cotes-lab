"""Collecteur multi-sites BetConstruct Swarm WebSocket : OlyBet.fr & Vbet.fr (agréés ANJ).

Collecte sur un même protocole rapide et borné :
- Matchs pré-match (Foot, Tennis, Basket NBA, Hockey NHL)
- Marchés standards (1N2, Vainqueur, Totaux, Handicaps, BTTS, Scores exacts)
- Marchés dérivés & SGP (Win to Nil, Result+BTTS, Result+O2.5, DC+BTTS, DC+O2.5)
- Marché dédié Early Payout +2 buts (``MatchResultEP``)
- Matchs Live strictement en état de PAUSE confirmé (mi-temps, inter-tiers, pause).
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from ..correspondance import normaliser_nom
from .winamax import recevoir_borne

SITES: dict[str, dict[str, Any]] = {
    "olybet": {
        "bookmaker": "OlyBet",
        "url": "wss://eu-swarm-reverse.betconstruct.com/",
        "origin": "https://sports.olybet.fr",
        "site_id": 18769041,
    },
    "vbet": {
        "bookmaker": "Vbet",
        "url": "wss://swarm-2.vbet.fr",
        "origin": "https://www.vbet.fr",
        "site_id": 277,
    },
}

_SPORTS_BC = {
    "Soccer": "football",
    "Tennis": "tennis",
    "Basketball": "basket",
    "IceHockey": "hockey",
}

_TYPES_MKT = [
    "P1XP2",
    "P1P2",
    "OverUnder",
    "AsianHandicap",
    "BothTeamsToScore",
    "CorrectScore",
    "Team1ToWinToNil",
    "Team2ToWinToNil",
    "OutcomeandBothTeamToScore",
    "OutcomeAndTotal25",
    "DoubleChanceAndBothTeamToScore",
    "MatchResultEP",
    "MatchTotal",
    "MatchTotal2",
    "MatchHandicap",
    "MatchHandicap2",
]

_MOTS_PAUSE = ("half_time", "halftime", "break", "intermission", "pause", "timeout")


def _float_cote(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 4) if f > 1.0 else None


def _float_ligne(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return round(float(v), 3)
    except (TypeError, ValueError):
        return None


def _iso_depuis_ts(ts: Any) -> str | None:
    try:
        return datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def parser_marches_betconstruct(
    bookmaker: str,
    sport: str,
    game: dict[str, Any],
    markets: dict[str, dict] | list[dict],
    ligue: str = "",
    is_live: bool = False,
    pause_statut: str | None = None,
    score_live: str | None = None,
) -> tuple[list[dict], list[dict]]:
    """Normalise les marchés BetConstruct d'un match en ``(lignes, sgps)`` compatibles cotes-lab."""
    dom = str(game.get("team1_name") or "").strip()
    ext = str(game.get("team2_name") or "").strip()
    if not dom or not ext:
        return [], []
    dom_n, ext_n = normaliser_nom(dom), normaliser_nom(ext)
    gid = game.get("id")
    mid = f"{bookmaker.lower()}|{gid}"
    debut_iso = _iso_depuis_ts(game.get("start_ts"))

    mkt_list = list(markets.values()) if isinstance(markets, dict) else (markets if isinstance(markets, list) else [])
    lignes: list[dict] = []
    sgps: list[dict] = []

    base_row = {
        "sport": sport,
        "ligue": ligue,
        "match_id": mid,
        "domicile": dom,
        "exterieur": ext,
        "debut": debut_iso,
        "bookmaker": bookmaker,
        "is_live": is_live,
    }
    if pause_statut:
        base_row["pause_statut"] = pause_statut
    if score_live:
        base_row["score_live"] = score_live

    for m in mkt_list:
        if not isinstance(m, dict):
            continue
        tp = str(m.get("type") or "").strip()
        base_val = _float_ligne(m.get("base"))
        evs = (m.get("event") or {}).values() if isinstance(m.get("event"), dict) else (m.get("event") or [])

        # 1. Standards : 1N2, Vainqueur, Totaux, Handicaps, BTTS
        if tp == "P1XP2":
            per = "TEMPS_REG" if sport == "hockey" else "MATCH"
            for ev in evs:
                c = _float_cote(ev.get("price"))
                iss = {"P1": "DOM", "W1": "DOM", "X": "NUL", "Draw": "NUL", "P2": "EXT", "W2": "EXT"}.get(str(ev.get("type") or ""))
                if not iss:
                    nm = str(ev.get("name") or "").strip().lower()
                    iss = "NUL" if nm in ("nul", "x", "match nul") else ("DOM" if nm == dom.lower() else ("EXT" if nm == ext.lower() else None))
                if c and iss:
                    lignes.append({**base_row, "marche": "RESULTAT_1N2", "periode": per, "ligne": None, "issue": iss, "cote": c})

        elif tp == "P1P2":
            for ev in evs:
                c = _float_cote(ev.get("price"))
                etp = str(ev.get("type") or "")
                iss = {"P1": "DOM", "W1": "DOM", "P2": "EXT", "W2": "EXT"}.get(etp)
                if not iss:
                    nm = str(ev.get("name") or "").strip().lower()
                    iss = "DOM" if nm == dom.lower() else ("EXT" if nm == ext.lower() else None)
                if c and iss:
                    lignes.append({**base_row, "marche": "VAINQUEUR", "periode": "MATCH", "ligne": None, "issue": iss, "cote": c})

        elif tp in ("OverUnder", "MatchTotal", "MatchTotal2"):
            if base_val is None:
                continue
            for ev in evs:
                c = _float_cote(ev.get("price"))
                etp = str(ev.get("type") or "").lower()
                nm = str(ev.get("name") or "").lower()
                iss = "PLUS" if (etp == "over" or "plus" in nm) else ("MOINS" if (etp == "under" or "moins" in nm) else None)
                if c and iss:
                    lignes.append({**base_row, "marche": "TOTAL", "periode": "MATCH", "ligne": base_val, "issue": iss, "cote": c})

        elif tp in ("AsianHandicap", "MatchHandicap", "MatchHandicap2"):
            if base_val is None:
                continue
            for ev in evs:
                c = _float_cote(ev.get("price"))
                etp = str(ev.get("type") or "").lower()
                iss = "DOM" if etp == "home" else ("EXT" if etp == "away" else None)
                if c and iss:
                    lignes.append({**base_row, "marche": "HANDICAP", "periode": "MATCH", "ligne": base_val, "issue": iss, "cote": c})

        elif tp == "BothTeamsToScore":
            for ev in evs:
                c = _float_cote(ev.get("price"))
                etp = str(ev.get("type") or "").lower()
                nm = str(ev.get("name") or "").strip().lower()
                iss = "YES" if (etp == "yes" or nm == "oui") else ("NO" if (etp == "no" or nm == "non") else None)
                if c and iss:
                    lignes.append({**base_row, "marche": "BOTH_TEAMS_TO_SCORE", "periode": "MATCH", "ligne": None, "issue": iss, "cote": c})

        # 2. Early Payout +2 buts explicite (MatchResultEP)
        elif tp == "MatchResultEP" and sport == "football":
            for ev in evs:
                c = _float_cote(ev.get("price"))
                nm = str(ev.get("name") or "").strip()
                iss = "DOM" if nm == "W1" else ("EXT" if nm == "W2" else None)
                if c and iss:
                    lignes.append({
                        **base_row,
                        "bookmaker": f"{bookmaker} (EP +2)",
                        "marche": "EARLY_PAYOUT_2BUTS_BOOK",
                        "periode": "MATCH",
                        "ligne": 2.0,
                        "issue": iss,
                        "cote": c,
                        "ep_inclus": True,
                    })

        # 3. Dérivés & SGP Football
        elif tp == "Team1ToWinToNil" and sport == "football":
            for ev in evs:
                c = _float_cote(ev.get("price"))
                if c and str(ev.get("type") or "").lower() == "yes":
                    lignes.append({**base_row, "marche": "WIN_TO_NIL", "periode": "MATCH", "ligne": None, "issue": "DOM", "cote": c, "critere": f"{dom} gagne sans concéder"})

        elif tp == "Team2ToWinToNil" and sport == "football":
            for ev in evs:
                c = _float_cote(ev.get("price"))
                if c and str(ev.get("type") or "").lower() == "yes":
                    lignes.append({**base_row, "marche": "WIN_TO_NIL", "periode": "MATCH", "ligne": None, "issue": "EXT", "cote": c, "critere": f"{ext} gagne sans concéder"})

        elif tp == "OutcomeandBothTeamToScore" and sport == "football":
            map_ob = {
                "W1And(BothToScore-Yes)": ("RESULTAT_BTTS", "DOM_YES", ("SGP_RESULT_BTTS", "DOM")),
                "W2And(BothToScore-Yes)": ("RESULTAT_BTTS", "EXT_YES", ("SGP_RESULT_BTTS", "EXT")),
                "W1And(BothToScore-No)": ("WIN_TO_NIL", "DOM", None),
                "W2And(BothToScore-No)": ("WIN_TO_NIL", "EXT", None),
            }
            for ev in evs:
                c = _float_cote(ev.get("price"))
                entry = map_ob.get(str(ev.get("type") or ""))
                if c and entry:
                    m_nom, iss_nom, sgp_info = entry
                    crit = str(ev.get("name") or "")
                    lignes.append({**base_row, "marche": m_nom, "periode": "MATCH", "ligne": None, "issue": iss_nom, "cote": c, "critere": crit})
                    if sgp_info:
                        sgps.append({**base_row, "marche": sgp_info[0], "issue": sgp_info[1], "cote": c, "critere": crit})

        elif tp == "OutcomeAndTotal25" and sport == "football":
            map_ot = {
                "W1Over": ("RESULTAT_OVER25", "DOM_OVER25", ("SGP_RESULT_OVER25", "DOM")),
                "W2Over": ("RESULTAT_OVER25", "EXT_OVER25", ("SGP_RESULT_OVER25", "EXT")),
                "1XOver": ("DC_OVER25", "DC_1X_OVER25", None),
                "X2Over": ("DC_OVER25", "DC_X2_OVER25", None),
            }
            for ev in evs:
                c = _float_cote(ev.get("price"))
                entry = map_ot.get(str(ev.get("type") or ""))
                if c and entry:
                    m_nom, iss_nom, sgp_info = entry
                    crit = str(ev.get("name") or "")
                    lignes.append({**base_row, "marche": m_nom, "periode": "MATCH", "ligne": None, "issue": iss_nom, "cote": c, "critere": crit})
                    if sgp_info:
                        sgps.append({**base_row, "marche": sgp_info[0], "issue": sgp_info[1], "cote": c, "critere": crit})

        elif tp == "DoubleChanceAndBothTeamToScore" and sport == "football":
            for ev in evs:
                c = _float_cote(ev.get("price"))
                nm_n = normaliser_nom(str(ev.get("name") or ""))
                if not c or "oui" not in nm_n:
                    continue
                if "nul" in nm_n and dom_n and dom_n in nm_n:
                    lignes.append({**base_row, "marche": "DC_BTTS", "periode": "MATCH", "ligne": None, "issue": "DC_1X_YES", "cote": c, "critere": str(ev.get("name") or "")})
                elif "nul" in nm_n and ext_n and ext_n in nm_n:
                    lignes.append({**base_row, "marche": "DC_BTTS", "periode": "MATCH", "ligne": None, "issue": "DC_X2_YES", "cote": c, "critere": str(ev.get("name") or "")})

        elif tp == "CorrectScore" and sport == "football":
            for ev in evs:
                c = _float_cote(ev.get("price"))
                nm = str(ev.get("name") or "").strip().replace(":", "-")
                if c and "-" in nm and all(p.strip().isdigit() for p in nm.split("-", 1)):
                    lignes.append({**base_row, "marche": "CORRECT_SCORE", "periode": "MATCH", "ligne": None, "issue": nm.replace(" ", ""), "cote": c})

    return lignes, sgps


def _ws_req(ws: Any, payload: dict[str, Any], fin: float) -> dict:
    rid = str(payload.get("rid") or "r")
    ws.send_str(json.dumps(payload, separators=(",", ":")))
    for _ in range(8):
        txt = recevoir_borne(ws, fin)
        try:
            doc = json.loads(txt)
        except ValueError:
            continue
        if isinstance(doc, dict) and str(doc.get("rid") or "") == rid:
            return doc
    return {}


def collecter_site(site_cle: str, horizon_heures: float = 48.0, timeout_s: float = 18.0) -> dict[str, Any]:
    """Collecte un site BetConstruct (``olybet`` ou ``vbet``) avec budget borné."""
    cfg = SITES[site_cle]
    bookmaker = cfg["bookmaker"]
    t0 = time.monotonic()
    fin = t0 + max(6.0, timeout_s)
    lignes: list[dict] = []
    sgps: list[dict] = []
    live_pauses: list[dict] = []
    erreurs: list[str] = []
    nb_matchs = 0

    ws = None
    try:
        from curl_cffi.requests import Session

        sess = Session(impersonate="chrome")
        ws = sess.ws_connect(cfg["url"], headers={"Origin": cfg["origin"]}, timeout=min(7.0, timeout_s))
        ses_rep = _ws_req(
            ws,
            {"command": "request_session", "params": {"site_id": cfg["site_id"], "language": "fra", "source": 42}, "rid": "ses"},
            min(fin, time.monotonic() + 5.0),
        )
        if ses_rep.get("code") != 0:
            raise OSError(f"request_session code={ses_rep.get('code')}")

        maintenant_ts = int(time.time())
        max_ts = int(maintenant_ts + horizon_heures * 3600)

        # 1. Liste des matchs pré-match
        rep_games = _ws_req(
            ws,
            {
                "command": "get",
                "params": {
                    "source": "betting",
                    "what": {
                        "sport": ["alias"],
                        "competition": ["name"],
                        "game": ["id", "team1_name", "team2_name", "start_ts", "markets_count"],
                    },
                    "where": {
                        "sport": {"alias": {"@in": list(_SPORTS_BC.keys())}},
                        "game": {"type": 0, "start_ts": {"@gt": maintenant_ts, "@lt": max_ts}},
                    },
                },
                "rid": "games",
            },
            min(fin, time.monotonic() + 6.0),
        )
        jeux_par_id: dict[int, tuple[str, str, dict]] = {}
        data_sp = (((rep_games.get("data") or {}).get("data") or {}).get("sport") or {})
        for sp in data_sp.values():
            if not isinstance(sp, dict):
                continue
            sport_norm = _SPORTS_BC.get(str(sp.get("alias") or ""))
            if not sport_norm:
                continue
            for comp in (sp.get("competition") or {}).values():
                if not isinstance(comp, dict):
                    continue
                ligue = str(comp.get("name") or "")
                for g in (comp.get("game") or {}).values():
                    if isinstance(g, dict) and g.get("id") and g.get("team1_name") and g.get("team2_name"):
                        jeux_par_id[int(g["id"])] = (sport_norm, ligue, g)

        # Priorise par date de départ (au max 100 matchs pour rester < 10s)
        jeux_tries = sorted(jeux_par_id.items(), key=lambda x: float(x[1][2].get("start_ts") or 0.0))[:100]
        nb_matchs = len(jeux_tries)

        # 2. Lots de marchés pré-match filtrés
        for b_idx in range(0, len(jeux_tries), 25):
            if time.monotonic() >= fin - 3.5:
                break
            batch = jeux_tries[b_idx:b_idx + 25]
            batch_ids = [gid for gid, _ in batch]
            try:
                rep_m = _ws_req(
                    ws,
                    {
                        "command": "get",
                        "params": {
                            "source": "betting",
                            "what": {
                                "game": ["id", "team1_name", "team2_name", "start_ts"],
                                "market": ["type", "name", "base"],
                                "event": ["name", "type", "price"],
                            },
                            "where": {
                                "game": {"id": {"@in": batch_ids}},
                                "market": {"type": {"@in": _TYPES_MKT}},
                            },
                        },
                        "rid": f"b{b_idx}",
                    },
                    min(fin, time.monotonic() + 5.0),
                )
            except TimeoutError:
                continue
            gm_data = (((rep_m.get("data") or {}).get("data") or {}).get("game") or {})
            for gid_str, gm_obj in gm_data.items():
                if not isinstance(gm_obj, dict):
                    continue
                meta = jeux_par_id.get(int(gid_str))
                if not meta:
                    continue
                sport_norm, ligue, g_info = meta
                l_g, s_g = parser_marches_betconstruct(
                    bookmaker, sport_norm, {**g_info, **gm_obj}, gm_obj.get("market") or {}, ligue=ligue
                )
                lignes.extend(l_g)
                sgps.extend(s_g)

        # 3. Matchs Live en pause
        if time.monotonic() < fin - 2.0:
            try:
                rep_live = _ws_req(
                    ws,
                    {
                        "command": "get",
                        "params": {
                            "source": "betting",
                            "what": {
                                "sport": ["alias"],
                                "game": ["id", "team1_name", "team2_name", "start_ts", "info", "stats"],
                                "market": ["type", "name", "base"],
                                "event": ["name", "type", "price"],
                            },
                            "where": {
                                "sport": {"alias": {"@in": list(_SPORTS_BC.keys())}},
                                "game": {"type": 1},
                                "market": {"type": {"@in": ["P1XP2", "P1P2", "OverUnder", "BothTeamsToScore"]}},
                            },
                        },
                        "rid": "live",
                    },
                    min(fin, time.monotonic() + 3.5),
                )
                for sp in (((rep_live.get("data") or {}).get("data") or {}).get("sport") or {}).values():
                    sport_norm = _SPORTS_BC.get(str(sp.get("alias") or ""))
                    if not sport_norm:
                        continue
                    for g in (sp.get("game") or {}).values():
                        if not isinstance(g, dict):
                            continue
                        info = g.get("info") or {}
                        st = str(info.get("current_game_state") or "").lower()
                        if not any(m in st for m in _MOTS_PAUSE):
                            continue
                        s1 = info.get("score1")
                        s2 = info.get("score2")
                        sc_txt = f"{s1}-{s2}" if s1 is not None and s2 is not None else "?"
                        l_lv, _ = parser_marches_betconstruct(
                            f"{bookmaker} Live",
                            sport_norm,
                            g,
                            g.get("market") or {},
                            is_live=True,
                            pause_statut=st,
                            score_live=sc_txt,
                        )
                        live_pauses.extend(l_lv)
            except TimeoutError:
                pass

    except Exception as exc:  # noqa: BLE001
        erreurs.append(f"{type(exc).__name__}: {str(exc)[:110]}")
    finally:
        try:
            if ws is not None:
                ws.close()
        except Exception:  # noqa: BLE001
            pass

    return {
        "lignes": lignes,
        "sgps": sgps,
        "live_pauses": live_pauses,
        "sante": {
            "source": f"{bookmaker} Swarm",
            "ok": len(lignes) > 0,
            "nb_items": len(lignes) + len(sgps) + len(live_pauses),
            "details": f"{nb_matchs} matchs, {len(lignes)} lignes, {len(sgps)} SGP, {len(live_pauses)} pauses live",
            "erreurs": erreurs,
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
