"""Indexation et cache partagé Multi-Bookmakers FR <-> Pinnacle (appariement + calibrations DC/Markov)."""
from __future__ import annotations

from typing import Any

from ..correspondance import instant_utc, memes_matchs
from ..modeles.dixon_coles import calibrer_dixon_coles, probas_derivees
from ..modeles.markov_tennis import calibrer_markov_tennis

SOURCES_PREMATCH_FR: tuple[tuple[str, str, str], ...] = (
    ("kambi_pmu", "prematch", "PMU"),
    ("winamax", "lignes", "Winamax"),
    ("betclic", "lignes", "Betclic"),
    ("olybet", "lignes", "OlyBet"),
    ("vbet", "lignes", "Vbet"),
)

_SGP_LABELS = {
    "PMU": "PMU BetBuilder",
    "Winamax": "Winamax MyMatch",
    "Betclic": "Betclic MyCombi",
    "OlyBet": "OlyBet",
    "Vbet": "Vbet",
}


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
                "bookmaker": l.get("bookmaker"),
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


_MOTIFS_TENNIS_NON_STANDARD = (
    "next gen",
    "fast4",
    "fast 4",
    "uts",
    "utr",
    "exhibition",
    "laver cup",
    "tie break tens",
    "short set",
)


def est_tennis_format_non_standard(ligue: str | None) -> bool:
    """Détecte les tournois tennis hors format classique 6 jeux (Next Gen Fast4, Exhibition, UTR...)."""
    txt = str(ligue or "").lower()
    return any(m in txt for m in _MOTIFS_TENNIS_NON_STANDARD)


def fit_tennis_pinnacle(pin_match: dict) -> dict | None:
    if est_tennis_format_non_standard(pin_match.get("ligue")):
        return None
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
    # Un total de jeux < 17.5 sur un match complet trahit souvent un format court (Fast4 / sets à 4 jeux)
    if meilleur_tot[0] < 17.5:
        return None
    return calibrer_markov_tennis(p_a, meilleur_tot[0], meilleur_tot[1], best_of=3)


def _match_pin_pour_fr(fr_m: dict, pin_par_sport: dict[str, list[dict]]) -> tuple[dict, bool] | None:
    sport = str(fr_m.get("sport") or "")
    da = fr_m.get("debut_dt") or instant_utc(fr_m.get("debut"))
    ligue_fr = fr_m.get("ligue") or ""
    meilleur: tuple[float, dict, bool] | None = None
    for cand in pin_par_sport.get(sport, ()):
        db = cand.get("debut_dt") or instant_utc(cand.get("debut"))
        ecart_s = abs((da - db).total_seconds()) if (da is not None and db is not None) else 0.0
        if da is not None and db is not None and ecart_s > 5400.0:
            continue
        ok, inv = memes_matchs(
            fr_m["domicile"], fr_m["exterieur"], da or fr_m.get("debut"),
            cand["domicile"], cand["exterieur"], db or cand.get("debut"),
            tolerance_heures=1.5,
            ligue_a=ligue_fr,
            ligue_b=cand.get("ligue") or "",
        )
        if ok:
            if meilleur is None or ecart_s < meilleur[0]:
                meilleur = (ecart_s, cand, inv)
                if ecart_s <= 60.0:
                    break
    if meilleur is None:
        return None
    return meilleur[1], meilleur[2]


def construire_cache_pmu_pin(contexte: dict) -> dict:
    """Construit une seule fois par cycle le mapping PMU <-> Pinnacle + fits DC/Markov."""
    cache = contexte.get("cache_pmu_pin")
    if isinstance(cache, dict):
        return cache

    pin_matchs = grouper_par_match((contexte.get("pinnacle") or {}).get("prematch") or [], exiger_proba=True)
    pmu_matchs = grouper_par_match((contexte.get("kambi_pmu") or {}).get("prematch") or [], exiger_proba=False)

    pin_par_sport: dict[str, list[dict]] = {}
    for pm in pin_matchs.values():
        pin_par_sport.setdefault(str(pm.get("sport") or ""), []).append(pm)

    paires: dict[str, tuple[dict, dict, bool]] = {}
    fits_foot: dict[str, dict | None] = {}
    fits_tennis: dict[str, dict | None] = {}

    for pmu_mid, pmu_m in pmu_matchs.items():
        m_pin = _match_pin_pour_fr(pmu_m, pin_par_sport)
        if not m_pin:
            continue
        cand, inv = m_pin
        paires[pmu_mid] = (pmu_m, cand, inv)
        pin_mid = cand["match_id"]
        sport = str(pmu_m.get("sport") or "")
        if sport == "football" and pin_mid not in fits_foot:
            fits_foot[pin_mid] = fit_foot_pinnacle(cand)
        elif sport == "tennis" and pin_mid not in fits_tennis:
            fits_tennis[pin_mid] = fit_tennis_pinnacle(cand)

    res = {
        "pin_matchs": pin_matchs,
        "pmu_matchs": pmu_matchs,
        "paires": paires,
        "fits_foot": fits_foot,
        "fits_tennis": fits_tennis,
    }
    contexte["cache_pmu_pin"] = res
    return res


