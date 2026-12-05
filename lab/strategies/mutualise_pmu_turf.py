"""Stratégie 2 : PMU Hippique (Chutes tardives / Grosses prises / Betfair Exchange)."""
from __future__ import annotations

from datetime import datetime, timezone

from ..correspondance import ressemblance_equipe
from ..marge import mise_kelly, proba_justes
from ..modeles.harville import probas_place_harville

ID = "mutualise_pmu_turf"


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    turf = contexte.get("pmu_turf") or {}
    courses = turf.get("courses") or []
    betfair_turf = turf.get("betfair_turf") or []
    if not courses:
        return []

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    paris: list[dict] = []

    for c in courses:
        partants = c.get("partants") or []
        n = len(partants)
        if n < 5:
            continue
        mins = float(c.get("minutes_avant_depart") or 999.0)
        # On suit les courses proches du départ (< 45 min) pour capter les mouvements tardifs réels
        if mins > 45.0 or mins < -2.0:
            continue

        cotes_dir = [float(pt["cote_direct"]) for pt in partants]
        p_win_list = proba_justes(cotes_dir, complet=True)
        if not p_win_list:
            continue
        places = 3 if n >= 8 else 2
        p_place_list = probas_place_harville(p_win_list, places=places, gamma=0.85)

        for pt, p_win, p_place in zip(partants, p_win_list, p_place_list):
            c_dir = float(pt["cote_direct"])
            c_ref = pt.get("cote_ref")
            grosse_prise = bool(pt.get("grosse_prise"))
            ratio_chute = (float(c_ref) / c_dir) if (c_ref and c_dir > 0) else 1.0

            # Signal 1 : Chute tardive marquée + Grosse Prise PMU (argent informé en piste/pro)
            # Sur le Simple Gagnant, une chute >= 28% dans les dernières minutes indique souvent
            # un cheval sous-coté par le PMU grand public ; on simule avec prudence à +18% d'avantage estimé
            # pour mesurer son ROI réel sur les rapports définitifs.
            signal_chute = (ratio_chute >= 1.28 and c_dir <= 16.0) or (grosse_prise and ratio_chute >= 1.15 and c_dir <= 12.0)

            # Signal 2 : Croisement optionnel Betfair Exchange si relais actif
            p_bf = None
            if betfair_turf:
                for mkt in betfair_turf:
                    for runner in mkt.get("runners") or []:
                        r_nom = str((runner.get("description") or {}).get("runnerName") or "")
                        if ressemblance_equipe(pt["nom"], r_nom) >= 0.85:
                            ex = runner.get("exchange") or {}
                            backs = ex.get("availableToBack") or []
                            lays = ex.get("availableToLay") or []
                            if backs and lays:
                                b_p = float(backs[0].get("price") or 0)
                                l_p = float(lays[0].get("price") or 0)
                                if b_p > 1.0 and l_p >= b_p:
                                    mid = 0.5 * (b_p + l_p)
                                    p_bf = 1.0 / mid
                            break

            if p_bf is not None and (c_dir * p_bf - 1.0) >= 0.08 and c_dir <= 20.0:
                ev = c_dir * p_bf - 1.0
                p_est = p_bf
                raison = f"Betfair p={p_bf*100:.1f}% vs PMU {c_dir}"
            elif signal_chute:
                # Estimation prudente de la proba après chute tardive pour sizing Kelly 1/8
                p_est = min(0.65, p_win * min(1.30, 1.0 + 0.55 * (ratio_chute - 1.0)))
                ev = c_dir * p_est - 1.0
                if ev < 0.05:
                    continue
                raison = f"Chute {c_ref}->{c_dir} (x{ratio_chute:.2f}) | GrossePrise={grosse_prise} | T-{mins:.0f}m"
            else:
                continue

            mise = mise_kelly(c_dir, p_est, bankroll=bankroll, fraction=0.10, plafond_pct=0.025)
            if mise <= 0:
                continue
            pid = f"{ID}|{c['date_pmu']}|R{c['reunion']}C{c['course']}|{pt['num']}|SG"
            paris.append({
                "id": pid,
                "strategie": ID,
                "type_pari": "pmu_turf",
                "sport": "hippisme",
                "ligue": f"{c['hippodrome']} ({c['pays']})",
                "match_nom": f"R{c['reunion']}C{c['course']} {c['hippodrome']} - {c['libelle']}",
                "domicile": c["hippodrome"],
                "exterieur": c["libelle"],
                "debut": c["depart"],
                "bookmaker": "PMU Turf",
                "marche": "SIMPLE_GAGNANT",
                "periode": "COURSE",
                "ligne": None,
                "issue": str(pt["num"]),
                "selection": f"#{pt['num']} {pt['nom']} (Simple Gagnant)",
                "date_pmu": c["date_pmu"],
                "reunion": c["reunion"],
                "course": c["course"],
                "cheval_num": pt["num"],
                "cote": round(c_dir, 2),
                "cote_ref": round(float(c_ref), 2) if c_ref else None,
                "ratio_chute": round(ratio_chute, 2),
                "grosse_prise": grosse_prise,
                "minutes_avant_depart": round(mins, 0),
                "p_place_harville": round(p_place, 4),
                "proba_juste": round(p_est, 5),
                "cote_juste": round(1.0 / p_est, 2),
                "ev": round(ev, 4),
                "mise": mise,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "note": f"{raison} | Harville Placé={p_place*100:.1f}%",
            })
    return paris
