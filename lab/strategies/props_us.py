"""Stratégie 4 : Props Joueurs NBA/NHL par consensus US (FD+DK+Pinnacle) & interpolation."""
from __future__ import annotations

from datetime import datetime, timezone

from ..config import ECART_MIN_PROPS
from ..correspondance import cle_joueur, memes_matchs
from ..marge import esperance, mise_kelly
from ..modeles.props_dist import interpoler_prop
from ._index import choisir_meilleur_book

ID = "props_us"


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    fd_dk = contexte.get("fanduel_dk") or {}
    pin_props = (contexte.get("pinnacle") or {}).get("props") or []
    us_refs = list(fd_dk.get("us_refs") or []) + list(pin_props)

    kambi_props = [l for l in ((contexte.get("kambi_pmu") or {}).get("props") or []) if l.get("marche") != "JOUEUR:But"]
    cv_fr = fd_dk.get("fr_cotes_value") or []
    fr_props = list(kambi_props) + list(cv_fr)

    if not us_refs or not fr_props:
        return []

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # Regroupe les cotes de référence US/Pinnacle par (sport, cle_joueur, stat)
    refs_par_cle: dict[tuple[str, str, str], list[dict]] = {}
    for r in us_refs:
        if not r.get("proba_juste") or r.get("ligne") is None:
            continue
        cj = r.get("cle_joueur") or cle_joueur(r.get("joueur"))
        marche = str(r.get("marche") or "")
        if not cj or not marche.startswith("JOUEUR:"):
            continue
        stat = marche.split(":", 1)[1]
        refs_par_cle.setdefault((str(r.get("sport")), cj, stat), []).append(r)

    groupes: dict[tuple[str, str, str, float, str], list[dict]] = {}
    for fr in fr_props:
        marche = str(fr.get("marche") or "")
        if not marche.startswith("JOUEUR:"):
            continue
        stat = marche.split(":", 1)[1]
        sport = str(fr.get("sport") or "")
        cj = fr.get("cle_joueur") or cle_joueur(fr.get("joueur"))
        ligne_fr = fr.get("ligne")
        cote_fr = float(fr.get("cote") or 0.0)
        issue_fr = str(fr.get("issue") or "")
        if not cj or ligne_fr is None or not (1.20 <= cote_fr <= 8.0) or issue_fr not in ("PLUS", "MOINS"):
            continue
        ligne_fr = float(ligne_fr)

        cands = refs_par_cle.get((sport, cj, stat)) or []
        if not cands:
            continue

        exact_probs: list[float] = []
        exact_srcs: list[str] = []
        interp_probs: list[float] = []
        interp_notes: list[str] = []

        for r in cands:
            ok, _inv = memes_matchs(
                fr.get("domicile", ""), fr.get("exterieur", ""), fr.get("debut"),
                r.get("domicile", ""), r.get("exterieur", ""), r.get("debut"),
                seuil=0.72, tolerance_heures=12.0,
            )
            if not ok:
                continue
            ligne_r = float(r["ligne"])
            if abs(ligne_r - ligne_fr) < 0.05 and r.get("issue") == issue_fr:
                exact_probs.append(float(r["proba_juste"]))
                exact_srcs.append(str(r.get("source") or "ref"))
            elif abs(ligne_r - ligne_fr) <= 4.0 and r.get("issue") == "PLUS":
                res_i = interpoler_prop(ligne_r, float(r["proba_juste"]), ligne_fr, stat=stat)
                if res_i:
                    p_plus, p_moins = res_i
                    interp_probs.append(p_plus if issue_fr == "PLUS" else p_moins)
                    interp_notes.append(f"{r.get('source')}@{ligne_r}")

        if exact_probs:
            p_juste = sum(exact_probs) / len(exact_probs)
            methode = f"Exact consensus ({','.join(sorted(set(exact_srcs)))})"
        elif interp_probs:
            p_juste = sum(interp_probs) / len(interp_probs)
            methode = f"Interpolé NegBin ({','.join(interp_notes[:2])})"
        else:
            continue

        if not (0.08 <= p_juste <= 0.90):
            continue
        ev = esperance(cote_fr, p_juste)
        bk = str(fr.get("bookmaker") or "FR")
        groupes.setdefault((sport, cj, stat, ligne_fr, issue_fr), []).append({
            "bookmaker": bk,
            "cote": cote_fr,
            "ev": ev,
            "p_juste": p_juste,
            "methode": methode,
            "fr": fr,
        })

    paris: list[dict] = []
    for (sport, cj, stat, ligne_fr, issue_fr), cands in groupes.items():
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        ev = float(best["ev"])
        if not (ECART_MIN_PROPS <= ev <= 0.30):
            continue
        cote_fr = float(best["cote"])
        p_juste = float(best["p_juste"])
        mise = mise_kelly(cote_fr, p_juste, bankroll=bankroll)
        if mise <= 0:
            continue

        fr = best["fr"]
        bk = best["bookmaker"]
        pid = f"{ID}|{sport}|{cj}|{stat}|{ligne_fr}|{issue_fr}"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": sport,
            "ligue": fr.get("ligue") or "",
            "match_nom": f"{fr.get('domicile')} - {fr.get('exterieur')}",
            "domicile": fr.get("domicile"),
            "exterieur": fr.get("exterieur"),
            "debut": fr.get("debut"),
            "bookmaker": bk,
            "marche": str(fr.get("marche")),
            "periode": "MATCH",
            "ligne": ligne_fr,
            "issue": issue_fr,
            "joueur": fr.get("joueur"),
            "selection": f"{fr.get('joueur')} · {stat} {issue_fr} {ligne_fr}",
            "cote": cote_fr,
            "proba_juste": round(p_juste, 5),
            "cote_juste": round(1.0 / p_juste, 3),
            "ev": round(ev, 4),
            "mise": mise,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": maintenant_iso,
            "note": best["methode"],
        }
        if len(comp) >= 2:
            pari["comparaison_books"] = comp
        paris.append(pari)

    return paris
