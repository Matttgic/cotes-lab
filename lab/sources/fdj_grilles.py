"""Collecteur FDJ Loto Foot / Loto Rugby / Loto Basket (grilles ouvertes & résultats).

Extrait les données JSON SSR ``gridsResolver`` depuis :
- ``https://www.pointdevente.parionssport.fdj.fr/grilles/ouvertes``
- ``https://www.pointdevente.parionssport.fdj.fr/grilles/resultats``
"""
from __future__ import annotations

import html
import json
import re
import time
from typing import Any

from ..correspondance import instant_utc
from ..http import HttpClient

URL_OUVERTES = "https://www.pointdevente.parionssport.fdj.fr/grilles/ouvertes"
URL_RESULTATS = "https://www.pointdevente.parionssport.fdj.fr/grilles/resultats"

_RE_STATE = re.compile(
    r'<script[^>]*id="[^"]*state[^"]*"[^>]*type="application/json"[^>]*>(.*?)</script>',
    re.S | re.I,
)


def extraire_grilles_html(page_html: str) -> list[dict[str, Any]]:
    m = _RE_STATE.search(page_html or "")
    if not m:
        return []
    # Encodage « TransferState » Angular : &q; " · &s; ' · &l; < · &g; > · &a; & (en dernier)
    brut = (
        m.group(1).replace("&q;", '"').replace("&s;", "'").replace("&l;", "<").replace("&g;", ">").replace("&a;", "&")
    )
    brut = html.unescape(brut)
    try:
        doc = json.loads(brut)
    except ValueError:
        return []
    grids = (doc.get("gridsResolver") or {}).get("grids") or []
    return [g for g in grids if isinstance(g, dict)]


def _normaliser_grille(g: dict[str, Any]) -> dict[str, Any]:
    prod = g.get("product") or {}
    sport_obj = prod.get("sport") or {}
    jackpot = g.get("jackpot") or {}
    events_norm = []
    for ev in g.get("events") or []:
        opps = ev.get("opponents") or []
        dom = str(opps[0]).strip() if len(opps) >= 1 else ""
        ext = str(opps[1]).strip() if len(opps) >= 2 else ""
        rep = {}
        for oc in ev.get("outcomes") or []:
            lbl = str(oc.get("label") or "").strip().upper()
            pct = oc.get("percentagePlayed")
            if lbl in ("1", "N", "2") and isinstance(pct, (int, float)):
                rep[lbl] = max(0.01, float(pct) / 100.0)
        debut_dt = instant_utc(ev.get("startDate"))
        raw_res = str(ev.get("result") or "").strip()
        res_map = {
            "firstOpponentWinner": "1",
            "draw": "N",
            "secondOpponentWinner": "2",
            "1": "1",
            "N": "N",
            "2": "2",
        }
        events_norm.append({
            "event_id": ev.get("eventId"),
            "domicile": dom,
            "exterieur": ext,
            "handicap": ev.get("handicap"),
            "debut": debut_dt.isoformat() if debut_dt else None,
            "repartition_public": rep,
            "result": res_map.get(raw_res, raw_res or None),
        })

    winranks = []
    for wr in g.get("winranks") or []:
        if not isinstance(wr, dict):
            continue
        winranks.append({
            "rang": wr.get("rankNumberMarket"),
            "nb_gagnants": wr.get("rankNumberGrid"),
            "rapport_eur": round(float(wr.get("rankAmount") or 0.0) / 100.0, 2),
        })

    fin_dt = instant_utc(g.get("endValidationDate"))
    sport_raw = str(sport_obj.get("labelShort") or sport_obj.get("label") or "Football").lower()
    sport = "rugby" if "rugby" in sport_raw else ("basket" if "basket" in sport_raw else "football")

    return {
        "grid_number": g.get("gridNumber"),
        "internal_draw": g.get("internalDrawNumber"),
        "produit": str(prod.get("label") or prod.get("deeplink") or "Loto Foot"),
        "deeplink": str(prod.get("deeplink") or ""),
        "sport": sport,
        "nb_matchs": len(events_norm),
        "fin_validation": fin_dt.isoformat() if fin_dt else None,
        "pactole_eur": float(jackpot.get("amount") or 0.0),
        "pactole_nom": str(jackpot.get("gmg") or ""),
        "events": events_norm,
        "winranks": winranks,
    }


def collecter(http: HttpClient | None = None) -> dict[str, Any]:
    t0 = time.monotonic()
    client = http or HttpClient(timeout=12.0)
    erreurs: list[str] = []

    ouvertes: list[dict] = []
    terminees: list[dict] = []

    code_o, html_o, _h, err_o = client.get_text(URL_OUVERTES)
    if err_o or code_o != 200:
        erreurs.append(f"ouvertes: {err_o}")
    else:
        ouvertes = [_normaliser_grille(g) for g in extraire_grilles_html(html_o)]

    code_r, html_r, _hr, err_r = client.get_text(URL_RESULTATS)
    if err_r or code_r != 200:
        erreurs.append(f"resultats: {err_r}")
    else:
        terminees = [_normaliser_grille(g) for g in extraire_grilles_html(html_r)]

    return {
        "ouvertes": ouvertes,
        "terminees": terminees,
        "sante": {
            "source": "FDJ Grilles",
            "ok": len(ouvertes) > 0 or len(terminees) > 0,
            "nb_items": len(ouvertes) + len(terminees),
            "details": f"{len(ouvertes)} grilles ouvertes, {len(terminees)} grilles réglées",
            "erreurs": erreurs,
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
