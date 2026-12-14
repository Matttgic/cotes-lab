"""Calculs statistiques rigoureux par stratégie (ROI Kelly & fixe, Z-score, Brier, CLV, glissement PMU, duel V1/V2)."""
from __future__ import annotations

import math
from typing import Any

from .config import (
    BANKROLL_INITIALE,
    MISE_FIXE_REF,
    SEUIL_N_JUGEABLE,
    SEUIL_Z_PROMETTEUR,
    SEUIL_Z_SOUS_PERF,
    STRATEGIES_META,
)


def _est_grille(strat_id: str) -> bool:
    return strat_id in ("mutualise_fdj", "mutualise_fdj_v2")


def _est_turf(strat_id: str) -> bool:
    return strat_id.startswith("mutualise_pmu_")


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

    # ROI & Z-score à mise fixe de référence (10 €) — détecte les divergences de sizing Kelly
    est_grille = _est_grille(strat_id)
    est_turf = _est_turf(strat_id)
    gain_fixe = 0.0
    var_fixe = 0.0
    nb_fixe = 0
    if not est_grille:
        for p in decides:
            cote = float(p.get("cote") or 0.0)
            if cote <= 1.0:
                continue
            nb_fixe += 1
            p0 = 1.0 / cote
            # Sur le turf PMU, le rapport définitif (cote_cloture) fixe le vrai payout si gagné
            cote_pay = float(p.get("cote_cloture") or cote) if (est_turf and p.get("statut") == "gagne") else cote
            gain_fixe += (MISE_FIXE_REF * (cote_pay - 1.0)) if p.get("statut") == "gagne" else -MISE_FIXE_REF
            var_fixe += (MISE_FIXE_REF * cote) ** 2 * p0 * (1.0 - p0)
    roi_fixe = round(gain_fixe / (MISE_FIXE_REF * nb_fixe), 4) if nb_fixe > 0 else None
    z_score_fixe = round(gain_fixe / math.sqrt(var_fixe), 2) if var_fixe > 0 else None

    # Z-score exact sous H0 : p_i = 1 / cote (ou t-stat empirique sur les grilles multi-rangs)
    if est_grille:
        profits = [float(p.get("profit") or 0.0) for p in decides]
        if len(profits) >= 2:
            moy = sum(profits) / len(profits)
            var_emp = sum((x - moy) ** 2 for x in profits) / (len(profits) - 1)
            se = math.sqrt(var_emp * len(profits)) if var_emp > 0 else 0.0
            z_score = (gain_net / se) if se > 0 else 0.0
            p_value = math.erfc(abs(z_score) / math.sqrt(2.0)) if se > 0 else 1.0
        else:
            z_score, p_value = 0.0, 1.0
    else:
        var_totale = 0.0
        for p in decides:
            mise = float(p.get("mise") or 0.0)
            cote = float(p.get("cote") or 0.0)
            if mise > 0 and cote > 1.0:
                p0 = 1.0 / cote
                var_totale += (mise * cote) ** 2 * p0 * (1.0 - p0)
        z_score = (gain_net / math.sqrt(var_totale)) if var_totale > 0 else 0.0
        p_value = math.erfc(abs(z_score) / math.sqrt(2.0)) if var_totale > 0 else 1.0

    # CLV (cote fixe) vs Glissement pari-mutuel PMU (rapport définitif / cote relevée - 1)
    clvs: list[float] = []
    glissements: list[float] = []
    for p in tous:
        c = p.get("cote")
        cc = p.get("cote_cloture")
        if isinstance(c, (int, float)) and isinstance(cc, (int, float)) and c > 1.0 and cc > 1.0:
            if est_turf:
                glissements.append((float(cc) / float(c)) - 1.0)
            else:
                clvs.append((float(c) / float(cc)) - 1.0)
    clv_moyenne = (sum(clvs) / len(clvs)) if clvs else None
    glissement_pmu = (sum(glissements) / len(glissements)) if glissements else None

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
    if not meta.active:
        statut = "Archivée"
    elif n_dec < SEUIL_N_JUGEABLE:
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
        "version": meta.version,
        "base_id": meta.base_id,
        "active": meta.active,
        "remplacee_par": meta.remplacee_par,
        "motif_arret": meta.motif_arret,
        "nb_paris": len(tous),
        "nb_regles": len(regles),
        "nb_decides": n_dec,
        "nb_en_cours": len(en_cours),
        "mises_totales": mises_totales,
        "gain_net": gain_net,
        "bankroll_actuelle": round(BANKROLL_INITIALE + gain_net, 2),
        "roi": round(roi, 4),
        "roi_fixe": roi_fixe,
        "z_score_fixe": z_score_fixe,
        "ev_moyenne": round(ev_moyenne, 4),
        "gagnes_reels": gagnes_reels,
        "gagnes_attendus": round(gagnes_attendus, 2),
        "brier_score": round(brier_score, 4) if brier_score is not None else None,
        "z_score": round(z_score, 2),
        "p_value": round(p_value, 4),
        "clv_moyenne": round(clv_moyenne, 4) if clv_moyenne is not None else None,
        "nb_clv": len(clvs),
        "glissement_pmu": round(glissement_pmu, 4) if glissement_pmu is not None else None,
        "nb_glissement": len(glissements),
        "statut": statut,
        "courbe": courbe,
    }


