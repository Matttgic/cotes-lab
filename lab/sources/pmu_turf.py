"""Collecteur PMU Hippique (API officielle TurfInfo) et support Betfair Exchange via relais."""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from ..correspondance import instant_utc
from ..http import HttpClient

logger = logging.getLogger(__name__)

BASE = "https://online.turfinfo.api.pmu.fr/rest/client/61"
AK_DEFAUT_BETFAIR = "nzIFcwyWhrlwYMrh"
_RE_NUM_CHEVAL = re.compile(r"^\s*\d+\s*[\.\)]\s*")
_RE_PAYS_CHEVAL = re.compile(r"\s*\([A-Z]{2,4}\)\s*$")
_RE_MOTIFS_AK = (
    re.compile(r"""["']?appKey["']?\s*[:=]\s*["']([A-Za-z0-9]{16})["']"""),
    re.compile(r"""[?&]_ak=([A-Za-z0-9]{16})"""),
)


def _date_pmu(dt: datetime) -> str:
    # Heure de Paris approximée (+1h hiver / +2h) : pour le programme du jour, +1h suffit largement
    paris = dt.astimezone(timezone(timedelta(hours=1)))
    return paris.strftime("%d%m%Y")


def _nettoyer_nom_cheval(nom: str | None) -> str:
    """Nettoie « 1. Ouragan (FR) » -> « Ouragan » pour comparaison PMU / Betfair."""
    s = str(nom or "").strip()
    s = _RE_NUM_CHEVAL.sub("", s)
    while _RE_PAYS_CHEVAL.search(s):
        s = _RE_PAYS_CHEVAL.sub("", s)
    return re.sub(r"\s+", " ", s).strip()


