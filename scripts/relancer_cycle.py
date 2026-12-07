"""Relance automatique et fiable du workflow cycle.yml (avec vérification de démarrage)."""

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
INTERVALLE_DEFAUT_S = 600
FANTOME_MINUTES = 3
DELAIS_RETRY = (20, 40, 60, 80, 100)

ARRET_PROPRE = 10
ECHEC = 11
PASSAGER = 12

_STATUTS_ACTIFS = {"queued", "in_progress", "waiting", "pending", "requested"}
_CONCLUSIONS_IGNOREES = {"cancelled", "skipped", "startup_failure"}

_MOTIFS_ARRET_PROPRE = (
    r"\bHTTP\s*422\b",
    r"\b422\b",
    r"workflow[^\n]*disabled",
    r"disabled[^\n]*workflow",
    r"is disabled",
    r"désactivé",
    r"could not create workflow dispatch",
    r"does not have 'workflow_dispatch'",
)

_MOTIFS_PASSAGER = (
    r"\b429\b",
    r"HTTP\s*5[0-9]{2}\b",
    r"\b50[0-9]\b",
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

_MOTIF_HTTP_4XX = re.compile(r"\b(?:HTTP\s*)?4[0-9]{2}\b", re.IGNORECASE)


def classer(erreur: str) -> int:
    """Classe une erreur gh CLI : arrêt propre (10), échec définitif (11) ou passager (12)."""
    texte = erreur or ""
    for motif in _MOTIFS_ARRET_PROPRE:
        if re.search(motif, texte, re.IGNORECASE):
            return ARRET_PROPRE
    for motif in _MOTIFS_PASSAGER:
        if re.search(motif, texte, re.IGNORECASE):
            return PASSAGER
    if _MOTIF_HTTP_4XX.search(texte):
        return ECHEC
    return PASSAGER


def _executer_gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["gh", *args],
        text=True,
        capture_output=True,
        check=False,
    )


def _erreur_cmd(res: subprocess.CompletedProcess[str], defaut: str = "Erreur gh CLI") -> str:
    return (res.stderr or res.stdout or "").strip() or defaut


def workflow_actif(depot: str) -> tuple[bool, int, str]:
    """Vérifie via l'API Actions que cycle.yml est actif (autorisé avec actions: write)."""
    res = _executer_gh(
        [
            "api",
            f"repos/{depot}/actions/workflows/{WORKFLOW}",
            "--jq",
            ".state",
        ]
    )
    if res.returncode == 0:
        etat = (res.stdout or "").strip()
        if etat and etat != "active":
            return False, 0, etat
        return True, 0, ""
    err = _erreur_cmd(res, "Impossible de lire l'état du workflow")
    return False, classer(err), err


def date_creation_run(depot: str, run_id: str) -> tuple[str, int, str]:
    """Lit created_at ISO UTC du run courant."""
    res = _executer_gh(
        [
            "api",
            f"repos/{depot}/actions/runs/{run_id}",
            "--jq",
            ".created_at",
        ]
    )
    if res.returncode == 0:
        return (res.stdout or "").strip(), 0, ""
    err = _erreur_cmd(res, f"Impossible de lire le run {run_id}")
    return "", classer(err), err


def existe_plus_recent(depot: str, run_id_actuel: str, cree_actuel: str = "") -> tuple[bool, int, str]:
    """Retourne (existe, code_erreur, message) pour éviter de dupliquer la chaîne."""
    res = _executer_gh(
        [
            "run",
            "list",
            "--repo",
            depot,
            "--workflow",
            WORKFLOW,
            "--limit",
            "20",
            "--json",
            "databaseId,createdAt,status,conclusion",
        ]
    )
    if res.returncode != 0:
        err = _erreur_cmd(res, "Impossible de lister les runs")
        return False, classer(err), err
    try:
        runs = json.loads(res.stdout or "[]")
    except json.JSONDecodeError:
        return False, PASSAGER, "Réponse JSON invalide de gh run list"
    if not isinstance(runs, list):
        return False, PASSAGER, "Format inattendu de gh run list"

    try:
        id_actuel = int(str(run_id_actuel).strip()) if run_id_actuel else None
    except ValueError:
        id_actuel = None

    for run in runs:
        if not isinstance(run, dict):
            continue
        concl = str(run.get("conclusion") or "").lower()
        if concl in _CONCLUSIONS_IGNOREES:
            continue
        run_id = run.get("databaseId")
        if run_id_actuel and str(run_id or "") == str(run_id_actuel):
            continue
        cree = str(run.get("createdAt") or "")
        if cree_actuel:
            if cree and cree > cree_actuel:
                return True, 0, ""
        elif id_actuel is not None and isinstance(run_id, int):
            if run_id > id_actuel:
                return True, 0, ""
        elif str(run.get("status") or "").lower() in _STATUTS_ACTIFS:
            return True, 0, ""

    return False, 0, ""


