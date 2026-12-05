"""Stratégie 5 : Arbitrage des Règles Spéciales (Early Payout +2 buts Winamax, Super Sub, Abandon Tennis)."""
from __future__ import annotations

from datetime import datetime, timezone

from ..correspondance import memes_matchs
from ..marge import esperance, mise_kelly
from ..modeles.dixon_coles import proba_early_payout_2buts
from ._index import construire_cache_pmu_pin, fit_foot_pinnacle, grouper_par_match

ID = "regles_speciales"


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    cache = construire_cache_pmu_pin(contexte)
    paires = cache["paires"]
    pin_matchs = cache["pin_matchs"]
    fits_foot = cache["fits_foot"]

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    paris: list[dict] = []

    # 1. Football : Early Payout +2 buts STRICTEMENT sur cotes Winamax 1N2 (seul book FR où EP+2 est inclus par défaut)
    wina_lignes = [
        l for l in ((contexte.get("winamax") or {}).get("lignes") or [])
        if l.get("sport") == "football" and l.get("marche") == "RESULTAT_1N2" and l.get("ep_inclus")
    ]
    wina_matchs = grouper_par_match(wina_lignes, exiger_proba=False)
    pin_foot = [pm for pm in pin_matchs.values() if pm.get("sport") == "football"]

    for wm in wina_matchs.values():
        pin_m = None
        est_inv = False
        da = wm.get("debut_dt")
        for cand in pin_foot:
            db = cand.get("debut_dt")
            if da is not None and db is not None and abs((da - db).total_seconds()) > 14400.0:
                continue
            ok, inv = memes_matchs(
                wm["domicile"], wm["exterieur"], da or wm.get("debut"),
                cand["domicile"], cand["exterieur"], db or cand.get("debut"),
            )
            if ok:
                pin_m = cand
                est_inv = inv
                break
        if not pin_m:
            continue

        pin_mid = pin_m["match_id"]
        if pin_mid not in fits_foot:
            fits_foot[pin_mid] = fit_foot_pinnacle(pin_m)
        fit = fits_foot.get(pin_mid)
        if not fit:
            continue

        for l in wm["lignes"]:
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
            if ev < 0.025 or bonus_ep < 0.015:
                continue
            mise = mise_kelly(cote, p_ep2, bankroll=bankroll, fraction=0.10, plafond_pct=0.025)
            if mise <= 0:
                continue
            eq_nom = wm["domicile"] if iss_fr == "DOM" else wm["exterieur"]
            pid = f"{ID}|wina|{l['match_id']}|EP2|{iss_fr}"
            paris.append({
                "id": pid,
                "strategie": ID,
                "type_pari": "simple",
                "sport": "football",
                "ligue": wm.get("ligue") or pin_m.get("ligue") or "",
                "match_nom": f"{wm['domicile']} - {wm['exterieur']}",
                "domicile": wm["domicile"],
                "exterieur": wm["exterieur"],
                "debut": wm.get("debut") or pin_m.get("debut"),
                "bookmaker": "Winamax (1N2 · EP +2 inclus)",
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
                    f"Cote Winamax 1N2={cote:.2f} | P(victoire)={p_win*100:.1f}% -> "
                    f"P(EP+2)={p_ep2*100:.1f}% (+{bonus_ep*100:.2f} pts gratuits)"
                ),
            })

    # 2. Tennis : Asymétrie d'abandon (règle 1er set / match sur PMU)
    for pmu_m, pin_m, est_inv in paires.values():
        if pmu_m["sport"] != "tennis":
            continue
        pin_ml = {
            l["issue"]: float(l["proba_juste"])
            for l in pin_m["lignes"]
            if l.get("marche") == "VAINQUEUR" and l.get("periode") == "MATCH" and l.get("proba_juste")
        }
        if set(pin_ml) != {"DOM", "EXT"}:
            continue
        for l in pmu_m["lignes"]:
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
            if cote * p_pin - 1.0 < 0.005:
                continue
            p_eff = min(0.92, p_pin + 0.018)
            ev = esperance(cote, p_eff)
            if ev < 0.025:
                continue
            mise = mise_kelly(cote, p_eff, bankroll=bankroll, fraction=0.10, plafond_pct=0.02)
            if mise <= 0:
                continue
            eq_nom = pmu_m["domicile"] if iss_fr == "DOM" else pmu_m["exterieur"]
            pid = f"{ID}|{l['match_id']}|RETIRE|{iss_fr}"
            paris.append({
                "id": pid,
                "strategie": ID,
                "type_pari": "simple",
                "sport": "tennis",
                "ligue": pmu_m.get("ligue") or "",
                "match_nom": f"{pmu_m['domicile']} - {pmu_m['exterieur']}",
                "domicile": pmu_m["domicile"],
                "exterieur": pmu_m["exterieur"],
                "debut": pmu_m.get("debut") or pin_m.get("debut"),
                "bookmaker": "PMU (abandon remboursé)",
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
            })

    # 3. Football : Super Sub / Garantie Buteur (réf. cote FR Kambi, jouable sur Winamax / Bet365.fr / Unibet)
    kambi_props = (contexte.get("kambi_pmu") or {}).get("props") or []
    buteurs_par_match: dict[str, list[dict]] = {}
    for kp in kambi_props:
        if kp.get("marche") == "JOUEUR:But" and kp.get("regle_super_sub"):
            buteurs_par_match.setdefault(str(kp.get("match_id") or ""), []).append(kp)

    for mid, cands in buteurs_par_match.items():
        paire = paires.get(mid)
        if not paire:
            continue
        pmu_m, pin_m, _inv = paire
        if pmu_m.get("sport") != "football":
            continue
        fit = fits_foot.get(pin_m["match_id"])
        if not fit or (fit["lam_h"] + fit["lam_a"]) < 2.75:
            continue
        cands_tries = sorted(cands, key=lambda x: float(x.get("cote") or 99.0))
        pris_match = 0
        for kp in cands_tries:
            if pris_match >= 2:
                break
            cote = float(kp.get("cote") or 0.0)
            if not (1.85 <= cote <= 4.20):
                continue
            p_base = (1.0 / cote) * 0.88
            p_super_sub = min(0.75, p_base * 1.18)
            ev = esperance(cote, p_super_sub)
            if ev < 0.03:
                continue
            mise = mise_kelly(cote, p_super_sub, bankroll=bankroll, fraction=0.08, plafond_pct=0.015)
            if mise <= 0:
                continue
            joueur = str(kp.get("joueur") or "")
            pid = f"{ID}|{mid}|SUPERSUB|{joueur}"
            paris.append({
                "id": pid,
                "strategie": ID,
                "type_pari": "simple",
                "sport": "football",
                "ligue": pmu_m.get("ligue") or "",
                "match_nom": f"{pmu_m['domicile']} - {pmu_m['exterieur']}",
                "domicile": pmu_m["domicile"],
                "exterieur": pmu_m["exterieur"],
                "debut": pmu_m.get("debut") or pin_m.get("debut"),
                "bookmaker": "Winamax / Bet365.fr / Unibet (Garantie Buteur)",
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
                    f"Cote réf.={cote:.2f} | Match offensif λ={fit['lam_h']+fit['lam_a']:.2f} | "
                    f"Transfert remplaçant (+18% rel., à jouer sur Bet365.fr / Winamax)"
                ),
            })
            pris_match += 1

    return paris
