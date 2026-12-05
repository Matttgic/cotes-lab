"""Module d'alertes Pushover (inactif par défaut pendant la phase de test papier).

Activation sélective via variables d'environnement :
- ``PUSHOVER_TOKEN`` : jeton applicatif Pushover
- ``PUSHOVER_USER`` : clé utilisateur Pushover
- ``PUSHOVER_STRATEGIES`` : liste séparée par des virgules des identifiants de stratégies à alerter
  (ou ``toutes`` pour tout envoyer). Vide par défaut -> aucune alerte envoyée.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Iterable

import requests

from .stockage import ecrire_json, lire_json

logger = logging.getLogger(__name__)
PUSHOVER_API = "https://api.pushover.net/1/messages.json"


def strategies_actives(environ=None) -> set[str]:
    env = os.environ if environ is None else environ
    brut = str(env.get("PUSHOVER_STRATEGIES", "")).strip()
    if not brut:
        return set()
    return {s.strip() for s in brut.split(",") if s.strip()}


def envoyer_alertes(
    nouveaux_paris: Iterable[dict],
    dossier_donnees: Path,
    *,
    environ=None,
) -> dict[str, int]:
    """Envoie les alertes Pushover uniquement pour les stratégies explicitement activées."""
    env = os.environ if environ is None else environ
    token = str(env.get("PUSHOVER_TOKEN", "")).strip()
    user = str(env.get("PUSHOVER_USER", "")).strip()
    actives = strategies_actives(env)
    if not token or not user or not actives:
        return {"envoyes": 0, "ignores": 0, "erreurs": 0}

    chemin_envoyes = dossier_donnees / "pushover_envoyes.json"
    envoyes_ids = set(lire_json(chemin_envoyes, []))
    envoyes = ignores = erreurs = 0

    for p in nouveaux_paris:
        strat = str(p.get("strategie") or "")
        pid = str(p.get("id") or "")
        if not pid or pid in envoyes_ids:
            continue
        if "toutes" not in actives and strat not in actives:
            ignores += 1
            continue
        ev_pct = round(float(p.get("ev") or 0.0) * 100.0, 1)
        titre = f"[Lab · {strat}] {p.get('match_nom', '')}"
        corps = (
            f"Pari : {p.get('selection', '')}\n"
            f"Bookmaker : {p.get('bookmaker', '')} @ {p.get('cote', '')}\n"
            f"Proba juste : {round(float(p.get('proba_juste') or 0) * 100, 1)} % "
            f"(cote juste {p.get('cote_juste', '')})\n"
            f"EV estimée : +{ev_pct} % · Mise papier : {p.get('mise', '')} €\n"
            f"Détail : {p.get('note', '')}"
        )
        try:
            r = requests.post(
                PUSHOVER_API,
                data={"token": token, "user": user, "title": titre[:250], "message": corps[:1024]},
                timeout=10,
            )
            if r.status_code == 200:
                envoyes_ids.add(pid)
                envoyes += 1
            else:
                erreurs += 1
                logger.warning("Pushover HTTP %s", r.status_code)
        except requests.RequestException as exc:
            erreurs += 1
            logger.warning("Pushover erreur réseau : %s", exc)

    if envoyes > 0:
        ecrire_json(chemin_envoyes, sorted(envoyes_ids)[-5000:])
    return {"envoyes": envoyes, "ignores": ignores, "erreurs": erreurs}
