"""Moteur de règlement automatique des paris papier (FDJ, PMU Turf, Sports via ESPN)."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from ..correspondance import instant_utc, memes_joueurs, memes_matchs, normaliser_nom
from ..http import HttpClient
from .pmu_turf import lire_rapports_definitifs

logger = logging.getLogger(__name__)

ESPN_SCOREBOARDS = {
    "football": ["soccer/all"],
    "basket": ["basketball/nba", "basketball/mens-college-basketball"],
    "hockey": ["hockey/nhl"],
    "tennis": ["tennis/atp", "tennis/wta"],
}

LIVESCORE_SPORTS = {
    "football": "soccer",
    "basket": "basketball",
    "hockey": "hockey",
    "tennis": "tennis",
}

_LS_FINIS_PAR_SPORT = {
    "football": {"FT", "AET", "AP"},
    "basket": {"FT", "OT", "AOT"},
    "hockey": {"FT", "OT", "AOT", "AP", "SO"},
    "tennis": {"FT", "AET"},
}

_LS_RETIRED = {
    "RET.", "RET", "WO", "W.O.", "CANC.", "CANC",
    "POSTP.", "POSTP", "ABAND.", "ABAND", "AW", "AWRD.",
}


def _fetch_espn_scoreboard(
    http: HttpClient,
    cache: dict[tuple[str, str], list[dict]],
    sport: str,
    date_yyyymmdd: str,
) -> list[dict]:
    cle = (sport, date_yyyymmdd)
    if cle in cache:
        return cache[cle]
    events: list[dict] = []
    for path in ESPN_SCOREBOARDS.get(sport, []):
        code, doc, _h, err = http.get_json(
            f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard",
            params={"dates": date_yyyymmdd},
            timeout=10.0,
        )
        if err or code != 200 or not isinstance(doc, dict):
            continue
        for ev in doc.get("events") or []:
            events.append({"_espn_path": path, **ev})
    cache[cle] = events
    return events


def _extraire_scores_espn(ev: dict, sport: str) -> dict | None:
    comps = ev.get("competitions") or []
    if not comps:
        return None
    c0 = comps[0]
    st_type = (c0.get("status") or {}).get("type") or {}
    st_name = str(st_type.get("name") or "")
    completed = bool(st_type.get("completed")) or "FINAL" in st_name
    retired = "RETIRED" in st_name or "WALKOVER" in st_name or "POSTPONED" in st_name or "CANCELED" in st_name
    if not completed and not retired:
        return None

    dom = ext = ""
    s_dom = s_ext = None
    sets_dom: list[int] = []
    sets_ext: list[int] = []

    for cp in c0.get("competitors") or []:
        if sport == "tennis":
            nm = str((cp.get("athlete") or {}).get("displayName") or (cp.get("roster") or {}).get("displayName") or "")
            ls = [int(x.get("value")) for x in (cp.get("linescores") or []) if isinstance(x.get("value"), (int, float))]
            sc = sum(1 for a in ls if a is not None) if False else None
            # Pour le tennis, order=1 est home/top, order=2 away/bottom ; winner booléen
            if cp.get("order") == 1 or cp.get("homeAway") == "home":
                dom = nm
                sets_dom = ls
                s_dom = 1 if cp.get("winner") else 0
            else:
                ext = nm
                sets_ext = ls
                s_ext = 1 if cp.get("winner") else 0
        else:
            nm = str((cp.get("team") or {}).get("displayName") or "")
            try:
                sc_val = int(float(cp.get("score")))
            except (TypeError, ValueError):
                sc_val = None
            if cp.get("homeAway") == "home":
                dom = nm
                s_dom = sc_val
            elif cp.get("homeAway") == "away":
                ext = nm
                s_ext = sc_val

    if sport == "tennis" and sets_dom and sets_ext:
        sets_gagnes_dom = sum(1 for a, b in zip(sets_dom, sets_ext) if a > b)
        sets_gagnes_ext = sum(1 for a, b in zip(sets_dom, sets_ext) if b > a)
        s_dom, s_ext = sets_gagnes_dom, sets_gagnes_ext

    return {
        "source": "espn",
        "event_id": str(ev.get("id") or ""),
        "path": ev.get("_espn_path", ""),
        "domicile": dom,
        "exterieur": ext,
        "debut": ev.get("date"),
        "s_dom": s_dom,
        "s_ext": s_ext,
        "sets_dom": sets_dom,
        "sets_ext": sets_ext,
        "retired": retired,
        "status_name": st_name,
    }


def _fetch_espn_summary(
    http: HttpClient,
    cache: dict[str, dict],
    path: str,
    event_id: str,
) -> dict:
    if event_id in cache:
        return cache[event_id]
    code, doc, _h, err = http.get_json(
        f"https://site.api.espn.com/apis/site/v2/sports/{path}/summary",
        params={"event": event_id},
        timeout=10.0,
    )
    res = doc if (not err and code == 200 and isinstance(doc, dict)) else {}
    cache[event_id] = res
    return res


def _trouver_match_espn(
    http: HttpClient,
    sb_cache: dict,
    sport: str,
    dom: str,
    ext: str,
    debut_iso: str | None,
) -> tuple[dict | None, bool]:
    deb_dt = instant_utc(debut_iso) or datetime.now(timezone.utc)
    for delta_j in (0, -1, 1):
        d_str = (deb_dt + timedelta(days=delta_j)).strftime("%Y%m%d")
        for ev in _fetch_espn_scoreboard(http, sb_cache, sport, d_str):
            sc = _extraire_scores_espn(ev, sport)
            if not sc or not sc["domicile"] or not sc["exterieur"]:
                continue
            ok, inv = memes_matchs(dom, ext, debut_iso, sc["domicile"], sc["exterieur"], sc["debut"], seuil=0.72, tolerance_heures=12.0)
            if ok:
                return sc, inv
    return None, False


def _int_ou_none(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def _fetch_livescore_date(
    http: HttpClient,
    cache: dict[tuple[str, str], list[dict]],
    sport: str,
    date_yyyymmdd: str,
) -> list[dict]:
    cle = (sport, date_yyyymmdd)
    if cle in cache:
        return cache[cle]
    ls_sport = LIVESCORE_SPORTS.get(sport)
    if not ls_sport:
        cache[cle] = []
        return []
    code, doc, _h, err = http.get_json(
        f"https://prod-public-api.livescore.com/v1/api/app/date/{ls_sport}/{date_yyyymmdd}/0",
        params={"locale": "en"},
        timeout=10.0,
    )
    if err or code != 200 or not isinstance(doc, dict):
        cache[cle] = []
        return []
    events: list[dict] = []
    for stage in doc.get("Stages") or []:
        if not isinstance(stage, dict):
            continue
        for ev in stage.get("Events") or []:
            if isinstance(ev, dict):
                events.append(ev)
    cache[cle] = events
    return events


def _extraire_scores_livescore(ev: dict, sport: str) -> dict | None:
    eps_up = str(ev.get("Eps") or "").strip().upper()
    retired = eps_up in _LS_RETIRED
    completed = eps_up in _LS_FINIS_PAR_SPORT.get(sport, {"FT"})
    if not completed and not retired:
        return None

    dom = str(((ev.get("T1") or [{}])[0]).get("Nm") or "").strip()
    ext = str(((ev.get("T2") or [{}])[0]).get("Nm") or "").strip()
    if not dom or not ext:
        return None

    esd_raw = str(ev.get("Esd") or "").strip()
    debut_iso = None
    if len(esd_raw) >= 14 and esd_raw[:14].isdigit():
        try:
            debut_iso = datetime.strptime(esd_raw[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            debut_iso = None

    tr1, tr2 = _int_ou_none(ev.get("Tr1")), _int_ou_none(ev.get("Tr2"))
    tr1_or, tr2_or = _int_ou_none(ev.get("Tr1OR")), _int_ou_none(ev.get("Tr2OR"))

    s_dom = s_ext = None
    sets_dom: list[int] = []
    sets_ext: list[int] = []

    if sport == "football":
        if tr1_or is not None and tr2_or is not None:
            s_dom, s_ext = tr1_or, tr2_or
        else:
            s_dom, s_ext = tr1, tr2
    elif sport in ("basket", "hockey"):
        s_dom, s_ext = tr1, tr2
    elif sport == "tennis":
        for i in range(1, 6):
            s1 = _int_ou_none(ev.get(f"Tr1S{i}"))
            s2 = _int_ou_none(ev.get(f"Tr2S{i}"))
            if s1 is not None and s2 is not None:
                sets_dom.append(s1)
                sets_ext.append(s2)
        if sets_dom and sets_ext:
            s_dom = sum(1 for a, b in zip(sets_dom, sets_ext) if a > b)
            s_ext = sum(1 for a, b in zip(sets_dom, sets_ext) if b > a)
        else:
            s_dom, s_ext = tr1, tr2
    else:
        s_dom, s_ext = tr1, tr2

    return {
        "source": "livescore",
        "event_id": str(ev.get("Eid") or ""),
        "path": "",
        "domicile": dom,
        "exterieur": ext,
        "debut": debut_iso,
        "s_dom": s_dom,
        "s_ext": s_ext,
        "s_dom_reg": tr1_or,
        "s_ext_reg": tr2_or,
        "sets_dom": sets_dom,
        "sets_ext": sets_ext,
        "retired": retired,
        "status_name": eps_up,
    }


def _trouver_match_livescore(
    http: HttpClient,
    ls_cache: dict,
    sport: str,
    dom: str,
    ext: str,
    debut_iso: str | None,
) -> tuple[dict | None, bool]:
    deb_dt = instant_utc(debut_iso) or datetime.now(timezone.utc)
    for delta_j in (0, -1, 1):
        d_str = (deb_dt + timedelta(days=delta_j)).strftime("%Y%m%d")
        for ev in _fetch_livescore_date(http, ls_cache, sport, d_str):
            sc = _extraire_scores_livescore(ev, sport)
            if not sc or not sc["domicile"] or not sc["exterieur"]:
                continue
            ok, inv = memes_matchs(
                dom, ext, debut_iso,
                sc["domicile"], sc["exterieur"], sc["debut"],
                seuil=0.72, tolerance_heures=12.0,
            )
            if ok:
                return sc, inv
    return None, False


def _a_mene_de_2_buts(summary: dict, cote_cible_is_home_in_espn: bool) -> bool | None:
    """Vérifie via la chronologie des buts ESPN si l'équipe a mené de >= 2 buts à un moment donné."""
    # ESPN soccer summary fournit `keyEvents` ou `details`
    events = summary.get("keyEvents") or []
    if not events:
        return None
    # On identifie l'équipe home/away depuis header.competitions[0].competitors
    comps = ((summary.get("header") or {}).get("competitions") or [])
    if not comps:
        return None
    home_id = away_id = None
    for cp in comps[0].get("competitors") or []:
        tid = str((cp.get("team") or {}).get("id") or cp.get("id") or "")
        if cp.get("homeAway") == "home":
            home_id = tid
        elif cp.get("homeAway") == "away":
            away_id = tid
    if not home_id or not away_id:
        return None

    h_sc = a_sc = 0
    ordered = sorted(
        [e for e in events if (e.get("scoringPlay") or "goal" in str((e.get("type") or {}).get("text") or "").lower())],
        key=lambda e: float((e.get("clock") or {}).get("value") or 0.0),
    )
    for ev in ordered:
        tid = str((ev.get("team") or {}).get("id") or "")
        if tid == home_id:
            h_sc += 1
        elif tid == away_id:
            a_sc += 1
        diff = (h_sc - a_sc) if cote_cible_is_home_in_espn else (a_sc - h_sc)
        if diff >= 2:
            return True
    return False


