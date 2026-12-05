"""Collecteur direct Winamax (Socket.IO) : cotes 1N2 avec Early Payout + Grilles mutualisées.

1. Cotes 1N2 Football & Rugby :
   Winamax est le seul opérateur ANJ (déc. 2026) incluant par défaut la garantie
   « 2 buts d'avance » sur le 1N2 Football standard (``eligibleGuarantee == 'TWO_GOALS_AHEAD_GUARANTEE'``)
   et « 15 points d'avance » sur le 1N2 Rugby (``eligibleGuarantee == 'FIFTEEN_POINTS_AHEAD_GUARANTEE'``).

2. Grilles Winamax (Grille 7, Grille 9 Ligue 1, Grille 12) :
   Récupère sur le même WebSocket ``gridsServer`` les grilles ouvertes, les grilles
   collectives publiques (tendance empirique des joueurs), les reports (``addedAmount``)
   et les grilles terminées avec rapports officiels exacts pour le règlement automatique.

La lecture WebSocket utilise systématiquement ``recv_fragment`` + ``select.select`` afin
de ne jamais bloquer au-delà du budget imparti.
"""
from __future__ import annotations

import json
import re
import select
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from ..marge import proba_justes

URL_WS = "wss://sports-eu-west-3.winamax.fr/uof-sports-server/socket.io/?EIO=4&transport=websocket"
ORIGIN = "https://www.winamax.fr"

SPORTS_WINAMAX: tuple[tuple[int, str, str], ...] = (
    (1, "football", "TWO_GOALS_AHEAD_GUARANTEE"),
    (12, "rugby", "FIFTEEN_POINTS_AHEAD_GUARANTEE"),
)

_CODE_ISSUE = {"1": "DOM", "x": "NUL", "X": "NUL", "2": "EXT"}
_BITS_SIGNE = ("1", "N", "2")
_RE_NUM_GRILLE = re.compile(r"n°\s*(\d+)", re.I)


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


def decoder_bitmask_grille(str_bits: str | None, nb_matchs: int) -> list[list[str]]:
    """Décode un bitmask ``strPoolResult`` / ``strGridSelection`` Winamax de longueur ``3 * nb_matchs``.

    Sur Winamax, le match d'indice ``0`` occupe les 3 bits les plus à droite
    (``bits[3*(N-1) : 3*N]``) et les 3 bits codent dans l'ordre ``("1", "N", "2")``.
    """
    if nb_matchs <= 0 or not str_bits:
        return []
    brut = str(str_bits).strip()
    if not brut or brut == "0" or set(brut) - {"0", "1"}:
        return []
    attendu = 3 * nb_matchs
    bits = brut.zfill(attendu)
    if len(bits) > attendu:
        bits = bits[-attendu:]

    out: list[list[str]] = []
    for idx in range(nb_matchs):
        debut = 3 * (nb_matchs - 1 - idx)
        chunk = bits[debut:debut + 3]
        out.append([sig for b, sig in zip(chunk, _BITS_SIGNE) if b == "1"])
    return out


def _prior_match_winamax(m: dict[str, Any]) -> dict[str, float]:
    o1 = _float_sain(m.get("odds1"))
    ox = _float_sain(m.get("oddsX"))
    o2 = _float_sain(m.get("odds2"))
    if o1 and ox and o2:
        justes = proba_justes([o1, ox, o2], complet=True)
        if justes and len(justes) == 3:
            biais = [max(0.015, p) ** 1.25 for p in justes]
            s = sum(biais)
            return {"1": biais[0] / s, "N": biais[1] / s, "2": biais[2] / s}
    return {"1": 0.34, "N": 0.33, "2": 0.33}


