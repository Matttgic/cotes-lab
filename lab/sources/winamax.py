"""Collecteur direct Winamax (Socket.IO) pour les cotes 1N2 avec garantie Early Payout intégrée.

Winamax est le seul opérateur ANJ (déc. 2026) incluant par défaut la garantie
« 2 buts d'avance » sur le 1N2 Football standard (``eligibleGuarantee == 'TWO_GOALS_AHEAD_GUARANTEE'``)
et « 15 points d'avance » sur le 1N2 Rugby (``eligibleGuarantee == 'FIFTEEN_POINTS_AHEAD_GUARANTEE'``).
La lecture WebSocket utilise systématiquement ``recv_fragment`` + ``select.select`` afin
de ne jamais bloquer au-delà du budget imparti.
"""
from __future__ import annotations

import json
import select
import time
from datetime import datetime, timedelta, timezone
from typing import Any

URL_WS = "wss://sports-eu-west-3.winamax.fr/uof-sports-server/socket.io/?EIO=4&transport=websocket"
ORIGIN = "https://www.winamax.fr"

SPORTS_WINAMAX: tuple[tuple[int, str, str], ...] = (
    (1, "football", "TWO_GOALS_AHEAD_GUARANTEE"),
    (12, "rugby", "FIFTEEN_POINTS_AHEAD_GUARANTEE"),
)

_CODE_ISSUE = {"1": "DOM", "x": "NUL", "X": "NUL", "2": "EXT"}


def recevoir_borne(ws: Any, fin_mono: float) -> str:
    """Lit une trame texte complète depuis ``ws`` avant ``fin_mono`` (ou lève ``TimeoutError``)."""
    fragment = getattr(ws, "recv_fragment", None)
    if fragment is None:
        return str(ws.recv_str())
    from curl_cffi import CurlECode, CurlError, CurlInfo, CurlWsFlag

    prise = ws.curl.getinfo(CurlInfo.ACTIVESOCKET)
    morceaux: list[bytes] = []
    while True:
        try:
            morceau, trame = fragment()
        except CurlError as exc:
            if exc.code != CurlECode.AGAIN:
                raise
            reste = fin_mono - time.monotonic()
            if reste <= 0:
                raise TimeoutError("délai WebSocket Winamax") from None
            select.select([prise], [], [], min(0.5, reste))
            continue
        if trame.flags & (CurlWsFlag.PING | CurlWsFlag.PONG):
            continue
        if trame.flags & CurlWsFlag.CLOSE:
            raise OSError("fermeture WebSocket Winamax")
        morceaux.append(morceau)
        if trame.bytesleft == 0 and not (trame.flags & CurlWsFlag.CONT):
            return b"".join(morceaux).decode("utf-8")
        if time.monotonic() >= fin_mono:
            raise TimeoutError("délai assemblage trame Winamax")


