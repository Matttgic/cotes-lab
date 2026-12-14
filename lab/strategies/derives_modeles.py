"""Stratégie 3 : Marchés dérivés synthétiques (Dixon-Coles Foot & Markov Tennis)."""
from __future__ import annotations

from datetime import datetime, timezone

from ..config import COTE_MAX_STANDARD, COTE_MIN, ECART_MIN_DERIVES
from ..marge import esperance, mise_kelly
from ._index import (
    choisir_meilleur_book,
    construire_cache_multi_books,
    est_tennis_format_non_standard,
    fit_foot_pinnacle as _fit_foot_pinnacle,
    fit_tennis_pinnacle as _fit_tennis_pinnacle,
    grouper_par_match,
)

ID = "derives_modeles"


def _grouper_pinnacle(lignes: list[dict]) -> dict[str, dict]:
    return grouper_par_match(lignes, exiger_proba=True)


def _grouper_pmu(lignes: list[dict]) -> dict[str, dict]:
    return grouper_par_match(lignes, exiger_proba=False)


def _inverser_issue_derivee(marche: str, issue: str) -> str:
    swaps = {
        "WIN_TO_NIL": {"DOM": "EXT", "EXT": "DOM"},
        "RESULTAT_BTTS": {"DOM_YES": "EXT_YES", "EXT_YES": "DOM_YES"},
        "RESULTAT_OVER25": {"DOM_OVER25": "EXT_OVER25", "EXT_OVER25": "DOM_OVER25"},
        "DC_BTTS": {"DC_1X_YES": "DC_X2_YES", "DC_X2_YES": "DC_1X_YES"},
        "DC_OVER25": {"DC_1X_OVER25": "DC_X2_OVER25", "DC_X2_OVER25": "DC_1X_OVER25"},
        "TENNIS_GAGNE_SET": {"DOM": "EXT", "EXT": "DOM"},
    }
    if marche in swaps:
        return swaps[marche].get(issue, issue)
    if marche == "TENNIS_SETS_EXACT" and "-" in issue:
        a, b = issue.split("-", 1)
        return f"{b}-{a}"
    return issue


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    cache = construire_cache_multi_books(contexte)
    paires = cache["paires"]
    if not paires:
        return []

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    groupes: dict[tuple, list[dict]] = {}

    for fr_m, pin_m, est_inv in paires.values():
        sport = fr_m["sport"]
        pin_mid = pin_m["match_id"]
        if sport == "football":
            fit = cache["fits_foot"].get(pin_mid)
            if not fit:
                continue
            der = fit["der"]
            map_probas = {
                ("WIN_TO_NIL", "DOM"): der["win_to_nil_dom"],
                ("WIN_TO_NIL", "EXT"): der["win_to_nil_ext"],
                ("RESULTAT_BTTS", "DOM_YES"): der["dom_and_btts_yes"],
                ("RESULTAT_BTTS", "EXT_YES"): der["ext_and_btts_yes"],
                ("RESULTAT_BTTS", "ANY_WIN_YES"): der["any_win_and_btts_yes"],
                ("RESULTAT_OVER25", "DOM_OVER25"): der["dom_and_over25"],
                ("RESULTAT_OVER25", "EXT_OVER25"): der["ext_and_over25"],
                ("RESULTAT_OVER25", "ANY_WIN_OVER25"): der["any_win_and_over25"],
                ("DC_BTTS", "DC_1X_YES"): der["dc_1x_and_btts_yes"],
                ("DC_BTTS", "DC_X2_YES"): der["dc_x2_and_btts_yes"],
                ("DC_OVER25", "DC_1X_OVER25"): der["dc_1x_and_over25"],
                ("DC_OVER25", "DC_X2_OVER25"): der["dc_x2_and_over25"],
            }
            modele_note = f"Dixon-Coles (λ={fit['lam_h']:.2f}/{fit['lam_a']:.2f}, ρ={fit['rho']:.3f}, mae={fit['mae']:.4f})"
        elif sport == "tennis":
            if est_tennis_format_non_standard(fr_m.get("ligue")) or est_tennis_format_non_standard(pin_m.get("ligue")):
                continue
            fit = cache["fits_tennis"].get(pin_mid)
            if not fit:
                continue
            scores = fit.get("scores_sets") or {}
            map_probas = {
                ("TENNIS_TIEBREAK", "YES"): fit["p_tiebreak_oui"],
                ("TENNIS_TIEBREAK", "NO"): fit["p_tiebreak_non"],
                ("TENNIS_GAGNE_SET", "DOM"): fit["p_a_gagne_1_set"],
                ("TENNIS_GAGNE_SET", "EXT"): fit["p_b_gagne_1_set"],
                **{("TENNIS_SETS_EXACT", sc): pr for sc, pr in scores.items()},
            }
            modele_note = f"Markov Tennis (sA={fit['s_a']:.3f}, sB={fit['s_b']:.3f})"
        else:
            continue

        for l in fr_m["lignes"]:
            marche = str(l.get("marche") or "")
            issue_fr = str(l.get("issue") or "")
            cote = float(l.get("cote") or 0.0)
            if not (COTE_MIN <= cote <= COTE_MAX_STANDARD):
                continue

            periode = str(l.get("periode") or "MATCH")
            ligne_fr = l.get("ligne")
            issue_pin = _inverser_issue_derivee(marche, issue_fr) if est_inv else issue_fr
            p_juste = None
            if sport == "tennis" and marche == "JEUX_TOTAL" and periode == "SET1":
                if ligne_fr == 9.5:
                    p_juste = fit["p_set1_over_95"] if issue_fr == "PLUS" else 1.0 - fit["p_set1_over_95"]
                elif ligne_fr == 10.5:
                    p_juste = fit["p_set1_over_105"] if issue_fr == "PLUS" else 1.0 - fit["p_set1_over_105"]
            else:
                p_juste = map_probas.get((marche, issue_pin))

            if p_juste is None or not (0.04 <= p_juste <= 0.94):
                continue
            ev = esperance(cote, p_juste)
            bk = str(l.get("bookmaker") or fr_m.get("bookmaker") or "FR")
            cle = (pin_mid, marche, periode, ligne_fr, issue_pin)
            groupes.setdefault(cle, []).append({
                "bookmaker": bk,
                "cote": cote,
                "ev": ev,
                "p_juste": p_juste,
                "modele_note": modele_note,
                "fr_m": fr_m,
                "pin_m": pin_m,
                "l": l,
            })

    paris: list[dict] = []
    for (pin_mid, marche, periode, ligne_pin, issue_pin), cands in groupes.items():
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        ev = float(best["ev"])
        if not (ECART_MIN_DERIVES <= ev <= 0.35):
            continue
        cote = float(best["cote"])
        p_juste = float(best["p_juste"])
        mise = mise_kelly(cote, p_juste, bankroll=bankroll)
        if mise <= 0:
            continue

        fr_m = best["fr_m"]
        pin_m = best["pin_m"]
        l = best["l"]
        pid = f"{ID}|{pin_mid}|{marche}|{periode}|{ligne_pin}|{issue_pin}"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": fr_m["sport"],
            "ligue": fr_m.get("ligue") or pin_m.get("ligue") or "",
            "match_nom": f"{fr_m['domicile']} - {fr_m['exterieur']}",
            "domicile": fr_m["domicile"],
            "exterieur": fr_m["exterieur"],
            "debut": fr_m.get("debut") or pin_m.get("debut"),
            "bookmaker": best["bookmaker"],
            "marche": marche,
            "periode": periode,
            "ligne": ligne_pin,
            "issue": str(l.get("issue") or ""),
            "selection": l.get("critere") or f"{marche} · {l.get('issue')}",
            "cote": cote,
            "proba_juste": round(p_juste, 5),
            "cote_juste": round(1.0 / p_juste, 3),
            "ev": round(ev, 4),
            "mise": mise,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": maintenant_iso,
            "note": best["modele_note"],
        }
        if len(comp) >= 2:
            pari["comparaison_books"] = comp
        paris.append(pari)

    return paris