def sans_job(depot: str, run_id: str) -> bool:
    """Retourne True si le run n'a encore aucun job (potentiel fantôme GitHub)."""
    res = _executer_gh(
        [
            "api",
            f"repos/{depot}/actions/runs/{run_id}/jobs",
            "--jq",
            ".total_count",
        ]
    )
    return res.returncode == 0 and (res.stdout or "").strip() == "0"


def etat_dernier_apres(depot: str, cree_ref: str, run_id_actuel: str = "") -> tuple[str, str, str]:
    """Renvoie (id, status, conclusion) du run le plus récent créé après cree_ref."""
    res = _executer_gh(
        [
            "run",
            "list",
            "--repo",
            depot,
            "--workflow",
            WORKFLOW,
            "--limit",
            "10",
            "--json",
            "databaseId,createdAt,status,conclusion",
        ]
    )
    if res.returncode != 0:
        return "", "inconnu", ""
    try:
        runs = json.loads(res.stdout or "[]")
    except json.JSONDecodeError:
        return "", "inconnu", ""
    if not isinstance(runs, list):
        return "", "inconnu", ""

    try:
        id_actuel = int(str(run_id_actuel).strip()) if run_id_actuel else None
    except ValueError:
        id_actuel = None

    candidats: list[dict] = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        rid = run.get("databaseId")
        if run_id_actuel and str(rid or "") == str(run_id_actuel):
            continue
        cree = str(run.get("createdAt") or "")
        if cree_ref:
            if cree and cree > cree_ref:
                candidats.append(run)
        elif id_actuel is not None and isinstance(rid, int) and rid > id_actuel:
            candidats.append(run)

    if not candidats:
        return "", "inconnu", ""

    candidats.sort(key=lambda r: (str(r.get("createdAt") or ""), int(r.get("databaseId") or 0)), reverse=True)
    dernier = candidats[0]
    return (
        str(dernier.get("databaseId") or ""),
        str(dernier.get("status") or "inconnu").lower(),
        str(dernier.get("conclusion") or "").lower(),
    )


def verifier_demarrage(
    depot: str,
    ref: str,
    cree_ref: str,
    run_id_actuel: str = "",
    *,
    poll_s: int = 60,
    max_relances: int = 3,
) -> int:
    """Contrôle que le cycle suivant démarre réellement et relance en cas de fantôme ou startup_failure."""
    relances = 0
    attente = 0
    while True:
        if poll_s > 0:
            time.sleep(poll_s)
        attente += 1
        ident, statut, conclusion = etat_dernier_apres(depot, cree_ref, run_id_actuel)
        if conclusion == "startup_failure":
            motif = "a échoué au démarrage (startup_failure)"
        elif statut == "queued" and ident and sans_job(depot, ident):
            if attente < FANTOME_MINUTES:
                continue
            motif = f"reste dans la file sans job depuis {attente} min (fantôme GitHub)"
        elif not ident or statut == "inconnu":
            if attente < FANTOME_MINUTES:
                continue
            motif = f"n'apparaît pas dans les runs après {attente} min"
        else:
            print(f"Cycle suivant démarré ({conclusion or statut}).", flush=True)
            return 0

        if relances >= max_relances:
            print(f"::error::Le cycle suivant {motif} malgré {max_relances} relances.", file=sys.stderr, flush=True)
            return 1

        relances += 1
        print(
            f"::warning title=Relance::Le cycle suivant {motif} : nouvelle relance ({relances}/{max_relances}).",
            flush=True,
        )
        res = _executer_gh(["workflow", "run", WORKFLOW, "--repo", depot, "--ref", ref])
        if res.returncode != 0:
            print(f"Avertissement lors de la relance de secours : {_erreur_cmd(res)}", flush=True)
        attente = 0


