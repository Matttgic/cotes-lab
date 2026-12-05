"""Relance automatique du workflow cycle.yml toutes les 15 minutes."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

WORKFLOW = "cycle.yml"
MARGE_S = 30
INTERVALLE_DEFAUT_S = 900
DELAIS_RETRY = (15, 30, 60, 120)

ARRET_PROPRE = 10
ECHEC = 11
PASSAGER = 12

_MOTIFS_ARRET_PROPRE = (
    r"\b422\b",
    r"workflow[^\n]*disabled",
    r"disabled[^\n]*workflow",
    r"is disabled",
    r"could not create workflow dispatch",
    r"does not have 'workflow_dispatch'",
)

_MOTIFS_PASSAGER = (
    r"\b429\b",
    r"\b50[0234]\b",
    r"rate limit",
    r"timed?\s*out",
    r"timeout",
    r"connection",
    r"reset by peer",
    r"bad gateway",
    r"service unavailable",
    r"gateway timeout",
    r"temporary failure",
    r"could not resolve",
    r"network",
    r"tls",
    r"\beof\b",
    r"try again",
)


def classer(erreur: str) -> int:
    """Classe une erreur gh CLI en arrêt propre, erreur passagère ou échec."""
    texte = erreur or ""
    for motif in _MOTIFS_ARRET_PROPRE:
        if re.search(motif, texte, re.IGNORECASE):
            return ARRET_PROPRE
    for motif in _MOTIFS_PASSAGER:
        if re.search(motif, texte, re.IGNORECASE):
            return PASSAGER
    return ECHEC


def _executer_gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["gh", *args],
        text=True,
        capture_output=True,
        check=False,
    )


def existe_plus_recent(depot: str, run_id_actuel: str) -> bool:
    """Retourne True si un run plus récent ou actif de cycle.yml existe déjà."""
    res = _executer_gh(
        [
            "run",
            "list",
            "--repo",
            depot,
            "--workflow",
            WORKFLOW,
            "--limit",
            "5",
            "--json",
            "databaseId,status",
        ]
    )
    if res.returncode != 0:
        return False
    try:
        runs = json.loads(res.stdout or "[]")
    except json.JSONDecodeError:
        return False
    if not isinstance(runs, list):
        return False

    try:
        id_actuel = int(str(run_id_actuel).strip()) if run_id_actuel else None
    except ValueError:
        id_actuel = None

    statuts_actifs = {"queued", "in_progress", "waiting", "pending", "requested"}
    for run in runs:
        if not isinstance(run, dict):
            continue
        run_id = run.get("databaseId")
        if id_actuel is not None and isinstance(run_id, int):
            if run_id > id_actuel:
                return True
        elif str(run.get("status") or "").lower() in statuts_actifs:
            if str(run_id or "") != str(run_id_actuel or ""):
                return True
    return False


def collecte_auto_active(depot: str) -> bool:
    """Vérifie que la variable Actions COLLECTE_AUTO vaut toujours 'oui'."""
    for tentative in range(2):
        res = _executer_gh(
            [
                "api",
                f"repos/{depot}/actions/variables/COLLECTE_AUTO",
                "--jq",
                ".value",
            ]
        )
        if res.returncode == 0:
            return (res.stdout or "").strip().lower() == "oui"
        erreur = (res.stderr or res.stdout or "").strip()
        if tentative == 0 and classer(erreur) == PASSAGER:
            time.sleep(5)
            continue
        return False
    return False


def relancer(
    *,
    depot: str | None = None,
    debut: int | None = None,
    intervalle_s: int | None = None,
    ref: str | None = None,
    run_id: str | None = None,
) -> int:
    """Attend l'échéance de la boucle puis déclenche la prochaine exécution de cycle.yml."""
    depot_cible = depot or os.environ.get("DEPOT") or os.environ.get("GITHUB_REPOSITORY") or ""
    if not depot_cible:
        print("Dépôt cible manquant (DEPOT / GITHUB_REPOSITORY).", file=sys.stderr)
        return 1

    if debut is None:
        debut_env = os.environ.get("DEBUT")
        debut = int(debut_env) if debut_env and debut_env.isdigit() else int(time.time())

    if intervalle_s is None:
        intervalle_env = os.environ.get("INTERVALLE_S")
        intervalle_s = (
            int(intervalle_env)
            if intervalle_env and intervalle_env.isdigit()
            else INTERVALLE_DEFAUT_S
        )

    ref_cible = ref or os.environ.get("REF") or os.environ.get("GITHUB_REF_NAME") or "main"
    run_id_actuel = run_id if run_id is not None else (os.environ.get("RUN_ID") or os.environ.get("GITHUB_RUN_ID") or "")

    cible = debut + intervalle_s - MARGE_S
    attente = max(0.0, cible - time.time())
    if attente > 0:
        print(f"Attente de {attente:.0f}s avant la prochaine relance de {WORKFLOW}...")
        time.sleep(attente)

    if not collecte_auto_active(depot_cible):
        print("COLLECTE_AUTO != oui : arrêt propre de la boucle automatique.")
        return 0

    if existe_plus_recent(depot_cible, run_id_actuel):
        print(f"Un run plus récent de {WORKFLOW} existe déjà : relance ignorée.")
        return 0

    max_tentatives = 1 + len(DELAIS_RETRY)
    for tentative in range(1, max_tentatives + 1):
        res = _executer_gh(
            [
                "workflow",
                "run",
                WORKFLOW,
                "--repo",
                depot_cible,
                "--ref",
                ref_cible,
            ]
        )
        if res.returncode == 0:
            print(f"Relance {WORKFLOW} déclenchée sur {depot_cible} ({ref_cible}).")
            return 0

        erreur = (res.stderr or res.stdout or "").strip()
        categorie = classer(erreur)
        if categorie == ARRET_PROPRE:
            print(f"Arrêt propre lors du déclenchement de {WORKFLOW} : {erreur}")
            return 0
        if categorie == PASSAGER and tentative < max_tentatives:
            delai = DELAIS_RETRY[tentative - 1]
            print(
                f"Erreur passagère (tentative {tentative}/{max_tentatives}) : {erreur}. "
                f"Nouvel essai dans {delai}s..."
            )
            time.sleep(delai)
            continue

        print(f"Échec relance {WORKFLOW} : {erreur}", file=sys.stderr)
        return 1

    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Relance automatique du cycle 15 min.")
    parser.add_argument("--depot", default=None)
    parser.add_argument("--debut", type=int, default=None)
    parser.add_argument("--intervalle", type=int, default=None)
    parser.add_argument("--ref", default=None)
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args(argv)
    return relancer(
        depot=args.depot,
        debut=args.debut,
        intervalle_s=args.intervalle,
        ref=args.ref,
        run_id=args.run_id,
    )


if __name__ == "__main__":
    raise SystemExit(main())