def _stat_joueur_espn(summary: dict, joueur: str, stat: str, sport: str) -> tuple[float | None, bool]:
    """Retourne (valeur_stat, did_not_play) depuis boxscore.players ESPN."""
    players_blocks = ((summary.get("boxscore") or {}).get("players") or [])
    if not players_blocks:
        return None, False

    col_map = {
        "Points": ("PTS",),
        "Rebounds": ("REB",),
        "Assists": ("AST",),
        "ThreePoints": ("3PT",),
        "ShotsOnGoal": ("SOG", "S"),
        "HockeyPoints": ("PTS", "P"),
        "HockeyAssists": ("A",),
        "Goals": ("G",),
    }
    wanted_labels = col_map.get(stat, ())

    equipes_completes = 0
    for team_blk in players_blocks:
        avec_stats = 0
        for stat_grp in team_blk.get("statistics") or []:
            for ath_row in stat_grp.get("athletes") or []:
                st_vals = ath_row.get("stats") or []
                if any(str(v).strip() not in ("", "--", "-") for v in st_vals):
                    avec_stats += 1
        if avec_stats >= 5:
            equipes_completes += 1

        for stat_grp in team_blk.get("statistics") or []:
            labels = [str(x).upper() for x in (stat_grp.get("labels") or stat_grp.get("names") or [])]
            idx = None
            for wl in wanted_labels:
                if wl in labels:
                    idx = labels.index(wl)
                    break
            for ath_row in stat_grp.get("athletes") or []:
                nm = str((ath_row.get("athlete") or {}).get("displayName") or "")
                if not memes_joueurs(joueur, nm):
                    continue
                if ath_row.get("didNotPlay"):
                    return None, True
                stats = ath_row.get("stats") or []
                if not stats:
                    return None, True
                if idx is None or idx >= len(stats):
                    return None, False
                raw = str(stats[idx]).strip()
                if raw in ("", "--", "-"):
                    return None, True
                if "-" in raw and stat == "ThreePoints":
                    raw = raw.split("-", 1)[0]
                try:
                    return float(raw), False
                except ValueError:
                    return None, False

    if equipes_completes >= 2:
        return None, True
    return None, False


