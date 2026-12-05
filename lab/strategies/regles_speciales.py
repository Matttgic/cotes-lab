"""Stratégie 5 : Arbitrage des Règles Spéciales (Early Payout +2, Super Sub, Abandon Tennis)."""
from __future__ import annotations

from datetime import datetime, timezone

from ..correspondance import cle_joueur
from ..marge import esperance, mise_kelly
from ..modeles.dixon_coles import proba_early_payout_2buts
from ._index import choisir_meilleur_book, construire_cache_multi_books

ID = "regles_speciales"


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    cache = construire_cache_multi_books(contexte)
    paires = cache["paires"]
    fits_foot = cache["fits_foot"]

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    paris: list[dict] = []

    # ------------------------------------------------------------------
    # 1. Football : Early Payout +2 buts STRICTEMENT sur cotes avec ep_inclus=True
    #    (Winamax 1N2 EP+2 inclus, Betclic EarlyWin +2, OlyBet EP +2, Vbet EP +2)
    # ------------------------------------------------------------------
    ep_groupes: dict[tuple[str, str], list[dict]] = {}
    for fr_m, pin_m, est_inv in paires.values():
        if fr_m.get("sport") != "football":
            continue
        pin_mid = pin_m["match_id"]
        fit = fits_foot.get(pin_mid)
        if not fit:
            continue

        for l in fr_m["lignes"]:
            if not l.get("ep_inclus"):
                continue
            if l.get("marche") not in ("RESULTAT_1N2", "EARLY_PAYOUT_2BUTS_BOOK"):
                continue
            iss_fr = str(l.get("issue") or "")
            if iss_fr not in ("DOM", "EXT"):
                continue
            cote = float(l.get("cote") or 0.0)
            if not (1.30 <= cote <= 6.5):
                continue

            side_pin = ("EXT" if iss_fr == "DOM" else "DOM") if est_inv else iss_fr
            p_ep2 = proba_early_payout_2buts(fit["lam_h"], fit["lam_a"], fit["rho"], equipe=side_pin)
            p_win = fit["der"]["dom"] if side_pin == "DOM" else fit["der"]["ext"]
            bonus_ep = p_ep2 - p_win
            ev = esperance(cote, p_ep2)

            raw_bk = str(l.get("bookmaker") or fr_m.get("bookmaker") or "FR")
            bk_label = "Winamax (1N2 · EP +2 inclus)" if raw_bk == "Winamax" else raw_bk
            ep_groupes.setdefault((pin_mid, side_pin), []).append({
                "bookmaker": bk_label,
                "cote": cote,
                "ev": ev,
                "p_win": p_win,
                "p_ep2": p_ep2,
                "bonus_ep": bonus_ep,
                "fr_m": fr_m,
                "pin_m": pin_m,
                "iss_fr": iss_fr,
            })

    for (pin_mid, side_pin), cands in ep_groupes.items():
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        ev = float(best["ev"])
        bonus_ep = float(best["bonus_ep"])
        if ev < 0.025 or bonus_ep < 0.015:
            continue
        cote = float(best["cote"])
        p_ep2 = float(best["p_ep2"])
        p_win = float(best["p_win"])
        mise = mise_kelly(cote, p_ep2, bankroll=bankroll, fraction=0.10, plafond_pct=0.025)
        if mise <= 0:
            continue

        fr_m = best["fr_m"]
        pin_m = best["pin_m"]
        iss_fr = best["iss_fr"]
        eq_nom = fr_m["domicile"] if iss_fr == "DOM" else fr_m["exterieur"]
        pid = f"{ID}|{pin_mid}|EP2|{side_pin}"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": "football",
            "ligue": fr_m.get("ligue") or pin_m.get("ligue") or "",
            "match_nom": f"{fr_m['domicile']} - {fr_m['exterieur']}",
            "domicile": fr_m["domicile"],
            "exterieur": fr_m["exterieur"],
            "debut": fr_m.get("debut") or pin_m.get("debut"),
            "bookmaker": best["bookmaker"],
            "marche": "EARLY_PAYOUT_2BUTS",
            "periode": "MATCH",
            "ligne": 2.0,
            "issue": iss_fr,
            "selection": f"Early Payout +2 · {eq_nom}",
            "cote": cote,
            "p_win": round(p_win, 5),
            "p_ep2": round(p_ep2, 5),
            "bonus_ep": round(bonus_ep, 5),
            "proba_juste": round(p_ep2, 5),
            "cote_juste": round(1.0 / p_ep2, 3),
            "ev": round(ev, 4),
            "mise": mise,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": maintenant_iso,
            "note": (
                f"Cote {best['bookmaker']}={cote:.2f} | P(victoire)={p_win*100:.1f}% -> "
                f"P(EP+2)={p_ep2*100:.1f}% (+{bonus_ep*100:.2f} pts gratuits)"
            ),
        }
        if len(comp) >= 2:
            pari["comparaison_books"] = comp
        paris.append(pari)

    # ------------------------------------------------------------------
    # 2. Tennis : Asymétrie d'abandon (PMU & Winamax remboursent tout abandon en pré-match)
    # ------------------------------------------------------------------
    ten_groupes: dict[tuple[str, str], list[dict]] = {}
    for fr_m, pin_m, est_inv in paires.values():
        if fr_m.get("sport") != "tennis":
            continue
        root_bk = str(fr_m.get("bookmaker") or "PMU")
        if root_bk not in ("PMU", "Winamax"):
            continue
        pin_ml = {
            l["issue"]: float(l["proba_juste"])
            for l in pin_m["lignes"]
            if l.get("marche") == "VAINQUEUR" and l.get("periode") == "MATCH" and l.get("proba_juste")
        }
        if set(pin_ml) != {"DOM", "EXT"}:
            continue
        pin_mid = pin_m["match_id"]

        for l in fr_m["lignes"]:
            if l.get("marche") != "VAINQUEUR" or l.get("periode") != "MATCH":
                continue
            iss_fr = str(l.get("issue") or "")
            if iss_fr not in ("DOM", "EXT"):
                continue
            cote = float(l.get("cote") or 0.0)
            if not (1.50 <= cote <= 4.50):
                continue
            iss_pin = ("EXT" if iss_fr == "DOM" else "DOM") if est_inv else iss_fr
            p_pin = pin_ml[iss_pin]
            p_eff = min(0.92, p_pin + 0.018)
            ev = esperance(cote, p_eff)

            ten_groupes.setdefault((pin_mid, iss_pin), []).append({
                "bookmaker": f"{root_bk} (abandon remboursé)",
                "cote": cote,
                "ev": ev,
                "p_pin": p_pin,
                "p_eff": p_eff,
                "fr_m": fr_m,
                "pin_m": pin_m,
                "iss_fr": iss_fr,
            })

    for (pin_mid, iss_pin), cands in ten_groupes.items():
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        cote = float(best["cote"])
        p_pin = float(best["p_pin"])
        ev = float(best["ev"])
        if cote * p_pin - 1.0 < 0.005 or ev < 0.025:
            continue
        p_eff = float(best["p_eff"])
        mise = mise_kelly(cote, p_eff, bankroll=bankroll, fraction=0.10, plafond_pct=0.02)
        if mise <= 0:
            continue

        fr_m = best["fr_m"]
        pin_m = best["pin_m"]
        iss_fr = best["iss_fr"]
        eq_nom = fr_m["domicile"] if iss_fr == "DOM" else fr_m["exterieur"]
        pid = f"{ID}|{pin_mid}|RETIRE|{iss_pin}"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": "tennis",
            "ligue": fr_m.get("ligue") or pin_m.get("ligue") or "",
            "match_nom": f"{fr_m['domicile']} - {fr_m['exterieur']}",
            "domicile": fr_m["domicile"],
            "exterieur": fr_m["exterieur"],
            "debut": fr_m.get("debut") or pin_m.get("debut"),
            "bookmaker": best["bookmaker"],
            "marche": "RETIREMENT_OPTION",
            "periode": "MATCH",
            "ligne": None,
            "issue": iss_fr,
            "selection": f"Vainqueur (remboursé abandon) · {eq_nom}",
            "cote": cote,
            "proba_juste": round(p_eff, 5),
            "cote_juste": round(1.0 / p_eff, 3),
            "ev": round(ev, 4),
            "mise": mise,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": maintenant_iso,
            "note": f"Pinnacle={p_pin*100:.1f}% + option abandon (+1.8%)",
        }
        if len(comp) >= 2:
            pari["comparaison_books"] = comp
        paris.append(pari)

    # ------------------------------------------------------------------
    # 3. Football : Super Sub / Garantie Buteur (Winamax Garantie Remplaçant + PMU Kambi)
    # ------------------------------------------------------------------
    paire_par_mid: dict[str, tuple[dict, dict, bool]] = {
        mid: paire for (_bk, mid), paire in paires.items()
    }
    ss_groupes: dict[tuple[str, str], list[dict]] = {}

    for prop in cache.get("props") or []:
        if prop.get("marche") != "JOUEUR:But" or not prop.get("regle_super_sub"):
            continue
        mid = str(prop.get("match_id") or "")
        bk_root = str(prop.get("_bk_root") or "PMU")
        paire = paires.get((bk_root, mid)) or paire_par_mid.get(mid)
        if not paire:
            continue
        fr_m, pin_m, _inv = paire
        if fr_m.get("sport") != "football":
            continue
        pin_mid = pin_m["match_id"]
        fit = fits_foot.get(pin_mid)
        if not fit or (fit["lam_h"] + fit["lam_a"]) < 2.75:
            continue
        cote = float(prop.get("cote") or 0.0)
        if not (1.85 <= cote <= 4.20):
            continue
        joueur = str(prop.get("joueur") or "").strip()
        cj = str(prop.get("cle_joueur") or cle_joueur(joueur))
        if not joueur or not cj:
            continue

        bk_label = (
            "Winamax (Garantie Remplaçant)"
            if bk_root == "Winamax"
            else "PMU (réf. Super Sub)"
        )
        ss_groupes.setdefault((pin_mid, cj), []).append({
            "bookmaker": bk_label,
            "cote": cote,
            "ev": 0.0,
            "p_super_sub": 0.0,
            "fr_m": fr_m,
            "pin_m": pin_m,
            "fit": fit,
            "joueur": joueur,
            "pin_mid": pin_mid,
            "cj": cj,
        })

    # Regroupe par match Pinnacle et retient les 2 meilleurs favoris buteurs EV+
    par_match_ss: dict[str, list[tuple[dict, list[dict]]]] = {}
    for (_pin_mid, _cj), cands in ss_groupes.items():
        avg_imp = sum(1.0 / float(c["cote"]) for c in cands) / len(cands)
        p_super_sub = min(0.75, avg_imp * 0.88 * 1.18)
        for c in cands:
            c["p_super_sub"] = p_super_sub
            c["ev"] = esperance(float(c["cote"]), p_super_sub)
        best, comp = choisir_meilleur_book(cands)
        if not best or float(best["ev"]) < 0.03:
            continue
        par_match_ss.setdefault(best["pin_mid"], []).append((best, comp))

    for pin_mid, entries in par_match_ss.items():
        entries.sort(key=lambda item: float(item[0]["cote"]))
        for best, comp in entries[:2]:
            cote = float(best["cote"])
            p_super_sub = float(best["p_super_sub"])
            ev = float(best["ev"])
            mise = mise_kelly(cote, p_super_sub, bankroll=bankroll, fraction=0.08, plafond_pct=0.015)
            if mise <= 0:
                continue
            fr_m = best["fr_m"]
            pin_m = best["pin_m"]
            fit = best["fit"]
            joueur = best["joueur"]
            cj = best["cj"]
            pid = f"{ID}|{pin_mid}|SUPERSUB|{cj}"
            pari = {
                "id": pid,
                "strategie": ID,
                "type_pari": "simple",
                "sport": "football",
                "ligue": fr_m.get("ligue") or pin_m.get("ligue") or "",
                "match_nom": f"{fr_m['domicile']} - {fr_m['exterieur']}",
                "domicile": fr_m["domicile"],
                "exterieur": fr_m["exterieur"],
                "debut": fr_m.get("debut") or pin_m.get("debut"),
                "bookmaker": best["bookmaker"],
                "marche": "JOUEUR:But",
                "periode": "MATCH",
                "ligne": 0.5,
                "issue": "YES",
                "joueur": joueur,
                "regle_super_sub": True,
                "selection": f"Super Sub Buteur · {joueur}",
                "cote": cote,
                "proba_juste": round(p_super_sub, 5),
                "cote_juste": round(1.0 / p_super_sub, 3),
                "ev": round(ev, 4),
                "mise": mise,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "note": (
                    f"Cote {best['bookmaker']}={cote:.2f} | Match offensif λ={fit['lam_h']+fit['lam_a']:.2f} | "
                    f"Transfert remplaçant (+18% rel.)"
                ),
            }
            if len(comp) >= 2:
                pari["comparaison_books"] = comp
            paris.append(pari)

    return paris