def _nombre(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parser_bymarket_betfair_turf(
    doc: dict[str, Any] | None,
    maintenant: datetime | None = None,
) -> list[dict[str, Any]]:
    """Normalise une réponse ``ero.betfair.com/.../bymarket`` pour les courses WIN pré-départ."""
    if not isinstance(doc, dict):
        return []
    out: list[dict[str, Any]] = []
    for et in doc.get("eventTypes") or []:
        if not isinstance(et, dict):
            continue
        for noeud in et.get("eventNodes") or []:
            if not isinstance(noeud, dict):
                continue
            ev = noeud.get("event") or {}
            event_id = str(noeud.get("eventId") or ev.get("eventId") or "")
            venue = str(ev.get("venue") or "").strip()
            country = str(ev.get("countryCode") or "").strip()
            open_date = ev.get("openDate")

            for m in noeud.get("marketNodes") or []:
                if not isinstance(m, dict):
                    continue
                etat = m.get("state") or {}
                desc = m.get("description") or {}
                if etat.get("status") != "OPEN" or etat.get("inplay"):
                    continue

                market_name = str(desc.get("marketName") or "").strip()
                mtype_raw = str(desc.get("marketType") or "").upper()
                if mtype_raw in ("WIN", "PLACE"):
                    market_type = mtype_raw
                elif "place" in market_name.lower() or "tbp" in market_name.lower():
                    market_type = "PLACE"
                else:
                    market_type = "WIN"

                raw_nw = etat.get("numberOfWinners")
                if isinstance(raw_nw, (int, float)) and not isinstance(raw_nw, bool) and int(raw_nw) >= 1:
                    nb_winners = int(raw_nw)
                else:
                    nb_winners = 3 if market_type == "PLACE" else 1

                start_dt = instant_utc(desc.get("marketTime") or open_date)
                total_matched = _nombre(etat.get("totalMatched")) or 0.0

                bruts: list[dict[str, Any]] = []
                for runner in m.get("runners") or []:
                    if not isinstance(runner, dict):
                        continue
                    r_state = runner.get("state") or {}
                    if r_state.get("status", "ACTIVE") != "ACTIVE":
                        continue
                    r_desc = runner.get("description") or {}
                    nom_brut = str(r_desc.get("runnerName") or "")
                    nom = _nettoyer_nom_cheval(nom_brut)
                    if not nom:
                        continue
                    ex = runner.get("exchange") or {}
                    backs = ex.get("availableToBack") or []
                    lays = ex.get("availableToLay") or []
                    if not backs or not lays:
                        continue
                    b = _nombre(backs[0].get("price")) if isinstance(backs[0], dict) else None
                    l = _nombre(lays[0].get("price")) if isinstance(lays[0], dict) else None
                    if b is None or l is None or not (1.01 < b <= l):
                        continue
                    if (l - b) / b > 0.25:
                        continue
                    mid = round(0.5 * (b + l), 4)
                    bruts.append({
                        "selection_id": runner.get("selectionId"),
                        "nom": nom,
                        "nom_brut": nom_brut,
                        "back": round(b, 4),
                        "lay": round(l, 4),
                        "mid": mid,
                        "inv_raw": 1.0 / mid,
                    })

                if not bruts:
                    continue

                somme_inv = sum(x["inv_raw"] for x in bruts)
                normaliser = len(bruts) >= 2 and (0.85 * nb_winners) <= somme_inv <= (1.35 * nb_winners)
                runners_norm = [
                    {
                        "selection_id": x["selection_id"],
                        "nom": x["nom"],
                        "back": x["back"],
                        "lay": x["lay"],
                        "mid": x["mid"],
                        "proba_juste": round(min(0.98, x["inv_raw"] * nb_winners / somme_inv), 5)
                        if normaliser else round(min(0.98, x["inv_raw"]), 5),
                    }
                    for x in bruts
                ]
                out.append({
                    "market_id": str(m.get("marketId") or ""),
                    "event_id": event_id,
                    "venue": venue,
                    "country": country,
                    "market_name": market_name,
                    "market_type": market_type,
                    "number_of_winners": nb_winners,
                    "start_time": start_dt.isoformat() if start_dt else None,
                    "total_matched": round(total_matched, 2),
                    "runners": runners_norm,
                })
    return out


def url_course_pmu(date_pmu: str, num_reunion: int, num_course: int) -> str:
    """Page publique PMU de la course (programme, arrivée et rapports officiels)."""
    return f"https://www.pmu.fr/turf/{date_pmu}/R{num_reunion}/C{num_course}/"


def lire_rapports_definitifs(
    http: HttpClient,
    date_pmu: str,
    num_reunion: int,
    num_course: int,
) -> dict | None:
    """Lit les rapports définitifs officiels d'une course terminée.

    ``rembourse`` ne concerne que les paris simples (gagnant / placé) : un remboursement
    d'un autre type de pari (Quinté, Multi…) ne doit pas annuler un Simple.
    """
    url = f"{BASE}/programme/{date_pmu}/R{num_reunion}/C{num_course}/rapports-definitifs"
    code, doc, _h, err = http.get_json(url, params={"specialisation": "INTERNET"}, timeout=8.0)
    if err or code != 200 or not isinstance(doc, list):
        return None
    gagnant: dict[str, float] = {}
    place: dict[str, float] = {}
    rembourse_sg = rembourse_sp = False
    for bloc in doc:
        if not isinstance(bloc, dict):
            continue
        tp = str(bloc.get("typePari") or "")
        est_sg = tp in ("E_SIMPLE_GAGNANT", "SIMPLE_GAGNANT")
        est_sp = tp in ("E_SIMPLE_PLACE", "SIMPLE_PLACE")
        if bloc.get("rembourse"):
            rembourse_sg = rembourse_sg or est_sg
            rembourse_sp = rembourse_sp or est_sp
        for r in bloc.get("rapports") or []:
            comb = str(r.get("combinaison") or "").strip()
            div = r.get("dividendePourUnEuro") or r.get("dividende")
            if not comb or isinstance(div, bool) or not isinstance(div, (int, float)):
                continue
            cote = round(float(div) / 100.0, 2)
            if est_sg:
                gagnant[comb] = cote
            elif est_sp:
                place[comb] = cote
    return {
        "simple_gagnant": gagnant,
        "simple_place": place,
        "rembourse": rembourse_sg and rembourse_sp,
        "rembourse_sg": rembourse_sg,
        "rembourse_sp": rembourse_sp,
        "api": f"{url}?specialisation=INTERNET",
        "url": url_course_pmu(date_pmu, num_reunion, num_course),
    }


def lire_participants(
    http: HttpClient,
    date_pmu: str,
    num_reunion: int,
    num_course: int,
) -> dict[str, dict] | None:
    """Partants officiels : ``{"4": {"nom": "MAXIMILIEN", "statut": "PARTANT", "ordre": 2}}``.

    Sert à rembourser un non-partant (règle PMU) et à afficher l'arrivée officielle.
    """
    url = f"{BASE}/programme/{date_pmu}/R{num_reunion}/C{num_course}/participants"
    code, doc, _h, err = http.get_json(url, params={"specialisation": "INTERNET"}, timeout=8.0)
    if err or code != 200 or not isinstance(doc, dict):
        return None
    out: dict[str, dict] = {}
    for x in doc.get("participants") or []:
        if not isinstance(x, dict) or x.get("numPmu") is None:
            continue
        ordre = x.get("ordreArrivee")
        rd = x.get("dernierRapportDirect") or {}
        cote_dep = rd.get("rapport") if isinstance(rd, dict) else None
        cote_dep_val = (
            round(float(cote_dep), 2)
            if isinstance(cote_dep, (int, float)) and not isinstance(cote_dep, bool) and float(cote_dep) > 1.0
            else None
        )
        out[str(x.get("numPmu"))] = {
            "nom": _nettoyer_nom_cheval(x.get("nom")),
            "statut": str(x.get("statut") or "").upper(),
            "ordre": int(ordre) if isinstance(ordre, (int, float)) and not isinstance(ordre, bool) else None,
            "incident": x.get("incident"),
            "cote_depart": cote_dep_val,
        }
    return out or None


def _appel_betfair_relais(
    http: HttpClient,
    url_relais: str,
    secret: str,
    region: str,
    methode: str,
    url_bf: str,
    params: dict[str, Any] | None = None,
    corps: dict[str, Any] | None = None,
    timeout: float = 12.0,
) -> tuple[int, str]:
    payload: dict[str, Any] = {
        "methode": methode,
        "url": url_bf,
        "params": params or {},
    }
    if corps is not None:
        payload["corps"] = corps
    code, doc, err = http.post_json(
        url_relais,
        payload,
        headers={"x-secret": secret, "x-region": region},
        timeout=timeout,
    )
    if err or code != 200 or not isinstance(doc, dict):
        return 0, ""
    st = doc.get("status")
    return (int(st) if isinstance(st, int) else 0), str(doc.get("corps") or "")


def _relire_ak_betfair(
    http: HttpClient,
    url_relais: str,
    secret: str,
    region: str,
) -> str | None:
    st, html = _appel_betfair_relais(
        http,
        url_relais,
        secret,
        region,
        "GET",
        "https://www.betfair.com/exchange/plus/",
        timeout=10.0,
    )
    if st != 200 or not html:
        return None
    for motif in _RE_MOTIFS_AK:
        trouves = motif.findall(html)
        if trouves:
            return str(trouves[0])
    return None


def _collecter_betfair_turf(
    http: HttpClient,
    erreurs: list[str] | None = None,
    horizon_minutes: int = 150,
) -> list[dict[str, Any]]:
    """Lit Betfair Exchange Horse Racing via ``BETFAIR_RELAIS_URL`` (Irlande ``eu-west-1``)."""
    url_relais = os.environ.get("BETFAIR_RELAIS_URL", "").strip()
    secret = os.environ.get("BETFAIR_RELAIS_SECRET", "").strip()
    if not url_relais.lower().startswith("https://") or not secret:
        return []

    region = os.environ.get("BETFAIR_RELAIS_REGION", "").strip() or "eu-west-1"
    ak = os.environ.get("BETFAIR_AK", "").strip() or AK_DEFAUT_BETFAIR

    search_body = {
        "filter": {
            "marketBettingTypes": ["ODDS"],
            "productTypes": ["EXCHANGE"],
            "marketTypeCodes": ["WIN", "PLACE"],
            "selectBy": "FIRST_TO_START",
            "contentGroup": {"language": "en", "regionCode": "UK"},
            "turnInPlayEnabled": True,
            "maxResults": 0,
            "eventTypeIds": [7],
        },
        "facets": [
            {
                "type": "EVENT",
                "skipValues": 0,
                "maxValues": 60,
                "next": {"type": "MARKET", "skipValues": 0, "maxValues": 20},
            }
        ],
        "currencyCode": "EUR",
        "locale": "en_GB",
    }

    try:
        st, corps = _appel_betfair_relais(
            http,
            url_relais,
            secret,
            region,
            "POST",
            "https://scan-inbf.betfair.com/www/sports/navigation/facet/v1/search",
            params={"_ak": ak, "alt": "json"},
            corps=search_body,
            timeout=10.0,
        )
        if st in (400, 401):
            nouv_ak = _relire_ak_betfair(http, url_relais, secret, region)
            if nouv_ak and nouv_ak != ak:
                ak = nouv_ak
                st, corps = _appel_betfair_relais(
                    http,
                    url_relais,
                    secret,
                    region,
                    "POST",
                    "https://scan-inbf.betfair.com/www/sports/navigation/facet/v1/search",
                    params={"_ak": ak, "alt": "json"},
                    corps=search_body,
                    timeout=10.0,
                )
        if st != 200 or not corps:
            if erreurs is not None:
                erreurs.append(f"Betfair search HTTP {st}")
            return []

        doc1 = json.loads(corps)
        mkts_att = (doc1.get("attachments") or {}).get("markets") or {}
        if not isinstance(mkts_att, dict) or not mkts_att:
            return []

        maintenant = datetime.now(timezone.utc)
        cibles: list[tuple[float, float, str]] = []
        sans_heure: list[tuple[float, str]] = []
        for mid_key, m in mkts_att.items():
            if not isinstance(m, dict):
                continue
            mid = str(m.get("marketId") or mid_key or "")
            if not mid or m.get("inplay"):
                continue
            if str(m.get("marketType") or "WIN") not in ("WIN", "PLACE"):
                continue
            if str(m.get("marketStatus") or "OPEN") not in ("OPEN", ""):
                continue
            matched = _nombre(m.get("totalMatched")) or 0.0
            dt = instant_utc(m.get("marketTime") or m.get("marketStartTime"))
            if dt is not None:
                diff_min = (dt - maintenant).total_seconds() / 60.0
                if -5.0 <= diff_min <= horizon_minutes:
                    cibles.append((diff_min, -matched, mid))
            else:
                sans_heure.append((-matched, mid))

        cibles.sort(key=lambda x: (x[0], x[1]))
        market_ids = [x[2] for x in cibles[:60]]
        if not market_ids and sans_heure:
            sans_heure.sort()
            market_ids = [x[1] for x in sans_heure[:40]]
        if not market_ids:
            return []

        marches: list[dict[str, Any]] = []
        for idx in range(0, len(market_ids), 20):
            lot = market_ids[idx:idx + 20]
            st_b, corps_b = _appel_betfair_relais(
                http,
                url_relais,
                secret,
                region,
                "GET",
                "https://ero.betfair.com/www/sports/exchange/readonly/v1/bymarket",
                params={
                    "_ak": ak,
                    "alt": "json",
                    "marketIds": ",".join(lot),
                    "types": "MARKET_STATE,MARKET_DESCRIPTION,EVENT,RUNNER_DESCRIPTION,RUNNER_STATE,RUNNER_EXCHANGE_PRICES_BEST",
                },
                timeout=12.0,
            )
            if st_b != 200 or not corps_b:
                if erreurs is not None:
                    erreurs.append(f"Betfair bymarket HTTP {st_b}")
                continue
            doc_b = json.loads(corps_b)
            marches.extend(parser_bymarket_betfair_turf(doc_b, maintenant=maintenant))

        return marches
    except Exception as exc:  # noqa: BLE001
        if erreurs is not None:
            erreurs.append(f"Betfair erreur: {type(exc).__name__}")
        return []


def collecter(
    http: HttpClient | None = None,
    *,
    horizon_minutes: int = 120,
    max_courses: int = 16,
) -> dict:
    """Collecte les courses PMU à venir et leurs partants/rapports directs + Betfair Exchange."""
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

    betfair_turf = _collecter_betfair_turf(client, erreurs=erreurs)
    nb_bf_runners = sum(len(m.get("runners") or []) for m in betfair_turf)
    nb_win = sum(1 for m in betfair_turf if (m.get("market_type") or "WIN") == "WIN")
    nb_place = sum(1 for m in betfair_turf if (m.get("market_type") or "WIN") == "PLACE")
    bf_txt = f"{nb_win} WIN / {nb_place} PLACE ({nb_bf_runners} partants)" if betfair_turf else "0"

    return {
        "courses": courses_detail,
        "betfair_turf": betfair_turf,
        "date_pmu": date_str,
        "sante": {
            "source": "PMU Turf",
            "ok": True,
            "nb_items": nb_partants + nb_bf_runners,
            "details": f"{len(courses_detail)} courses à venir ({nb_partants} partants), Betfair={bf_txt}",
            "erreurs": erreurs,
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
