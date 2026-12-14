"""Stratégie V2 : PMU Hippique Simple Placé — 100 % Betfair Exchange (T <= 10 min, slippage -18 %)."""
from __future__ import annotations

from datetime import datetime, timezone

from ..marge import mise_kelly, proba_justes
from ..modeles.harville import probas_place_harville
from .mutualise_pmu_turf import _trouver_correspondance_betfair

ID = "mutualise_pmu_place_v2"

# Compression empirique mesurée sur la semaine 1 (rapport définitif PMU Placé / estimation = 0,813)
FACTEUR_SLIPPAGE_SP = 0.82
DELAI_MAX_MIN_SP_V2 = 10.0
EV_MIN_SP_V2 = 0.08


def cote_place_apres_slippage(cote_est: float, facteur: float = FACTEUR_SLIPPAGE_SP) -> float:
    return 1.0 + facteur * max(0.0, float(cote_est) - 1.0)


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    turf = contexte.get("pmu_turf") or {}
    courses = turf.get("courses") or []
    betfair_turf = turf.get("betfair_turf") or []
    if not courses or not betfair_turf:
        return []

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    paris: list[dict] = []

    for c in courses:
        partants = c.get("partants") or []
        n = len(partants)
        if n < 5:
            continue
        mins = float(c.get("minutes_avant_depart") or 999.0)
        if mins > DELAI_MAX_MIN_SP_V2 or mins < -2.0:
            continue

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

        for pt, p_win, p_place_pmu in zip(partants, p_win_list, p_place_pmu_list):
            c_dir = float(pt["cote_direct"])
            c_ref = pt.get("cote_ref")
            grosse_prise = bool(pt.get("grosse_prise"))
            ratio_chute = (float(c_ref) / c_dir) if (c_ref and c_dir > 0) else 1.0
            cote_place_est = max(1.10, round(0.84 / max(0.05, p_place_pmu), 2))
            if not (1.35 <= cote_place_est <= 6.5):
                continue
            cote_place_att = cote_place_apres_slippage(cote_place_est)
            pt_num = int(pt.get("num") or 0)

            p_est = None
            ev_net = -1.0
            bf_cote_val = None
            bf_liq_val = 0.0
            raison = ""

            # Signal 1 : Carnet direct Betfair Exchange PLACE (post-slippage)
            p_bf_place = bf_place_probs.get(pt_num)
            if p_bf_place is not None:
                ev_1 = cote_place_att * p_bf_place - 1.0
                if ev_1 >= EV_MIN_SP_V2:
                    p_est = min(0.92, p_bf_place)
                    ev_net = ev_1
                    bf_cote_val = round(1.0 / p_est, 2)
                    bf_liq_val = bf_place_liq
                    liq_txt = f" (liq {int(bf_liq_val):,} €)".replace(",", " ") if bf_liq_val > 0 else ""
                    raison = (
                        f"V2 Betfair PLACE {bf_cote_val:.2f}{liq_txt} vs PMU ~{cote_place_est:.2f} "
                        f"(attendue {cote_place_att:.2f})"
                    )

            # Signal 2 : Betfair WIN projeté en Placé via Harville (post-slippage)
            if p_est is None and pt_num in bf_win_probs and pt_num in bf_harville_map:
                p_bf_win = bf_win_probs[pt_num]
                if p_win > 0 and (p_bf_win / p_win) >= 1.28 and p_place_pmu >= 0.25:
                    p_cand = min(0.92, bf_harville_map[pt_num])
                    ev_2 = cote_place_att * p_cand - 1.0
                    if ev_2 >= 0.10:
                        p_est = p_cand
                        ev_net = ev_2
                        bf_cote_val = round(1.0 / p_est, 2)
                        bf_liq_val = bf_win_liq
                        liq_txt = f" (liq {int(bf_liq_val):,} €)".replace(",", " ") if bf_liq_val > 0 else ""
                        raison = (
                            f"V2 Betfair WIN->Harville {bf_cote_val:.2f}{liq_txt} vs PMU ~{cote_place_est:.2f} "
                            f"(attendue {cote_place_att:.2f})"
                        )

            if p_est is None:
                continue

            mise = mise_kelly(cote_place_att, p_est, bankroll=bankroll, fraction=0.08, plafond_pct=0.015, min_mise=1.0)
            if mise <= 0:
                continue

            pid = f"{ID}|{c['date_pmu']}|R{c['reunion']}C{c['course']}|{pt['num']}|SP"
            pari = {
                "id": pid,
                "strategie": ID,
                "sous_signal": "betfair_exchange",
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
                "cote_attendue_slippage": round(cote_place_att, 2),
                "cote_win_pmu": round(c_dir, 2),
                "cote_ref": round(float(c_ref), 2) if c_ref else None,
                "ratio_chute": round(ratio_chute, 2),
                "grosse_prise": grosse_prise,
                "minutes_avant_depart": round(mins, 0),
                "p_place_harville": round(p_place_pmu, 4),
                "proba_juste": round(p_est, 5),
                "cote_juste": bf_cote_val,
                "ev": round(ev_net, 4),
                "mise": mise,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "betfair_cote": bf_cote_val,
                "note": f"{raison} | T-{mins:.0f}m",
            }
            if bf_liq_val > 0:
                pari["betfair_matched"] = round(bf_liq_val, 0)
            paris.append(pari)

    return paris
