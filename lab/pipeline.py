"""Orchestration complète d'un cycle du laboratoire :
1. Collecte parallèle de toutes les sources réelles
2. Mise à jour des cotes de clôture Pinnacle pour les paris imminents (< 20 min)
3. Exécution des 9 stratégies de simulation papier
4. Fusion & dédoublonnage dans ``paris_papier.json``
5. Règlement automatique sur les résultats officiels (FDJ, PMU Turf, ESPN)
6. Calcul des bilans statistiques et santé des sources
7. Envoi Pushover sélectif (désactivé par défaut)
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .alertes import envoyer_alertes
from .config import BANKROLL_INITIALE, HORIZON_HEURES
from .correspondance import cle_joueur, instant_utc, memes_matchs
from .http import HttpClient
from .sources import (
    betclic,
    betconstruct,
    fanduel_dk,
    fdj_grilles,
    kambi_pmu,
    news_sources,
    pinnacle,
    pmu_turf,
    polymarket,
    resultats,
    winamax,
)
from .stats import calculer_bilans
from .stockage import compacter_paris_regles, ecrire_json, fusionner_paris, lire_json
from .strategies import STRATEGIES
from .strategies._index import construire_cache_multi_books, construire_cache_pmu_pin

logger = logging.getLogger(__name__)


def _maj_clotures(
    paris: list[dict],
    pinnacle_prematch: list[dict],
    us_props_refs: list[dict] | None = None,
) -> int:
    """Capture la cote juste de clôture (Pinnacle pré-match et consensus US Props) à < 25 min du départ."""
    maintenant = datetime.now(timezone.utc)
    maj = 0
    pin_by_sport: dict[str, list[dict]] = {}
    for l in pinnacle_prematch:
        if l.get("cote_juste"):
            pin_by_sport.setdefault(str(l.get("sport")), []).append(l)

    props_by_key: dict[tuple[str, str, str], list[dict]] = {}
    for r in (us_props_refs or []):
        pj = r.get("proba_juste")
        if not isinstance(pj, (int, float)) or not (0.02 < float(pj) < 0.98):
            continue
        cj = r.get("cle_joueur") or cle_joueur(r.get("joueur"))
        marche = str(r.get("marche") or "")
        if cj and marche.startswith("JOUEUR:"):
            props_by_key.setdefault((str(r.get("sport") or ""), cj, marche), []).append(r)

    for p in paris:
        if p.get("statut") != "en_cours" or p.get("cote_cloture") is not None:
            continue
        if p.get("type_pari") not in ("simple",):
            continue
        deb = instant_utc(p.get("debut"))
        if not deb:
            continue
        reste_min = (deb - maintenant).total_seconds() / 60.0
        if not (-10.0 <= reste_min <= 25.0):
            continue
        sport = str(p.get("sport") or "")
        marche_p = str(p.get("marche") or "")

        # Clôture Props Joueurs (FanDuel / DraftKings / Pinnacle) sur ligne exacte
        if marche_p.startswith("JOUEUR:") and props_by_key:
            cj_p = cle_joueur(p.get("joueur"))
            lg_p = p.get("ligne")
            iss_p = str(p.get("issue") or "")
            if cj_p and lg_p is not None:
                cands_p = props_by_key.get((sport, cj_p, marche_p)) or []
                probs_clot = []
                for r in cands_p:
                    if r.get("issue") != iss_p or r.get("ligne") is None:
                        continue
                    if abs(float(r["ligne"]) - float(lg_p)) >= 0.05:
                        continue
                    ok_p, _ = memes_matchs(
                        str(p.get("domicile") or ""), str(p.get("exterieur") or ""), p.get("debut"),
                        str(r.get("domicile") or ""), str(r.get("exterieur") or ""), r.get("debut"),
                        seuil=0.72, tolerance_heures=6.0,
                    )
                    if ok_p:
                        probs_clot.append(float(r["proba_juste"]))
                if probs_clot:
                    p_cl = sum(probs_clot) / len(probs_clot)
                    if p_cl > 0.01:
                        p["cote_cloture"] = round(1.0 / p_cl, 4)
                        maj += 1
            continue

        for lp in pin_by_sport.get(sport, []):
            if lp.get("marche") != marche_p or lp.get("periode") != p.get("periode"):
                continue
            ok, inv = memes_matchs(
                str(p.get("domicile") or ""), str(p.get("exterieur") or ""), p.get("debut"),
                str(lp.get("domicile") or ""), str(lp.get("exterieur") or ""), lp.get("debut"),
                tolerance_heures=1.5,
                ligue_a=p.get("ligue") or "",
                ligue_b=lp.get("ligue") or "",
            )
            if not ok:
                continue
            iss_p = p.get("issue")
            if inv and iss_p in ("DOM", "EXT"):
                iss_p = "EXT" if iss_p == "DOM" else "DOM"
            if lp.get("issue") == iss_p and lp.get("ligne") == p.get("ligne"):
                p["cote_cloture"] = lp["cote_juste"]
                maj += 1
                break
    return maj


def _pools_winamax_a_lire(paris: list[dict]) -> list[int]:
    """Pools Winamax à relire : grilles en cours, puis grilles réglées sans preuve de résultat."""
    en_cours = [
        int(p["pool_id"])
        for p in paris
        if p.get("statut") == "en_cours" and p.get("type_pari") == "grille_winamax" and p.get("pool_id")
    ]
    limite = datetime.now(timezone.utc) - timedelta(days=resultats.FENETRE_REVERIF_JOURS)
    sans_preuve = [
        int(p["pool_id"])
        for p in paris
        if p.get("type_pari") == "grille_winamax" and p.get("pool_id")
        and p.get("statut") in ("gagne", "perdu", "rembourse")
        and not (p.get("resultat") or {}).get("source")
        and int(p.get("reverif_tentatives") or 0) < resultats.MAX_TENTATIVES_REVERIF
        and (instant_utc(p.get("regle_le")) or limite) >= limite
    ]
    return list(dict.fromkeys(en_cours + sans_preuve))


def _journaliser_corrections(dossier_donnees: Path, rapport: dict[str, Any], horodatage: str) -> None:
    """Historique des corrections de règlement (``corrections.json``), le plus récent en premier."""
    if not rapport.get("corrections"):
        return
    chemin = dossier_donnees / "corrections.json"
    historique: list[dict] = lire_json(chemin, [])
    nouvelles = [{**c, "corrige_le": horodatage} for c in rapport["corrections"]]
    ecrire_json(chemin, (nouvelles + historique)[:500])


def _resume_reverif(rapport: dict[str, Any]) -> dict[str, Any]:
    return {k: rapport.get(k, 0) for k in ("verifies", "confirmes", "corriges", "introuvables")}


def executer_cycle(dossier_donnees: Path, *, envoyer_pushover: bool = True) -> dict[str, Any]:
    t0 = time.monotonic()
    dossier_donnees.mkdir(parents=True, exist_ok=True)
    maintenant_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # Lit les paris existants dès le début pour identifier les grilles Winamax à régler
    chemin_paris = dossier_donnees / "paris_papier.json"
    existants: list[dict] = lire_json(chemin_paris, [])
    pool_ids_wina = _pools_winamax_a_lire(existants)

    # 1. Collecte parallèle de toutes les sources (chacune avec son propre client HTTP thread-safe)
    taches = {
        "pinnacle": lambda: pinnacle.collecter(HttpClient(timeout=25.0), horizon_heures=HORIZON_HEURES, inclure_live=True),
        "kambi_pmu": lambda: kambi_pmu.collecter(HttpClient(timeout=12.0), horizon_heures=HORIZON_HEURES),
        "winamax": lambda: winamax.collecter(horizon_heures=HORIZON_HEURES, pool_ids_reglement=pool_ids_wina),
        "betclic": lambda: betclic.collecter(horizon_heures=HORIZON_HEURES, timeout_s=18.0),
        "olybet": lambda: betconstruct.collecter_site("olybet", horizon_heures=HORIZON_HEURES, timeout_s=12.0),
        "vbet": lambda: betconstruct.collecter_site("vbet", horizon_heures=HORIZON_HEURES, timeout_s=12.0),
        "fdj": lambda: fdj_grilles.collecter(HttpClient(timeout=12.0)),
        "pmu_turf": lambda: pmu_turf.collecter(HttpClient(timeout=10.0)),
        "fanduel_dk": lambda: fanduel_dk.collecter(HttpClient(timeout=10.0)),
        "polymarket": lambda: polymarket.collecter(HttpClient(timeout=12.0)),
        "news": lambda: news_sources.collecter(HttpClient(timeout=10.0)),
    }

    contexte: dict[str, Any] = {"donnees_dir": str(dossier_donnees)}
    sante_sources: list[dict] = []

    with ThreadPoolExecutor(max_workers=11) as pool:
        futs = {nom: pool.submit(fn) for nom, fn in taches.items()}
        for nom, fut in futs.items():
            try:
                res = fut.result()
                contexte[nom] = res
                if isinstance(res, dict) and isinstance(res.get("sante"), dict):
                    sante_sources.append(res["sante"])
            except Exception as exc:
                logger.exception("Échec collecteur %s", nom)
                contexte[nom] = {}
                sante_sources.append({
                    "source": nom,
                    "ok": False,
                    "nb_items": 0,
                    "details": "Exception collecteur",
                    "erreurs": [f"{type(exc).__name__}: {str(exc)[:100]}"],
                    "duree_s": 0.0,
                })

    # 2. Calcule les bankrolls courantes par stratégie
    bilan_avant = calculer_bilans(existants)
    bankroll_par_strat = {
        s["id"]: max(200.0, float(s.get("bankroll_actuelle") or BANKROLL_INITIALE))
        for s in bilan_avant["strategies"]
    }

    # Capture de cotes de clôture proches du coup d'envoi (Pinnacle + Props US)
    us_props_clot = list((contexte.get("fanduel_dk") or {}).get("us_refs") or []) + list(
        (contexte.get("pinnacle") or {}).get("props") or []
    )
    _maj_clotures(existants, (contexte.get("pinnacle") or {}).get("prematch") or [], us_props_refs=us_props_clot)

    # 3. Pré-construit l'index partagé multi-bookmakers FR <-> Pinnacle & exécute les stratégies (V1 + V2)
    construire_cache_multi_books(contexte)
    construire_cache_pmu_pin(contexte)
    contexte["paris_existants"] = existants
    opportunites_cycle: list[dict] = []
    for mod in STRATEGIES:
        try:
            br = bankroll_par_strat.get(mod.ID, BANKROLL_INITIALE)
            detections = mod.detecter(contexte, bankroll=br)
            opportunites_cycle.extend(detections)
        except Exception as exc:
            logger.exception("Erreur stratégie %s", getattr(mod, "ID", mod))
            sante_sources.append({
                "source": f"Stratégie {getattr(mod, 'ID', '')}",
                "ok": False,
                "nb_items": 0,
                "details": "Erreur exécution",
                "erreurs": [f"{type(exc).__name__}: {str(exc)[:100]}"],
                "duree_s": 0.0,
            })

    # 4. Fusion & dédoublonnage
    ids_avant = {str(p.get("id") or "") for p in existants}
    tous_paris, nb_nouveaux = fusionner_paris(existants, opportunites_cycle)
    nouveaux_paris = [p for p in tous_paris if str(p.get("id") or "") not in ids_avant]

    # 5. Règlement automatique (FDJ + Winamax Grilles + PMU Turf + ESPN)
    tous_paris, nb_regles = resultats.regler_paris(
        tous_paris,
        fdj_terminees=(contexte.get("fdj") or {}).get("terminees") or [],
        winamax_terminees=(contexte.get("winamax") or {}).get("grilles_terminees") or [],
        http=HttpClient(timeout=10.0),
    )

    # 5b. Re-vérification des paris réglés sans preuve (ancien moteur) : preuve + correction tracée
    tous_paris, rapport_reverif = resultats.reverifier_paris(
        tous_paris,
        fdj_terminees=(contexte.get("fdj") or {}).get("terminees") or [],
        winamax_terminees=(contexte.get("winamax") or {}).get("grilles_terminees") or [],
        http=HttpClient(timeout=10.0),
    )
    _journaliser_corrections(dossier_donnees, rapport_reverif, maintenant_iso)

    # 5c. Compactage des grilles déjà réglées (supprime events_detail redondant pour garder le JSON léger)
    compacter_paris_regles(tous_paris)

    # 6. Bilans statistiques & persistance
    bilan = calculer_bilans(tous_paris)
    duree_tot = round(time.monotonic() - t0, 2)

    alertes_stats = (
        envoyer_alertes(nouveaux_paris, dossier_donnees)
        if envoyer_pushover else {"envoyes": 0, "ignores": 0, "erreurs": 0}
    )

    sante = {
        "dernier_cycle": maintenant_iso,
        "duree_s": duree_tot,
        "nb_opportunites_cycle": len(opportunites_cycle),
        "nb_nouveaux_paris": nb_nouveaux,
        "nb_paris_regles": nb_regles,
        "reverification": _resume_reverif(rapport_reverif),
        "alertes": alertes_stats,
        "sources": sante_sources,
    }

    ecrire_json(chemin_paris, tous_paris)
    ecrire_json(dossier_donnees / "opportunites_actuelles.json", opportunites_cycle)
    ecrire_json(dossier_donnees / "grilles_fdj.json", (contexte.get("fdj") or {}).get("ouvertes") or [])
    ecrire_json(dossier_donnees / "grilles_winamax.json", (contexte.get("winamax") or {}).get("grilles_ouvertes") or [])
    ecrire_json(dossier_donnees / "bilan.json", bilan)
    ecrire_json(dossier_donnees / "sante.json", sante)

    return {
        "sante": sante,
        "bilan": bilan,
        "opportunites": opportunites_cycle,
        "paris": tous_paris,
    }


def executer_reglement_seul(dossier_donnees: Path) -> dict[str, Any]:
    chemin_paris = dossier_donnees / "paris_papier.json"
    existants: list[dict] = lire_json(chemin_paris, [])
    fdj = fdj_grilles.collecter(HttpClient(timeout=12.0))
    wina_terminees = winamax.lire_grilles_terminees(_pools_winamax_a_lire(existants))
    tous_paris, nb_regles = resultats.regler_paris(
        existants,
        fdj_terminees=fdj.get("terminees") or [],
        winamax_terminees=wina_terminees,
        http=HttpClient(timeout=10.0),
    )
    tous_paris, rapport_reverif = resultats.reverifier_paris(
        tous_paris,
        fdj_terminees=fdj.get("terminees") or [],
        winamax_terminees=wina_terminees,
        http=HttpClient(timeout=10.0),
    )
    _journaliser_corrections(dossier_donnees, rapport_reverif, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    bilan = calculer_bilans(tous_paris)
    ecrire_json(chemin_paris, tous_paris)
    ecrire_json(dossier_donnees / "bilan.json", bilan)
    return {"nb_regles": nb_regles, "reverification": rapport_reverif, "bilan": bilan}


def verifier_resultats(dossier_donnees: Path, *, corriger: bool = False, jours: float = 30.0) -> dict[str, Any]:
    """Audit complet : revérifie TOUS les paris réglés contre les sources officielles.

    Sans ``corriger`` : rapport seulement (aucune écriture). Avec : applique preuves et corrections.
    """
    chemin_paris = dossier_donnees / "paris_papier.json"
    existants: list[dict] = lire_json(chemin_paris, [])
    fdj = fdj_grilles.collecter(HttpClient(timeout=12.0))
    pools = [int(p["pool_id"]) for p in existants if p.get("type_pari") == "grille_winamax" and p.get("pool_id")]
    try:
        wina_terminees = winamax.lire_grilles_terminees(list(dict.fromkeys(pools))[-12:])
    except Exception:  # noqa: BLE001
        wina_terminees = []
    tous_paris, rapport = resultats.reverifier_paris(
        existants,
        fdj_terminees=fdj.get("terminees") or [],
        winamax_terminees=wina_terminees,
        http=HttpClient(timeout=12.0),
        fenetre_jours=jours,
        max_paris=100000,
        forcer=True,
    )
    if corriger:
        _journaliser_corrections(dossier_donnees, rapport, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        ecrire_json(chemin_paris, tous_paris)
        ecrire_json(dossier_donnees / "bilan.json", calculer_bilans(tous_paris))
    return rapport