def relancer(
    *,
    depot: str | None = None,
    debut: int | None = None,
    intervalle_s: int | None = None,
    ref: str | None = None,
    run_id: str | None = None,
    poll_s: int = 60,
) -> int:
    """Attend l'échéance puis déclenche la prochaine exécution de cycle.yml sans lire actions/variables."""
    collecte_auto_env = os.environ.get("COLLECTE_AUTO", "").strip()
    if collecte_auto_env and collecte_auto_env.lower() != "oui":
        print(f"COLLECTE_AUTO={collecte_auto_env!r} != 'oui' : arrêt propre de la boucle automatique.")
        return 0

    depot_cible = depot or os.environ.get("DEPOT") or os.environ.get("GITHUB_REPOSITORY") or ""
    if not depot_cible:
        print("Dépôt cible manquant (DEPOT / GITHUB_REPOSITORY).", file=sys.stderr)
        return 1

    if debut is None:
        debut_env = os.environ.get("DEBUT", "").strip()
        debut = int(debut_env) if debut_env.isdigit() else int(time.time())

    if intervalle_s is None:
        intervalle_env = os.environ.get("INTERVALLE_S", "").strip()
        intervalle_s = int(intervalle_env) if intervalle_env.isdigit() else INTERVALLE_DEFAUT_S
    intervalle_s = max(60, int(intervalle_s))

    ref_cible = ref or os.environ.get("REF") or os.environ.get("GITHUB_REF_NAME") or "main"
    run_id_actuel = (
        str(run_id)
        if run_id is not None
        else (os.environ.get("RUN_ID") or os.environ.get("GITHUB_RUN_ID") or "")
    )

    cible = debut + intervalle_s - MARGE_S
    attente = max(0.0, cible - time.time())
    if attente > 0:
        print(f"Attente de {attente:.0f}s avant la prochaine relance de {WORKFLOW}...", flush=True)
        time.sleep(attente)

    max_tentatives = 1 + len(DELAIS_RETRY)
    for tentative in range(1, max_tentatives + 1):
        actif, categorie, erreur = workflow_actif(depot_cible)
        if categorie == 0 and not actif:
            print(f"Workflow {WORKFLOW} non actif ({erreur}) : pas de relance.")
            return 0

        cree_actuel = ""
        if categorie == 0 and run_id_actuel:
            cree_actuel, categorie, erreur = date_creation_run(depot_cible, run_id_actuel)

        if categorie == 0:
            deja_recent, categorie, erreur = existe_plus_recent(depot_cible, run_id_actuel, cree_actuel)
            if categorie == 0 and deja_recent:
                print(f"Un lancement plus récent de {WORKFLOW} existe déjà : relance ignorée.")
                return 0

        if categorie == 0:
            cree_ref = cree_actuel or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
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
                print(f"Cycle suivant lancé sur {depot_cible} ({ref_cible}).", flush=True)
                return verifier_demarrage(
                    depot_cible,
                    ref_cible,
                    cree_ref,
                    run_id_actuel,
                    poll_s=poll_s,
                )
            erreur = _erreur_cmd(res, "Échec de gh workflow run")
            categorie = classer(erreur)

        print(f"Erreur relance {WORKFLOW} (tentative {tentative}/{max_tentatives}) : {erreur}", flush=True)
        if categorie == ARRET_PROPRE:
            print(f"Arrêt propre lors du déclenchement de {WORKFLOW} : {erreur}")
            return 0
        if categorie == ECHEC:
            print(f"::error::Relance refusée par l'API GitHub ({erreur}).", file=sys.stderr, flush=True)
            return 1
        if tentative < max_tentatives:
            delai = DELAIS_RETRY[tentative - 1]
            print(f"Erreur passagère — nouvel essai dans {delai}s...", flush=True)
            time.sleep(delai)
            continue

        print(f"::error::Échec définitif relance {WORKFLOW} après {max_tentatives} essais : {erreur}", file=sys.stderr)
        return 1

    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Relance automatique du cycle 10 min.")
    parser.add_argument("--depot", default=None)
    parser.add_argument("--debut", type=int, default=None)
    parser.add_argument("--intervalle", type=int, default=None)
    parser.add_argument("--ref", default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--poll-s", type=int, default=60)
    args = parser.parse_args(argv)
    return relancer(
        depot=args.depot,
        debut=args.debut,
        intervalle_s=args.intervalle,
        ref=args.ref,
        run_id=args.run_id,
        poll_s=args.poll_s,
    )


if __name__ == "__main__":
    raise SystemExit(main())
