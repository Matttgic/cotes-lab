"""Stratégie 8 : News Shocks en amont (NBA Injuries -> Usage Boost, NHL Goalies confirmés)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from ..correspondance import cle_joueur, memes_matchs, ressemblance_equipe
from ..marge import esperance, mise_kelly
from ..stockage import ecrire_json, lire_json
from ._index import choisir_meilleur_book, construire_cache_multi_books

ID = "news_shocks"


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    news = contexte.get("news") or {}
    nba_injuries = news.get("nba_injuries") or []
    nhl_goalies = news.get("nhl_goalies") or []

    donnees_dir = contexte.get("donnees_dir")
    chemin_etat = Path(donnees_dir) / "news_etat.json" if donnees_dir else None
    etat_prev = lire_json(chemin_etat, {"nba": {}, "nhl": {}}) if chemin_etat else {"nba": {}, "nhl": {}}

    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    paris: list[dict] = []

    # 1. Transitions NBA Injuries -> Usage Rate boost sur coéquipiers (multi-books FR)
    nba_actuel: dict[str, str] = {}
    equipes_avec_out_frais: dict[str, list[str]] = {}
    equipes_out_tous: dict[str, list[str]] = {}

    for inj in nba_injuries:
        eq = str(inj.get("equipe") or "")
        jr = str(inj.get("joueur") or "")
        st = str(inj.get("statut") or "")
        cle = f"{eq}|{jr}"
        nba_actuel[cle] = st
        prev_st = (etat_prev.get("nba") or {}).get(cle)
        if st.lower() == "out":
            equipes_out_tous.setdefault(eq, []).append(jr)
            if prev_st and prev_st.lower() != "out":
                equipes_avec_out_frais.setdefault(eq, []).append(jr)

    fd_dk = contexte.get("fanduel_dk") or {}
    us_refs = [r for r in (fd_dk.get("us_refs") or []) if r.get("sport") == "basket" and r.get("issue") == "PLUS"]
    fr_props = [
        l for l in ((contexte.get("kambi_pmu") or {}).get("props") or []) + (fd_dk.get("fr_cotes_value") or [])
        if l.get("sport") == "basket" and l.get("issue") == "PLUS"
    ]

    nba_groupes: dict[tuple[str, str, float], list[dict]] = {}
    for fr in fr_props:
        cote_fr = float(fr.get("cote") or 0.0)
        if not (1.30 <= cote_fr <= 4.50):
            continue
        dom, ext = str(fr.get("domicile") or ""), str(fr.get("exterieur") or "")
        choc_joueurs = []
        est_frais = False
        for eq_out, jrs in equipes_avec_out_frais.items():
            if ressemblance_equipe(eq_out, dom) >= 0.80 or ressemblance_equipe(eq_out, ext) >= 0.80:
                choc_joueurs.extend(jrs)
                est_frais = True
        if not choc_joueurs:
            for eq_out, jrs in equipes_out_tous.items():
                if ressemblance_equipe(eq_out, dom) >= 0.80 or ressemblance_equipe(eq_out, ext) >= 0.80:
                    choc_joueurs.extend(jrs[:2])

        if not choc_joueurs:
            continue

        cj = fr.get("cle_joueur") or cle_joueur(fr.get("joueur"))
        marche = str(fr.get("marche") or "")
        ligne = fr.get("ligne")
        if not cj or ligne is None:
            continue
        lg_f = float(ligne)
        ref_probs = [
            float(r["proba_juste"])
            for r in us_refs
            if (r.get("cle_joueur") or cle_joueur(r.get("joueur"))) == cj
            and r.get("marche") == marche
            and r.get("ligne") is not None
            and abs(float(r["ligne"]) - lg_f) < 0.05
            and memes_matchs(dom, ext, fr.get("debut"), r["domicile"], r["exterieur"], r["debut"], seuil=0.72, tolerance_heures=12.0)[0]
        ]
        if not ref_probs:
            continue
        p_us = sum(ref_probs) / len(ref_probs)
        ev = esperance(cote_fr, p_us)
        nba_groupes.setdefault((cj, marche, lg_f), []).append({
            "bookmaker": str(fr.get("bookmaker") or "FR"),
            "cote": cote_fr,
            "ev": ev,
            "p_us": p_us,
            "est_frais": est_frais,
            "choc_joueurs": choc_joueurs,
            "fr": fr,
        })

    for (cj, marche, lg_f), cands in nba_groupes.items():
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        seuil_ev = 0.015 if best["est_frais"] else 0.025
        ev = float(best["ev"])
        if ev < seuil_ev:
            continue
        cote_fr = float(best["cote"])
        p_us = float(best["p_us"])
        mise = mise_kelly(cote_fr, p_us, bankroll=bankroll)
        if mise <= 0:
            continue
        fr = best["fr"]
        dom, ext = str(fr.get("domicile") or ""), str(fr.get("exterieur") or "")
        tag_frais = "CHOC FRAIS" if best["est_frais"] else "Out confirmé"
        pid = f"{ID}|NBA|{cj}|{marche}|{lg_f}"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": "basket",
            "ligue": "NBA",
            "match_nom": f"{dom} - {ext}",
            "domicile": dom,
            "exterieur": ext,
            "debut": fr.get("debut"),
            "bookmaker": best["bookmaker"],
            "marche": marche,
            "periode": "MATCH",
            "ligne": lg_f,
            "issue": "PLUS",
            "joueur": fr.get("joueur"),
            "selection": f"[{tag_frais}] {fr.get('joueur')} {marche.split(':')[1]} +{lg_f}",
            "cote": cote_fr,
            "proba_juste": round(p_us, 5),
            "cote_juste": round(1.0 / p_us, 3),
            "ev": round(ev, 4),
            "mise": mise,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": maintenant_iso,
            "note": f"NBA {tag_frais} ({', '.join(best['choc_joueurs'][:2])}) | US={p_us*100:.1f}% vs {best['bookmaker']} {cote_fr}",
        }
        if len(comp) >= 2:
            pari["comparaison_books"] = comp
        paris.append(pari)

    # 2. NHL Gardiens confirmés (DailyFaceoff -> Total PLUS sur tous les books FR)
    nhl_actuel: dict[str, dict] = {}
    cache = construire_cache_multi_books(contexte)
    nhl_paires = [
        (fr_m, pin_m)
        for fr_m, pin_m, _inv in cache["paires"].values()
        if fr_m.get("sport") == "hockey"
    ]

    nhl_groupes: dict[tuple[str, float], list[dict]] = {}
    for g in nhl_goalies:
        dom, ext = g.get("domicile", ""), g.get("exterieur", "")
        if not dom or not ext:
            continue
        cle_g = f"{dom}|{ext}"
        nhl_actuel[cle_g] = {"dom": g.get("gardien_dom"), "ext": g.get("gardien_ext")}
        prev_g = (etat_prev.get("nhl") or {}).get(cle_g) or {}

        alerte_txt = []
        for side, g_nm, st_nm, sv in (
            ("DOM", g.get("gardien_dom"), g.get("statut_dom"), g.get("sv_pct_dom")),
            ("EXT", g.get("gardien_ext"), g.get("statut_ext"), g.get("sv_pct_ext")),
        ):
            if str(st_nm).lower() == "confirmed":
                if prev_g and prev_g.get(side.lower()) and prev_g.get(side.lower()) != g_nm:
                    alerte_txt.append(f"Changement gardien {side}: {g_nm}")
                elif isinstance(sv, (int, float)) and 0.70 < float(sv) < 0.895:
                    alerte_txt.append(f"Gardien faible {side}: {g_nm} ({float(sv):.3f})")

        if not alerte_txt:
            continue

        for fr_m, pin_m in nhl_paires:
            if not memes_matchs(dom, ext, g.get("date"), fr_m["domicile"], fr_m["exterieur"], fr_m.get("debut"), seuil=0.72, tolerance_heures=12.0)[0]:
                continue
            pin_mid = pin_m["match_id"]
            pin_totaux = {
                float(lp["ligne"]): float(lp["proba_juste"])
                for lp in pin_m["lignes"]
                if lp.get("marche") == "TOTAL" and lp.get("issue") == "PLUS" and isinstance(lp.get("ligne"), (int, float)) and lp.get("proba_juste")
            }
            for lp_fr in fr_m["lignes"]:
                if lp_fr.get("marche") != "TOTAL" or lp_fr.get("issue") != "PLUS" or lp_fr.get("ligne") is None:
                    continue
                lg = float(lp_fr["ligne"])
                cote_fr = float(lp_fr.get("cote") or 0.0)
                p_pin = pin_totaux.get(lg)
                if not p_pin or cote_fr <= 1.01:
                    continue
                ev = esperance(cote_fr, p_pin)
                nhl_groupes.setdefault((pin_mid, lg), []).append({
                    "bookmaker": str(lp_fr.get("bookmaker") or fr_m.get("bookmaker") or "FR"),
                    "cote": cote_fr,
                    "ev": ev,
                    "p_pin": p_pin,
                    "fr_m": fr_m,
                    "alerte_txt": alerte_txt,
                })

    for (pin_mid, lg), cands in nhl_groupes.items():
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        ev = float(best["ev"])
        if ev < 0.015:
            continue
        cote_fr = float(best["cote"])
        p_pin = float(best["p_pin"])
        mise = mise_kelly(cote_fr, p_pin, bankroll=bankroll)
        if mise <= 0:
            continue
        fr_m = best["fr_m"]
        pid = f"{ID}|NHL|{pin_mid}|TOTAL|{lg}"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": "hockey",
            "ligue": "NHL",
            "match_nom": f"{fr_m['domicile']} - {fr_m['exterieur']}",
            "domicile": fr_m["domicile"],
            "exterieur": fr_m["exterieur"],
            "debut": fr_m.get("debut"),
            "bookmaker": best["bookmaker"],
            "marche": "TOTAL",
            "periode": "MATCH",
            "ligne": lg,
            "issue": "PLUS",
            "selection": f"[NHL Goalie] Total Plus de {lg}",
            "cote": cote_fr,
            "proba_juste": round(p_pin, 5),
            "cote_juste": round(1.0 / p_pin, 3),
            "ev": round(ev, 4),
            "mise": mise,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": maintenant_iso,
            "note": " | ".join(best["alerte_txt"]),
        }
        if len(comp) >= 2:
            pari["comparaison_books"] = comp
        paris.append(pari)

    if chemin_etat is not None:
        ecrire_json(chemin_etat, {"nba": nba_actuel, "nhl": nhl_actuel, "maj": maintenant_iso})

    return paris
