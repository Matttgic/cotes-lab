"""Stratégie 6 : SGP / Bet Builder — Corrélation sous-estimée vs Dixon-Coles."""
from __future__ import annotations

from datetime import datetime, timezone

from ..config import ECART_MIN_SGP
from ..marge import esperance, mise_kelly
from ._index import construire_cache_pmu_pin

ID = "sgp_correlation"


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    cache = construire_cache_pmu_pin(contexte)
    paires = cache["paires"]
    kambi = contexte.get("kambi_pmu") or {}
    sgps = kambi.get("sgps") or []
    prematch_pmu = kambi.get("prematch") or []
    if not paires or not sgps:
        return []

    cotes_simples: dict[tuple[str, str, str], float] = {}
    for l in prematch_pmu:
        if l.get("sport") != "football" or l.get("periode") != "MATCH":
            continue
        m = str(l.get("marche") or "")
        iss = str(l.get("issue") or "")
        lg = l.get("ligne")
        c = float(l.get("cote") or 0.0)
        if m == "RESULTAT_1N2":
            cotes_simples[(l["match_id"], "1N2", iss)] = c
        elif m == "BOTH_TEAMS_TO_SCORE":
            cotes_simples[(l["match_id"], "BTTS", iss)] = c
        elif m == "TOTAL" and lg == 2.5:
            cotes_simples[(l["match_id"], "O25", iss)] = c

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    paris: list[dict] = []

    for sgp in sgps:
        cote_sgp = float(sgp.get("cote") or 0.0)
        if not (1.50 <= cote_sgp <= 12.0):
            continue
        side_fr = str(sgp.get("issue") or "")
        if side_fr not in ("DOM", "EXT"):
            continue
        mid = str(sgp.get("match_id") or "")
        paire = paires.get(mid)
        if not paire:
            continue
        _pmu_m, pin_m, est_inv = paire
        fit = cache["fits_foot"].get(pin_m["match_id"])
        if not fit:
            continue
        der = fit["der"]
        side_pin = ("EXT" if side_fr == "DOM" else "DOM") if est_inv else side_fr

        c_win = cotes_simples.get((mid, "1N2", side_fr))
        marche_sgp = sgp.get("marche")

        if marche_sgp == "SGP_RESULT_BTTS":
            p_joint = der["dom_and_btts_yes"] if side_pin == "DOM" else der["ext_and_btts_yes"]
            p_win = der["dom"] if side_pin == "DOM" else der["ext"]
            p_sec = der["btts_yes"]
            c_sec = cotes_simples.get((mid, "BTTS", "YES"))
            marche_reg = "RESULTAT_BTTS"
            issue_reg = f"{side_fr}_YES"
        elif marche_sgp == "SGP_RESULT_OVER25":
            p_joint = der["dom_and_over25"] if side_pin == "DOM" else der["ext_and_over25"]
            p_win = der["dom"] if side_pin == "DOM" else der["ext"]
            p_sec = der["over_25"]
            c_sec = cotes_simples.get((mid, "O25", "PLUS"))
            marche_reg = "RESULTAT_OVER25"
            issue_reg = f"{side_fr}_OVER25"
        else:
            continue

        if not (0.06 <= p_joint <= 0.70):
            continue
        ev = esperance(cote_sgp, p_joint)
        if ev < ECART_MIN_SGP:
            continue

        mult_dc = p_joint / max(1e-9, p_win * p_sec)
        mult_book = ((c_win * c_sec) / cote_sgp) if (c_win and c_sec and cote_sgp > 0) else None
        mise = mise_kelly(cote_sgp, p_joint, bankroll=bankroll)
        if mise <= 0:
            continue

        pid = f"{ID}|{mid}|{marche_reg}|{issue_reg}"
        note_corr = (
            f"Corr réelle x{mult_dc:.2f} vs Book x{mult_book:.2f}"
            if mult_book else f"Corr réelle x{mult_dc:.2f}"
        )
        paris.append({
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": "football",
            "ligue": sgp.get("ligue") or "",
            "match_nom": f"{sgp['domicile']} - {sgp['exterieur']}",
            "domicile": sgp["domicile"],
            "exterieur": sgp["exterieur"],
            "debut": sgp.get("debut") or pin_m.get("debut"),
            "bookmaker": "PMU BetBuilder",
            "marche": marche_reg,
            "periode": "MATCH",
            "ligne": None,
            "issue": issue_reg,
            "selection": sgp.get("critere") or f"SGP {marche_reg} {issue_reg}",
            "cote": cote_sgp,
            "proba_juste": round(p_joint, 5),
            "cote_juste": round(1.0 / p_joint, 3),
            "ev": round(ev, 4),
            "mise": mise,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": maintenant_iso,
            "note": note_corr,
        })
    return paris
