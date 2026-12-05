"""Stratégie 8 : News Shocks en amont (NBA Injuries -> Usage Boost, NHL Goalies confirmés)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from ..correspondance import cle_joueur, memes_matchs, ressemblance_equipe
from ..marge import esperance, mise_kelly
from ..stockage import ecrire_json, lire_json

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

    # 1. Transitions NBA Injuries -> Usage Rate boost sur coéquipiers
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

    # Cherche les props NBA des équipes impactées par un joueur Out (frais en priorité, sinon >=2% US vs FR)
    fd_dk = contexte.get("fanduel_dk") or {}
    us_refs = [r for r in (fd_dk.get("us_refs") or []) if r.get("sport") == "basket" and r.get("issue") == "PLUS"]
    fr_props = [
        l for l in ((contexte.get("kambi_pmu") or {}).get("props") or []) + (fd_dk.get("fr_cotes_value") or [])
        if l.get("sport") == "basket" and l.get("issue") == "PLUS"
    ]

    for fr in fr_props:
        cote_fr = float(fr.get("cote") or 0.0)
        if not (1.30 <= cote_fr <= 4.50):
            continue
        dom, ext = str(fr.get("domicile") or ""), str(fr.get("exterieur") or "")
        # Vérifie si l'une des deux équipes a un choc Out frais (ou un Out notable avec écart >= 2.5%)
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

        # Cherche la cote de référence US exacte correspondante
        cj = fr.get("cle_joueur") or cle_joueur(fr.get("joueur"))
        marche = str(fr.get("marche") or "")
        ligne = fr.get("ligne")
        if not cj or ligne is None:
            continue
        ref_probs = [
            float(r["proba_juste"])
            for r in us_refs
            if (r.get("cle_joueur") or cle_joueur(r.get("joueur"))) == cj
            and r.get("marche") == marche
            and r.get("ligne") is not None
            and abs(float(r["ligne"]) - float(ligne)) < 0.05
            and memes_matchs(dom, ext, fr.get("debut"), r["domicile"], r["exterieur"], r["debut"], seuil=0.72, tolerance_heures=12.0)[0]
        ]
        if not ref_probs:
            continue
        p_us = sum(ref_probs) / len(ref_probs)
        seuil_ev = 0.015 if est_frais else 0.025
        ev = esperance(cote_fr, p_us)
        if ev < seuil_ev:
            continue
        mise = mise_kelly(cote_fr, p_us, bankroll=bankroll)
        if mise <= 0:
            continue
        tag_frais = "CHOC FRAIS" if est_frais else "Out confirmé"
        pid = f"{ID}|NBA|{fr.get('bookmaker')}|{cj}|{marche}|{ligne}"
        paris.append({
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": "basket",
            "ligue": "NBA",
            "match_nom": f"{dom} - {ext}",
            "domicile": dom,
            "exterieur": ext,
            "debut": fr.get("debut"),
            "bookmaker": fr.get("bookmaker") or "FR",
            "marche": marche,
            "periode": "MATCH",
            "ligne": float(ligne),
            "issue": "PLUS",
            "joueur": fr.get("joueur"),
            "selection": f"[{tag_frais}] {fr.get('joueur')} {marche.split(':')[1]} +{ligne}",
            "cote": cote_fr,
            "proba_juste": round(p_us, 5),
            "cote_juste": round(1.0 / p_us, 3),
            "ev": round(ev, 4),
            "mise": mise,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": maintenant_iso,
            "note": f"NBA {tag_frais} ({', '.join(choc_joueurs[:2])}) | US={p_us*100:.1f}% vs FR {cote_fr}",
        })

    # 2. NHL Gardiens confirmés (DailyFaceoff)
    nhl_actuel: dict[str, dict] = {}
    pin_nhl = [l for l in ((contexte.get("pinnacle") or {}).get("prematch") or []) if l.get("sport") == "hockey"]
    pmu_nhl = [l for l in ((contexte.get("kambi_pmu") or {}).get("prematch") or []) if l.get("sport") == "hockey"]

    for g in nhl_goalies:
        dom, ext = g.get("domicile", ""), g.get("exterieur", "")
        if not dom or not ext:
            continue
        cle_g = f"{dom}|{ext}"
        nhl_actuel[cle_g] = {"dom": g.get("gardien_dom"), "ext": g.get("gardien_ext")}
        prev_g = (etat_prev.get("nhl") or {}).get(cle_g) or {}

        # Détecte gardien confirmé faible (<0.895 SV%) ou changement tardif de gardien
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

        # Cherche Total NHL PLUS sur PMU vs Pinnacle
        for lp_fr in pmu_nhl:
            if lp_fr.get("marche") != "TOTAL" or lp_fr.get("issue") != "PLUS":
                continue
            ok, _inv = memes_matchs(dom, ext, g.get("date"), lp_fr["domicile"], lp_fr["exterieur"], lp_fr.get("debut"), seuil=0.72, tolerance_heures=12.0)
            if not ok:
                continue
            lg = lp_fr.get("ligne")
            cote_fr = float(lp_fr.get("cote") or 0.0)
            p_pin = None
            for lp_pin in pin_nhl:
                if lp_pin.get("marche") == "TOTAL" and lp_pin.get("issue") == "PLUS" and lp_pin.get("ligne") == lg:
                    if memes_matchs(dom, ext, g.get("date"), lp_pin["domicile"], lp_pin["exterieur"], lp_pin.get("debut"), seuil=0.72, tolerance_heures=12.0)[0]:
                        p_pin = lp_pin.get("proba_juste")
                        break
            if not p_pin:
                continue
            ev = esperance(cote_fr, float(p_pin))
            if ev < 0.015:
                continue
            mise = mise_kelly(cote_fr, float(p_pin), bankroll=bankroll)
            if mise <= 0:
                continue
            pid = f"{ID}|NHL|{lp_fr['match_id']}|TOTAL|{lg}"
            paris.append({
                "id": pid,
                "strategie": ID,
                "type_pari": "simple",
                "sport": "hockey",
                "ligue": "NHL",
                "match_nom": f"{lp_fr['domicile']} - {lp_fr['exterieur']}",
                "domicile": lp_fr["domicile"],
                "exterieur": lp_fr["exterieur"],
                "debut": lp_fr.get("debut"),
                "bookmaker": "PMU",
                "marche": "TOTAL",
                "periode": "MATCH",
                "ligne": lg,
                "issue": "PLUS",
                "selection": f"[NHL Goalie] Total Plus de {lg}",
                "cote": cote_fr,
                "proba_juste": round(float(p_pin), 5),
                "cote_juste": round(1.0 / float(p_pin), 3),
                "ev": round(ev, 4),
                "mise": mise,
                "statut": "en_cours",
                "profit": None,
                "detecte_le": maintenant_iso,
                "note": " | ".join(alerte_txt),
            })

    if chemin_etat is not None:
        ecrire_json(chemin_etat, {"nba": nba_actuel, "nhl": nhl_actuel, "maj": maintenant_iso})

    return paris
