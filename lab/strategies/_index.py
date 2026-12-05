"""Indexation et cache partagé PMU <-> Pinnacle (appariement + calibrations DC/Markov)."""
from __future__ import annotations

from ..correspondance import instant_utc, memes_matchs
from ..modeles.dixon_coles import calibrer_dixon_coles, probas_derivees
from ..modeles.markov_tennis import calibrer_markov_tennis


def grouper_par_match(lignes: list[dict], exiger_proba: bool = False) -> dict[str, dict]:
    par_match: dict[str, dict] = {}
    for l in lignes:
        if exiger_proba and not l.get("proba_juste"):
            continue
        mid = str(l.get("match_id") or "")
        if not mid:
            continue
        m = par_match.get(mid)
        if m is None:
            m = {
                "match_id": mid,
                "sport": l.get("sport"),
                "ligue": l.get("ligue"),
                "domicile": l.get("domicile"),
                "exterieur": l.get("exterieur"),
                "debut": l.get("debut"),
                "debut_dt": instant_utc(l.get("debut")),
                "lignes": [],
            }
            par_match[mid] = m
        m["lignes"].append(l)
    return par_match


def fit_foot_pinnacle(pin_match: dict) -> dict | None:
    lignes = pin_match["lignes"]
    p_1n2 = {}
    totaux_map: dict[float, float] = {}
    p_btts = None
    for l in lignes:
        if l.get("periode") != "MATCH":
            continue
        m = l.get("marche")
        if m == "RESULTAT_1N2":
            p_1n2[l["issue"]] = float(l["proba_juste"])
        elif m == "TOTAL" and l.get("issue") == "PLUS" and isinstance(l.get("ligne"), (int, float)):
            totaux_map[float(l["ligne"])] = float(l["proba_juste"])
        elif m == "BOTH_TEAMS_TO_SCORE" and l.get("issue") == "YES":
            p_btts = float(l["proba_juste"])
    if set(p_1n2) != {"DOM", "NUL", "EXT"} or not totaux_map:
        return None
    totaux = sorted(totaux_map.items(), key=lambda x: abs(x[0] - 2.5))[:3]
    fit = calibrer_dixon_coles(p_1n2["DOM"], p_1n2["NUL"], p_1n2["EXT"], totaux, p_btts=p_btts)
    if not fit:
        return None
    fit["der"] = probas_derivees(fit["lam_h"], fit["lam_a"], fit["rho"])
    return fit


def fit_tennis_pinnacle(pin_match: dict) -> dict | None:
    lignes = pin_match["lignes"]
    p_a = None
    meilleur_tot = None
    for l in lignes:
        if l.get("periode") != "MATCH":
            continue
        if l.get("marche") == "VAINQUEUR" and l.get("issue") == "DOM":
            p_a = float(l["proba_juste"])
        elif l.get("marche") == "JEUX_TOTAL" and l.get("issue") == "PLUS" and isinstance(l.get("ligne"), (int, float)):
            p_o = float(l["proba_juste"])
            if meilleur_tot is None or abs(p_o - 0.5) < abs(meilleur_tot[1] - 0.5):
                meilleur_tot = (float(l["ligne"]), p_o)
    if p_a is None or meilleur_tot is None:
        return None
    return calibrer_markov_tennis(p_a, meilleur_tot[0], meilleur_tot[1], best_of=3)


def construire_cache_pmu_pin(contexte: dict) -> dict:
    """Construit une seule fois par cycle le mapping PMU <-> Pinnacle + fits DC/Markov."""
    cache = contexte.get("cache_pmu_pin")
    if isinstance(cache, dict):
        return cache

    pin_matchs = grouper_par_match((contexte.get("pinnacle") or {}).get("prematch") or [], exiger_proba=True)
    pmu_matchs = grouper_par_match((contexte.get("kambi_pmu") or {}).get("prematch") or [], exiger_proba=False)

    # Indexe les matchs Pinnacle par sport pour filtrage rapide par fenêtre horaire
    pin_par_sport: dict[str, list[dict]] = {}
    for pm in pin_matchs.values():
        pin_par_sport.setdefault(str(pm.get("sport") or ""), []).append(pm)

    paires: dict[str, tuple[dict, dict, bool]] = {}
    fits_foot: dict[str, dict | None] = {}
    fits_tennis: dict[str, dict | None] = {}

    for pmu_mid, pmu_m in pmu_matchs.items():
        sport = str(pmu_m.get("sport") or "")
        da = pmu_m.get("debut_dt")
        for cand in pin_par_sport.get(sport, ()):
            db = cand.get("debut_dt")
            if da is not None and db is not None and abs((da - db).total_seconds()) > 14400.0:
                continue
            ok, inv = memes_matchs(
                pmu_m["domicile"], pmu_m["exterieur"], da or pmu_m.get("debut"),
                cand["domicile"], cand["exterieur"], db or cand.get("debut"),
            )
            if ok:
                paires[pmu_mid] = (pmu_m, cand, inv)
                pin_mid = cand["match_id"]
                if sport == "football" and pin_mid not in fits_foot:
                    fits_foot[pin_mid] = fit_foot_pinnacle(cand)
                elif sport == "tennis" and pin_mid not in fits_tennis:
                    fits_tennis[pin_mid] = fit_tennis_pinnacle(cand)
                break

    res = {
        "pin_matchs": pin_matchs,
        "pmu_matchs": pmu_matchs,
        "paires": paires,
        "fits_foot": fits_foot,
        "fits_tennis": fits_tennis,
    }
    contexte["cache_pmu_pin"] = res
    return res
