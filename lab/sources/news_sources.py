"""Collecteurs d'informations amont (News Shocks) :
1. Blessures NBA officielles ESPN (``/nba/injuries``)
2. Gardiens titulaires NHL confirmés DailyFaceoff (``__NEXT_DATA__``)
3. Compositions & arbitres Football ESPN (``scoreboard`` / ``summary``)
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

from ..http import HttpClient

URL_NBA_INJURIES = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
URL_DAILYFACEOFF = "https://www.dailyfaceoff.com/starting-goalies"
ESPN_FOOT_LEAGUES = ("eng.1", "fra.1", "esp.1", "ger.1", "ita.1", "uefa.champions")

_RE_NEXT_DATA = re.compile(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def _collecter_nba_injuries(client: HttpClient) -> tuple[list[dict], str | None]:
    code, doc, _h, err = client.get_json(URL_NBA_INJURIES, timeout=10.0)
    if err or code != 200 or not isinstance(doc, dict):
        return [], err or f"HTTP {code}"
    out: list[dict] = []
    for team_block in doc.get("injuries") or []:
        equipe = str(team_block.get("displayName") or "").strip()
        for inj in team_block.get("injuries") or []:
            ath = inj.get("athlete") or {}
            joueur = str(ath.get("displayName") or "").strip()
            statut = str(inj.get("status") or "").strip()
            if not joueur or not statut:
                continue
            out.append({
                "equipe": equipe,
                "joueur": joueur,
                "statut": statut,
                "date": str(inj.get("date") or ""),
                "detail": str(inj.get("shortComment") or ""),
            })
    return out, None


def _collecter_nhl_goalies(client: HttpClient) -> tuple[list[dict], str | None]:
    code, html_txt, _h, err = client.get_text(URL_DAILYFACEOFF, timeout=12.0)
    if err or code != 200:
        return [], err or f"HTTP {code}"
    m = _RE_NEXT_DATA.search(html_txt)
    if not m:
        return [], "__NEXT_DATA__ absent"
    try:
        doc = json.loads(m.group(1))
    except ValueError:
        return [], "JSON DailyFaceoff invalide"
    games = (((doc.get("props") or {}).get("pageProps") or {}).get("data")) or []
    out: list[dict] = []
    for g in games:
        if not isinstance(g, dict):
            continue
        out.append({
            "domicile": str(g.get("homeTeamName") or "").strip(),
            "exterieur": str(g.get("awayTeamName") or "").strip(),
            "date": str(g.get("dateGmt") or g.get("date") or ""),
            "gardien_dom": str(g.get("homeGoalieName") or "").strip(),
            "statut_dom": str(g.get("homeNewsStrengthName") or "").strip(),
            "sv_pct_dom": g.get("homeGoalieSavePercentage"),
            "gardien_ext": str(g.get("awayGoalieName") or "").strip(),
            "statut_ext": str(g.get("awayNewsStrengthName") or "").strip(),
            "sv_pct_ext": g.get("awayGoalieSavePercentage"),
        })
    return out, None


def _collecter_foot_infos(client: HttpClient) -> tuple[list[dict], list[str]]:
    infos: list[dict] = []
    errs: list[str] = []
    for lg in ESPN_FOOT_LEAGUES:
        code, doc, _h, err = client.get_json(
            f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/scoreboard",
            timeout=8.0,
        )
        if err or code != 200 or not isinstance(doc, dict):
            errs.append(f"ESPN {lg}: {err or code}")
            continue
        for ev in doc.get("events") or []:
            comps = ev.get("competitions") or []
            if not comps:
                continue
            c0 = comps[0]
            st_name = str(((c0.get("status") or {}).get("type") or {}).get("name") or "")
            if st_name != "STATUS_SCHEDULED":
                continue
            competitors = c0.get("competitors") or []
            dom = ext = ""
            for cp in competitors:
                nm = str((cp.get("team") or {}).get("displayName") or "")
                if cp.get("homeAway") == "home":
                    dom = nm
                elif cp.get("homeAway") == "away":
                    ext = nm
            officials = [str(o.get("displayName") or "") for o in (c0.get("officials") or []) if o.get("displayName")]
            if dom and ext:
                infos.append({
                    "ligue": lg,
                    "event_id": str(ev.get("id") or ""),
                    "domicile": dom,
                    "exterieur": ext,
                    "debut": str(ev.get("date") or ""),
                    "arbitres": officials,
                })
    return infos, errs


def collecter(http: HttpClient | None = None) -> dict[str, Any]:
    t0 = time.monotonic()
    client = http or HttpClient(timeout=10.0)
    erreurs: list[str] = []

    nba_injuries, err_nba = _collecter_nba_injuries(client)
    if err_nba:
        erreurs.append(f"NBA injuries: {err_nba}")

    nhl_goalies, err_nhl = _collecter_nhl_goalies(client)
    if err_nhl:
        erreurs.append(f"NHL goalies: {err_nhl}")

    foot_infos, err_foot = _collecter_foot_infos(client)
    erreurs.extend(err_foot[:3])

    return {
        "nba_injuries": nba_injuries,
        "nhl_goalies": nhl_goalies,
        "foot_infos": foot_infos,
        "sante": {
            "source": "News (ESPN / DailyFaceoff)",
            "ok": len(nba_injuries) > 0 or len(nhl_goalies) > 0 or len(foot_infos) > 0,
            "nb_items": len(nba_injuries) + len(nhl_goalies) + len(foot_infos),
            "details": f"NBA injuries={len(nba_injuries)}, NHL goalies={len(nhl_goalies)}, Foot infos={len(foot_infos)}",
            "erreurs": erreurs[:6],
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