def calculer_repartition_winamax(
    matchs_grille: list[dict[str, Any]],
    public_grids: dict[str, dict] | None = None,
) -> tuple[list[dict[str, float]], int, str]:
    """Agrège les grilles collectives publiques + lissage bayésien vers le prior biaisé favoris."""
    n = len(matchs_grille)
    if n <= 0:
        return [], 0, "Aucune donnée"

    priors = [_prior_match_winamax(m) for m in matchs_grille]
    comptes = [{"1": 0.0, "N": 0.0, "2": 0.0} for _ in range(n)]
    n_valides = 0

    for g in (public_grids or {}).values():
        if not isinstance(g, dict):
            continue
        dec = decoder_bitmask_grille(g.get("strGridSelection"), n)
        if not dec or len(dec) != n or not any(dec):
            continue
        try:
            amt = float(g.get("allBetAmount") or 1.0)
        except (TypeError, ValueError):
            amt = 1.0
        w = min(50.0, max(1.0, amt))
        n_valides += 1
        for i, picks in enumerate(dec):
            if not picks:
                continue
            part = w / len(picks)
            for sig in picks:
                comptes[i][sig] += part

    alpha = n_valides / (n_valides + 15.0)
    repartitions: list[dict[str, float]] = []
    for i in range(n):
        tot_emp = sum(comptes[i].values())
        brut: dict[str, float] = {}
        for k in _BITS_SIGNE:
            q_emp = (comptes[i][k] / tot_emp) if tot_emp > 0 else priors[i][k]
            brut[k] = max(0.015, alpha * q_emp + (1.0 - alpha) * priors[i][k])
        norm = sum(brut.values())
        repartitions.append({k: round(brut[k] / norm, 4) for k in _BITS_SIGNE})

    source = (
        f"{n_valides} grilles collectives Winamax"
        if n_valides >= 5
        else f"Estimation ({n_valides} grilles pub. + biais favoris)"
    )
    return repartitions, n_valides, source


def normaliser_grille_winamax(
    pool: dict[str, Any],
    matches_map: dict[str, dict],
    public_grids: dict[str, dict] | None = None,
) -> dict[str, Any] | None:
    """Normalise une grille Winamax (ouverte ou fermée) dans le schéma commun du labo."""
    if not isinstance(pool, dict) or not pool.get("poolId"):
        return None
    mids = pool.get("matches") or []
    n = int(pool.get("nbMatches") or len(mids))
    if n <= 0 or len(mids) != n:
        return None

    raw_matches = [matches_map.get(str(mid)) or {} for mid in mids]
    if any(not rm.get("competitor1Name") or not rm.get("competitor2Name") for rm in raw_matches):
        return None

    reps, n_valides, src_tendance = calculer_repartition_winamax(raw_matches, public_grids)
    res_bits = decoder_bitmask_grille(pool.get("strPoolResult"), n)

    events_norm: list[dict[str, Any]] = []
    for idx, (mid, rm, q_rep) in enumerate(zip(mids, raw_matches, reps)):
        deb_dt = _heure_unix(rm.get("matchStart"))
        res_ev = None
        if res_bits and idx < len(res_bits) and len(res_bits[idx]) == 1:
            res_ev = res_bits[idx][0]
        elif str(rm.get("status") or "").upper() == "ENDED":
            s1, s2 = rm.get("regularScore1"), rm.get("regularScore2")
            if isinstance(s1, (int, float)) and isinstance(s2, (int, float)):
                res_ev = "1" if s1 > s2 else ("2" if s2 > s1 else "N")

        odds_wina = None
        o1, ox, o2 = _float_sain(rm.get("odds1")), _float_sain(rm.get("oddsX")), _float_sain(rm.get("odds2"))
        if o1 and ox and o2:
            odds_wina = {"1": o1, "N": ox, "2": o2}

        events_norm.append({
            "event_id": int(mid) if str(mid).isdigit() else mid,
            "domicile": str(rm["competitor1Name"]).strip(),
            "exterieur": str(rm["competitor2Name"]).strip(),
            "handicap": 0,
            "debut": deb_dt.isoformat() if deb_dt else None,
            "odds_wina": odds_wina,
            "repartition_public": q_rep,
            "result": res_ev,
        })

    titre = str(pool.get("poolTitle") or f"Grille {n}").strip()
    m_num = _RE_NUM_GRILLE.search(titre)
    gnum = int(m_num.group(1)) if m_num else (int(pool["poolId"]) % 100000)
    produit = f"Grille {n}"

    fin_dt = _heure_unix(pool.get("poolEnd"))
    garanti = float(pool.get("guaranteedAmount") or 0.0)
    mises_nettes = float(pool.get("netStakes") or 0.0)
    report = float(pool.get("addedAmount") or 0.0)
    prize_raw = pool.get("prizepoolAmount")
    prizepool = float(prize_raw) if prize_raw is not None else max(garanti, mises_nettes + report)

    payout = []
    for wr in pool.get("payout") or []:
        if not isinstance(wr, dict) or wr.get("nbCorrectResults") is None:
            continue
        payout.append({
            "rang": int(wr["nbCorrectResults"]),
            "nb_gagnants": int(wr.get("winningGrids") or 0),
            "rapport_eur": round(float(wr.get("winningsPerGrid") or 0.0), 2),
        })

    return {
        "operateur": "Winamax",
        "pool_id": int(pool["poolId"]),
        "grid_number": gnum,
        "produit": produit,
        "titre": titre,
        "sport": "football",
        "nb_matchs": n,
        "pool_status": str(pool.get("poolStatus") or ""),
        "fin_validation": fin_dt.isoformat() if fin_dt else None,
        "garanti_eur": round(garanti, 2),
        "mises_nettes_eur": round(mises_nettes, 2),
        "report_eur": round(report, 2),
        "prizepool_eur": round(prizepool, 2),
        "pactole_eur": round(max(garanti, prizepool), 2),
        "nb_grilles_pub": n_valides,
        "nb_public_annonces": int(pool.get("nbPublicGrids") or 0),
        "source_tendance": src_tendance,
        "events": events_norm,
        "payout": payout,
    }


