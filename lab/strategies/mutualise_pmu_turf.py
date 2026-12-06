"""Stratégie 2 : PMU Hippique (Chutes tardives / Grosses prises / Betfair Exchange)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..correspondance import instant_utc, ressemblance_equipe
from ..marge import mise_kelly, proba_justes
from ..modeles.harville import probas_place_harville

ID = "mutualise_pmu_turf"


def _proba_depuis_runner(runner: dict[str, Any]) -> float | None:
    if isinstance(runner.get("proba_juste"), (int, float)) and 0.005 <= float(runner["proba_juste"]) <= 0.98:
        return float(runner["proba_juste"])
    ex = runner.get("exchange") or {}
    backs = ex.get("availableToBack") or []
    lays = ex.get("availableToLay") or []
    if backs and lays and isinstance(backs[0], dict) and isinstance(lays[0], dict):
        b_p = float(backs[0].get("price") or 0)
        l_p = float(lays[0].get("price") or 0)
        if b_p > 1.01 and l_p >= b_p and (l_p - b_p) / b_p <= 0.25:
            mid = 0.5 * (b_p + l_p)
            return 1.0 / mid
    return None


def _nom_runner(runner: dict[str, Any]) -> str:
    return str(runner.get("nom") or (runner.get("description") or {}).get("runnerName") or "").strip()


def _trouver_correspondance_betfair(
    course: dict[str, Any],
    betfair_turf: list[dict[str, Any]],
    *,
    market_type: str = "WIN",
    places_attendues: int | None = None,
    liq_min: float = 250.0,
) -> tuple[dict[int, float], float] | None:
    """Apparie une course PMU à sa course Betfair Exchange homologue (heure + type + partants/hippodrome).

    Retourne ``(probas_par_num_pmu, total_matched)`` ou ``None``.
    """
    if not betfair_turf:
        return None
    dep_pmu = instant_utc(course.get("depart"))
    partants = course.get("partants") or []
    hippo = str(course.get("hippodrome") or "")
    mtype_cible = str(market_type or "WIN").upper()

    meilleur_score: tuple[int, float] | None = None
    meilleur_res: tuple[dict[int, float], float] | None = None

    for mkt in betfair_turf:
        if not isinstance(mkt, dict):
            continue
        est_normalise = ("start_time" in mkt) or ("total_matched" in mkt)
        mkt_type = str(mkt.get("market_type") or "WIN").upper()
        if mkt_type != mtype_cible:
            continue
        if mtype_cible == "PLACE" and places_attendues is not None and mkt.get("number_of_winners") is not None:
            if int(mkt["number_of_winners"]) != int(places_attendues):
                continue

        tot_matched = float(mkt.get("total_matched") or 0.0)
        if est_normalise and tot_matched < liq_min:
            continue

        dep_bf = instant_utc(mkt.get("start_time"))
        if est_normalise and dep_pmu is not None and dep_bf is not None:
            if abs((dep_pmu - dep_bf).total_seconds()) > 1200.0:  # ±20 min
                continue

        runners = mkt.get("runners") or []
        p_par_num: dict[int, float] = {}
        for pt in partants:
            pt_num = int(pt.get("num") or 0)
            pt_nom = str(pt.get("nom") or "")
            best_sim = 0.0
            best_prob = None
            for r in runners:
                r_nom = _nom_runner(r)
                if not r_nom:
                    continue
                sim = ressemblance_equipe(pt_nom, r_nom)
                if sim >= 0.85 and sim > best_sim:
                    prob = _proba_depuis_runner(r)
                    if prob is not None:
                        best_sim = sim
                        best_prob = prob
            if best_prob is not None:
                p_par_num[pt_num] = best_prob

        if not p_par_num:
            continue

        venue = str(mkt.get("venue") or "")
        venue_ok = bool(venue and hippo and ressemblance_equipe(hippo, venue) >= 0.78)
        nb_match = len(p_par_num)
        if est_normalise and not (nb_match >= 2 or (venue_ok and nb_match >= 1)):
            continue

        score = (nb_match + (2 if venue_ok else 0), tot_matched)
        if meilleur_score is None or score > meilleur_score:
            meilleur_score = score
            meilleur_res = (p_par_num, tot_matched)

    return meilleur_res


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
        if mins > 45.0 or mins < -2.0:
            continue
        reunion_num = int(c.get("reunion") or 99)

        cotes_dir = [float(pt["cote_direct"]) for pt in partants]
        p_win_list = proba_justes(cotes_dir, complet=True)
        if not p_win_list:
            continue
        places = 3 if n >= 8 else 2
        p_place_list = probas_place_harville(p_win_list, places=places, gamma=0.85)

        bf_match = _trouver_correspondance_betfair(c, betfair_turf, market_type="WIN", liq_min=250.0)
        bf_probs = bf_match[0] if bf_match else {}
        bf_liq = bf_match[1] if bf_match else 0.0

        for pt, p_win, p_place in zip(partants, p_win_list, p_place_list):
            c_dir = float(pt["cote_direct"])
            c_ref = pt.get("cote_ref")
            grosse_prise = bool(pt.get("grosse_prise"))
            ratio_chute = (float(c_ref) / c_dir) if (c_ref and c_dir > 0) else 1.0

            # Signal 1 : Chute tardive PMU limitée aux grosses réunions R1-R5 proches du départ (<= 15 min)
            chute_valide = (ratio_chute >= 1.28 and c_dir <= 8.0) or (
                grosse_prise and ratio_chute >= 1.15 and c_dir <= 8.0
            )
            signal_chute = (reunion_num <= 5) and (-2.0 <= mins <= 15.0) and chute_valide

            # Signal 2 : Croisement Betfair Exchange WIN (toutes réunions dès >= 250 € de liquidité)
            pt_num = int(pt.get("num") or 0)
            p_bf = bf_probs.get(pt_num)
            bf_cote_val = None
            sous_signal = None
            if p_bf is not None and (c_dir * p_bf - 1.0) >= 0.08 and c_dir <= 10.0:
                ev = c_dir * p_bf - 1.0
                p_est = p_bf
                bf_cote_val = round(1.0 / p_bf, 2)
                sous_signal = "betfair_exchange"
                liq_txt = f" (liq {int(bf_liq):,} €)".replace(",", " ") if bf_liq > 0 else ""
                raison = f"Betfair Exchange {bf_cote_val:.2f}{liq_txt} vs PMU {c_dir}"
            elif signal_chute:
                p_est = min(0.65, p_win * min(1.30, 1.0 + 0.55 * (ratio_chute - 1.0)))
                ev = c_dir * p_est - 1.0
                if ev < 0.05:
                    continue
                sous_signal = "chute_pmu"
                raison = f"Chute R{reunion_num} {c_ref}->{c_dir} (x{ratio_chute:.2f}) | GrossePrise={grosse_prise} | T-{mins:.0f}m"
            else:
                continue

            frac_k, plaf_k = (0.07, 0.015) if c_dir > 5.0 else (0.10, 0.025)
            mise = mise_kelly(c_dir, p_est, bankroll=bankroll, fraction=frac_k, plafond_pct=plaf_k)
            if mise <= 0:
                continue
            pid = f"{ID}|{c['date_pmu']}|R{c['reunion']}C{c['course']}|{pt['num']}|SG"
            pari = {
                "id": pid,
                "strategie": ID,
                "sous_signal": sous_signal,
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
            }
            if bf_cote_val is not None:
                pari["betfair_cote"] = bf_cote_val
                if bf_liq > 0:
                    pari["betfair_matched"] = round(bf_liq, 0)
            paris.append(pari)
    return paris
