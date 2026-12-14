"""Moteur de règlement automatique des paris papier (FDJ, Winamax, PMU Turf, sports via ESPN / LiveScore).

Chaque pari réglé reçoit une **preuve de résultat** (`resultat`) : source officielle, lien public,
nom des équipes tel que la source les écrit, score orienté comme le pari et détail utile
(mi-temps, sets, arrivée, statistique du joueur…). Elle permet de vérifier chaque ligne à la main.

Garde-fous principaux :
- on choisit le *meilleur* match candidat (similarité de noms puis proximité horaire), y compris
  s'il est encore en cours : un match en cours n'est jamais remplacé par un autre déjà terminé
  (ex. « VfB Stuttgart U19 » joué le matin) ;
- les équipes jeunes / féminines / réserves ne sont jamais confondues avec l'équipe première ;
- LiveScore : un match n'est terminé que si ``Epr == 2`` (« OT » désigne aussi une prolongation
  encore en cours) ;
- tennis : ESPN publie les matchs dans ``groupings[].competitions[]`` et les tie-breaks se lisent
  aussi bien en 7-6 qu'en 4-3 (format court Next Gen / Fast4).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from ..libelles import libelle_pari
from ..correspondance import instant_utc, memes_joueurs, ressemblance_equipe, sans_accents
from ..http import HttpClient
from .pmu_turf import lire_participants, lire_rapports_definitifs, url_course_pmu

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

_LS_URL_SPORT = {"football": "football", "basket": "basketball", "hockey": "hockey", "tennis": "tennis"}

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

URL_FDJ_RESULTATS = "https://www.pointdevente.parionssport.fdj.fr/grilles/resultats"
URL_WINAMAX_GRILLES = "https://www.winamax.fr/paris-sportifs"

SEUIL_APPARIEMENT = 0.72
TOLERANCE_HEURES = 12.0

# Re-vérification des paris déjà réglés (ajout des preuves + correction éventuelle)
FENETRE_REVERIF_JOURS = 10.0
MAX_REVERIF_PAR_CYCLE = 60
MAX_TENTATIVES_REVERIF = 4


# ----------------------------------------------------------------------
# Utilitaires
# ----------------------------------------------------------------------


def _int_ou_none(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def _slug(texte: str) -> str:
    s = sans_accents(texte).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "match"


def _fmt_eur(v: float) -> str:
    return f"{v:,.2f} €".replace(",", " ").replace(".", ",")


def _fmt_sets(sd: list[int], se: list[int], tb_d: list[int | None], tb_e: list[int | None]) -> str:
    morceaux = []
    for i, (a, b) in enumerate(zip(sd, se)):
        ta = tb_d[i] if i < len(tb_d) else None
        tbe = tb_e[i] if i < len(tb_e) else None
        tb_txt = f"({ta}-{tbe})" if ta is not None and tbe is not None else ""
        morceaux.append(f"{a}-{b}{tb_txt}")
    return " ".join(morceaux)


def est_tie_break(a: int, b: int, tb_a: int | None = None, tb_b: int | None = None) -> bool:
    """Un set s'est-il joué au jeu décisif ?

    Points de tie-break publiés, ou set gagné d'un seul jeu (7-6, 4-3 en format court
    Next Gen / Fast4, 13-12…) : un set terminé normalement exige 2 jeux d'écart.
    """
    if tb_a is not None or tb_b is not None:
        return True
    return abs(a - b) == 1 and max(a, b) >= 4


# ----------------------------------------------------------------------
# ESPN
# ----------------------------------------------------------------------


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
            if isinstance(ev, dict):
                events.append({"_espn_path": path, "_espn_date": date_yyyymmdd, **ev})
    cache[cle] = events
    return events


def _competitions_espn(ev: dict) -> list[dict]:
    """Toutes les rencontres d'un événement ESPN (tennis : ``groupings[].competitions[]``)."""
    comps = [c for c in (ev.get("competitions") or []) if isinstance(c, dict)]
    for grp in ev.get("groupings") or []:
        if isinstance(grp, dict):
            comps.extend(c for c in (grp.get("competitions") or []) if isinstance(c, dict))
    return comps


def _url_espn(ev: dict, path: str, comp_id: str, sport: str) -> str:
    for lien in ev.get("links") or []:
        href = str((lien or {}).get("href") or "")
        if "/gameId/" in href or "/scoreboard/tournament/" in href:
            return href
    gid = str(ev.get("id") or comp_id)
    if path.startswith("soccer"):
        return f"https://www.espn.com/soccer/match/_/gameId/{gid}"
    if path == "basketball/nba":
        return f"https://www.espn.com/nba/game/_/gameId/{gid}"
    if path == "basketball/mens-college-basketball":
        return f"https://www.espn.com/mens-college-basketball/game/_/gameId/{gid}"
    if path == "hockey/nhl":
        return f"https://www.espn.com/nhl/game/_/gameId/{gid}"
    return f"https://www.espn.com/{sport}/scoreboard"


