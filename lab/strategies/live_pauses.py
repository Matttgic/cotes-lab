"""Stratégie 7 : Live « Zero-Latency » ciblé strictement pendant les pauses de jeu (PMU, OlyBet, Vbet)."""
from __future__ import annotations

from datetime import datetime, timezone

from ..config import ECART_MIN_LIVE_PAUSE
from ..correspondance import memes_matchs
from ..marge import esperance, mise_kelly
from ._index import choisir_meilleur_book, construire_cache_multi_books

ID = "live_pauses"


def _inverser_issue(marche: str, issue: str, ligne):
    if marche in ("RESULTAT_1N2", "VAINQUEUR", "HANDICAP"):
        iss = {"DOM": "EXT", "EXT": "DOM"}.get(issue, issue)
        lg = -ligne if (marche == "HANDICAP" and isinstance(ligne, (int, float))) else ligne
        return iss, lg
    return issue, ligne


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    cache = construire_cache_multi_books(contexte)
    fr_live = cache.get("live_pauses") or []
    pin_live = (contexte.get("pinnacle") or {}).get("live") or []
    if not fr_live or not pin_live:
        return []

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # Regroupe Pinnacle Live par match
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
            "domicile": l.get("domicile"),
            "exterieur": l.get("exterieur"),
            "debut": l.get("debut"),
            "lignes": [],
        })
        m["lignes"].append(l)

    groupes: dict[tuple, list[dict]] = {}
    for l_fr in fr_live:
        cote = float(l_fr.get("cote") or 0.0)
        if not (1.15 <= cote <= 8.0):
            continue
        sport = str(l_fr.get("sport") or "")
        marche = str(l_fr.get("marche") or "")
        if marche not in ("RESULTAT_1N2", "VAINQUEUR", "HANDICAP", "TOTAL", "BOTH_TEAMS_TO_SCORE"):
            continue

        # Trouve le match Pinnacle Live correspondant
        pin_m = None
        est_inv = False
        for cand in pin_par_match.values():
            if cand["sport"] != sport:
                continue
            ok, inv = memes_matchs(
                l_fr["domicile"], l_fr["exterieur"], l_fr.get("debut"),
                cand["domicile"], cand["exterieur"], cand.get("debut"),
                seuil=0.72, tolerance_heures=6.0,
            )
            if ok:
                pin_m, est_inv = cand, inv
                break
        if not pin_m:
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
        if p_juste is None or not (0.10 <= p_juste <= 0.90):
            continue

        ev = esperance(cote, p_juste)
        pause_tag = str(l_fr.get("pause_statut") or "Pause")
        pin_mid = pin_m["match_id"]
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

    paris: list[dict] = []
    for (pin_mid, pause_tag, marche, periode, lg_cible, iss_cible), cands in groupes.items():
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        ev = float(best["ev"])
        if not (ECART_MIN_LIVE_PAUSE <= ev <= 0.30):
            continue
        cote = float(best["cote"])
        p_juste = float(best["p_juste"])
        mise = mise_kelly(cote, p_juste, bankroll=bankroll)
        if mise <= 0:
            continue

        l_fr = best["l_fr"]
        pin_m = best["pin_m"]
        pid = f"{ID}|{pin_mid}|{pause_tag}|{marche}|{lg_cible}|{iss_cible}"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": str(l_fr.get("sport") or ""),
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
            "note": f"Pause={pause_tag} | Score={l_fr.get('score_live', '?')} | vs Pinnacle Live",
        }
        if len(comp) >= 2:
            pari["comparaison_books"] = comp
        paris.append(pari)

    return paris