def _evaluer_jambe(
    leg: dict,
    http: HttpClient,
    sb_cache: dict,
    sum_cache: dict,
    ls_cache: dict | None = None,
) -> str | None:
    """Retourne 'gagne', 'perdu', 'rembourse' ou None si pas encore terminé."""
    sport = str(leg.get("sport") or "")
    dom = str(leg.get("domicile") or "")
    ext = str(leg.get("exterieur") or "")
    debut_iso = leg.get("debut")
    deb_dt = instant_utc(debut_iso)
    delai_min_s = 1800 if sport == "tennis" else 3600
    if deb_dt and (datetime.now(timezone.utc) - deb_dt).total_seconds() < delai_min_s:
        return None

    sc, inv = _trouver_match_espn(http, sb_cache, sport, dom, ext, debut_iso)
    if not sc:
        sc, inv = _trouver_match_livescore(
            http,
            ls_cache if ls_cache is not None else {},
            sport,
            dom,
            ext,
            debut_iso,
        )
    if not sc:
        return None

    if sc["retired"]:
        if leg.get("marche") == "RETIREMENT_OPTION":
            return "rembourse"
        # En tennis, beaucoup de books FR remboursent sur abandon
        if sport == "tennis":
            return "rembourse"
        return "rembourse"

    s_dom, s_ext = sc["s_dom"], sc["s_ext"]
    if s_dom is None or s_ext is None:
        return None
    # Rétablit l'orientation DOM/EXT du pari si la source est inversée
    hd, ad = (s_ext, s_dom) if inv else (s_dom, s_ext)
    tot = hd + ad
    btts = hd >= 1 and ad >= 1

    marche = str(leg.get("marche") or "")
    issue = str(leg.get("issue") or "")
    ligne = leg.get("ligne")

    if marche == "RESULTAT_1N2":
        h_1n2, a_1n2 = hd, ad
        if sport == "hockey" and sc.get("s_dom_reg") is not None and sc.get("s_ext_reg") is not None:
            h_1n2, a_1n2 = (sc["s_ext_reg"], sc["s_dom_reg"]) if inv else (sc["s_dom_reg"], sc["s_ext_reg"])
        if issue == "DOM":
            return "gagne" if h_1n2 > a_1n2 else "perdu"
        if issue == "NUL":
            return "gagne" if h_1n2 == a_1n2 else "perdu"
        if issue == "EXT":
            return "gagne" if a_1n2 > h_1n2 else "perdu"

    if marche == "VAINQUEUR":
        if hd == ad:
            return "rembourse"
        return "gagne" if ((issue == "DOM" and hd > ad) or (issue == "EXT" and ad > hd)) else "perdu"

    if marche == "HANDICAP" and isinstance(ligne, (int, float)):
        diff = (hd + ligne - ad) if issue == "DOM" else (ad - ligne - hd)
        if abs(diff) < 1e-6:
            return "rembourse"
        return "gagne" if diff > 0 else "perdu"

    if marche == "TOTAL" and isinstance(ligne, (int, float)):
        if abs(tot - ligne) < 1e-6:
            return "rembourse"
        return "gagne" if ((issue == "PLUS" and tot > ligne) or (issue == "MOINS" and tot < ligne)) else "perdu"

    if marche == "BOTH_TEAMS_TO_SCORE":
        return "gagne" if ((issue == "YES" and btts) or (issue == "NO" and not btts)) else "perdu"

    if marche == "WIN_TO_NIL":
        if issue == "DOM":
            return "gagne" if (hd > ad and ad == 0) else "perdu"
        if issue == "EXT":
            return "gagne" if (ad > hd and hd == 0) else "perdu"

    if marche == "RESULTAT_BTTS":
        if issue == "DOM_YES":
            return "gagne" if (hd > ad and btts) else "perdu"
        if issue == "EXT_YES":
            return "gagne" if (ad > hd and btts) else "perdu"
        if issue == "ANY_WIN_YES":
            return "gagne" if (hd != ad and btts) else "perdu"

    if marche == "RESULTAT_OVER25":
        if issue == "DOM_OVER25":
            return "gagne" if (hd > ad and tot > 2.5) else "perdu"
        if issue == "EXT_OVER25":
            return "gagne" if (ad > hd and tot > 2.5) else "perdu"
        if issue == "ANY_WIN_OVER25":
            return "gagne" if (hd != ad and tot > 2.5) else "perdu"

    if marche == "DC_BTTS":
        if issue == "DC_1X_YES":
            return "gagne" if (hd >= ad and btts) else "perdu"
        if issue == "DC_X2_YES":
            return "gagne" if (ad >= hd and btts) else "perdu"

    if marche == "DC_OVER25":
        if issue == "DC_1X_OVER25":
            return "gagne" if (hd >= ad and tot > 2.5) else "perdu"
        if issue == "DC_X2_OVER25":
            return "gagne" if (ad >= hd and tot > 2.5) else "perdu"

    if marche == "CORRECT_SCORE":
        try:
            a_i, b_i = [int(x) for x in issue.split("-")]
            return "gagne" if (hd == a_i and ad == b_i) else "perdu"
        except ValueError:
            return None

    if marche == "EARLY_PAYOUT_2BUTS":
        victoire = (hd > ad) if issue == "DOM" else (ad > hd)
        if victoire:
            return "gagne"
        if sc.get("source", "espn") != "espn":
            return None
        summary = _fetch_espn_summary(http, sum_cache, sc["path"], sc["event_id"])
        is_home_espn = (issue == "DOM" and not inv) or (issue == "EXT" and inv)
        mene2 = _a_mene_de_2_buts(summary, is_home_espn)
        if mene2 is None:
            return None
        return "gagne" if mene2 else "perdu"

    if sport == "tennis":
        sd, se = (sc["sets_ext"], sc["sets_dom"]) if inv else (sc["sets_dom"], sc["sets_ext"])
        if marche == "TENNIS_TIEBREAK":
            has_tb = any((a == 7 and b == 6) or (b == 7 and a == 6) for a, b in zip(sd, se))
            return "gagne" if ((issue == "YES" and has_tb) or (issue == "NO" and not has_tb)) else "perdu"
        if marche == "TENNIS_SETS_EXACT":
            return "gagne" if f"{hd}-{ad}" == issue else "perdu"
        if marche == "TENNIS_GAGNE_SET":
            return "gagne" if ((issue == "DOM" and hd >= 1) or (issue == "EXT" and ad >= 1)) else "perdu"
        if marche == "JEUX_TOTAL" and leg.get("periode") == "SET1" and sd and se and isinstance(ligne, (int, float)):
            s1 = sd[0] + se[0]
            return "gagne" if ((issue == "PLUS" and s1 > ligne) or (issue == "MOINS" and s1 < ligne)) else "perdu"

    if marche.startswith("JOUEUR:"):
        if sc.get("source", "espn") != "espn":
            return None
        stat = marche.split(":", 1)[1]
        joueur = str(leg.get("joueur") or "")
        summary = _fetch_espn_summary(http, sum_cache, sc["path"], sc["event_id"])
        if stat == "But":
            # Vérifie les buteurs dans keyEvents (+ remplaçant si Super Sub)
            key_events = summary.get("keyEvents") or []
            if not key_events:
                return None
            buteurs = []
            remplacants: dict[str, str] = {}
            for ev in key_events:
                txt = str(ev.get("text") or "").lower()
                if ev.get("scoringPlay") or "goal" in str((ev.get("type") or {}).get("text") or "").lower():
                    for p in ev.get("participants") or []:
                        nm = str((p.get("athlete") or {}).get("displayName") or "")
                        if nm:
                            buteurs.append(nm)
                if "substitution" in str((ev.get("type") or {}).get("text") or "").lower():
                    parts = [str((p.get("athlete") or {}).get("displayName") or "") for p in (ev.get("participants") or [])]
                    if len(parts) >= 2:
                        remplacants[parts[1]] = parts[0]  # sortant -> entrant
            if any(memes_joueurs(joueur, b) for b in buteurs):
                return "gagne"
            if leg.get("regle_super_sub"):
                for sortant, entrant in remplacants.items():
                    if memes_joueurs(joueur, sortant) and any(memes_joueurs(entrant, b) for b in buteurs):
                        return "gagne"
            return "perdu"
        val, dnp = _stat_joueur_espn(summary, joueur, stat, sport)
        if dnp:
            return "rembourse"
        if val is None or not isinstance(ligne, (int, float)):
            return None
        if abs(val - ligne) < 1e-6:
            return "rembourse"
        return "gagne" if ((issue == "PLUS" and val > ligne) or (issue == "MOINS" and val < ligne)) else "perdu"

    return None