def _extraire_scores_espn(ev: dict, sport: str, comp: dict | None = None) -> dict | None:
    """Rencontre ESPN normalisée (terminée ou non : voir la clé ``termine``)."""
    comps = _competitions_espn(ev)
    c0 = comp if isinstance(comp, dict) else (comps[0] if comps else None)
    if not isinstance(c0, dict):
        return None
    st_type = ((c0.get("status") or {}).get("type") or {}) or ((ev.get("status") or {}).get("type") or {})
    st_name = str(st_type.get("name") or "")
    retired = any(x in st_name for x in ("RETIRED", "WALKOVER", "POSTPONED", "CANCELED", "CANCELLED", "ABANDONED"))
    termine = bool(st_type.get("completed")) or "FINAL" in st_name or retired

    dom = ext = ""
    s_dom = s_ext = None
    reg_dom = reg_ext = None
    sets_dom: list[int] = []
    sets_ext: list[int] = []
    tb_dom: list[int | None] = []
    tb_ext: list[int | None] = []
    n_reg = _int_ou_none((((c0.get("format") or {}).get("regulation") or {}).get("periods")))
    if not n_reg:
        n_reg = {"hockey": 3, "basket": 4}.get(sport)

    for i_cp, cp in enumerate(c0.get("competitors") or []):
        est_dom = cp.get("homeAway") == "home" if cp.get("homeAway") else (cp.get("order") == 1 or (cp.get("order") is None and i_cp == 0))
        if sport == "tennis":
            nm = str((cp.get("athlete") or {}).get("displayName") or (cp.get("roster") or {}).get("displayName") or "")
            ls_vals: list[int] = []
            ls_tb: list[int | None] = []
            for x in cp.get("linescores") or []:
                v = x.get("value") if isinstance(x, dict) else None
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    ls_vals.append(int(v))
                    ls_tb.append(_int_ou_none(x.get("tiebreak")))
            if est_dom:
                dom, sets_dom, tb_dom = nm, ls_vals, ls_tb
                s_dom = 1 if cp.get("winner") else 0
            else:
                ext, sets_ext, tb_ext = nm, ls_vals, ls_tb
                s_ext = 1 if cp.get("winner") else 0
        else:
            nm = str((cp.get("team") or {}).get("displayName") or "")
            sc_val = _int_ou_none(cp.get("score"))
            per = [
                _int_ou_none(x.get("value")) for x in (cp.get("linescores") or []) if isinstance(x, dict)
            ]
            reg_val = None
            if n_reg and sport in ("hockey", "basket") and len(per) >= n_reg and all(v is not None for v in per[:n_reg]):
                reg_val = sum(v for v in per[:n_reg] if v is not None)
            if est_dom:
                dom, s_dom, reg_dom = nm, sc_val, reg_val
            else:
                ext, s_ext, reg_ext = nm, sc_val, reg_val

    if sport == "tennis" and sets_dom and sets_ext:
        s_dom = sum(1 for a, b in zip(sets_dom, sets_ext) if a > b)
        s_ext = sum(1 for a, b in zip(sets_dom, sets_ext) if b > a)

    # Football : ESPN additionne la prolongation au score -> score réglementaire inconnu ici.
    prolongation = sport == "football" and any(x in st_name for x in ("AET", "PEN", "EXTRA", "SHOOTOUT"))
    if sport == "football" and not prolongation:
        reg_dom, reg_ext = s_dom, s_ext

    path = ev.get("_espn_path", "")
    comp_id = str(c0.get("id") or ev.get("id") or "")
    return {
        "source": "espn",
        "event_id": str(ev.get("id") or ""),
        "comp_id": comp_id,
        "path": path,
        "domicile": dom,
        "exterieur": ext,
        "debut": c0.get("date") or c0.get("startDate") or ev.get("date"),
        "s_dom": s_dom,
        "s_ext": s_ext,
        "s_dom_reg": reg_dom,
        "s_ext_reg": reg_ext,
        "sets_dom": sets_dom,
        "sets_ext": sets_ext,
        "tb_dom": tb_dom,
        "tb_ext": tb_ext,
        "retired": retired,
        "termine": termine,
        "prolongation": prolongation,
        "status_name": st_name,
        "competition": str(ev.get("name") or ev.get("shortName") or "") if sport == "tennis" else "",
        "url": _url_espn(ev, path, comp_id, sport),
        "api": f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={ev.get('_espn_date', '')}",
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


# ----------------------------------------------------------------------
# LiveScore
# ----------------------------------------------------------------------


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
        meta = {k: stage.get(k) for k in ("Ccd", "Scd", "Cnm", "Snm") if stage.get(k)}
        for ev in stage.get("Events") or []:
            if isinstance(ev, dict):
                events.append({**ev, "_stage": meta, "_ls_date": date_yyyymmdd})
    cache[cle] = events
    return events


def _extraire_scores_livescore(ev: dict, sport: str) -> dict | None:
    eps_up = str(ev.get("Eps") or "").strip().upper()
    epr = _int_ou_none(ev.get("Epr"))
    retired = eps_up in _LS_RETIRED
    fini_eps = eps_up in _LS_FINIS_PAR_SPORT.get(sport, {"FT"})
    if epr is None:
        termine = fini_eps or retired
    else:
        # Epr : 0 = à venir, 1 = en cours (« OT » = prolongation EN COURS), 2 = terminé
        termine = (epr == 2 and (fini_eps or retired)) or (retired and epr not in (0, 1))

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
    reg_dom, reg_ext = tr1_or, tr2_or
    sets_dom: list[int] = []
    sets_ext: list[int] = []
    tb_dom: list[int | None] = []
    tb_ext: list[int | None] = []

    if sport == "football":
        if tr1_or is not None and tr2_or is not None:
            s_dom, s_ext = tr1_or, tr2_or
        else:
            s_dom, s_ext = tr1, tr2
        reg_dom, reg_ext = s_dom, s_ext
    elif sport in ("basket", "hockey"):
        s_dom, s_ext = tr1, tr2
        if reg_dom is None or reg_ext is None:
            reg_dom, reg_ext = (tr1, tr2) if eps_up == "FT" else (None, None)
    elif sport == "tennis":
        for i in range(1, 6):
            s1 = _int_ou_none(ev.get(f"Tr1S{i}"))
            s2 = _int_ou_none(ev.get(f"Tr2S{i}"))
            if s1 is not None and s2 is not None:
                sets_dom.append(s1)
                sets_ext.append(s2)
                tb_dom.append(_int_ou_none(ev.get(f"Tr1S{i}T")))
                tb_ext.append(_int_ou_none(ev.get(f"Tr2S{i}T")))
        if sets_dom and sets_ext:
            s_dom = sum(1 for a, b in zip(sets_dom, sets_ext) if a > b)
            s_ext = sum(1 for a, b in zip(sets_dom, sets_ext) if b > a)
        else:
            s_dom, s_ext = tr1, tr2
    else:
        s_dom, s_ext = tr1, tr2

    stage = ev.get("_stage") or {}
    eid = str(ev.get("Eid") or "")
    ls_sport = LIVESCORE_SPORTS.get(sport, "soccer")
    if stage.get("Ccd") and stage.get("Scd") and eid:
        url = (
            f"https://www.livescore.com/en/{_LS_URL_SPORT.get(sport, 'football')}/{stage['Ccd']}/{stage['Scd']}/"
            f"{_slug(dom)}-vs-{_slug(ext)}/{eid}/"
        )
    else:
        url = f"https://www.livescore.com/en/{_LS_URL_SPORT.get(sport, 'football')}/"
    competition = " · ".join(x for x in (stage.get("Cnm"), stage.get("Snm")) if x)

    mt = None
    h1, h2 = _int_ou_none(ev.get("Trh1")), _int_ou_none(ev.get("Trh2"))
    if h1 is not None and h2 is not None:
        mt = (h1, h2)

    return {
        "source": "livescore",
        "event_id": eid,
        "path": "",
        "domicile": dom,
        "exterieur": ext,
        "debut": debut_iso,
        "s_dom": s_dom,
        "s_ext": s_ext,
        "s_dom_reg": reg_dom,
        "s_ext_reg": reg_ext,
        "mi_temps": mt,
        "sets_dom": sets_dom,
        "sets_ext": sets_ext,
        "tb_dom": tb_dom,
        "tb_ext": tb_ext,
        "retired": retired,
        "termine": termine,
        "prolongation": eps_up in ("AET", "AP", "OT", "AOT", "SO"),
        "status_name": eps_up,
        "competition": competition,
        "url": url,
        "api": f"https://prod-public-api.livescore.com/v1/api/app/date/{ls_sport}/{ev.get('_ls_date', '')}/0?locale=en",
    }


# ----------------------------------------------------------------------
# Appariement pari <-> rencontre source
# ----------------------------------------------------------------------


def _score_appariement(
    dom: str, ext: str, debut_iso: str | None, sc: dict, sport: str = ""
) -> tuple[float, bool, float] | None:
    """(score, inversé, écart_heures) si la rencontre source correspond au pari, sinon None.

    Exige les deux équipes au-dessus du seuil ET au moins une équipe clairement identifiée (≥ 0,85).
    Tolérance horaire : 12 h au tennis (ordre de passage), 6 h ailleurs.
    """
    tol_h = TOLERANCE_HEURES if sport == "tennis" else 6.0
    da, db = instant_utc(debut_iso), instant_utc(sc.get("debut"))
    dt_h = 0.0
    if da is not None and db is not None:
        dt_h = abs((da - db).total_seconds()) / 3600.0
        if dt_h > tol_h:
            return None
    s_dd, s_ee = ressemblance_equipe(dom, sc["domicile"]), ressemblance_equipe(ext, sc["exterieur"])
    s_de, s_ed = ressemblance_equipe(dom, sc["exterieur"]), ressemblance_equipe(ext, sc["domicile"])
    direct, inverse = min(s_dd, s_ee), min(s_de, s_ed)
    if direct >= SEUIL_APPARIEMENT and direct >= inverse and max(s_dd, s_ee) >= 0.85:
        return direct, False, dt_h
    if inverse >= SEUIL_APPARIEMENT and max(s_de, s_ed) >= 0.85:
        return inverse, True, dt_h
    return None


def _choisir_candidat(
    dom: str, ext: str, debut_iso: str | None, candidats: list[dict], sport: str = ""
) -> tuple[dict | None, bool, float]:
    """Meilleure rencontre : similarité des noms, puis proximité de l'horaire (terminée ou non)."""
    meilleur: tuple[float, dict, bool] | None = None
    for sc in candidats:
        if not sc or not sc.get("domicile") or not sc.get("exterieur"):
            continue
        res = _score_appariement(dom, ext, debut_iso, sc, sport)
        if not res:
            continue
        score, inv, dt_h = res
        cle = score - 0.02 * dt_h
        if meilleur is None or cle > meilleur[0]:
            meilleur = (cle, sc, inv)
    if not meilleur:
        return None, False, 0.0
    return meilleur[1], meilleur[2], meilleur[0]


def _dates_recherche(debut_iso: str | None) -> list[str]:
    deb_dt = instant_utc(debut_iso) or datetime.now(timezone.utc)
    return [(deb_dt + timedelta(days=d)).strftime("%Y%m%d") for d in (0, -1, 1)]


def _trouver_match_espn(
    http: HttpClient,
    sb_cache: dict,
    sport: str,
    dom: str,
    ext: str,
    debut_iso: str | None,
    *,
    avec_score: bool = False,
):
    candidats: list[dict] = []
    for d_str in _dates_recherche(debut_iso):
        for ev in _fetch_espn_scoreboard(http, sb_cache, sport, d_str):
            for comp in _competitions_espn(ev):
                sc = _extraire_scores_espn(ev, sport, comp)
                if sc:
                    candidats.append(sc)
    sc, inv, cle = _choisir_candidat(dom, ext, debut_iso, candidats, sport)
    return (sc, inv, cle) if avec_score else (sc, inv)


def _trouver_match_livescore(
    http: HttpClient,
    ls_cache: dict,
    sport: str,
    dom: str,
    ext: str,
    debut_iso: str | None,
    *,
    avec_score: bool = False,
):
    candidats: list[dict] = []
    for d_str in _dates_recherche(debut_iso):
        for ev in _fetch_livescore_date(http, ls_cache, sport, d_str):
            sc = _extraire_scores_livescore(ev, sport)
            if sc:
                candidats.append(sc)
    sc, inv, cle = _choisir_candidat(dom, ext, debut_iso, candidats, sport)
    return (sc, inv, cle) if avec_score else (sc, inv)


# ----------------------------------------------------------------------
# Marchés spéciaux (ESPN summary)
# ----------------------------------------------------------------------


def _a_mene_de_2_buts(summary: dict, cote_cible_is_home_in_espn: bool) -> bool | None:
    """Vérifie via la chronologie des buts ESPN si l'équipe a mené de >= 2 buts à un moment donné."""
    events = summary.get("keyEvents") or []
    if not events:
        return None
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


def _stat_joueur_espn_detail(summary: dict, joueur: str, stat: str) -> tuple[float | None, bool, dict]:
    """Retourne (valeur_stat, did_not_play, infos{nom, equipe, minutes}) depuis boxscore.players ESPN."""
    players_blocks = ((summary.get("boxscore") or {}).get("players") or [])
    if not players_blocks:
        return None, False, {}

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

        equipe = str(((team_blk.get("team") or {}).get("displayName")) or "")
        for stat_grp in team_blk.get("statistics") or []:
            labels = [str(x).upper() for x in (stat_grp.get("labels") or stat_grp.get("names") or [])]
            idx = None
            for wl in wanted_labels:
                if wl in labels:
                    idx = labels.index(wl)
                    break
            idx_min = labels.index("MIN") if "MIN" in labels else None
            for ath_row in stat_grp.get("athletes") or []:
                nm = str((ath_row.get("athlete") or {}).get("displayName") or "")
                if not memes_joueurs(joueur, nm):
                    continue
                stats = ath_row.get("stats") or []
                infos = {"nom": nm, "equipe": equipe}
                if idx_min is not None and idx_min < len(stats):
                    infos["minutes"] = str(stats[idx_min])
                if ath_row.get("didNotPlay") or not stats:
                    return None, True, infos
                if idx is None or idx >= len(stats):
                    return None, False, infos
                raw = str(stats[idx]).strip()
                if raw in ("", "--", "-"):
                    return None, True, infos
                if "-" in raw and stat == "ThreePoints":
                    raw = raw.split("-", 1)[0]
                try:
                    return float(raw), False, infos
                except ValueError:
                    return None, False, infos

    if equipes_completes >= 2:
        return None, True, {"absent_feuille": True}
    return None, False, {}


def _stat_joueur_espn(summary: dict, joueur: str, stat: str, sport: str) -> tuple[float | None, bool]:
    """Compatibilité : (valeur_stat, did_not_play)."""
    val, dnp, _infos = _stat_joueur_espn_detail(summary, joueur, stat)
    return val, dnp


_NOMS_STATS = {
    "Points": ("point", "points"),
    "Rebounds": ("rebond", "rebonds"),
    "Assists": ("passe décisive", "passes décisives"),
    "ThreePoints": ("panier à 3 points", "paniers à 3 points"),
    "ShotsOnGoal": ("tir cadré", "tirs cadrés"),
    "HockeyPoints": ("point", "points"),
    "HockeyAssists": ("passe décisive", "passes décisives"),
    "Goals": ("but", "buts"),
}


def nom_stat(stat: str, valeur: float | None = None) -> str:
    sing, plur = _NOMS_STATS.get(stat, (stat, stat))
    return sing if valeur is not None and abs(valeur) < 2 else plur


# ----------------------------------------------------------------------
# Évaluation d'une jambe (pari simple ou jambe de combiné)
# ----------------------------------------------------------------------


def _trouver_resultat(
    leg: dict,
    http: HttpClient,
    sb_cache: dict,
    ls_cache: dict,
) -> tuple[dict | None, bool]:
    """Rencontre terminée correspondant au pari, sinon (None, False).

    ESPN et LiveScore sont interrogés tous les deux ; la meilleure correspondance l'emporte
    (ESPN à égalité, car il fournit feuilles de match et buteurs). Si la meilleure rencontre
    n'est pas terminée, on n'accepte l'autre source que s'il s'agit visiblement du même match.
    """
    sport = str(leg.get("sport") or "")
    dom = str(leg.get("domicile") or "")
    ext = str(leg.get("exterieur") or "")
    debut_iso = leg.get("debut")

    sc_e, inv_e, cle_e = _trouver_match_espn(http, sb_cache, sport, dom, ext, debut_iso, avec_score=True)
    sc_l, inv_l, cle_l = _trouver_match_livescore(http, ls_cache, sport, dom, ext, debut_iso, avec_score=True)

    def _exploitable(sc: dict | None) -> bool:
        if not sc or not sc.get("termine"):
            return False
        # Football ESPN après prolongation : il faut le score à 90 min (LiveScore Tr1OR)
        return not (sport == "football" and sc.get("source") == "espn" and sc.get("prolongation") and not sc.get("retired"))

    options = []
    if sc_e:
        options.append((cle_e + 0.03, sc_e, inv_e))
    if sc_l:
        options.append((cle_l, sc_l, inv_l))
    if not options:
        return None, False
    options.sort(key=lambda x: x[0], reverse=True)
    meilleure_cle = options[0][0]
    for cle, sc, inv in options:
        if meilleure_cle - cle > 0.06:
            break
        if _exploitable(sc):
            return sc, inv
    return None, False


def _preuve_rencontre(sc: dict, inv: bool, sport: str) -> dict:
    """Preuve lisible orientée comme le pari (équipe « domicile » du pari en premier)."""
    nom_a, nom_b = (sc["exterieur"], sc["domicile"]) if inv else (sc["domicile"], sc["exterieur"])
    sa, sb = (sc["s_ext"], sc["s_dom"]) if inv else (sc["s_dom"], sc["s_ext"])
    preuve: dict[str, Any] = {
        "source": "ESPN" if sc.get("source") == "espn" else "LiveScore",
        "url": sc.get("url"),
        "api": sc.get("api"),
        "competition": sc.get("competition") or None,
        "evenement": f"{nom_a} – {nom_b}",
        "debut_source": sc.get("debut"),
        "statut_source": sc.get("status_name"),
        "inverse": bool(inv),
    }
    details: list[str] = []
    if sc.get("retired"):
        preuve["score"] = None
        details.append(f"Match non terminé normalement ({sc.get('status_name') or 'abandon / annulation'})")
    elif sport == "tennis":
        sd, se = (sc["sets_ext"], sc["sets_dom"]) if inv else (sc["sets_dom"], sc["sets_ext"])
        td, te = (sc.get("tb_ext") or [], sc.get("tb_dom") or []) if inv else (sc.get("tb_dom") or [], sc.get("tb_ext") or [])
        preuve["score"] = f"{sa}-{sb} en sets" if sa is not None and sb is not None else None
        if sd and se:
            details.append(f"Jeux : {_fmt_sets(sd, se, td, te)}")
            nb_tb = sum(
                1 for i, (a, b) in enumerate(zip(sd, se))
                if est_tie_break(a, b, td[i] if i < len(td) else None, te[i] if i < len(te) else None)
            )
            details.append(f"{nb_tb} tie-break{'s' if nb_tb > 1 else ''}" if nb_tb else "aucun tie-break")
    else:
        preuve["score"] = f"{sa}-{sb}" if sa is not None and sb is not None else None
        ra, rb = (sc.get("s_ext_reg"), sc.get("s_dom_reg")) if inv else (sc.get("s_dom_reg"), sc.get("s_ext_reg"))
        mt = sc.get("mi_temps")
        if sport == "football" and mt:
            ma, mb = (mt[1], mt[0]) if inv else mt
            details.append(f"Mi-temps {ma}-{mb}")
        if ra is not None and rb is not None and (ra, rb) != (sa, sb):
            libelle_reg = "Temps réglementaire" if sport != "football" else "Score à 90 min"
            details.append(f"{libelle_reg} {ra}-{rb}")
        statut = str(sc.get("status_name") or "").upper()
        if statut in ("OT", "AOT") or "OT" in statut.split("_"):
            details.append("après prolongation")
        elif statut in ("AP", "SO") or "SHOOTOUT" in statut:
            details.append("après tirs au but")
        elif statut == "AET" or "AET" in statut:
            details.append("après prolongation")
    preuve["detail"] = " · ".join(details) if details else None
    return preuve


def evaluer_jambe_detail(
    leg: dict,
    http: HttpClient,
    sb_cache: dict,
    sum_cache: dict,
    ls_cache: dict | None = None,
    *,
    ignorer_delai: bool = False,
) -> tuple[str | None, dict | None]:
    """Retourne (verdict, preuve). Verdict : 'gagne', 'perdu', 'rembourse' ou None (pas encore décidable)."""
    if ls_cache is None:
        ls_cache = {}
    sport = str(leg.get("sport") or "")
    debut_iso = leg.get("debut")
    deb_dt = instant_utc(debut_iso)
    delai_min_s = 1800 if sport == "tennis" else 3600
    if not ignorer_delai and deb_dt and (datetime.now(timezone.utc) - deb_dt).total_seconds() < delai_min_s:
        return None, None

    sc, inv = _trouver_resultat(leg, http, sb_cache, ls_cache)
    if not sc:
        return None, None
    preuve = _preuve_rencontre(sc, inv, sport)

    if sc["retired"]:
        # Abandon / annulation / report : remboursement (règle usuelle des books FR)
        return "rembourse", preuve

    s_dom, s_ext = sc["s_dom"], sc["s_ext"]
    if s_dom is None or s_ext is None:
        return None, None
    # Rétablit l'orientation DOM/EXT du pari si la source est inversée
    hd, ad = (s_ext, s_dom) if inv else (s_dom, s_ext)

    marche = str(leg.get("marche") or "")
    issue = str(leg.get("issue") or "")
    ligne = leg.get("ligne")
    periode = str(leg.get("periode") or "")

    # Score réglementaire (60 min hockey, 4 QT basket, 90 min football)
    r_dom, r_ext = sc.get("s_dom_reg"), sc.get("s_ext_reg")
    hr, ar = ((r_ext, r_dom) if inv else (r_dom, r_ext)) if (r_dom is not None and r_ext is not None) else (None, None)
    if periode == "TEMPS_REG":
        if hr is None or ar is None:
            return None, None
        hd, ad = hr, ar
    tot = hd + ad
    btts = hd >= 1 and ad >= 1

    def _v(ok: bool) -> str:
        return "gagne" if ok else "perdu"

    if marche == "RESULTAT_1N2":
        h_1n2, a_1n2 = hd, ad
        if sport in ("hockey", "basket") and hr is not None and ar is not None:
            h_1n2, a_1n2 = hr, ar
        if issue == "DOM":
            return _v(h_1n2 > a_1n2), preuve
        if issue == "NUL":
            return _v(h_1n2 == a_1n2), preuve
        if issue == "EXT":
            return _v(a_1n2 > h_1n2), preuve

    if marche in ("VAINQUEUR", "RETIREMENT_OPTION"):
        if hd == ad:
            return "rembourse", preuve
        return _v((issue == "DOM" and hd > ad) or (issue == "EXT" and ad > hd)), preuve

    if marche == "HANDICAP" and isinstance(ligne, (int, float)):
        diff = (hd + ligne - ad) if issue == "DOM" else (ad - ligne - hd)
        if abs(diff) < 1e-6:
            return "rembourse", preuve
        return _v(diff > 0), preuve

    if marche == "TOTAL" and isinstance(ligne, (int, float)):
        if abs(tot - ligne) < 1e-6:
            return "rembourse", preuve
        return _v((issue == "PLUS" and tot > ligne) or (issue == "MOINS" and tot < ligne)), preuve

    if marche == "BOTH_TEAMS_TO_SCORE":
        return _v((issue == "YES" and btts) or (issue == "NO" and not btts)), preuve

    if marche == "WIN_TO_NIL":
        if issue == "DOM":
            return _v(hd > ad and ad == 0), preuve
        if issue == "EXT":
            return _v(ad > hd and hd == 0), preuve

    if marche == "RESULTAT_BTTS":
        if issue == "DOM_YES":
            return _v(hd > ad and btts), preuve
        if issue == "EXT_YES":
            return _v(ad > hd and btts), preuve
        if issue == "ANY_WIN_YES":
            return _v(hd != ad and btts), preuve

    if marche == "RESULTAT_OVER25":
        if issue == "DOM_OVER25":
            return _v(hd > ad and tot > 2.5), preuve
        if issue == "EXT_OVER25":
            return _v(ad > hd and tot > 2.5), preuve
        if issue == "ANY_WIN_OVER25":
            return _v(hd != ad and tot > 2.5), preuve

    if marche == "DC_BTTS":
        if issue == "DC_1X_YES":
            return _v(hd >= ad and btts), preuve
        if issue == "DC_X2_YES":
            return _v(ad >= hd and btts), preuve

    if marche == "DC_OVER25":
        if issue == "DC_1X_OVER25":
            return _v(hd >= ad and tot > 2.5), preuve
        if issue == "DC_X2_OVER25":
            return _v(ad >= hd and tot > 2.5), preuve

    if marche == "CORRECT_SCORE":
        try:
            a_i, b_i = [int(x) for x in issue.split("-")]
            return _v(hd == a_i and ad == b_i), preuve
        except ValueError:
            return None, None

    if marche == "EARLY_PAYOUT_2BUTS":
        victoire = (hd > ad) if issue == "DOM" else (ad > hd)
        if victoire:
            return "gagne", preuve
        if sc.get("source", "espn") != "espn":
            return None, None
        summary = _fetch_espn_summary(http, sum_cache, sc["path"], sc["event_id"])
        is_home_espn = (issue == "DOM" and not inv) or (issue == "EXT" and inv)
        mene2 = _a_mene_de_2_buts(summary, is_home_espn)
        if mene2 is None:
            return None, None
        preuve = {**preuve, "detail": " · ".join(
            x for x in (preuve.get("detail"), "a mené de 2 buts (paiement anticipé)" if mene2 else "n'a jamais mené de 2 buts") if x
        )}
        return _v(mene2), preuve

    if sport == "tennis":
        sd, se = (sc["sets_ext"], sc["sets_dom"]) if inv else (sc["sets_dom"], sc["sets_ext"])
        td, te = (sc.get("tb_ext") or [], sc.get("tb_dom") or []) if inv else (sc.get("tb_dom") or [], sc.get("tb_ext") or [])
        if marche == "TENNIS_TIEBREAK":
            if not sd or not se:
                return None, None
            has_tb = any(
                est_tie_break(a, b, td[i] if i < len(td) else None, te[i] if i < len(te) else None)
                for i, (a, b) in enumerate(zip(sd, se))
            )
            return _v((issue == "YES" and has_tb) or (issue == "NO" and not has_tb)), preuve
        if marche == "TENNIS_SETS_EXACT":
            return _v(f"{hd}-{ad}" == issue), preuve
        if marche == "TENNIS_GAGNE_SET":
            return _v((issue == "DOM" and hd >= 1) or (issue == "EXT" and ad >= 1)), preuve
        if marche == "JEUX_TOTAL" and leg.get("periode") == "SET1" and sd and se and isinstance(ligne, (int, float)):
            s1 = sd[0] + se[0]
            return _v((issue == "PLUS" and s1 > ligne) or (issue == "MOINS" and s1 < ligne)), preuve

    if marche.startswith("JOUEUR:"):
        if sc.get("source", "espn") != "espn":
            return None, None
        stat = marche.split(":", 1)[1]
        joueur = str(leg.get("joueur") or "")
        summary = _fetch_espn_summary(http, sum_cache, sc["path"], sc["event_id"])
        if stat == "But":
            # Vérifie les buteurs dans keyEvents (+ remplaçant si Super Sub)
            key_events = summary.get("keyEvents") or []
            if not key_events:
                return None, None
            buteurs = []
            remplacants: dict[str, str] = {}
            for ev in key_events:
                if ev.get("scoringPlay") or "goal" in str((ev.get("type") or {}).get("text") or "").lower():
                    for part in ev.get("participants") or []:
                        nm = str((part.get("athlete") or {}).get("displayName") or "")
                        if nm:
                            buteurs.append(nm)
                if "substitution" in str((ev.get("type") or {}).get("text") or "").lower():
                    parts = [str((part.get("athlete") or {}).get("displayName") or "") for part in (ev.get("participants") or [])]
                    if len(parts) >= 2:
                        remplacants[parts[1]] = parts[0]  # sortant -> entrant
            preuve = {**preuve, "detail": " · ".join(
                x for x in (preuve.get("detail"), f"Buteurs : {', '.join(dict.fromkeys(buteurs)) or 'aucun'}") if x
            )}
            if any(memes_joueurs(joueur, b) for b in buteurs):
                return "gagne", preuve
            if leg.get("regle_super_sub"):
                for sortant, entrant in remplacants.items():
                    if memes_joueurs(joueur, sortant) and any(memes_joueurs(entrant, b) for b in buteurs):
                        return "gagne", preuve
            return "perdu", preuve
        val, dnp, infos = _stat_joueur_espn_detail(summary, joueur, stat)
        if dnp:
            motif = "absent de la feuille de match" if infos.get("absent_feuille") else "n'a pas joué"
            return "rembourse", {**preuve, "detail": f"{joueur} {motif} (pari remboursé)"}
        if val is None or not isinstance(ligne, (int, float)):
            return None, None
        mins = f" en {infos['minutes']} min" if infos.get("minutes") else ""
        eq = f" ({infos['equipe']})" if infos.get("equipe") else ""
        preuve = {**preuve, "detail": f"{infos.get('nom') or joueur}{eq} : {val:g} {nom_stat(stat, val)}{mins}", "stat_joueur": val}
        if abs(val - ligne) < 1e-6:
            return "rembourse", preuve
        return _v((issue == "PLUS" and val > ligne) or (issue == "MOINS" and val < ligne)), preuve

    return None, None


def _evaluer_jambe(
    leg: dict,
    http: HttpClient,
    sb_cache: dict,
    sum_cache: dict,
    ls_cache: dict | None = None,
) -> str | None:
    """Compatibilité : retourne seulement le verdict."""
    verdict, _preuve = evaluer_jambe_detail(leg, http, sb_cache, sum_cache, ls_cache)
    return verdict


# ----------------------------------------------------------------------
# Évaluation d'un pari complet (tous types)
# ----------------------------------------------------------------------


class _Contexte:
    def __init__(
        self,
        http: HttpClient,
        fdj_terminees: list[dict] | None,
        winamax_terminees: list[dict] | None,
    ) -> None:
        self.http = http
        self.sb_cache: dict[tuple[str, str], list[dict]] = {}
        self.sum_cache: dict[str, dict] = {}
        self.ls_cache: dict[tuple[str, str], list[dict]] = {}
        self.turf_cache: dict[tuple[str, int, int], dict | None] = {}
        self.partants_cache: dict[tuple[str, int, int], dict | None] = {}
        self.fdj_index = {
            (str(g.get("produit") or ""), g.get("grid_number")): g
            for g in (fdj_terminees or [])
            if g.get("grid_number") is not None
        }
        self.wina_index = {
            int(g["pool_id"]): g
            for g in (winamax_terminees or [])
            if g.get("pool_id") is not None
        }
        self.maintenant = datetime.now(timezone.utc)
        self.maintenant_iso = self.maintenant.isoformat(timespec="seconds")


def _regler_grille(p: dict, g: dict | None, operateur: str) -> dict | None:
    if not g:
        return None
    events = g.get("events") or []
    pronos = p.get("pronos") or []
    if len(events) != len(pronos) or any(not e.get("result") for e in events):
        return None
    res_map = {"firstOpponentWinner": "1", "draw": "N", "secondOpponentWinner": "2"}
    resultats = [res_map.get(str(e["result"]), str(e["result"])).upper() for e in events]
    bonnes = sum(1 for prono, r in zip(pronos, resultats) if r in str(prono).upper())
    rangs = g.get("winranks") if operateur == "FDJ" else g.get("payout")
    gain_brut = 0.0
    rangs_payes = []
    for wr in rangs or []:
        rapport = float(wr.get("rapport_eur") or 0.0)
        if rapport > 0:
            rangs_payes.append(f"{wr.get('rang')} bons : {_fmt_eur(rapport)}")
        if wr.get("rang") == bonnes:
            gain_brut = rapport
    nb = len(events)
    detail_matchs = " · ".join(
        f"{e.get('domicile')}–{e.get('exterieur')} {r}{' ✓' if r in str(pr).upper() else ' ✗'}"
        for e, r, pr in zip(events, resultats, pronos)
    )
    if operateur == "FDJ":
        nom = f"{p.get('produit') or g.get('produit') or 'Loto Foot'} n°{p.get('grid_number')}"
        preuve = {
            "source": "FDJ (résultats officiels)",
            "url": URL_FDJ_RESULTATS,
            "api": URL_FDJ_RESULTATS,
            "evenement": nom,
        }
    else:
        nom = f"Winamax {p.get('produit') or g.get('produit') or 'Grille'} n°{p.get('grid_number')}"
        preuve = {
            "source": "Winamax (pool clôturé)",
            "url": URL_WINAMAX_GRILLES,
            "api": f"winamax getPool {p.get('pool_id')}",
            "evenement": nom,
        }
    preuve["score"] = f"{bonnes}/{nb} bons pronostics"
    preuve["detail"] = (
        f"Résultats : {'-'.join(resultats)} · Rangs payés : {', '.join(rangs_payes) or 'aucun'} · {detail_matchs}"
    )
    return {
        "statut": "gagne" if gain_brut > 0.0 else "perdu",
        "profit": round(gain_brut - float(p["mise"]), 2),
        "resultat": preuve,
        "maj": {"bonnes_reponses": bonnes},
    }


def _regler_turf(p: dict, ctx: _Contexte) -> dict | None:
    dep_dt = instant_utc(p.get("debut"))
    if dep_dt and (ctx.maintenant - dep_dt).total_seconds() < 300:
        return None
    cle_t = (str(p.get("date_pmu") or ""), int(p.get("reunion") or 0), int(p.get("course") or 0))
    if cle_t not in ctx.turf_cache:
        ctx.turf_cache[cle_t] = lire_rapports_definitifs(ctx.http, *cle_t)
    rap = ctx.turf_cache[cle_t]
    if not rap:
        return None
    est_sg = p.get("marche") == "SIMPLE_GAGNANT"
    table = rap.get("simple_gagnant") if est_sg else rap.get("simple_place")
    rembourse_type = bool(rap.get("rembourse_sg") if est_sg else rap.get("rembourse_sp")) or bool(rap.get("rembourse"))
    if not table and not rembourse_type:
        return None

    if cle_t not in ctx.partants_cache:
        try:
            ctx.partants_cache[cle_t] = lire_participants(ctx.http, *cle_t)
        except Exception:  # noqa: BLE001
            ctx.partants_cache[cle_t] = None
    partants = ctx.partants_cache[cle_t] or {}
    num_s = str(p.get("cheval_num") or "")
    info = partants.get(num_s) or {}

    arrivee = sorted(
        ((v["ordre"], k) for k, v in partants.items() if isinstance(v.get("ordre"), int) and v["ordre"] > 0),
    )
    arrivee_txt = "-".join(k for _o, k in arrivee[:5])
    type_txt = "Simple Gagnant" if est_sg else "Simple Placé"
    rapports_txt = ", ".join(f"n°{k} : {_fmt_eur(v)}" for k, v in sorted((table or {}).items(), key=lambda x: x[1]))
    nom_cheval = info.get("nom") or ""
    preuve: dict[str, Any] = {
        "source": "PMU (rapports définitifs)",
        "url": rap.get("url") or url_course_pmu(*cle_t),
        "api": rap.get("api"),
        "evenement": f"R{cle_t[1]}C{cle_t[2]} {p.get('ligue') or p.get('domicile') or ''}".strip(),
    }
    details = []
    if arrivee_txt:
        details.append(f"Arrivée officielle : {arrivee_txt}")
    if info.get("ordre"):
        preuve["score"] = f"n°{num_s} {nom_cheval} {info['ordre']}{'er' if info['ordre'] == 1 else 'e'}".replace("  ", " ")
    if rapports_txt:
        details.append(f"Rapports {type_txt} (pour 1 €) : {rapports_txt}")

    statut_cheval = str(info.get("statut") or "")
    if statut_cheval and statut_cheval != "PARTANT":
        preuve["score"] = f"n°{num_s} {nom_cheval} non-partant".replace("  ", " ")
        preuve["detail"] = " · ".join(details + ["Non-partant : mise remboursée (règle PMU)"])
        return {"statut": "rembourse", "profit": 0.0, "resultat": preuve, "maj": {}}
    if rembourse_type:
        preuve["detail"] = " · ".join(details + [f"{type_txt} remboursé par le PMU"])
        return {"statut": "rembourse", "profit": 0.0, "resultat": preuve, "maj": {}}
    preuve["detail"] = " · ".join(details) or None
    if num_s in table:
        cote_def = float(table[num_s])
        return {
            "statut": "gagne",
            "profit": round(float(p["mise"]) * (cote_def - 1.0), 2),
            "resultat": preuve,
            "maj": {"cote_cloture": cote_def},
        }
    if not preuve.get("score"):
        preuve["score"] = f"n°{num_s} {nom_cheval} non classé".replace("  ", " ")
    maj_perdu: dict[str, Any] = {}
    if est_sg and isinstance(info.get("cote_depart"), (int, float)) and float(info["cote_depart"]) > 1.0:
        maj_perdu["cote_cloture"] = float(info["cote_depart"])
    return {"statut": "perdu", "profit": round(-float(p["mise"]), 2), "resultat": preuve, "maj": maj_perdu}


def _regler_combo(p: dict, ctx: _Contexte, ignorer_delai: bool) -> dict | None:
    legs = p.get("legs") or []
    evals = [
        evaluer_jambe_detail(lg, ctx.http, ctx.sb_cache, ctx.sum_cache, ctx.ls_cache, ignorer_delai=ignorer_delai)
        for lg in legs
    ]
    res_legs = [v for v, _pr in evals]
    legs_maj = []
    for lg, (v, pr) in zip(legs, evals):
        lg2 = dict(lg)
        if v is not None:
            lg2["statut"] = v
            lg2["resultat"] = pr
        legs_maj.append(lg2)
    preuve = {
        "source": "Multi-sources (voir chaque sélection)",
        "url": None,
        "evenement": f"Combiné {len(legs)} sélections",
        "score": f"{sum(1 for r in res_legs if r == 'gagne')} gagnée(s) / {len(legs)}",
        "detail": " · ".join(
            f"{lg.get('domicile')}–{lg.get('exterieur')} : {r or 'en attente'}"
            + (f" ({pr.get('score')})" if pr and pr.get("score") else "")
            for lg, (r, pr) in zip(legs, evals)
        ),
    }
    if any(r == "perdu" for r in res_legs):
        return {"statut": "perdu", "profit": round(-float(p["mise"]), 2), "resultat": preuve, "maj": {"legs": legs_maj}}
    if res_legs and all(r in ("gagne", "rembourse") for r in res_legs):
        cote_eff = 1.0
        nb_gagnes = 0
        for lg, r in zip(legs, res_legs):
            if r == "gagne":
                cote_eff *= float(lg["cote"])
                nb_gagnes += 1
        if nb_gagnes == 0:
            return {"statut": "rembourse", "profit": 0.0, "resultat": preuve, "maj": {"legs": legs_maj}}
        bonus = float(p.get("bonus_pct") or 0.0) if nb_gagnes == len(legs) else 0.0
        cote_tot = cote_eff * (1.0 + bonus) - bonus
        return {
            "statut": "gagne",
            "profit": round(float(p["mise"]) * (cote_tot - 1.0), 2),
            "resultat": preuve,
            "maj": {"legs": legs_maj},
        }
    return None


def _evaluer_pari(p: dict, ctx: _Contexte, *, ignorer_delai: bool = False) -> dict | None:
    """Décision complète d'un pari : {statut, profit, resultat, maj} ou None si pas encore décidable."""
    tp = p.get("type_pari")
    if tp == "grille_fdj":
        return _regler_grille(p, ctx.fdj_index.get((str(p.get("produit") or ""), p.get("grid_number"))), "FDJ")
    if tp == "grille_winamax":
        pid_raw = p.get("pool_id")
        g = ctx.wina_index.get(int(pid_raw)) if pid_raw is not None else None
        return _regler_grille(p, g, "Winamax")
    if tp == "pmu_turf":
        return _regler_turf(p, ctx)
    if tp == "combo":
        return _regler_combo(p, ctx, ignorer_delai)
    if p.get("marche") == "OUTRIGHT":
        return None
    verdict, preuve = evaluer_jambe_detail(
        p, ctx.http, ctx.sb_cache, ctx.sum_cache, ctx.ls_cache, ignorer_delai=ignorer_delai
    )
    if verdict == "gagne":
        return {"statut": "gagne", "profit": round(float(p["mise"]) * (float(p["cote"]) - 1.0), 2), "resultat": preuve, "maj": {}}
    if verdict == "perdu":
        return {"statut": "perdu", "profit": round(-float(p["mise"]), 2), "resultat": preuve, "maj": {}}
    if verdict == "rembourse":
        return {"statut": "rembourse", "profit": 0.0, "resultat": preuve, "maj": {}}
    return None


def _appliquer(p: dict, dec: dict, maintenant_iso: str) -> None:
    p["statut"] = dec["statut"]
    p["profit"] = dec["profit"]
    p.update(dec.get("maj") or {})
    preuve = dict(dec.get("resultat") or {})
    preuve["verifie_le"] = maintenant_iso
    p["resultat"] = preuve


def regler_paris(
    paris: list[dict],
    *,
    fdj_terminees: list[dict] | None = None,
    winamax_terminees: list[dict] | None = None,
    http: HttpClient | None = None,
) -> tuple[list[dict], int]:
    """Tente de régler tous les paris ``en_cours`` sans jamais altérer ceux déjà réglés."""
    ctx = _Contexte(http or HttpClient(timeout=10.0), fdj_terminees, winamax_terminees)
    nb_regles = 0
    out: list[dict] = []

    for pari in paris:
        if pari.get("statut") != "en_cours":
            out.append(pari)
            continue
        p = dict(pari)
        try:
            dec = _evaluer_pari(p, ctx)
        except Exception:  # noqa: BLE001
            logger.exception("Règlement impossible pour %s", p.get("id"))
            dec = None
        if dec:
            _appliquer(p, dec, ctx.maintenant_iso)
            p["regle_le"] = ctx.maintenant_iso
            nb_regles += 1
        out.append(p)

    return out, nb_regles


def _a_preuve(p: dict) -> bool:
    res = p.get("resultat")
    return isinstance(res, dict) and bool(res.get("source"))


def _grille_non_disponible(p: dict, ctx: "_Contexte") -> bool:
    tp = p.get("type_pari")
    if tp == "grille_winamax":
        pid = p.get("pool_id")
        try:
            return pid is None or int(pid) not in ctx.wina_index
        except (TypeError, ValueError):
            return True
    if tp == "grille_fdj":
        return (str(p.get("produit") or ""), p.get("grid_number")) not in ctx.fdj_index
    return False


def reverifier_paris(
    paris: list[dict],
    *,
    fdj_terminees: list[dict] | None = None,
    winamax_terminees: list[dict] | None = None,
    http: HttpClient | None = None,
    fenetre_jours: float = FENETRE_REVERIF_JOURS,
    max_paris: int = MAX_REVERIF_PAR_CYCLE,
    forcer: bool = False,
) -> tuple[list[dict], dict[str, Any]]:
    """Re-vérifie les paris déjà réglés sans preuve de résultat (moteur antérieur).

    - ajoute la preuve (`resultat`) quand la source officielle est retrouvée ;
    - corrige statut et profit si le verdict diffère, en gardant la trace dans `correction` ;
    - abandonne après ``MAX_TENTATIVES_REVERIF`` cycles sans source exploitable.

    ``forcer=True`` re-vérifie aussi les paris qui ont déjà une preuve (audit complet).
    """
    ctx = _Contexte(http or HttpClient(timeout=10.0), fdj_terminees, winamax_terminees)
    limite = ctx.maintenant - timedelta(days=fenetre_jours)
    rapport: dict[str, Any] = {"verifies": 0, "confirmes": 0, "corriges": 0, "introuvables": 0, "corrections": []}
    out: list[dict] = []
    budget = max_paris

    for pari in paris:
        if pari.get("statut") not in ("gagne", "perdu", "rembourse"):
            out.append(pari)
            continue
        if not forcer and (_a_preuve(pari) or int(pari.get("reverif_tentatives") or 0) >= MAX_TENTATIVES_REVERIF):
            out.append(pari)
            continue
        regle_dt = instant_utc(pari.get("regle_le")) or instant_utc(pari.get("debut"))
        if not forcer and regle_dt and regle_dt < limite:
            out.append(pari)
            continue
        if not forcer and _grille_non_disponible(pari, ctx):
            # Grille dont les résultats n'ont pas été lus à ce cycle : ce n'est pas un échec
            out.append(pari)
            continue
        if budget <= 0:
            out.append(pari)
            continue
        budget -= 1
        p = dict(pari)
        rapport["verifies"] += 1
        try:
            dec = _evaluer_pari(p, ctx, ignorer_delai=True)
        except Exception:  # noqa: BLE001
            logger.exception("Re-vérification impossible pour %s", p.get("id"))
            dec = None
        if not dec:
            p["reverif_tentatives"] = int(p.get("reverif_tentatives") or 0) + 1
            rapport["introuvables"] += 1
            out.append(p)
            continue
        ancien_statut, ancien_profit = p.get("statut"), p.get("profit")
        nouveau_profit = dec["profit"]
        change = dec["statut"] != ancien_statut or abs(float(nouveau_profit or 0.0) - float(ancien_profit or 0.0)) > 0.011
        _appliquer(p, dec, ctx.maintenant_iso)
        p.pop("reverif_tentatives", None)
        if change:
            p["correction"] = {
                "ancien_statut": ancien_statut,
                "ancien_profit": ancien_profit,
                "nouveau_statut": dec["statut"],
                "nouveau_profit": nouveau_profit,
                "corrige_le": ctx.maintenant_iso,
                "motif": "Re-vérification multi-sources : " + str((dec.get("resultat") or {}).get("source") or ""),
            }
            rapport["corriges"] += 1
            res = dec.get("resultat") or {}
            rapport["corrections"].append({
                "id": p.get("id"),
                "strategie": p.get("strategie"),
                "evenement": res.get("evenement"),
                "libelle": libelle_pari(p),
                "selection": p.get("selection"),
                "score": res.get("score"),
                "detail": res.get("detail"),
                "source": res.get("source"),
                "url": res.get("url"),
                "ancien_statut": ancien_statut,
                "ancien_profit": ancien_profit,
                "nouveau_statut": dec["statut"],
                "nouveau_profit": nouveau_profit,
                "avant": f"{ancien_statut} ({ancien_profit})",
                "apres": f"{dec['statut']} ({nouveau_profit})",
            })
        else:
            rapport["confirmes"] += 1
        out.append(p)

    return out, rapport
