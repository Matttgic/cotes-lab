"""Stratégie 9 : Combinés +EV (Combo Booster), Freebets haute cote & Outrights Polymarket."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from ..config import COTE_MAX_FREEBET, COTE_MIN_FREEBET, ECART_MIN_OUTRIGHT
from ..correspondance import normaliser_nom, ressemblance_equipe
from ..marge import esperance, mise_kelly
from ..modeles.dixon_coles import matrice_scores
from ._index import construire_cache_pmu_pin

ID = "combo_freebets_outrights"

COMBO_BONUS = {4: 0.10, 5: 0.15, 6: 0.20}

_MOTS_EXCLUS_OUTRIGHT = (
    "playoff", "mvp", "rookie", "division", "top 4", "relegat", "buteur",
    "scorer", "phase de ligue", "league phase", "victoires", "wins",
    "tete de serie", "seed", "meilleur", "exact",
)


def _inverser_issue_std(marche: str, issue: str, ligne):
    if marche in ("RESULTAT_1N2", "VAINQUEUR", "HANDICAP"):
        iss = {"DOM": "EXT", "EXT": "DOM"}.get(issue, issue)
        lg = -ligne if (marche == "HANDICAP" and isinstance(ligne, (int, float))) else ligne
        return iss, lg
    return issue, ligne


def cle_competition_outright(comp: str, critere: str = "") -> str | None:
    """Identifie canoniquement un marché outright Vainqueur/Champion final sans faux croisements."""
    c_n = normaliser_nom(comp)
    cr_n = normaliser_nom(critere)
    tot = f"{c_n} {cr_n}".strip()
    if any(m in tot for m in _MOTS_EXCLUS_OUTRIGHT):
        return None
    est_champion_fr = (not cr_n) or any(w in cr_n for w in ("classement final", "vainqueur", "champion"))
    if not est_champion_fr:
        return None

    if ("champions league" in c_n or "ligue des champions" in c_n) and ("champion" in c_n or "classement final" in cr_n or "vainqueur" in cr_n):
        return "UEFA_UCL_WINNER"
    if ("premier league" in c_n or "epl" in c_n) and ("champion" in c_n or "classement final" in cr_n or "vainqueur" in cr_n):
        return "EPL_WINNER"
    if "ligue 1" in c_n and ("champion" in c_n or "classement final" in cr_n or "vainqueur" in cr_n):
        return "LIGUE1_WINNER"
    if ("la liga" in c_n or "laliga" in c_n) and ("champion" in c_n or "classement final" in cr_n or "vainqueur" in cr_n):
        return "LALIGA_WINNER"
    if "bundesliga" in c_n and ("champion" in c_n or "classement final" in cr_n or "vainqueur" in cr_n):
        return "BUNDESLIGA_WINNER"
    if "nba" in c_n or "conference" in c_n:
        if "eastern" in tot and "conference" in tot:
            return "NBA_EAST_CONF"
        if "western" in tot and "conference" in tot:
            return "NBA_WEST_CONF"
        if ("nba" in c_n) and ("champion" in tot or "championship" in tot) and "eastern" not in tot and "western" not in tot and "conference" not in tot:
            return "NBA_CHAMPION"
    return None


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    maintenant_dt = datetime.now(timezone.utc)
    maintenant_iso = maintenant_dt.isoformat(timespec="seconds")
    jour_str = maintenant_dt.strftime("%Y-%m-%d")
    paris: list[dict] = []

    cache = construire_cache_pmu_pin(contexte)
    paires = cache["paires"]

    # ------------------------------------------------------------------
    # A. Combo Booster +EV (4 à 5 matchs indépendants à faible marge + bonus)
    # ------------------------------------------------------------------
    jambes_candidates: list[dict] = []
    foot_fits: list[tuple[dict, dict, bool, dict]] = []

    for pmu_m, pin_m, est_inv in paires.values():
        sport = pmu_m["sport"]
        if sport == "football":
            fit = cache["fits_foot"].get(pin_m["match_id"])
            if fit:
                foot_fits.append((pmu_m, pin_m, est_inv, fit))

        meilleure_jambe = None
        for l_fr in pmu_m["lignes"]:
            m_nom = str(l_fr.get("marche") or "")
            if m_nom not in ("RESULTAT_1N2", "VAINQUEUR", "TOTAL", "HANDICAP"):
                continue
            cote = float(l_fr.get("cote") or 0.0)
            if not (1.25 <= cote <= 2.60):
                continue
            iss_c, lg_c = (
                _inverser_issue_std(m_nom, l_fr["issue"], l_fr.get("ligne"))
                if est_inv else (l_fr["issue"], l_fr.get("ligne"))
            )
            p_pin = None
            for lp in pin_m["lignes"]:
                if lp.get("marche") == m_nom and lp.get("periode") == l_fr.get("periode") and lp.get("issue") == iss_c:
                    lg_p = lp.get("ligne")
                    if (lg_c is None and lg_p is None) or (
                        isinstance(lg_c, (int, float)) and isinstance(lg_p, (int, float)) and abs(lg_c - lg_p) < 1e-6
                    ):
                        p_pin = float(lp["proba_juste"])
                        break
            if not p_pin:
                continue
            ev_s = esperance(cote, p_pin)
            # Garde-fou : rejette toute jambe isolée > +12% EV (probable erreur de ligne/sous-match)
            if -0.025 <= ev_s <= 0.12 and (meilleure_jambe is None or ev_s > meilleure_jambe["ev_simple"]):
                meilleure_jambe = {
                    "sport": sport,
                    "ligue": pmu_m.get("ligue") or "",
                    "match_id": l_fr["match_id"],
                    "domicile": pmu_m["domicile"],
                    "exterieur": pmu_m["exterieur"],
                    "debut": pmu_m.get("debut") or pin_m.get("debut"),
                    "marche": m_nom,
                    "periode": l_fr.get("periode", "MATCH"),
                    "ligne": l_fr.get("ligne"),
                    "issue": l_fr["issue"],
                    "cote": cote,
                    "proba_juste": p_pin,
                    "ev_simple": ev_s,
                }
        if meilleure_jambe:
            jambes_candidates.append(meilleure_jambe)

    jambes_candidates.sort(key=lambda x: x["ev_simple"], reverse=True)
    if len(jambes_candidates) >= 4:
        for k_legs in (5, 4):
            if len(jambes_candidates) < k_legs:
                continue
            sel = jambes_candidates[:k_legs]
            cote_brute = 1.0
            p_combo = 1.0
            for j in sel:
                cote_brute *= j["cote"]
                p_combo *= j["proba_juste"]
            bonus = COMBO_BONUS[k_legs]
            cote_boostee = cote_brute * (1.0 + bonus) - bonus
            ev_combo = esperance(cote_boostee, p_combo)
            if 0.04 <= ev_combo <= 0.45:
                mise = mise_kelly(cote_boostee, p_combo, bankroll=bankroll, fraction=0.10, plafond_pct=0.015)
                if mise > 0:
                    sig = "|".join(sorted(f"{j['match_id']}:{j['marche']}:{j['issue']}" for j in sel))
                    h_sig = hashlib.sha1(sig.encode()).hexdigest()[:10]
                    pid = f"{ID}|COMBO{k_legs}|{jour_str}|{h_sig}"
                    paris.append({
                        "id": pid,
                        "strategie": ID,
                        "type_pari": "combo",
                        "sport": "multi",
                        "ligue": f"Combo Booster {k_legs} matchs",
                        "match_nom": f"Combo {k_legs} sélections (+{int(bonus*100)}%)",
                        "domicile": sel[0]["domicile"],
                        "exterieur": f"+{k_legs-1} matchs",
                        "debut": max(str(j.get("debut") or "") for j in sel),
                        "bookmaker": "PMU / Combo Booster",
                        "marche": "COMBO_BOOSTER",
                        "periode": "MATCH",
                        "ligne": float(k_legs),
                        "issue": f"{k_legs}LEGS",
                        "legs": sel,
                        "bonus_pct": bonus,
                        "selection": " + ".join(f"{j['domicile']}({j['issue']}@{j['cote']})" for j in sel),
                        "cote": round(cote_boostee, 2),
                        "proba_juste": round(p_combo, 5),
                        "cote_juste": round(1.0 / p_combo, 2),
                        "ev": round(ev_combo, 4),
                        "mise": mise,
                        "statut": "en_cours",
                        "profit": None,
                        "detecte_le": maintenant_iso,
                        "note": f"Cote brute {cote_brute:.2f} -> {cote_boostee:.2f} (+{int(bonus*100)}% cash)",
                    })
                    break

    # ------------------------------------------------------------------
    # B. Conversion optimale de Freebets (grosses cotes 5.0-25.0 en value)
    # ------------------------------------------------------------------
    for pmu_m, pin_m, est_inv, fit in foot_fits:
        mat = matrice_scores(fit["lam_h"], fit["lam_a"], fit["rho"])
        for l_fr in pmu_m["lignes"]:
            if l_fr.get("marche") != "CORRECT_SCORE":
                continue
            cote = float(l_fr.get("cote") or 0.0)
            if not (COTE_MIN_FREEBET <= cote <= COTE_MAX_FREEBET):
                continue
            sc_str = str(l_fr.get("issue") or "")
            try:
                i_fr, j_fr = [int(x) for x in sc_str.split("-")]
            except ValueError:
                continue
            i_p, j_p = (j_fr, i_fr) if est_inv else (i_fr, j_fr)
            if not (0 <= i_p <= 9 and 0 <= j_p <= 9):
                continue
            p_juste = mat[i_p][j_p]
            rendement_fb = (cote - 1.0) * p_juste
            if rendement_fb < 0.82 or esperance(cote, p_juste) < 0.03:
                continue
            pid = f"{ID}|FREEBET|{l_fr['match_id']}|CS|{sc_str}"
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
                "bookmaker": "PMU (Freebet)",
                "marche": "CORRECT_SCORE",
                "periode": "MATCH",
                "ligne": None,
                "issue": sc_str,
                "selection": f"[Freebet {rendement_fb*100:.0f}%] Score exact {sc_str}",
                "cote": cote,
                "proba_juste": round(p_juste, 5),
                "cote_juste": round(1.0 / max(1e-6, p_juste), 2),
                "ev": round(esperance(cote, p_juste), 4),
                "mise": 10.0,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "note": f"Conversion Freebet = {rendement_fb*100:.1f}% (DC)",
            })

    # ------------------------------------------------------------------
    # C. Outrights Polymarket vs PMU Kambi (appariement strict par clé canonique)
    # ------------------------------------------------------------------
    pmu_out = (contexte.get("kambi_pmu") or {}).get("outrights") or []
    poly_out = (contexte.get("polymarket") or {}).get("outrights") or []
    poly_by_key: dict[str, list[dict]] = {}
    for op in poly_out:
        k = cle_competition_outright(str(op.get("competition") or ""))
        if k:
            poly_by_key.setdefault(k, []).append(op)

    for o_fr in pmu_out:
        cote_fr = float(o_fr.get("cote") or 0.0)
        if not (1.50 <= cote_fr <= 25.0):
            continue
        k_fr = cle_competition_outright(str(o_fr.get("competition") or ""), str(o_fr.get("critere") or ""))
        if not k_fr or k_fr not in poly_by_key:
            continue
        sel_fr = str(o_fr.get("selection") or "")
        for o_poly in poly_by_key[k_fr]:
            if ressemblance_equipe(sel_fr, o_poly.get("selection")) < 0.85:
                continue
            p_poly = float(o_poly["proba_juste"])
            ev = esperance(cote_fr, p_poly)
            if not (ECART_MIN_OUTRIGHT <= ev <= 0.45):
                continue
            mise = mise_kelly(cote_fr, p_poly, bankroll=bankroll, fraction=0.08, plafond_pct=0.02)
            if mise <= 0:
                continue
            comp_fr = str(o_fr.get("competition") or "")
            pid = f"{ID}|OUTRIGHT|{k_fr}|{sel_fr}"
            paris.append({
                "id": pid,
                "strategie": ID,
                "type_pari": "simple",
                "sport": o_fr.get("sport", "football"),
                "ligue": comp_fr,
                "match_nom": comp_fr,
                "domicile": comp_fr,
                "exterieur": sel_fr,
                "debut": o_poly.get("fin"),
                "bookmaker": "PMU Outright",
                "marche": "OUTRIGHT",
                "periode": "COMPETITION",
                "ligne": None,
                "issue": sel_fr,
                "selection": f"[Outright] {comp_fr} · {sel_fr}",
                "cote": cote_fr,
                "proba_juste": round(p_poly, 5),
                "cote_juste": round(1.0 / p_poly, 2),
                "ev": round(ev, 4),
                "mise": mise,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "note": f"Polymarket p={p_poly*100:.1f}% (liq=${int(o_poly.get('liquidite', 0)):,}) vs PMU {cote_fr}",
            })
    return paris
