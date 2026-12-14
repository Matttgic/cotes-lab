"""Stratégie V2 : Grilles Mutualisées (FDJ & Winamax) — Discipliné H-2h, plafonné à 4 tickets/grille."""
from __future__ import annotations

import math
from datetime import datetime, timezone

from ..correspondance import instant_utc
from ..modeles.harville import esperance_combinaison_fdj, esperance_combinaison_winamax
from .mutualise_fdj import (
    _TAUX_POOL_WINAMAX,
    _apparier_matchs_grille,
    _detail_pour_pronos,
    _pinnacle_1n2_par_match,
)

ID = "mutualise_fdj_v2"

MAX_TICKETS_PAR_GRILLE = 4
FENETRE_HEURES_FDJ = 4.0
FENETRE_HEURES_WINAMAX = 2.5
MIN_GRILLES_PUB_WINAMAX = 30
DISTANCE_HAMMING_MIN = 2


def _meilleures_combinaisons_diversifiees(
    match_probs: list[dict[str, float]],
    match_public: list[dict[str, float]],
    *,
    pronos_existants: list[list[str]] | None = None,
    top_k: int = MAX_TICKETS_PAR_GRILLE,
    hamming_min: int = DISTANCE_HAMMING_MIN,
    beam_width: int = 1200,
) -> list[tuple[list[str], float, float]]:
    """Beam search sélectionnant jusqu'à ``top_k`` grilles diversifiées (distance de Hamming >= 2)."""
    beam: list[tuple[float, float, float, list[str]]] = [(0.0, 1.0, 1.0, [])]
    for p_map, q_map in zip(match_probs, match_public):
        suivants: list[tuple[float, float, float, list[str]]] = []
        for _sc, pc, qc, choix in beam:
            for issue in ("1", "N", "2"):
                p = max(0.02, float(p_map.get(issue, 0.33)))
                q = max(0.015, float(q_map.get(issue, 0.33)))
                npc = pc * p
                nqc = qc * q
                score = math.log(npc) + 1.35 * (math.log(p) - math.log(q))
                suivants.append((score, npc, nqc, choix + [issue]))
        suivants.sort(key=lambda x: x[0], reverse=True)
        beam = suivants[:beam_width]

    candidates = [(ch, pc, qc) for _sc, pc, qc, ch in beam if pc > qc * 1.25]
    candidates.sort(key=lambda x: x[1] / max(1e-12, x[2]), reverse=True)

    deja: list[list[str]] = [list(pr) for pr in (pronos_existants or [])]
    choisies: list[tuple[list[str], float, float]] = []
    for cand in candidates:
        if len(choisies) >= top_k:
            break
        if all(sum(a != b for a, b in zip(cand[0], ref)) >= hamming_min for ref in deja):
            choisies.append(cand)
            deja.append(cand[0])
    return choisies


