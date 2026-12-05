"""Stratégie 1 : Grilles FDJ (Loto Foot 7/8/12/15, Loto Rugby) — Pinnacle vs Public."""
from __future__ import annotations

import math
from datetime import datetime, timezone

from ..correspondance import instant_utc, memes_matchs
from ..modeles.harville import esperance_combinaison_fdj

ID = "mutualise_fdj"


def _pinnacle_1n2_par_match(pinnacle_prematch: list[dict]) -> list[dict]:
    par_match: dict[str, dict] = {}
    for l in pinnacle_prematch:
        if l.get("marche") != "RESULTAT_1N2" or l.get("periode") != "MATCH":
            continue
        if not l.get("proba_juste"):
            continue
        mid = str(l.get("match_id") or "")
        bloc = par_match.setdefault(mid, {
            "sport": l.get("sport"),
            "domicile": l.get("domicile"),
            "exterieur": l.get("exterieur"),
            "debut": l.get("debut"),
            "probs": {},
        })
        iss_map = {"DOM": "1", "NUL": "N", "EXT": "2"}
        code = iss_map.get(str(l.get("issue")))
        if code:
            bloc["probs"][code] = float(l["proba_juste"])
    return [b for b in par_match.values() if set(b["probs"]) == {"1", "N", "2"}]


def _meilleures_combinaisons(
    match_probs: list[dict[str, float]],
    match_public: list[dict[str, float]],
    top_k: int = 8,
    beam_width: int = 1200,
) -> list[tuple[list[str], float, float]]:
    """Beam search rapide des ``top_k`` grilles simples maximisant p_combo / q_public^(0.8)."""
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

    candidates = [(ch, pc, qc) for _sc, pc, qc, ch in beam if pc > qc * 1.15]
    candidates.sort(key=lambda x: x[1] / max(1e-12, x[2]), reverse=True)
    choisies: list[tuple[list[str], float, float]] = []
    for cand in candidates:
        if len(choisies) >= top_k:
            break
        if all(sum(a != b for a, b in zip(cand[0], c[0])) >= 1 for c in choisies):
            choisies.append(cand)
    return choisies


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    fdj_ouvertes = (contexte.get("fdj") or {}).get("ouvertes") or []
    pin_matchs = _pinnacle_1n2_par_match((contexte.get("pinnacle") or {}).get("prematch") or [])
    if not fdj_ouvertes or not pin_matchs:
        return []

    maintenant = datetime.now(timezone.utc)
    maintenant_iso = maintenant.isoformat(timespec="seconds")
    paris: list[dict] = []

    for grille in fdj_ouvertes:
        events = grille.get("events") or []
        n_ev = len(events)
        if n_ev < 6 or n_ev > 15:
            continue
        fin_dt = instant_utc(grille.get("fin_validation"))
        if fin_dt and fin_dt <= maintenant:
            continue
        heures_restantes = round((fin_dt - maintenant).total_seconds() / 3600.0, 1) if fin_dt else None

        match_probs: list[dict[str, float]] = []
        match_public: list[dict[str, float]] = []
        events_info: list[dict] = []
        nb_pin = 0

        for idx_ev, ev in enumerate(events, start=1):
            q_pub = ev.get("repartition_public") or {"1": 0.34, "N": 0.33, "2": 0.33}
            p_trouve = None
            pin_ok = False
            if not ev.get("handicap"):
                for pm in pin_matchs:
                    if pm["sport"] != grille.get("sport"):
                        continue
                    ok, inv = memes_matchs(
                        ev["domicile"], ev["exterieur"], ev.get("debut"),
                        pm["domicile"], pm["exterieur"], pm.get("debut"),
                        seuil=0.72, tolerance_heures=6.0,
                    )
                    if ok:
                        pr = pm["probs"]
                        p_trouve = {"1": pr["2"], "N": pr["N"], "2": pr["1"]} if inv else dict(pr)
                        nb_pin += 1
                        pin_ok = True
                        break
            if p_trouve is None:
                p_trouve = dict(q_pub)
            match_probs.append(p_trouve)
            match_public.append(q_pub)
            events_info.append({
                "num": idx_ev,
                "domicile": ev.get("domicile") or "",
                "exterieur": ev.get("exterieur") or "",
                "debut": ev.get("debut"),
                "handicap": ev.get("handicap"),
                "pin_trouve": pin_ok,
                "p_pin": {k: round(float(v), 4) for k, v in p_trouve.items()} if pin_ok else None,
                "q_pub": {k: round(float(v), 4) for k, v in q_pub.items()},
            })

        couverture = nb_pin / n_ev
        if couverture < 0.45:
            continue

        pactole = float(grille.get("pactole_eur") or 0.0)
        masse_defaut = 80000.0 if n_ev <= 8 else (200000.0 if n_ev <= 12 else 600000.0)
        nb_grilles_est = max(masse_defaut, pactole * 1.6)
        combos = _meilleures_combinaisons(match_probs, match_public, top_k=8)

        gnum = grille.get("grid_number")
        produit = str(grille.get("produit") or "Loto Foot")

        for idx, (pronos, p_c, q_c) in enumerate(combos, start=1):
            esp_brut = esperance_combinaison_fdj(p_c, q_c, pactole, nb_grilles_est)
            ev_val = esp_brut - 1.0
            ratio_pq = p_c / max(1e-12, q_c)
            if ev_val < 0.05 and not (pactole >= 100000 and ratio_pq >= 2.0):
                continue
            cote_eq = round(min(25000.0, esp_brut / max(1e-9, p_c)), 2)
            pid = f"{ID}|{produit}|{gnum}|{''.join(pronos)}"

            detail_matchs = []
            for info, ch in zip(events_info, pronos):
                p_ch = (info["p_pin"] or info["q_pub"]).get(ch, 0.33)
                q_ch = info["q_pub"].get(ch, 0.33)
                detail_matchs.append({
                    **info,
                    "choix": ch,
                    "ratio_choix": round(float(p_ch) / max(0.015, float(q_ch)), 2),
                })

            paris.append({
                "id": pid,
                "strategie": ID,
                "type_pari": "grille_fdj",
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
                "selection": f"Grille #{idx} : {'-'.join(pronos)}",
                "produit": produit,
                "grid_number": gnum,
                "pronos": pronos,
                "nb_matchs": n_ev,
                "nb_pin": nb_pin,
                "pactole_eur": pactole,
                "ratio_pq": round(ratio_pq, 2),
                "heures_restantes": heures_restantes,
                "events_detail": detail_matchs,
                "cote": cote_eq,
                "proba_juste": round(p_c, 8),
                "cote_juste": round(1.0 / max(1e-9, p_c), 2),
                "ev": round(ev_val, 4),
                "mise": 1.0,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "note": (
                    f"P/Q={ratio_pq:.2f}x | Couverture Pin={nb_pin}/{n_ev} | "
                    f"Pactole={int(pactole):,}€ | H-{heures_restantes}h"
                ),
            })
    return paris