def _heure_unix(val: Any) -> datetime | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        return datetime.fromtimestamp(float(val), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _float_sain(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        v = float(val)
    except (TypeError, ValueError):
        return None
    return v if v > 1.0 else None


def parser_reponses_winamax(
    doc: dict[str, Any],
    sport: str,
    garantie_attendue: str | None = None,
    horizon_heures: float = 48.0,
    maintenant: datetime | None = None,
) -> tuple[list[dict], list[dict]]:
    """Transforme une réponse JSON ``sport:<id>`` Winamax en ``(matchs, lignes)`` normalisés."""
    if not isinstance(doc, dict):
        return [], []
    ref_dt = maintenant or datetime.now(timezone.utc)
    max_dt = ref_dt + timedelta(hours=horizon_heures)

    matches_raw = doc.get("matches") or {}
    bets_raw = doc.get("bets") or {}
    outcomes_raw = doc.get("outcomes") or {}
    odds_raw = doc.get("odds") or {}

    if not isinstance(matches_raw, dict) or not isinstance(bets_raw, dict):
        return [], []

    # Indexe le pari 1N2 principal par matchId
    bets_par_match: dict[str, list[dict]] = {}
    for b in bets_raw.values():
        if not isinstance(b, dict):
            continue
        if b.get("available") is False or b.get("betTypeIsLive"):
            continue
        if int(b.get("marketId") or 0) != 1:
            continue
        mid = str(b.get("matchId") or "")
        if mid:
            bets_par_match.setdefault(mid, []).append(b)

    matchs: list[dict] = []
    lignes: list[dict] = []

    for mid_cle, m in matches_raw.items():
        if not isinstance(m, dict):
            continue
        if m.get("status") != "PREMATCH":
            continue
        dom = str(m.get("competitor1Name") or "").strip()
        ext = str(m.get("competitor2Name") or "").strip()
        if not dom or not ext:
            continue
        deb_dt = _heure_unix(m.get("matchStart"))
        if not deb_dt or deb_dt <= ref_dt or deb_dt > max_dt:
            continue

        mid = str(m.get("matchId") or mid_cle)
        cands = bets_par_match.get(mid) or []
        if not cands:
            continue
        # Privilégie mainBetId s'il s'agit du marché 1N2 temps réglementaire
        main_bid = str(m.get("mainBetId") or "")
        choisi = next((b for b in cands if str(b.get("betId") or "") == main_bid), cands[0])

        guar = str(choisi.get("eligibleGuarantee") or "")
        ep_inclus = (guar == garantie_attendue) if garantie_attendue else bool(guar)

        issues_cotes: dict[str, float] = {}
        for oid in choisi.get("outcomes") or []:
            oc = outcomes_raw.get(str(oid))
            if not isinstance(oc, dict) or oc.get("available") is False:
                continue
            issue = _CODE_ISSUE.get(str(oc.get("code") or ""))
            cote = _float_sain(odds_raw.get(str(oid)))
            if issue and cote:
                issues_cotes[issue] = cote

        if set(issues_cotes) != {"DOM", "NUL", "EXT"}:
            continue

        debut_iso = deb_dt.isoformat()
        match_id_norm = f"wina:{mid}"
        ligue = str(m.get("tournamentName") or m.get("categoryName") or "").strip()

        matchs.append({
            "sport": sport,
            "match_id": match_id_norm,
            "domicile": dom,
            "exterieur": ext,
            "ligue": ligue,
            "debut": debut_iso,
            "bookmaker": "Winamax",
            "ep_inclus": ep_inclus,
        })

        for iss, cote in issues_cotes.items():
            lignes.append({
                "sport": sport,
                "match_id": match_id_norm,
                "domicile": dom,
                "exterieur": ext,
                "ligue": ligue,
                "debut": debut_iso,
                "bookmaker": "Winamax",
                "marche": "RESULTAT_1N2",
                "periode": "MATCH",
                "ligne": None,
                "issue": iss,
                "cote": cote,
                "ep_inclus": ep_inclus,
                "eligible_guarantee": guar or None,
            })

    return matchs, lignes


def collecter(horizon_heures: float = 48.0, timeout_s: float = 16.0) -> dict[str, Any]:
    """Collecte les cotes 1N2 Football & Rugby Winamax avec tag d'éligibilité EP+2/+15."""
    t0 = time.monotonic()
    fin = t0 + max(5.0, timeout_s)
    matchs: list[dict] = []
    lignes: list[dict] = []
    erreurs: list[str] = []

    ws = None
    sess = None
    try:
        from curl_cffi.requests import Session

        sess = Session(impersonate="chrome")
        ws = sess.ws_connect(URL_WS, headers={"Origin": ORIGIN}, timeout=min(8.0, timeout_s))
        msg_open = recevoir_borne(ws, min(fin, time.monotonic() + 6.0))
        if not msg_open.startswith("0"):
            raise OSError("handshake Engine.IO inattendu")
        ws.send_str("40")
        msg_ns = recevoir_borne(ws, min(fin, time.monotonic() + 6.0))
        if not msg_ns.startswith("40"):
            raise OSError("namespace Socket.IO refusé")

        for sid, sport, guar in SPORTS_WINAMAX:
            if time.monotonic() >= fin - 1.5:
                erreurs.append(f"{sport}: budget dépassé")
                break
            rid = f"lab_{sid}"
            route = f"sport:{sid}"
            ws.send_str("42" + json.dumps(["m", {"route": route, "requestId": rid}], separators=(",", ":")))
            fin_req = min(fin, time.monotonic() + 8.0)
            rep = None
            for _ in range(12):
                trame = recevoir_borne(ws, fin_req)
                if trame == "2":
                    ws.send_str("3")
                    continue
                if not trame.startswith("42"):
                    continue
                try:
                    arr = json.loads(trame[2:])
                except ValueError:
                    continue
                body = arr[1] if isinstance(arr, list) and len(arr) > 1 else None
                if isinstance(body, dict) and body.get("requestId") == rid:
                    rep = body
                    break
            if not rep:
                erreurs.append(f"{sport}: réponse absente")
                continue
            m_sp, l_sp = parser_reponses_winamax(rep, sport=sport, garantie_attendue=guar, horizon_heures=horizon_heures)
            matchs.extend(m_sp)
            lignes.extend(l_sp)
    except Exception as exc:  # noqa: BLE001
        erreurs.append(f"{type(exc).__name__}: {str(exc)[:110]}")
    finally:
        try:
            if ws is not None:
                ws.close()
        except Exception:  # noqa: BLE001
            pass

    nb_ep = sum(1 for m in matchs if m.get("ep_inclus"))
    return {
        "matchs": matchs,
        "lignes": lignes,
        "sante": {
            "source": "Winamax Direct",
            "ok": len(matchs) > 0,
            "nb_items": len(lignes),
            "details": f"{len(matchs)} matchs 1N2 ({nb_ep} avec garantie EP incluse)",
            "erreurs": erreurs,
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