def _existants_par_grille(paris_existants: list[dict]) -> dict[str, list[list[str]]]:
    """Recense les grilles déjà posées en V2 par identifiant de tirage (tous statuts confondus)."""
    par_cle: dict[str, list[list[str]]] = {}
    for ex in paris_existants:
        if ex.get("strategie") != ID:
            continue
        if ex.get("type_pari") == "grille_winamax" and ex.get("pool_id") is not None:
            cle = f"wina|{ex['pool_id']}"
        else:
            cle = f"fdj|{ex.get('produit') or ''}|{ex.get('grid_number') or ''}"
        pronos = ex.get("pronos") or list(str(ex.get("issue") or ""))
        par_cle.setdefault(cle, []).append(list(pronos))
    return par_cle


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    pin_matchs = _pinnacle_1n2_par_match((contexte.get("pinnacle") or {}).get("prematch") or [])
    if not pin_matchs:
        return []

    maintenant = instant_utc(contexte.get("maintenant")) or datetime.now(timezone.utc)
    maintenant_iso = maintenant.isoformat(timespec="seconds")
    deja_par_grille = _existants_par_grille(contexte.get("paris_existants") or [])
    paris: list[dict] = []

    # 1. Grilles FDJ Point de Vente : fenêtre finale <= 4 h, max 4 tickets diversifiés par tirage
    for grille in (contexte.get("fdj") or {}).get("ouvertes") or []:
        events = grille.get("events") or []
        n_ev = len(events)
        if n_ev < 6 or n_ev > 15:
            continue
        fin_dt = instant_utc(grille.get("fin_validation"))
        if not fin_dt or fin_dt <= maintenant:
            continue
        heures_restantes = round((fin_dt - maintenant).total_seconds() / 3600.0, 1)
        if heures_restantes > FENETRE_HEURES_FDJ:
            continue

        gnum = grille.get("grid_number")
        produit = str(grille.get("produit") or "Loto Foot")
        cle_grille = f"fdj|{produit}|{gnum}"
        pronos_deja = deja_par_grille.get(cle_grille) or []
        places_restantes = MAX_TICKETS_PAR_GRILLE - len(pronos_deja)
        if places_restantes <= 0:
            continue

        match_probs, match_public, events_info, nb_pin = _apparier_matchs_grille(
            events, str(grille.get("sport") or "football"), pin_matchs
        )
        if (nb_pin / n_ev) < 0.55:
            continue

        pactole = float(grille.get("pactole_eur") or 0.0)
        masse_defaut = 80000.0 if n_ev <= 8 else (200000.0 if n_ev <= 12 else 600000.0)
        nb_grilles_est = max(masse_defaut, pactole * 1.6)
        combos = _meilleures_combinaisons_diversifiees(
            match_probs, match_public, pronos_existants=pronos_deja, top_k=places_restantes
        )

        for idx, (pronos, p_c, q_c) in enumerate(combos, start=len(pronos_deja) + 1):
            esp_brut = esperance_combinaison_fdj(p_c, q_c, pactole, nb_grilles_est)
            ev_val = esp_brut - 1.0
            ratio_pq = p_c / max(1e-12, q_c)
            if ev_val < 0.12 and not (pactole >= 100000 and ratio_pq >= 2.5):
                continue
            cote_eq = round(min(25000.0, esp_brut / max(1e-9, p_c)), 2)
            pid = f"{ID}|{produit}|{gnum}|{''.join(pronos)}"
            paris.append({
                "id": pid,
                "strategie": ID,
                "type_pari": "grille_fdj",
                "operateur": "FDJ",
                "sport": grille.get("sport", "football"),
                "ligue": produit,
                "match_nom": f"{produit} #{gnum} ({n_ev} matchs)",
                "domicile": produit,
                "exterieur": f"Grille #{gnum}",
                "debut": grille.get("fin_validation"),
                "bookmaker": "FDJ Point de Vente",
                "marche": "GRILLE_1N2",
                "periode": "GRILLE",
                "ligne": float(n_ev),
                "issue": "".join(pronos),
                "selection": f"Grille V2 #{idx} : {'-'.join(pronos)}",
                "produit": produit,
                "grid_number": gnum,
                "pronos": pronos,
                "nb_matchs": n_ev,
                "nb_pin": nb_pin,
                "pactole_eur": pactole,
                "ratio_pq": round(ratio_pq, 2),
                "heures_restantes": heures_restantes,
                "events_detail": _detail_pour_pronos(events_info, pronos),
                "cote": cote_eq,
                "proba_juste": round(p_c, 8),
                "cote_juste": round(1.0 / max(1e-9, p_c), 2),
                "ev": round(ev_val, 4),
                "mise": 1.0,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "note": (
                    f"V2 discipliné (cap {MAX_TICKETS_PAR_GRILLE}, H-{heures_restantes}h) | "
                    f"P/Q={ratio_pq:.2f}x | Pin={nb_pin}/{n_ev} | Pactole={int(pactole):,}€"
                ),
            })

    # 2. Grilles Winamax : fenêtre <= 2,5 h, >= 30 grilles publiques, max 4 tickets diversifiés
    for grille in (contexte.get("winamax") or {}).get("grilles_ouvertes") or []:
        events = grille.get("events") or []
        n_ev = len(events)
        if n_ev not in (7, 9, 12):
            continue
        fin_dt = instant_utc(grille.get("fin_validation"))
        if not fin_dt or fin_dt <= maintenant:
            continue
        heures_restantes = round((fin_dt - maintenant).total_seconds() / 3600.0, 1)
        if heures_restantes > FENETRE_HEURES_WINAMAX:
            continue

        nb_pub = int(grille.get("nb_grilles_pub") or 0)
        if nb_pub < MIN_GRILLES_PUB_WINAMAX:
            continue

        pool_id = int(grille["pool_id"])
        cle_grille = f"wina|{pool_id}"
        pronos_deja = deja_par_grille.get(cle_grille) or []
        places_restantes = MAX_TICKETS_PAR_GRILLE - len(pronos_deja)
        if places_restantes <= 0:
            continue

        match_probs, match_public, events_info, nb_pin = _apparier_matchs_grille(
            events, str(grille.get("sport") or "football"), pin_matchs
        )
        if (nb_pin / n_ev) < 0.60:
            continue

        garanti = float(grille.get("garanti_eur") or 0.0)
        mises_nettes = float(grille.get("mises_nettes_eur") or 0.0)
        report = float(grille.get("report_eur") or 0.0)
        taux_base = _TAUX_POOL_WINAMAX.get(n_ev, 0.75)

        mises_finales = max(1000.0, mises_nettes * (1.25 if heures_restantes <= 1.2 else 1.50))
        prizepool_est = max(garanti, mises_finales * taux_base + report)
        overlay_est = prizepool_est / max(1.0, mises_finales)
        if not (garanti >= 2000.0 or report >= 500.0 or overlay_est >= 0.90):
            continue

        combos = _meilleures_combinaisons_diversifiees(
            match_probs, match_public, pronos_existants=pronos_deja, top_k=places_restantes
        )
        gnum = grille.get("grid_number")
        produit = str(grille.get("produit") or f"Grille {n_ev}")
        titre = str(grille.get("titre") or f"{produit} n°{gnum}")

        for idx, (pronos, p_c, q_c) in enumerate(combos, start=len(pronos_deja) + 1):
            esp_brut = esperance_combinaison_winamax(
                match_probs, match_public, pronos, prizepool_est=prizepool_est, nb_grilles_estime=mises_finales
            )
            ev_val = esp_brut - 1.0
            ratio_pq = p_c / max(1e-12, q_c)
            if ev_val < 0.12 and not (report >= 2000.0 and ratio_pq >= 2.5):
                continue
            cote_eq = round(min(25000.0, esp_brut / max(1e-9, p_c)), 2)
            pid = f"{ID}|wina|{pool_id}|{''.join(pronos)}"
            rep_txt = f" | Report +{int(report):,}€" if report > 0 else ""
            paris.append({
                "id": pid,
                "strategie": ID,
                "type_pari": "grille_winamax",
                "operateur": "Winamax",
                "sport": "football",
                "ligue": f"Winamax {produit}",
                "match_nom": f"Winamax {titre} ({n_ev} matchs)",
                "domicile": f"Winamax {produit}",
                "exterieur": f"n°{gnum}",
                "debut": grille.get("fin_validation"),
                "bookmaker": "Winamax Grilles",
                "marche": "GRILLE_1N2",
                "periode": "GRILLE",
                "ligne": float(n_ev),
                "issue": "".join(pronos),
                "selection": f"Grille V2 #{idx} : {'-'.join(pronos)}",
                "produit": produit,
                "grid_number": gnum,
                "pool_id": pool_id,
                "pronos": pronos,
                "nb_matchs": n_ev,
                "nb_pin": nb_pin,
                "pactole_eur": round(garanti, 2),
                "mises_nettes_eur": round(mises_nettes, 2),
                "report_eur": round(report, 2),
                "nb_grilles_pub": nb_pub,
                "source_tendance": grille.get("source_tendance") or "",
                "ratio_pq": round(ratio_pq, 2),
                "heures_restantes": heures_restantes,
                "events_detail": _detail_pour_pronos(events_info, pronos),
                "cote": cote_eq,
                "proba_juste": round(p_c, 8),
                "cote_juste": round(1.0 / max(1e-9, p_c), 2),
                "ev": round(ev_val, 4),
                "mise": 1.0,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "note": (
                    f"V2 discipliné (cap {MAX_TICKETS_PAR_GRILLE}, H-{heures_restantes}h) | "
                    f"P/Q={ratio_pq:.2f}x | Pin={nb_pin}/{n_ev} | {nb_pub} grilles pub."
                    f"{rep_txt} | Garanti={int(garanti):,}€"
                ),
            })

    return paris
