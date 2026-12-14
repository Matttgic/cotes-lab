"""Stratégie V2 : Live aux Pauses — Filtre EV >= 10 % (>= 14 % Foot Over), max 1 pari/match."""
from __future__ import annotations

from datetime import datetime, timezone

from ..correspondance import memes_matchs
from ..marge import esperance, mise_kelly
from ._index import choisir_meilleur_book, construire_cache_multi_books
from .live_pauses import _inverser_issue

ID = "live_pauses_v2"

ECART_MIN_V2 = 0.10
ECART_MIN_FOOT_TOTAL_PLUS_V2 = 0.14


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    cache = construire_cache_multi_books(contexte)
    fr_live = cache.get("live_pauses") or []
    pin_live = (contexte.get("pinnacle") or {}).get("live") or []
    if not fr_live or not pin_live:
        return []

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # Inter-cycle : 1 seul pari live_pauses_v2 actif par match Pinnacle
    matchs_actifs: set[str] = set()
    for ex in (contexte.get("paris_existants") or []):
        if ex.get("strategie") != ID or ex.get("statut") != "en_cours":
            continue
        ex_id = str(ex.get("id") or "")
        parts = ex_id.split("|")
        if len(parts) >= 3 and parts[0] == ID:
            matchs_actifs.add(f"{parts[1]}|{parts[2]}" if parts[1] == "pinnacle" else parts[1])

    pin_par_match: dict[str, dict] = {}
    for l in pin_live:
        if not l.get("proba_juste"):
            continue
        mid = str(l.get("match_id") or "")
        if not mid:
            continue
        m = pin_par_match.setdefault(mid, {
            "match_id": mid,
            "sport": l.get("sport"),
            "ligue": l.get("ligue") or "",
            "domicile": l.get("domicile"),
            "exterieur": l.get("exterieur"),
            "debut": l.get("debut"),
            "lignes": [],
        })
        m["lignes"].append(l)

    groupes: dict[tuple, list[dict]] = {}
    for l_fr in fr_live:
        cote = float(l_fr.get("cote") or 0.0)
        if not (1.20 <= cote <= 7.0):
            continue
        sport = str(l_fr.get("sport") or "")
        marche = str(l_fr.get("marche") or "")
        if marche not in ("RESULTAT_1N2", "VAINQUEUR", "HANDICAP", "TOTAL", "BOTH_TEAMS_TO_SCORE"):
            continue

        pin_m = None
        est_inv = False
        for cand in pin_par_match.values():
            if cand["sport"] != sport:
                continue
            ok, inv = memes_matchs(
                l_fr["domicile"], l_fr["exterieur"], l_fr.get("debut"),
                cand["domicile"], cand["exterieur"], cand.get("debut"),
                seuil=0.75, tolerance_heures=2.0,
                ligue_a=l_fr.get("ligue") or "",
                ligue_b=cand.get("ligue") or "",
            )
            if ok:
                pin_m, est_inv = cand, inv
                break
        if not pin_m:
            continue

        pin_mid = pin_m["match_id"]
        if pin_mid in matchs_actifs:
            continue

        periode = str(l_fr.get("periode") or "MATCH")
        iss_cible, lg_cible = (
            _inverser_issue(marche, l_fr["issue"], l_fr.get("ligne"))
            if est_inv else (l_fr["issue"], l_fr.get("ligne"))
        )

        p_juste = None
        for lp in pin_m["lignes"]:
            if lp.get("marche") != marche or lp.get("periode") != periode:
                continue
            if lp.get("issue") != iss_cible:
                continue
            lg_p = lp.get("ligne")
            if (lg_cible is None and lg_p is None) or (
                isinstance(lg_cible, (int, float)) and isinstance(lg_p, (int, float)) and abs(lg_cible - lg_p) < 1e-6
            ):
                p_juste = float(lp["proba_juste"])
                break
        if p_juste is None or not (0.12 <= p_juste <= 0.88):
            continue

        ev = esperance(cote, p_juste)
        pause_tag = str(l_fr.get("pause_statut") or "Pause")
        cle = (pin_mid, pause_tag, marche, periode, lg_cible, iss_cible)
        groupes.setdefault(cle, []).append({
            "bookmaker": str(l_fr.get("bookmaker") or "PMU Live"),
            "cote": cote,
            "ev": ev,
            "p_juste": p_juste,
            "l_fr": l_fr,
            "pin_m": pin_m,
            "pause_tag": pause_tag,
        })

    # Sélectionne au maximum 1 seul pari (meilleure EV) par match Pinnacle
    meilleur_par_match: dict[str, tuple[float, dict]] = {}
    for (pin_mid, pause_tag, marche, periode, lg_cible, iss_cible), cands in groupes.items():
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        l_fr = best["l_fr"]
        sport = str(l_fr.get("sport") or "")
        ev = float(best["ev"])
        seuil = (
            ECART_MIN_FOOT_TOTAL_PLUS_V2
            if (sport == "football" and marche == "TOTAL" and str(l_fr.get("issue")) == "PLUS")
            else ECART_MIN_V2
        )
        if not (seuil <= ev <= 0.30):
            continue

        cote = float(best["cote"])
        p_juste = float(best["p_juste"])
        mise = mise_kelly(cote, p_juste, bankroll=bankroll, fraction=0.10, plafond_pct=0.02)
        if mise <= 0:
            continue

        pin_m = best["pin_m"]
        pid = f"{ID}|{pin_mid}|{pause_tag}|{marche}|{lg_cible}|{iss_cible}"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": sport,
            "ligue": l_fr.get("ligue") or "",
            "match_nom": f"{l_fr['domicile']} - {l_fr['exterieur']}",
            "domicile": l_fr["domicile"],
            "exterieur": l_fr["exterieur"],
            "debut": l_fr.get("debut") or pin_m.get("debut"),
            "bookmaker": best["bookmaker"],
            "marche": marche,
            "periode": periode,
            "ligne": l_fr.get("ligne"),
            "issue": l_fr["issue"],
            "selection": f"[PAUSE: {pause_tag}] {marche} {l_fr['issue']} ({l_fr.get('ligne') or ''})".strip(),
            "cote": cote,
            "proba_juste": round(p_juste, 5),
            "cote_juste": round(1.0 / p_juste, 3),
            "ev": round(ev, 4),
            "mise": mise,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": maintenant_iso,
            "note": f"V2 (EV>={int(seuil*100)}%, 1/match) | Pause={pause_tag} | Score={l_fr.get('score_live', '?')} | vs Pinnacle Live",
        }
        if len(comp) >= 2:
            pari["comparaison_books"] = comp

        prev = meilleur_par_match.get(pin_mid)
        if prev is None or ev > prev[0]:
            meilleur_par_match[pin_mid] = (ev, pari)

    return [p for _ev, p in meilleur_par_match.values()]
