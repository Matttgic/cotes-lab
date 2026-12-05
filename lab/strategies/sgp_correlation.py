"""Stratégie 6 : SGP / Bet Builder — Corrélation sous-estimée vs Dixon-Coles (multi-bookmakers FR)."""
from __future__ import annotations

from datetime import datetime, timezone

from ..config import ECART_MIN_SGP
from ..marge import esperance, mise_kelly
from ._index import choisir_meilleur_book, construire_cache_multi_books

ID = "sgp_correlation"


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    cache = construire_cache_multi_books(contexte)
    paires = cache["paires"]
    sgps = cache.get("sgps") or []
    if not paires or not sgps:
        return []

    # Cotes simples de référence par (book_root, match_id) pour afficher le mult book vs DC
    cotes_simples: dict[tuple[str, str, str, str], float] = {}
    for (bk_root, mid), (fr_m, _pin_m, _inv) in paires.items():
        for l in fr_m["lignes"]:
            if l.get("sport") != "football" or l.get("periode") != "MATCH":
                continue
            m = str(l.get("marche") or "")
            iss = str(l.get("issue") or "")
            lg = l.get("ligne")
            c = float(l.get("cote") or 0.0)
            if m == "RESULTAT_1N2":
                cotes_simples[(bk_root, mid, "1N2", iss)] = c
            elif m == "BOTH_TEAMS_TO_SCORE":
                cotes_simples[(bk_root, mid, "BTTS", iss)] = c
            elif m == "TOTAL" and lg == 2.5:
                cotes_simples[(bk_root, mid, "O25", iss)] = c

    # Index de secours par mid brut si un sgp synthétique omet _bk_root
    paire_par_mid: dict[str, tuple[dict, dict, bool]] = {
        mid: paire for (_bk, mid), paire in paires.items()
    }

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    groupes: dict[tuple[str, str, str], list[dict]] = {}

    for sgp in sgps:
        cote_sgp = float(sgp.get("cote") or 0.0)
        if not (1.50 <= cote_sgp <= 12.0):
            continue
        side_fr = str(sgp.get("issue") or "")
        if side_fr not in ("DOM", "EXT"):
            continue
        mid = str(sgp.get("match_id") or "")
        bk_root = str(sgp.get("_bk_root") or "PMU")
        paire = paires.get((bk_root, mid)) or paire_par_mid.get(mid)
        if not paire:
            continue
        fr_m, pin_m, est_inv = paire
        pin_mid = pin_m["match_id"]
        fit = cache["fits_foot"].get(pin_mid)
        if not fit:
            continue
        der = fit["der"]
        side_pin = ("EXT" if side_fr == "DOM" else "DOM") if est_inv else side_fr

        bk_key = fr_m.get("bookmaker") or bk_root
        c_win = cotes_simples.get((bk_key, mid, "1N2", side_fr))
        marche_sgp = sgp.get("marche")

        if marche_sgp == "SGP_RESULT_BTTS":
            p_joint = der["dom_and_btts_yes"] if side_pin == "DOM" else der["ext_and_btts_yes"]
            p_win = der["dom"] if side_pin == "DOM" else der["ext"]
            p_sec = der["btts_yes"]
            c_sec = cotes_simples.get((bk_key, mid, "BTTS", "YES"))
            marche_reg = "RESULTAT_BTTS"
            issue_reg = f"{side_fr}_YES"
        elif marche_sgp == "SGP_RESULT_OVER25":
            p_joint = der["dom_and_over25"] if side_pin == "DOM" else der["ext_and_over25"]
            p_win = der["dom"] if side_pin == "DOM" else der["ext"]
            p_sec = der["over_25"]
            c_sec = cotes_simples.get((bk_key, mid, "O25", "PLUS"))
            marche_reg = "RESULTAT_OVER25"
            issue_reg = f"{side_fr}_OVER25"
        else:
            continue

        if not (0.06 <= p_joint <= 0.70):
            continue
        ev = esperance(cote_sgp, p_joint)
        mult_dc = p_joint / max(1e-9, p_win * p_sec)
        mult_book = ((c_win * c_sec) / cote_sgp) if (c_win and c_sec and cote_sgp > 0) else None
        note_corr = (
            f"Corr réelle x{mult_dc:.2f} vs Book x{mult_book:.2f}"
            if mult_book else f"Corr réelle x{mult_dc:.2f}"
        )

        cle = (pin_mid, marche_reg, side_pin)
        groupes.setdefault(cle, []).append({
            "bookmaker": str(sgp.get("bookmaker") or bk_key),
            "cote": cote_sgp,
            "ev": ev,
            "p_joint": p_joint,
            "issue_reg": issue_reg,
            "sgp": sgp,
            "pin_m": pin_m,
            "note": note_corr,
        })

    paris: list[dict] = []
    for (pin_mid, marche_reg, side_pin), cands in groupes.items():
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        ev = float(best["ev"])
        if ev < ECART_MIN_SGP:
            continue
        cote_sgp = float(best["cote"])
        p_joint = float(best["p_joint"])
        mise = mise_kelly(cote_sgp, p_joint, bankroll=bankroll)
        if mise <= 0:
            continue

        sgp = best["sgp"]
        pin_m = best["pin_m"]
        issue_reg = best["issue_reg"]
        pid = f"{ID}|{pin_mid}|{marche_reg}|{side_pin}"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": "football",
            "ligue": sgp.get("ligue") or pin_m.get("ligue") or "",
            "match_nom": f"{sgp['domicile']} - {sgp['exterieur']}",
            "domicile": sgp["domicile"],
            "exterieur": sgp["exterieur"],
            "debut": sgp.get("debut") or pin_m.get("debut"),
            "bookmaker": best["bookmaker"],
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
            "note": best["note"],
        }
        if len(comp) >= 2:
            pari["comparaison_books"] = comp
        paris.append(pari)

    return paris
