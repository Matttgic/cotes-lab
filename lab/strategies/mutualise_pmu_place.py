"""Stratégie : PMU Hippique Simple Placé (Betfair Exchange PLACE / Harville + Chutes R1–R5)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..marge import mise_kelly, proba_justes
from ..modeles.harville import probas_place_harville
from .mutualise_pmu_turf import _trouver_correspondance_betfair

ID = "mutualise_pmu_place"


def _harville_chute_place(
    idx: int,
    p_win_list: list[float],
    ratio_chute: float,
    grosse_prise: bool,
    places: int,
) -> float:
    mult = min(1.48, 1.0 + 0.95 * max(0.0, ratio_chute - 1.0) + (0.08 if grosse_prise else 0.0))
    pw_mod = list(p_win_list)
    pw_old = pw_mod[idx]
    pw_new = min(0.75, pw_old * mult)
    if len(pw_mod) > 1 and (1.0 - pw_old) > 1e-9:
        scale_other = max(0.05, (1.0 - pw_new) / (1.0 - pw_old))
        pw_mod = [pw_new if j == idx else p * scale_other for j, p in enumerate(pw_mod)]
    else:
        pw_mod[idx] = pw_new
    tot = sum(pw_mod)
    if tot > 0:
        pw_mod = [p / tot for p in pw_mod]
    return min(0.92, probas_place_harville(pw_mod, places=places, gamma=0.85)[idx])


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
        p_place_pmu_list = probas_place_harville(p_win_list, places=places, gamma=0.85)

        bf_place_match = _trouver_correspondance_betfair(
            c, betfair_turf, market_type="PLACE", places_attendues=places, liq_min=150.0,
        )
        bf_place_probs = bf_place_match[0] if bf_place_match else {}
        bf_place_liq = bf_place_match[1] if bf_place_match else 0.0

        bf_win_match = _trouver_correspondance_betfair(
            c, betfair_turf, market_type="WIN", liq_min=250.0,
        )
        bf_win_probs = bf_win_match[0] if bf_win_match else {}
        bf_win_liq = bf_win_match[1] if bf_win_match else 0.0

        bf_harville_map: dict[int, float] = {}
        if len(bf_win_probs) >= 4:
            nums = [int(pt.get("num") or 0) for pt in partants]
            somme_bf = sum(bf_win_probs[k] for k in nums if k in bf_win_probs)
            somme_unm_pmu = sum(pw for k, pw in zip(nums, p_win_list) if k not in bf_win_probs)
            p_win_bf_vec: list[float] = []
            if 0.01 < somme_bf < 0.99 and somme_unm_pmu > 0.0:
                reste = max(0.01, 1.0 - somme_bf)
                for k, pw in zip(nums, p_win_list):
                    p_win_bf_vec.append(bf_win_probs[k] if k in bf_win_probs else reste * (pw / somme_unm_pmu))
            else:
                for k, pw in zip(nums, p_win_list):
                    p_win_bf_vec.append(bf_win_probs.get(k, pw))
            tot_v = sum(p_win_bf_vec)
            if tot_v > 0:
                p_win_bf_vec = [v / tot_v for v in p_win_bf_vec]
                p_place_bf_vec = probas_place_harville(p_win_bf_vec, places=places, gamma=0.85)
                bf_harville_map = {k: pp for k, pp in zip(nums, p_place_bf_vec)}

        for idx, (pt, p_win, p_place_pmu) in enumerate(zip(partants, p_win_list, p_place_pmu_list)):
            c_dir = float(pt["cote_direct"])
            c_ref = pt.get("cote_ref")
            grosse_prise = bool(pt.get("grosse_prise"))
            ratio_chute = (float(c_ref) / c_dir) if (c_ref and c_dir > 0) else 1.0
            cote_place_est = max(1.10, round(0.84 / max(0.05, p_place_pmu), 2))
            pt_num = int(pt.get("num") or 0)

            p_est = None
            ev = -1.0
            sous_signal = None
            bf_cote_val = None
            bf_liq_val = 0.0
            raison = ""

            # Signal 1 : Carnet direct Betfair Exchange PLACE
            p_bf_place = bf_place_probs.get(pt_num)
            if p_bf_place is not None and 1.25 <= cote_place_est <= 6.5:
                ev_1 = cote_place_est * p_bf_place - 1.0
                if ev_1 >= 0.08:
                    p_est = min(0.92, p_bf_place)
                    ev = ev_1
                    sous_signal = "betfair_exchange"
                    bf_cote_val = round(1.0 / p_est, 2)
                    bf_liq_val = bf_place_liq
                    liq_txt = f" (liq {int(bf_liq_val):,} €)".replace(",", " ") if bf_liq_val > 0 else ""
                    raison = f"Betfair PLACE {bf_cote_val:.2f}{liq_txt} vs PMU Placé ~{cote_place_est:.2f}"

            # Signal 2 : Betfair Exchange WIN projeté en Simple Placé via Harville
            if sous_signal is None and pt_num in bf_win_probs and pt_num in bf_harville_map:
                p_bf_win = bf_win_probs[pt_num]
                if (
                    p_win > 0
                    and (p_bf_win / p_win) >= 1.25
                    and p_place_pmu >= 0.25
                    and 1.30 <= cote_place_est <= 5.5
                ):
                    p_cand = min(0.92, bf_harville_map[pt_num])
                    ev_2 = cote_place_est * p_cand - 1.0
                    if ev_2 >= 0.10:
                        p_est = p_cand
                        ev = ev_2
                        sous_signal = "betfair_exchange"
                        bf_cote_val = round(1.0 / p_est, 2)
                        bf_liq_val = bf_win_liq
                        liq_txt = f" (liq {int(bf_liq_val):,} €)".replace(",", " ") if bf_liq_val > 0 else ""
                        raison = (
                            f"Betfair WIN->Harville Placé {bf_cote_val:.2f}{liq_txt} "
                            f"(WIN BF {1.0/p_bf_win:.2f} vs PMU {c_dir:.2f})"
                        )

            # Signal 3 : Chute tardive PMU sur grosses réunions R1-R5 (<= 15 min)
            chute_ok = ((ratio_chute >= 1.32) or (grosse_prise and ratio_chute >= 1.18)) and (c_dir <= 8.0)
            if sous_signal is None and (reunion_num <= 5) and (-2.0 <= mins <= 15.0) and chute_ok:
                p_cand = _harville_chute_place(idx, p_win_list, ratio_chute, grosse_prise, places)
                ev_3 = cote_place_est * p_cand - 1.0
                if p_cand >= 0.35 and ev_3 >= 0.06:
                    p_est = p_cand
                    ev = ev_3
                    sous_signal = "chute_pmu"
                    raison = (
                        f"Chute Simple Placé R{reunion_num} WIN {c_ref}->{c_dir} (x{ratio_chute:.2f}) "
                        f"| Placé est ~{cote_place_est:.2f} | T-{mins:.0f}m"
                    )

            if sous_signal is None or p_est is None:
                continue

            frac_k, plaf_k = (0.08, 0.020) if cote_place_est <= 3.5 else (0.06, 0.015)
            mise = mise_kelly(cote_place_est, p_est, bankroll=bankroll, fraction=frac_k, plafond_pct=plaf_k)
            if mise <= 0:
                continue

            pid = f"{ID}|{c['date_pmu']}|R{c['reunion']}C{c['course']}|{pt['num']}|SP"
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
                "marche": "SIMPLE_PLACE",
                "periode": "COURSE",
                "ligne": None,
                "issue": str(pt["num"]),
                "selection": f"#{pt['num']} {pt['nom']} (Simple Placé · Top {places})",
                "date_pmu": c["date_pmu"],
                "reunion": c["reunion"],
                "course": c["course"],
                "cheval_num": pt["num"],
                "places_payees": places,
                "cote": cote_place_est,
                "cote_win_pmu": round(c_dir, 2),
                "cote_ref": round(float(c_ref), 2) if c_ref else None,
                "ratio_chute": round(ratio_chute, 2),
                "grosse_prise": grosse_prise,
                "minutes_avant_depart": round(mins, 0),
                "p_place_harville": round(p_place_pmu, 4),
                "proba_juste": round(p_est, 5),
                "cote_juste": round(1.0 / p_est, 2),
                "ev": round(ev, 4),
                "mise": mise,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "note": f"{raison} | Harville PMU={p_place_pmu*100:.1f}%",
            }
            if bf_cote_val is not None:
                pari["betfair_cote"] = bf_cote_val
                if bf_liq_val > 0:
                    pari["betfair_matched"] = round(bf_liq_val, 0)
            paris.append(pari)

    return paris
