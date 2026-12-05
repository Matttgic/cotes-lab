"""Calculs statistiques rigoureux par stratégie (ROI, calibration, Z-score, p-value, CLV)."""
from __future__ import annotations

import math
from typing import Any

from .config import (
    BANKROLL_INITIALE,
    SEUIL_N_JUGEABLE,
    SEUIL_Z_PROMETTEUR,
    SEUIL_Z_SOUS_PERF,
    STRATEGIES_META,
)


def calculer_bilan_strategie(strat_id: str, paris: list[dict]) -> dict[str, Any]:
    meta = STRATEGIES_META[strat_id]
    tous = [p for p in paris if p.get("strategie") == strat_id]
    regles = [p for p in tous if p.get("statut") in ("gagne", "perdu", "rembourse")]
    en_cours = [p for p in tous if p.get("statut") == "en_cours"]
    decides = [p for p in regles if p.get("statut") in ("gagne", "perdu")]

    mises_totales = round(sum(float(p.get("mise") or 0.0) for p in decides), 2)
    gain_net = round(sum(float(p.get("profit") or 0.0) for p in decides), 2)
    roi = (gain_net / mises_totales) if mises_totales > 0 else 0.0

    evs = [float(p["ev"]) for p in tous if isinstance(p.get("ev"), (int, float))]
    ev_moyenne = (sum(evs) / len(evs)) if evs else 0.0

    gagnes_reels = sum(1 for p in decides if p.get("statut") == "gagne")
    gagnes_attendus = sum(
        min(0.999, max(1e-6, float(p.get("proba_juste") or (1.0 / max(1.01, float(p.get("cote") or 2.0))))))
        for p in decides
    )

    # Brier score sur les paris décidés ayant une proba_juste
    briers = []
    for p in decides:
        pj = p.get("proba_juste")
        if isinstance(pj, (int, float)) and 0.0 < float(pj) < 1.0:
            y = 1.0 if p.get("statut") == "gagne" else 0.0
            briers.append((float(pj) - y) ** 2)
    brier_score = (sum(briers) / len(briers)) if briers else None

    # Z-score exact sous H0 : p_i = 1 / cote (pari équitable sans avantage)
    var_totale = 0.0
    for p in decides:
        mise = float(p.get("mise") or 0.0)
        cote = float(p.get("cote") or 0.0)
        if mise > 0 and cote > 1.0:
            p0 = 1.0 / cote
            var_totale += (mise * cote) ** 2 * p0 * (1.0 - p0)
    z_score = (gain_net / math.sqrt(var_totale)) if var_totale > 0 else 0.0
    p_value = math.erfc(abs(z_score) / math.sqrt(2.0)) if var_totale > 0 else 1.0

    # CLV moyenne sur les paris disposant d'une cote_cloture
    clvs = []
    for p in tous:
        c = p.get("cote")
        cc = p.get("cote_cloture")
        if isinstance(c, (int, float)) and isinstance(cc, (int, float)) and c > 1.0 and cc > 1.0:
            clvs.append((float(c) / float(cc)) - 1.0)
    clv_moyenne = (sum(clvs) / len(clvs)) if clvs else None

    # Courbe P&L cumulée triée par date de règlement
    decides_tries = sorted(decides, key=lambda x: str(x.get("regle_le") or x.get("debut") or ""))
    courbe = [{"t": "Départ", "bankroll": BANKROLL_INITIALE, "profit_cumule": 0.0}]
    cumul = 0.0
    for p in decides_tries:
        cumul = round(cumul + float(p.get("profit") or 0.0), 2)
        courbe.append({
            "t": str(p.get("regle_le") or p.get("debut") or "")[:16],
            "bankroll": round(BANKROLL_INITIALE + cumul, 2),
            "profit_cumule": cumul,
        })

    n_dec = len(decides)
    if n_dec < SEUIL_N_JUGEABLE:
        statut = "En collecte"
    elif roi > 0 and z_score >= SEUIL_Z_PROMETTEUR:
        statut = "Prometteur"
    elif z_score <= SEUIL_Z_SOUS_PERF:
        statut = "Sous-performant"
    else:
        statut = "Neutre"

    return {
        "id": strat_id,
        "nom": meta.nom,
        "categorie": meta.categorie,
        "description": meta.description,
        "limitation_anj": meta.limitation_anj,
        "nb_paris": len(tous),
        "nb_regles": len(regles),
        "nb_decides": n_dec,
        "nb_en_cours": len(en_cours),
        "mises_totales": mises_totales,
        "gain_net": gain_net,
        "bankroll_actuelle": round(BANKROLL_INITIALE + gain_net, 2),
        "roi": round(roi, 4),
        "ev_moyenne": round(ev_moyenne, 4),
        "gagnes_reels": gagnes_reels,
        "gagnes_attendus": round(gagnes_attendus, 2),
        "brier_score": round(brier_score, 4) if brier_score is not None else None,
        "z_score": round(z_score, 2),
        "p_value": round(p_value, 4),
        "clv_moyenne": round(clv_moyenne, 4) if clv_moyenne is not None else None,
        "nb_clv": len(clvs),
        "statut": statut,
        "courbe": courbe,
    }


def calculer_bilans(paris: list[dict]) -> dict[str, Any]:
    par_strat = [calculer_bilan_strategie(sid, paris) for sid in STRATEGIES_META]
    mises_tot = round(sum(s["mises_totales"] for s in par_strat), 2)
    gain_tot = round(sum(s["gain_net"] for s in par_strat), 2)
    return {
        "global": {
            "nb_paris": len(paris),
            "nb_regles": sum(s["nb_regles"] for s in par_strat),
            "nb_en_cours": sum(s["nb_en_cours"] for s in par_strat),
            "mises_totales": mises_tot,
            "gain_net": gain_tot,
            "roi": round(gain_tot / mises_tot, 4) if mises_tot > 0 else 0.0,
        },
        "strategies": par_strat,
    }