def regler_paris(
    paris: list[dict],
    *,
    fdj_terminees: list[dict] | None = None,
    winamax_terminees: list[dict] | None = None,
    http: HttpClient | None = None,
) -> tuple[list[dict], int]:
    """Tente de régler tous les paris ``en_cours`` sans jamais altérer ceux déjà réglés."""
    client = http or HttpClient(timeout=10.0)
    sb_cache: dict[tuple[str, str], list[dict]] = {}
    sum_cache: dict[str, dict] = {}
    ls_cache: dict[tuple[str, str], list[dict]] = {}
    turf_cache: dict[tuple[str, int, int], dict | None] = {}

    fdj_index = {
        (str(g.get("produit") or ""), g.get("grid_number")): g
        for g in (fdj_terminees or [])
        if g.get("grid_number") is not None
    }
    wina_index = {
        int(g["pool_id"]): g
        for g in (winamax_terminees or [])
        if g.get("pool_id") is not None
    }

    maintenant_dt = datetime.now(timezone.utc)
    maintenant_iso = maintenant_dt.isoformat(timespec="seconds")
    nb_regles = 0
    out: list[dict] = []

    for pari in paris:
        if pari.get("statut") != "en_cours":
            out.append(pari)
            continue
        p = dict(pari)
        tp = p.get("type_pari")

        # 1. Grilles FDJ
        if tp == "grille_fdj":
            g = fdj_index.get((str(p.get("produit") or ""), p.get("grid_number")))
            if not g:
                out.append(p)
                continue
            events = g.get("events") or []
            if len(events) != len(p.get("pronos") or []) or any(not e.get("result") for e in events):
                out.append(p)
                continue
            res_map = {"firstOpponentWinner": "1", "draw": "N", "secondOpponentWinner": "2"}
            bonnes = sum(
                1 for prono, ev in zip(p["pronos"], events)
                if res_map.get(str(ev["result"]), str(ev["result"])).upper() in str(prono).upper()
            )
            gain_brut = 0.0
            for wr in g.get("winranks") or []:
                if wr.get("rang") == bonnes:
                    gain_brut = float(wr.get("rapport_eur") or 0.0)
                    break
            p["bonnes_reponses"] = bonnes
            p["statut"] = "gagne" if gain_brut > 0.0 else "perdu"
            p["profit"] = round(gain_brut - float(p["mise"]), 2)
            p["regle_le"] = maintenant_iso
            nb_regles += 1
            out.append(p)
            continue

        # 1b. Grilles Winamax
        if tp == "grille_winamax":
            pid_raw = p.get("pool_id")
            g = wina_index.get(int(pid_raw)) if pid_raw is not None else None
            if not g:
                out.append(p)
                continue
            events = g.get("events") or []
            if len(events) != len(p.get("pronos") or []) or any(not e.get("result") for e in events):
                out.append(p)
                continue
            bonnes = sum(
                1 for prono, ev in zip(p["pronos"], events)
                if str(ev["result"]).upper() in str(prono).upper()
            )
            gain_brut = 0.0
            for wr in g.get("payout") or []:
                if wr.get("rang") == bonnes:
                    gain_brut = float(wr.get("rapport_eur") or 0.0)
                    break
            p["bonnes_reponses"] = bonnes
            p["statut"] = "gagne" if gain_brut > 0.0 else "perdu"
            p["profit"] = round(gain_brut - float(p["mise"]), 2)
            p["regle_le"] = maintenant_iso
            nb_regles += 1
            out.append(p)
            continue

        # 2. PMU Turf
        if tp == "pmu_turf":
            dep_dt = instant_utc(p.get("debut"))
            if dep_dt and (maintenant_dt - dep_dt).total_seconds() < 300:
                out.append(p)
                continue
            cle_t = (str(p.get("date_pmu") or ""), int(p.get("reunion") or 0), int(p.get("course") or 0))
            if cle_t not in turf_cache:
                turf_cache[cle_t] = lire_rapports_definitifs(client, *cle_t)
            rap = turf_cache[cle_t]
            if not rap:
                out.append(p)
                continue
            if rap.get("rembourse"):
                p["statut"] = "rembourse"
                p["profit"] = 0.0
                p["regle_le"] = maintenant_iso
                nb_regles += 1
                out.append(p)
                continue
            num_s = str(p.get("cheval_num") or "")
            table = rap["simple_gagnant"] if p.get("marche") == "SIMPLE_GAGNANT" else rap["simple_place"]
            if not table:
                out.append(p)
                continue
            if num_s in table:
                cote_def = float(table[num_s])
                p["cote_cloture"] = cote_def
                p["statut"] = "gagne"
                p["profit"] = round(float(p["mise"]) * (cote_def - 1.0), 2)
            else:
                p["statut"] = "perdu"
                p["profit"] = round(-float(p["mise"]), 2)
            p["regle_le"] = maintenant_iso
            nb_regles += 1
            out.append(p)
            continue

        # 3. Combiné multi-jambes (Combo Booster / SGP)
        if tp == "combo":
            legs = p.get("legs") or []
            res_legs = [_evaluer_jambe(lg, client, sb_cache, sum_cache, ls_cache=ls_cache) for lg in legs]
            if any(r == "perdu" for r in res_legs):
                p["statut"] = "perdu"
                p["profit"] = round(-float(p["mise"]), 2)
                p["regle_le"] = maintenant_iso
                nb_regles += 1
            elif all(r in ("gagne", "rembourse") for r in res_legs) and res_legs:
                cote_eff = 1.0
                nb_gagnes = 0
                for lg, r in zip(legs, res_legs):
                    if r == "gagne":
                        cote_eff *= float(lg["cote"])
                        nb_gagnes += 1
                if nb_gagnes == 0:
                    p["statut"] = "rembourse"
                    p["profit"] = 0.0
                else:
                    bonus = float(p.get("bonus_pct") or 0.0) if nb_gagnes == len(legs) else 0.0
                    cote_tot = cote_eff * (1.0 + bonus) - bonus
                    p["statut"] = "gagne"
                    p["profit"] = round(float(p["mise"]) * (cote_tot - 1.0), 2)
                p["regle_le"] = maintenant_iso
                nb_regles += 1
            out.append(p)
            continue

        # 4. Pari simple standard / dérivé / prop / live / news
        if p.get("marche") == "OUTRIGHT":
            out.append(p)
            continue
        res = _evaluer_jambe(p, client, sb_cache, sum_cache, ls_cache=ls_cache)
        if res == "gagne":
            p["statut"] = "gagne"
            p["profit"] = round(float(p["mise"]) * (float(p["cote"]) - 1.0), 2)
            p["regle_le"] = maintenant_iso
            nb_regles += 1
        elif res == "perdu":
            p["statut"] = "perdu"
            p["profit"] = round(-float(p["mise"]), 2)
            p["regle_le"] = maintenant_iso
            nb_regles += 1
        elif res == "rembourse":
            p["statut"] = "rembourse"
            p["profit"] = 0.0
            p["regle_le"] = maintenant_iso
            nb_regles += 1
        out.append(p)

    return out, nb_regles
