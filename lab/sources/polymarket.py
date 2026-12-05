"""Collecteur Polymarket Gamma API pour Outrights sportifs à liquidité élevée."""
from __future__ import annotations

import json
import time
from typing import Any

from ..correspondance import instant_utc
from ..http import HttpClient

BASE = "https://gamma-api.polymarket.com"


def _float_ou_none(x) -> float | None:
    if isinstance(x, bool) or x is None:
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def collecter(
    http: HttpClient | None = None,
    *,
    liquidite_min: float = 3000.0,
    spread_max: float = 0.08,
) -> dict[str, Any]:
    """Collecte les outrights sportifs actifs Polymarket (Champions League, NBA, EPL, etc.)."""
    t0 = time.monotonic()
    client = http or HttpClient(timeout=12.0)
    erreurs: list[str] = []
    outrights: list[dict] = []

    code, doc, _h, err = client.get_json(
        f"{BASE}/events",
        params={
            "active": "true",
            "closed": "false",
            "limit": "100",
            "order": "volume",
            "ascending": "false",
            "tag_slug": "sports",
        },
        timeout=12.0,
    )
    if err or code != 200 or not isinstance(doc, list):
        return {
            "outrights": [],
            "sante": {
                "source": "Polymarket",
                "ok": False,
                "nb_items": 0,
                "details": "API Gamma indisponible",
                "erreurs": [err or f"HTTP {code}"],
                "duree_s": round(time.monotonic() - t0, 2),
            },
        }

    for ev in doc:
        if not isinstance(ev, dict):
            continue
        titre = str(ev.get("title") or "").strip()
        mkts = ev.get("markets") or []
        if len(mkts) < 3:
            continue
        fin_dt = instant_utc(ev.get("endDate"))
        fin_iso = fin_dt.isoformat() if fin_dt else None
        for m in mkts:
            if not isinstance(m, dict) or m.get("closed"):
                continue
            sel = str(m.get("groupItemTitle") or m.get("question") or "").strip()
            if not sel:
                continue
            liq = _float_ou_none(m.get("liquidityNum")) or 0.0
            if liq < liquidite_min:
                continue
            bid = _float_ou_none(m.get("bestBid"))
            ask = _float_ou_none(m.get("bestAsk"))
            if bid is not None and ask is not None and 0.0 < bid <= ask < 1.0:
                spread = ask - bid
                if spread > spread_max:
                    continue
                proba = 0.5 * (bid + ask)
            else:
                raw_prices = m.get("outcomePrices")
                if isinstance(raw_prices, str):
                    try:
                        raw_prices = json.loads(raw_prices)
                    except ValueError:
                        raw_prices = None
                if isinstance(raw_prices, list) and raw_prices:
                    proba = _float_ou_none(raw_prices[0])
                else:
                    proba = None
                spread = None
            if proba is None or not (0.005 <= proba <= 0.96):
                continue
            outrights.append({
                "source": "Polymarket",
                "event_id": str(ev.get("id") or ""),
                "competition": titre,
                "selection": sel,
                "proba_juste": round(proba, 5),
                "cote_juste": round(1.0 / proba, 3),
                "liquidite": round(liq, 0),
                "spread": round(spread, 4) if spread is not None else None,
                "fin": fin_iso,
            })

    return {
        "outrights": outrights,
        "sante": {
            "source": "Polymarket",
            "ok": len(outrights) > 0,
            "nb_items": len(outrights),
            "details": f"{len(outrights)} sélections outrights liquides",
            "erreurs": erreurs,
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
