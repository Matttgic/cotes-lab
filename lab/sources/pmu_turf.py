"""Collecteur PMU Hippique (API officielle TurfInfo) et support optionnel Betfair Exchange."""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta, timezone

from ..correspondance import instant_utc
from ..http import HttpClient

logger = logging.getLogger(__name__)

BASE = "https://online.turfinfo.api.pmu.fr/rest/client/61"


def _date_pmu(dt: datetime) -> str:
    # Heure de Paris approximée (+1h hiver / +2h) : pour le programme du jour, +1h suffit largement
    paris = dt.astimezone(timezone(timedelta(hours=1)))
    return paris.strftime("%d%m%Y")


def lire_rapports_definitifs(
    http: HttpClient,
    date_pmu: str,
    num_reunion: int,
    num_course: int,
) -> dict | None:
    """Lit les rapports définitifs officiels d'une course terminée."""
    url = f"{BASE}/programme/{date_pmu}/R{num_reunion}/C{num_course}/rapports-definitifs"
    code, doc, _h, err = http.get_json(url, params={"specialisation": "INTERNET"}, timeout=8.0)
    if err or code != 200 or not isinstance(doc, list):
        return None
    gagnant: dict[str, float] = {}
    place: dict[str, float] = {}
    rembourse = False
    for bloc in doc:
        if not isinstance(bloc, dict):
            continue
        tp = str(bloc.get("typePari") or "")
        if bloc.get("rembourse"):
            rembourse = True
        for r in bloc.get("rapports") or []:
            comb = str(r.get("combinaison") or "").strip()
            div = r.get("dividendePourUnEuro") or r.get("dividende")
            if not comb or isinstance(div, bool) or not isinstance(div, (int, float)):
                continue
            cote = round(float(div) / 100.0, 2)
            if tp in ("E_SIMPLE_GAGNANT", "SIMPLE_GAGNANT"):
                gagnant[comb] = cote
            elif tp in ("E_SIMPLE_PLACE", "SIMPLE_PLACE"):
                place[comb] = cote
    return {"simple_gagnant": gagnant, "simple_place": place, "rembourse": rembourse}


def _collecter_betfair_turf(http: HttpClient) -> list[dict]:
    """Optionnel : lit Betfair Exchange Horse Racing si ``BETFAIR_RELAIS_URL`` est configuré."""
    url = os.environ.get("BETFAIR_RELAIS_URL", "").strip()
    secret = os.environ.get("BETFAIR_RELAIS_SECRET", "").strip()
    if not url or not secret:
        return []
    payload = {
        "method": "POST",
        "url": "https://ero.betfair.com/www/sports/exchange/readonly/v1/bymarket",
        "headers": {"X-Application": "nzIFcwyWhrlwYMrh", "Accept": "application/json"},
    }
    # Requête de recherche de marchés Win (eventTypeId=7) via scan-inbf
    search_body = {
        "filter": {
            "eventTypeIds": [7],
            "marketTypeCodes": ["WIN"],
            "turnInPlayEnabled": True,
        },
        "maxResults": 40,
        "facets": [{"type": "EVENT", "maxValues": 40}],
    }
    try:
        code, res, err = http.post_json(
            url,
            {
                "url": "https://scan-inbf.betfair.com/www/sports/navigation/facet/v1/search",
                "method": "POST",
                "body": search_body,
                "headers": {"X-Application": "nzIFcwyWhrlwYMrh", "Content-Type": "application/json"},
            },
            headers={"x-secret": secret},
            timeout=10.0,
        )
        if err or code != 200 or not isinstance(res, dict):
            return []
        out = []
        for m in (res.get("attachments", {}).get("markets") or {}).values():
            if isinstance(m, dict):
                out.append(m)
        return out
    except Exception:
        return []