def _agreger_global(liste: list[dict[str, Any]]) -> dict[str, Any]:
    mises_tot = round(sum(s["mises_totales"] for s in liste), 2)
    gain_tot = round(sum(s["gain_net"] for s in liste), 2)
    return {
        "nb_paris": sum(s["nb_paris"] for s in liste),
        "nb_regles": sum(s["nb_regles"] for s in liste),
        "nb_en_cours": sum(s["nb_en_cours"] for s in liste),
        "mises_totales": mises_tot,
        "gain_net": gain_tot,
        "roi": round(gain_tot / mises_tot, 4) if mises_tot > 0 else 0.0,
    }


def calculer_bilans(paris: list[dict]) -> dict[str, Any]:
    par_strat = [calculer_bilan_strategie(sid, paris) for sid in STRATEGIES_META]
    par_id = {s["id"]: s for s in par_strat}
    strats_actives = [s for s in par_strat if s.get("active", True)]
    strats_archives = [s for s in par_strat if not s.get("active", True)]
    strats_v1 = [s for s in par_strat if s.get("version") == "v1"]
    strats_v2 = [s for s in par_strat if s.get("version") != "v1"]

    comparatif_v1_v2 = []
    for s2 in strats_v2:
        bid = s2.get("base_id")
        s1 = par_id.get(bid) if bid else None
        if s1:
            comparatif_v1_v2.append({
                "base_id": bid,
                "v2_id": s2["id"],
                "nom_v1": s1["nom"],
                "nom_v2": s2["nom"],
                "v1_active": bool(s1.get("active", True)),
                "v2_active": bool(s2.get("active", True)),
                "v1_decides": s1["nb_decides"],
                "v2_decides": s2["nb_decides"],
                "v1_gain": s1["gain_net"],
                "v2_gain": s2["gain_net"],
                "v1_roi": s1["roi"],
                "v2_roi": s2["roi"],
                "v1_roi_fixe": s1["roi_fixe"],
                "v2_roi_fixe": s2["roi_fixe"],
                "v1_z": s1["z_score"],
                "v2_z": s2["z_score"],
            })

    gl_all = _agreger_global(par_strat)
    gl_all["nb_paris"] = len(paris)

    return {
        "global": gl_all,
        "global_actives": _agreger_global(strats_actives),
        "global_archives": _agreger_global(strats_archives),
        "global_v1": _agreger_global(strats_v1),
        "global_v2": _agreger_global(strats_v2),
        "comparatif_v1_v2": comparatif_v1_v2,
        "strategies": par_strat,
    }
