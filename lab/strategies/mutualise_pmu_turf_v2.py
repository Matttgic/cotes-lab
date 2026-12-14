"""Stratégie V2 : PMU Hippique Simple Gagnant — 100 % Betfair Exchange avec décote slippage -22 %."""
from __future__ import annotations

from datetime import datetime, timezone

from ..marge import mise_kelly, proba_justes
from ..modeles.harville import probas_place_harville
from .mutualise_pmu_turf import _trouver_correspondance_betfair

ID = "mutualise_pmu_turf_v2"

# Compression empirique mesurée sur la semaine 1 (rapport définitif PMU / cote relevée = 0,782)
FACTEUR_SLIPPAGE_SG = 0.78
COTE_MIN_SG_V2 = 2.60
COTE_MAX_SG_V2 = 12.0
EV_MIN_APRES_SLIPPAGE = 0.08
DELAI_MAX_MIN_STANDARD = 10.0
DELAI_MAX_MIN_HAUTE_LIQ = 18.0


def cote_attendue_apres_slippage(cote_snap: float, facteur: float = FACTEUR_SLIPPAGE_SG) -> float:
    """Projette le rapport final PMU attendu en tenant compte de la compression pari-mutuel."""
    return 1.0 + facteur * max(0.0, float(cote_snap) - 1.0)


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
        if mins > DELAI_MAX_MIN_HAUTE_LIQ or mins < -2.0:
            continue

        cotes_dir = [float(pt["cote_direct"]) for pt in partants]
        p_win_list = proba_justes(cotes_dir, complet=True)
        if not p_win_list:
            continue
        places = 3 if n >= 8 else 2
        p_place_list = probas_place_harville(p_win_list, places=places, gamma=0.85)

        bf_match = _trouver_correspondance_betfair(c, betfair_turf, market_type="WIN", liq_min=250.0)
        if not bf_match:
            continue
        bf_probs, bf_liq = bf_match

        for pt, p_place in zip(partants, p_place_list):
            c_dir = float(pt["cote_direct"])
            if not (COTE_MIN_SG_V2 <= c_dir <= COTE_MAX_SG_V2):
                continue

            pt_num = int(pt.get("num") or 0)
            p_bf = bf_probs.get(pt_num)
            if p_bf is None or p_bf <= 0.02:
                continue

            c_att = cote_attendue_apres_slippage(c_dir)
            ev_net = c_att * p_bf - 1.0
            if mins > DELAI_MAX_MIN_STANDARD:
                if bf_liq < 5000.0 or ev_net < 0.15:
                    continue
            if ev_net < EV_MIN_APRES_SLIPPAGE:
                continue

            mise = mise_kelly(c_att, p_bf, bankroll=bankroll, fraction=0.08, plafond_pct=0.015, min_mise=1.0)
            if mise <= 0:
                continue

            c_ref = pt.get("cote_ref")
            grosse_prise = bool(pt.get("grosse_prise"))
            ratio_chute = (float(c_ref) / c_dir) if (c_ref and c_dir > 0) else 1.0
            bf_cote_val = round(1.0 / p_bf, 2)
            liq_txt = f" (liq {int(bf_liq):,} €)".replace(",", " ") if bf_liq > 0 else ""

            pid = f"{ID}|{c['date_pmu']}|R{c['reunion']}C{c['course']}|{pt['num']}|SG"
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
                "cote_attendue_slippage": round(c_att, 2),
                "cote_ref": round(float(c_ref), 2) if c_ref else None,
                "ratio_chute": round(ratio_chute, 2),
                "grosse_prise": grosse_prise,
                "minutes_avant_depart": round(mins, 0),
                "p_place_harville": round(p_place, 4),
                "proba_juste": round(p_bf, 5),
                "cote_juste": bf_cote_val,
                "ev": round(ev_net, 4),
                "mise": mise,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "betfair_cote": bf_cote_val,
                "note": (
                    f"V2 Betfair {bf_cote_val:.2f}{liq_txt} vs PMU {c_dir:.2f} "
                    f"(attendue {c_att:.2f} après -22% slippage) | T-{mins:.0f}m"
                ),
            }
            if bf_liq > 0:
                pari["betfair_matched"] = round(bf_liq, 0)
            paris.append(pari)

    return paris