def _envoyer_ws_route(ws: Any, route: str, rid: str, fin_req: float) -> dict | None:
    ws.send_str("42" + json.dumps(["m", {"route": route, "requestId": rid}], separators=(",", ":")))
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
            return body
    return None


def _envoyer_grids(ws: Any, cmd: dict[str, Any], fin_req: float, expect_key: str) -> dict | None:
    ws.send_str("42" + json.dumps(["m", {"grids": cmd}], separators=(",", ":")))
    for _ in range(10):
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
        if isinstance(body, dict) and expect_key in body:
            return body
    return None


def _ouvrir_ws_winamax(timeout_connect: float = 8.0, fin: float = 0.0) -> tuple[Any, Any]:
    from curl_cffi.requests import Session

    sess = Session(impersonate="chrome")
    ws = sess.ws_connect(URL_WS, headers={"Origin": ORIGIN}, timeout=timeout_connect)
    msg_open = recevoir_borne(ws, min(fin, time.monotonic() + 6.0))
    if not msg_open.startswith("0"):
        raise OSError("handshake Engine.IO inattendu")
    ws.send_str("40")
    msg_ns = recevoir_borne(ws, min(fin, time.monotonic() + 6.0))
    if not msg_ns.startswith("40"):
        raise OSError("namespace Socket.IO refusé")
    return sess, ws


def lire_grilles_terminees(pool_ids: list[int], timeout_s: float = 12.0) -> list[dict[str, Any]]:
    """Interroge ``getPool`` sur une liste de ``pool_id`` pour régler les grilles Winamax terminées."""
    ids = [int(pid) for pid in dict.fromkeys(pool_ids) if pid]
    if not ids:
        return []
    t0 = time.monotonic()
    fin = t0 + max(5.0, timeout_s)
    ws = None
    out: list[dict[str, Any]] = []
    try:
        _sess, ws = _ouvrir_ws_winamax(timeout_connect=min(7.0, timeout_s), fin=fin)
        for pid in ids[:12]:
            if time.monotonic() >= fin - 1.0:
                break
            rep = _envoyer_grids(ws, {"command": "getPool", "poolId": pid}, min(fin, time.monotonic() + 3.0), "pools")
            if not rep:
                continue
            pool = (rep.get("pools") or {}).get(str(pid))
            matches_map = rep.get("matches") or {}
            if isinstance(pool, dict) and str(pool.get("poolStatus") or "").upper() == "CLOSED":
                norm = normaliser_grille_winamax(pool, matches_map, public_grids=None)
                if norm:
                    out.append(norm)
    except Exception:  # noqa: BLE001
        return out
    finally:
        try:
            if ws is not None:
                ws.close()
        except Exception:  # noqa: BLE001
            pass
    return out


