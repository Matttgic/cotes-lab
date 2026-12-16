"""Stratégie V2 : Props Joueurs NBA/NHL — NegBin recalibré (sur-dispersion relevée) et Kelly prudent."""
from __future__ import annotations

from datetime import datetime, timezone

from ..config import ECART_MIN_PROPS
from ..correspondance import cle_joueur, memes_matchs, ressemblance_equipe
from ..marge import esperance, mise_kelly
from ..modeles.props_dist import interpoler_prop
from ._index import choisir_meilleur_book

ID = "props_us_v2"

# Sur-dispersions recalibrées sur l'échantillon semaine 1 (évite le sur-optimisme d'EV sur sauts +2)
DISPERSION_V2: dict[str, float] = {
    "Points": 1.85,
    "Rebounds": 1.60,
    "Assists": 1.45,
    "ThreePoints": 1.30,
    "ShotsOnGoal": 1.15,
    "HockeyPoints": 1.10,
    "HockeyAssists": 1.10,
    "Goals": 1.05,
}

ECART_MIN_INTERP_V2 = 0.06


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

    out_par_equipe: dict[str, list[str]] = {}
    for inj in ((contexte.get("news") or {}).get("nba_injuries") or []):
        if str(inj.get("statut") or "").strip().lower() == "out":
            eq = str(inj.get("equipe") or "").strip()
            jr = str(inj.get("joueur") or "").strip()
            if eq and jr:
                out_par_equipe.setdefault(eq, []).append(jr)

    # Dédoublonnage inter-cycle strictement isolé sur props_us_v2
    actifs_props: list[tuple[str, str, str, dict]] = []
    for ex in (contexte.get("paris_existants") or []):
        if ex.get("strategie") != ID or ex.get("statut") != "en_cours":
            continue
        ex_marche = str(ex.get("marche") or "")
        if not ex_marche.startswith("JOUEUR:"):
            continue
        ex_stat = ex_marche.split(":", 1)[1]
        ex_cj = cle_joueur(ex.get("joueur"))
        ex_sport = str(ex.get("sport") or "")
        if ex_cj and ex_stat:
            actifs_props.append((ex_sport, ex_cj, ex_stat, ex))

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

    matchs_vus: dict[tuple[str, str, str], list[tuple[str, str, object]]] = {}
    groupes: dict[tuple[str, int, str, str, float, str], list[dict]] = {}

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
        dom = str(fr.get("domicile") or "")
        ext = str(fr.get("exterieur") or "")
        deb = fr.get("debut")

        deja_ouvert = False
        for ex_sp, ex_cj, ex_st, ex in actifs_props:
            if ex_sp == sport and ex_cj == cj and ex_st == stat:
                ok_ex, _ = memes_matchs(
                    dom, ext, deb,
                    ex.get("domicile", ""), ex.get("exterieur", ""), ex.get("debut"),
                    seuil=0.72, tolerance_heures=12.0,
                )
                if ok_ex:
                    deja_ouvert = True
                    break
        if deja_ouvert:
            continue

        cands = refs_par_cle.get((sport, cj, stat)) or []
        if not cands:
            continue

        disp_v2 = DISPERSION_V2.get(stat, 1.35)
        exact_probs: list[float] = []
        exact_srcs: list[str] = []
        interp_probs: list[float] = []
        interp_notes: list[str] = []
        max_saut = 0.0

        for r in cands:
            ok, _inv = memes_matchs(
                dom, ext, deb,
                r.get("domicile", ""), r.get("exterieur", ""), r.get("debut"),
                seuil=0.72, tolerance_heures=12.0,
            )
            if not ok:
                continue
            ligne_r = float(r["ligne"])
            saut = abs(ligne_r - ligne_fr)
            if saut < 0.05 and r.get("issue") == issue_fr:
                exact_probs.append(float(r["proba_juste"]))
                exact_srcs.append(str(r.get("source") or "ref"))
            elif saut <= 2.0 and r.get("issue") == "PLUS":
                res_i = interpoler_prop(ligne_r, float(r["proba_juste"]), ligne_fr, stat=stat, dispersion=disp_v2)
                if res_i:
                    p_plus, p_moins = res_i
                    interp_probs.append(p_plus if issue_fr == "PLUS" else p_moins)
                    interp_notes.append(f"{r.get('source')}@{ligne_r}")
                    max_saut = max(max_saut, saut)

        if exact_probs:
            p_juste = sum(exact_probs) / len(exact_probs)
            methode = f"V2 Exact ({','.join(sorted(set(exact_srcs)))})"
            est_interp = False
        elif interp_probs:
            p_brute = sum(interp_probs) / len(interp_probs)
            # Légère rétraction vers la proba implicite FR sur les sauts >= 1,5 (prévient le sur-optimisme NegBin)
            if max_saut >= 1.5:
                p_imp = 1.0 / cote_fr
                p_juste = 0.85 * p_brute + 0.15 * p_imp
            else:
                p_juste = p_brute
            methode = f"V2 NegBin d={disp_v2:.2f} ({','.join(interp_notes[:2])})"
            est_interp = True
        else:
            continue

        if not (0.08 <= p_juste <= 0.90):
            continue

        choc_nba = False
        if sport == "basket" and issue_fr == "PLUS" and out_par_equipe:
            choc_jrs: list[str] = []
            for eq_out, jrs in out_par_equipe.items():
                if ressemblance_equipe(eq_out, dom) >= 0.80 or ressemblance_equipe(eq_out, ext) >= 0.80:
                    for jr in jrs:
                        if cle_joueur(jr) != cj and jr not in choc_jrs:
                            choc_jrs.append(jr)
            if choc_jrs:
                choc_nba = True
                methode = f"{methode} [Choc NBA: {', '.join(choc_jrs[:2])} OUT]"

        liste_m = matchs_vus.setdefault((sport, cj, stat), [])
        match_idx = -1
        for i_m, (d0, e0, deb0) in enumerate(liste_m):
            if memes_matchs(dom, ext, deb, d0, e0, deb0, seuil=0.72, tolerance_heures=12.0)[0]:
                match_idx = i_m
                break
        if match_idx < 0:
            match_idx = len(liste_m)
            liste_m.append((dom, ext, deb))

        ev = esperance(cote_fr, p_juste)
        bk = str(fr.get("bookmaker") or "FR")
        groupes.setdefault((sport, match_idx, cj, stat, ligne_fr, issue_fr), []).append({
            "bookmaker": bk,
            "cote": cote_fr,
            "ev": ev,
            "p_juste": p_juste,
            "methode": methode,
            "est_interp": est_interp,
            "choc_nba": choc_nba,
            "fr": fr,
        })

    meilleurs_par_stat: dict[tuple[str, int, str, str], tuple[tuple[float, int], dict]] = {}
    for (sport, match_idx, cj, stat, ligne_fr, issue_fr), cands in groupes.items():
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        ev = float(best["ev"])
        est_interp = bool(best.get("est_interp"))
        seuil_ev = ECART_MIN_INTERP_V2 if est_interp else ECART_MIN_PROPS
        if not (seuil_ev <= ev <= 0.30):
            continue
        cote_fr = float(best["cote"])
        p_juste = float(best["p_juste"])
        if est_interp:
            mise = mise_kelly(cote_fr, p_juste, bankroll=bankroll, fraction=0.06, plafond_pct=0.015, min_mise=1.0)
        else:
            mise = mise_kelly(cote_fr, p_juste, bankroll=bankroll, fraction=0.10, plafond_pct=0.025, min_mise=1.0)
        if mise <= 0:
            continue

        fr = best["fr"]
        bk = best["bookmaker"]
        pid = f"{ID}|{sport}|{cj}|{stat}|{ligne_fr}|{issue_fr}"
        sel_txt = f"{fr.get('joueur')} · {stat} {issue_fr} {ligne_fr}"
        if best.get("choc_nba"):
            sel_txt += " [Choc NBA]"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": sport,
            "ligue": fr.get("ligue") or ("NBA" if sport == "basket" else "NHL"),
            "match_nom": f"{fr.get('domicile')} - {fr.get('exterieur')}",
            "domicile": fr.get("domicile"),
            "exterieur": fr.get("exterieur"),
            "debut": fr.get("debut"),
            "bookmaker": bk,
            "marche": f"JOUEUR:{stat}",
            "periode": "MATCH",
            "ligne": ligne_fr,
            "issue": issue_fr,
            "joueur": fr.get("joueur"),
            "selection": sel_txt,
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
        if fr.get("critere"):
            pari["critere"] = str(fr["critere"])
        if len(comp) >= 2:
            pari["comparaison_books"] = comp

        cle_stat = (sport, match_idx, cj, stat)
        score_cand = (ev, 0 if est_interp else 1)
        prev = meilleurs_par_stat.get(cle_stat)
        if prev is None or score_cand > prev[0]:
            meilleurs_par_stat[cle_stat] = (score_cand, pari)

    return [p for _sc, p in meilleurs_par_stat.values()]