def collecter(
    http: HttpClient | None = None,
    *,
    horizon_minutes: int = 120,
    max_courses: int = 16,
) -> dict:
    """Collecte les courses PMU à venir et leurs partants/rapports directs."""
    t0 = time.monotonic()
    client = http or HttpClient(timeout=10.0)
    maintenant_dt = datetime.now(timezone.utc)
    date_str = _date_pmu(maintenant_dt)
    erreurs: list[str] = []

    code, prog, _h, err = client.get_json(f"{BASE}/programme/{date_str}", timeout=10.0)
    if err or code != 200 or not isinstance(prog, dict):
        return {
            "courses": [],
            "betfair_turf": [],
            "date_pmu": date_str,
            "sante": {
                "source": "PMU Turf",
                "ok": False,
                "nb_items": 0,
                "details": "Programme indisponible",
                "erreurs": [err or f"HTTP {code}"],
                "duree_s": round(time.monotonic() - t0, 2),
            },
        }

    reunions = (prog.get("programme") or {}).get("reunions") or []
    candidates = []
    for reun in reunions:
        rnum = reun.get("numOfficiel")
        pays = (reun.get("pays") or {}).get("code") or ""
        hippo = (reun.get("hippodrome") or {}).get("libelleCourt") or ""
        for c in reun.get("courses") or []:
            cnum = c.get("numOrdre")
            statut = str(c.get("statut") or "")
            if statut in ("ARRIVEE_DEFINITIVE_COMPLETE", "ANNULEE", "ARRIVEE_PROVISOIRE"):
                continue
            depart_dt = instant_utc(c.get("heureDepart"))
            if depart_dt is None:
                continue
            diff_min = (depart_dt - maintenant_dt).total_seconds() / 60.0
            if -5.0 <= diff_min <= horizon_minutes:
                candidates.append((diff_min, rnum, cnum, pays, hippo, c, depart_dt))

    candidates.sort(key=lambda x: x[0])
    courses_detail: list[dict] = []
    nb_partants = 0

    for diff_min, rnum, cnum, pays, hippo, c_meta, depart_dt in candidates[:max_courses]:
        code_p, p_doc, _hp, err_p = client.get_json(
            f"{BASE}/programme/{date_str}/R{rnum}/C{cnum}/participants",
            timeout=8.0,
        )
        if err_p or code_p != 200 or not isinstance(p_doc, dict):
            continue
        partants = []
        for pt in p_doc.get("participants") or []:
            if pt.get("statut") != "PARTANT":
                continue
            rd = pt.get("dernierRapportDirect") or {}
            rr = pt.get("dernierRapportReference") or {}
            cote_dir = rd.get("rapport")
            cote_ref = rr.get("rapport")
            if isinstance(cote_dir, bool) or not isinstance(cote_dir, (int, float)) or cote_dir <= 1.0:
                continue
            partants.append({
                "num": int(pt.get("numPmu") or 0),
                "nom": str(pt.get("nom") or "").strip(),
                "cote_direct": float(cote_dir),
                "cote_ref": float(cote_ref) if isinstance(cote_ref, (int, float)) and cote_ref > 1.0 else None,
                "grosse_prise": bool(rd.get("grossePrise")),
                "tendance": rd.get("nombreIndicateurTendance"),
                "favori": bool(rd.get("favoris")),
                "musique": str(pt.get("musique") or ""),
            })
        if len(partants) < 4:
            continue
        nb_partants += len(partants)
        courses_detail.append({
            "date_pmu": date_str,
            "reunion": rnum,
            "course": cnum,
            "pays": pays,
            "hippodrome": hippo,
            "libelle": str(c_meta.get("libelleCourt") or c_meta.get("libelle") or ""),
            "discipline": str(c_meta.get("discipline") or ""),
            "depart": depart_dt.isoformat(),
            "minutes_avant_depart": round(diff_min, 1),
            "nb_partants": len(partants),
            "partants": partants,
        })

    betfair_turf = _collecter_betfair_turf(client)

    return {
        "courses": courses_detail,
        "betfair_turf": betfair_turf,
        "date_pmu": date_str,
        "sante": {
            "source": "PMU Turf",
            "ok": True,
            "nb_items": nb_partants,
            "details": f"{len(courses_detail)} courses à venir ({nb_partants} partants), Betfair={len(betfair_turf)}",
            "erreurs": erreurs,
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