def collecter(
    horizon_heures: float = 48.0,
    timeout_s: float = 22.0,
    pool_ids_reglement: list[int] | None = None,
) -> dict[str, Any]:
    """Collecte cotes 1N2 Winamax (EP inclus) + Grilles Winamax ouvertes et terminées."""
    t0 = time.monotonic()
    fin = t0 + max(6.0, timeout_s)
    matchs: list[dict] = []
    lignes: list[dict] = []
    grilles_ouvertes: list[dict] = []
    grilles_terminees: list[dict] = []
    erreurs: list[str] = []

    ws = None
    try:
        _sess, ws = _ouvrir_ws_winamax(timeout_connect=min(8.0, timeout_s), fin=fin)

        # 1. Cotes 1N2 Football & Rugby (Early Payout +2 / +15)
        for sid, sport, guar in SPORTS_WINAMAX:
            if time.monotonic() >= fin - 3.0:
                erreurs.append(f"{sport}: budget dépassé")
                break
            rep = _envoyer_ws_route(ws, f"sport:{sid}", f"lab_{sid}", min(fin, time.monotonic() + 7.5))
            if not rep:
                erreurs.append(f"{sport}: réponse absente")
                continue
            m_sp, l_sp = parser_reponses_winamax(rep, sport=sport, garantie_attendue=guar, horizon_heures=horizon_heures)
            matchs.extend(m_sp)
            lignes.extend(l_sp)

        # 2. Grilles mutualisées Winamax (7 / 9 / 12) + grilles collectives publiques
        if time.monotonic() < fin - 2.5:
            init_rep = _envoyer_grids(ws, {"command": "getInitialState"}, min(fin, time.monotonic() + 5.0), "pools")
            if init_rep:
                pools_map = init_rep.get("pools") or {}
                matches_map = init_rep.get("matches") or {}
                open_pools = [
                    p for p in pools_map.values()
                    if isinstance(p, dict) and str(p.get("poolStatus") or "").upper() == "OPEN"
                ]
                for pool in open_pools[:10]:
                    if time.monotonic() >= fin - 1.5:
                        break
                    pid = int(pool["poolId"])
                    pub_grids: dict[str, dict] = {}
                    if int(pool.get("nbPublicGrids") or 0) > 0:
                        try:
                            pg_rep = _envoyer_grids(
                                ws,
                                {"command": "getPublicGrids", "poolId": pid},
                                min(fin, time.monotonic() + 2.5),
                                "grids",
                            )
                            if pg_rep and isinstance(pg_rep.get("grids"), dict):
                                pub_grids = pg_rep["grids"]
                        except TimeoutError:
                            pass
                    norm = normaliser_grille_winamax(pool, matches_map, public_grids=pub_grids)
                    if norm:
                        grilles_ouvertes.append(norm)
            else:
                erreurs.append("grilles: getInitialState absent")

        # 3. Grilles Winamax terminées à régler
        for pid in list(dict.fromkeys(int(x) for x in (pool_ids_reglement or []) if x))[:10]:
            if time.monotonic() >= fin - 1.0:
                break
            try:
                gp_rep = _envoyer_grids(ws, {"command": "getPool", "poolId": pid}, min(fin, time.monotonic() + 2.5), "pools")
            except TimeoutError:
                continue
            if not gp_rep:
                continue
            pool = (gp_rep.get("pools") or {}).get(str(pid))
            if isinstance(pool, dict) and str(pool.get("poolStatus") or "").upper() == "CLOSED":
                norm = normaliser_grille_winamax(pool, gp_rep.get("matches") or {}, public_grids=None)
                if norm:
                    grilles_terminees.append(norm)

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
        "grilles_ouvertes": grilles_ouvertes,
        "grilles_terminees": grilles_terminees,
        "sante": {
            "source": "Winamax Direct",
            "ok": len(matchs) > 0 or len(grilles_ouvertes) > 0,
            "nb_items": len(lignes) + len(grilles_ouvertes),
            "details": f"{len(matchs)} matchs 1N2 ({nb_ep} EP) · {len(grilles_ouvertes)} grilles ouvertes",
            "erreurs": erreurs,
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