def construire_cache_multi_books(contexte: dict) -> dict:
    """Indexe tous les bookmakers FR (PMU, Winamax, Betclic, OlyBet, Vbet) face à Pinnacle."""
    cache = contexte.get("cache_multi_books")
    if isinstance(cache, dict):
        return cache

    pin_matchs = grouper_par_match((contexte.get("pinnacle") or {}).get("prematch") or [], exiger_proba=True)
    pin_par_sport: dict[str, list[dict]] = {}
    for pm in pin_matchs.values():
        pin_par_sport.setdefault(str(pm.get("sport") or ""), []).append(pm)

    fr_matchs: dict[tuple[str, str], dict] = {}
    for src_key, list_key, default_bk in SOURCES_PREMATCH_FR:
        lignes_src = (contexte.get(src_key) or {}).get(list_key) or []
        for l in lignes_src:
            mid = str(l.get("match_id") or "")
            if not mid:
                continue
            cle = (default_bk, mid)
            m = fr_matchs.get(cle)
            if m is None:
                m = {
                    "match_id": mid,
                    "sport": l.get("sport"),
                    "ligue": l.get("ligue"),
                    "domicile": l.get("domicile"),
                    "exterieur": l.get("exterieur"),
                    "debut": l.get("debut"),
                    "debut_dt": instant_utc(l.get("debut")),
                    "bookmaker": default_bk,
                    "lignes": [],
                }
                fr_matchs[cle] = m
            ligne_tag = l if l.get("bookmaker") else {**l, "bookmaker": default_bk}
            if ligne_tag.get("_bk_root") != default_bk:
                ligne_tag = {**ligne_tag, "_bk_root": default_bk}
            m["lignes"].append(ligne_tag)

    # Réutilise les fits déjà calculés dans cache_pmu_pin si présents
    ancien = contexte.get("cache_pmu_pin") or {}
    fits_foot: dict[str, dict | None] = dict(ancien.get("fits_foot") or {})
    fits_tennis: dict[str, dict | None] = dict(ancien.get("fits_tennis") or {})

    paires: dict[tuple[str, str], tuple[dict, dict, bool]] = {}
    par_pin: dict[str, list[tuple[dict, dict, bool]]] = {}

    for cle, fr_m in fr_matchs.items():
        m_pin = _match_pin_pour_fr(fr_m, pin_par_sport)
        if not m_pin:
            continue
        cand, inv = m_pin
        paire = (fr_m, cand, inv)
        paires[cle] = paire
        pin_mid = cand["match_id"]
        par_pin.setdefault(pin_mid, []).append(paire)
        sport = str(fr_m.get("sport") or "")
        if sport == "football" and pin_mid not in fits_foot:
            fits_foot[pin_mid] = fit_foot_pinnacle(cand)
        elif sport == "tennis" and pin_mid not in fits_tennis:
            fits_tennis[pin_mid] = fit_tennis_pinnacle(cand)

    # Pool SGP (PMU BetBuilder, Winamax MyMatch, Betclic MyCombi, OlyBet, Vbet)
    sgps_all: list[dict] = []
    for src_key, _, default_bk in SOURCES_PREMATCH_FR:
        for s in (contexte.get(src_key) or {}).get("sgps") or []:
            row = dict(s)
            row.setdefault("bookmaker", _SGP_LABELS.get(default_bk, default_bk))
            if default_bk == "Betclic" and row.get("bookmaker") == "Betclic":
                row["bookmaker"] = "Betclic MyCombi"
            elif default_bk == "Winamax" and row.get("bookmaker") == "Winamax":
                row["bookmaker"] = "Winamax MyMatch"
            elif default_bk == "PMU" and row.get("bookmaker") == "PMU":
                row["bookmaker"] = "PMU BetBuilder"
            row["_bk_root"] = default_bk
            sgps_all.append(row)

    # Pool Props (PMU Kambi + Winamax Super Sub)
    props_all: list[dict] = []
    for src_key, default_bk in (("kambi_pmu", "PMU"), ("winamax", "Winamax")):
        for p in (contexte.get(src_key) or {}).get("props") or []:
            row = dict(p)
            row.setdefault("bookmaker", default_bk)
            row["_bk_root"] = default_bk
            props_all.append(row)

    # Pool Live aux Pauses (PMU + OlyBet + Vbet)
    live_pauses_all: list[dict] = []
    for src_key, default_bk in (("kambi_pmu", "PMU Live"), ("olybet", "OlyBet Live"), ("vbet", "Vbet Live")):
        for lp in (contexte.get(src_key) or {}).get("live_pauses") or []:
            row = dict(lp)
            row.setdefault("bookmaker", default_bk)
            row["_bk_root"] = default_bk
            live_pauses_all.append(row)

    res = {
        "pin_matchs": pin_matchs,
        "fr_matchs": fr_matchs,
        "paires": paires,
        "par_pin": par_pin,
        "fits_foot": fits_foot,
        "fits_tennis": fits_tennis,
        "sgps": sgps_all,
        "props": props_all,
        "live_pauses": live_pauses_all,
    }
    contexte["cache_multi_books"] = res
    return res


def construire_comparaison(offres: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dédoublonne par bookmaker (meilleure cote) et trie du meilleur au moins bon."""
    par_bk: dict[str, dict[str, Any]] = {}
    for o in offres:
        bk = str(o.get("bookmaker") or "FR")
        cote = float(o.get("cote") or 0.0)
        ev = float(o.get("ev") or 0.0)
        cur = par_bk.get(bk)
        if cur is None or (cote, ev) > (cur["cote"], cur["ev"]):
            par_bk[bk] = {"bookmaker": bk, "cote": round(cote, 3), "ev": round(ev, 4)}
    return sorted(par_bk.values(), key=lambda x: (-x["cote"], -x["ev"], x["bookmaker"]))


def choisir_meilleur_book(offres: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Retourne ``(meilleure_offre, comparaison_books)`` depuis une liste de candidates."""
    if not offres:
        return None, []
    meilleur = max(offres, key=lambda x: (float(x.get("cote") or 0.0), float(x.get("ev") or 0.0)))
    comp = construire_comparaison(offres)
    return meilleur, comp
