"""Relance automatique, surveillance mutuelle et reprise fiable des workflows cycle.yml et surveillance.yml."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
import re
import subprocess
import sys
import time

WORKFLOW = "cycle.yml"
WORKFLOW_SURVEILLANCE = "surveillance.yml"
MARGE_S = 30
INTERVALLE_DEFAUT_S = 300
INTERVALLE_SURVEILLANCE_S = 900
SEUIL_INACTIVITE_SURVEILLANCE_S = 720
SEUIL_SURVEILLANCE_MORTE_S = 1800
FANTOME_MINUTES = 3
FANTOME_SECONDES = FANTOME_MINUTES * 60
DELAIS_RETRY = (20, 40, 60, 80, 100)
# Backoff progressif en cas de panne passagère GitHub Actions (~50 min d'endurance)
DELAIS_BACKOFF_FANTOME_S = (0, 60, 120, 180, 240, 300, 300, 300)

ARRET_PROPRE = 10
ECHEC = 11
PASSAGER = 12

_STATUTS_ACTIFS = {"queued", "in_progress", "waiting", "pending", "requested"}
_STATUTS_ATTENTE = {"queued", "waiting", "pending", "requested"}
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


def _parse_iso_epoch(ts: str) -> float | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def workflow_actif(depot: str, *, workflow: str = WORKFLOW) -> tuple[bool, int, str]:
    """Vérifie via l'API Actions que le workflow cible est actif (autorisé avec actions: write)."""
    res = _executer_gh(
        [
            "api",
            f"repos/{depot}/actions/workflows/{workflow}",
            "--jq",
            ".state",
        ]
    )
    if res.returncode == 0:
        etat = (res.stdout or "").strip()
        if etat and etat != "active":
            return False, 0, etat
        return True, 0, ""
    err = _erreur_cmd(res, f"Impossible de lire l'état du workflow {workflow}")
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


def lister_runs(depot: str, *, workflow: str = WORKFLOW, limit: int = 20) -> tuple[list[dict], int, str]:
    """Liste les dernières exécutions d'un workflow via gh CLI."""
    res = _executer_gh(
        [
            "run",
            "list",
            "--repo",
            depot,
            "--workflow",
            workflow,
            "--limit",
            str(limit),
            "--json",
            "databaseId,createdAt,status,conclusion",
        ]
    )
    if res.returncode != 0:
        err = _erreur_cmd(res, f"Impossible de lister les runs de {workflow}")
        return [], classer(err), err
    try:
        runs = json.loads(res.stdout or "[]")
    except json.JSONDecodeError:
        return [], PASSAGER, "Réponse JSON invalide de gh run list"
    if not isinstance(runs, list):
        return [], PASSAGER, "Format inattendu de gh run list"
    return [r for r in runs if isinstance(r, dict)], 0, ""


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


def _est_run_fantome(depot: str, run: dict, *, maintenant: float | None = None) -> bool:
    """Retourne True si le run est bloqué en file sans aucun job depuis >= FANTOME_SECONDES."""
    statut = str(run.get("status") or "").lower()
    if statut not in _STATUTS_ATTENTE:
        return False
    run_id = str(run.get("databaseId") or "").strip()
    if not run_id:
        return False
    ts = _parse_iso_epoch(str(run.get("createdAt") or ""))
    if ts is None:
        return False
    now = time.time() if maintenant is None else maintenant
    if (now - ts) < FANTOME_SECONDES:
        return False
    return sans_job(depot, run_id)


def _run_vraiment_demarre(statut: str, conclusion: str) -> bool:
    if statut == "in_progress":
        return True
    if statut == "completed" and conclusion not in _CONCLUSIONS_IGNOREES:
        return True
    return False


def inspecter_plus_recent(
    depot: str,
    run_id_actuel: str,
    cree_actuel: str = "",
    *,
    workflow: str = WORKFLOW,
    maintenant: float | None = None,
) -> tuple[str, int, str]:
    """Inspecte s'il existe un run plus récent : 'demarre', 'en_attente' (récent sans job) ou 'aucun'."""
    runs, code, err = lister_runs(depot, workflow=workflow, limit=20)
    if code != 0:
        return "aucun", code, err

    try:
        id_actuel = int(str(run_id_actuel).strip()) if run_id_actuel else None
    except ValueError:
        id_actuel = None

    now = time.time() if maintenant is None else maintenant
    trouve_attente = False

    for run in runs:
        concl = str(run.get("conclusion") or "").lower()
        if concl in _CONCLUSIONS_IGNOREES:
            continue
        run_id = run.get("databaseId")
        if run_id_actuel and str(run_id or "") == str(run_id_actuel):
            continue
        cree = str(run.get("createdAt") or "")
        statut = str(run.get("status") or "").lower()

        est_plus_recent = False
        if cree_actuel:
            est_plus_recent = bool(cree and cree > cree_actuel)
        elif id_actuel is not None and isinstance(run_id, int):
            est_plus_recent = run_id > id_actuel
        elif statut in _STATUTS_ACTIFS:
            est_plus_recent = True

        if not est_plus_recent:
            continue

        if statut in _STATUTS_ATTENTE:
            rid_str = str(run_id or "").strip()
            if rid_str and sans_job(depot, rid_str):
                ts = _parse_iso_epoch(cree)
                if ts is not None and (now - ts) >= FANTOME_SECONDES:
                    continue
                trouve_attente = True
                continue
            return "demarre", 0, ""

        return "demarre", 0, ""

    if trouve_attente:
        return "en_attente", 0, ""
    return "aucun", 0, ""


def existe_plus_recent(
    depot: str,
    run_id_actuel: str,
    cree_actuel: str = "",
    *,
    workflow: str = WORKFLOW,
    maintenant: float | None = None,
) -> tuple[bool, int, str]:
    """Retourne (existe, code_erreur, message) en ignorant les runs fantômes et annulés."""
    etat, code, err = inspecter_plus_recent(
        depot,
        run_id_actuel,
        cree_actuel,
        workflow=workflow,
        maintenant=maintenant,
    )
    if code != 0:
        return False, code, err
    return etat in ("demarre", "en_attente"), 0, ""


def etat_dernier_apres(
    depot: str,
    cree_ref: str,
    run_id_actuel: str = "",
    *,
    workflow: str = WORKFLOW,
) -> tuple[str, str, str]:
    """Renvoie (id, status, conclusion) d'un run démarré après cree_ref, sinon du plus récent."""
    runs, code, _err = lister_runs(depot, workflow=workflow, limit=15)
    if code != 0:
        return "", "inconnu", ""

    try:
        id_actuel = int(str(run_id_actuel).strip()) if run_id_actuel else None
    except ValueError:
        id_actuel = None

    candidats: list[dict] = []
    for run in runs:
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
    # Si un essai précédent a finalement démarré (in_progress ou terminé normalement), le signaler en priorité.
    for cand in candidats:
        st = str(cand.get("status") or "inconnu").lower()
        concl = str(cand.get("conclusion") or "").lower()
        if _run_vraiment_demarre(st, concl):
            return str(cand.get("databaseId") or ""), st, concl

    dernier = candidats[0]
    return (
        str(dernier.get("databaseId") or ""),
        str(dernier.get("status") or "inconnu").lower(),
        str(dernier.get("conclusion") or "").lower(),
    )


def _statut_est_demarre(depot: str, ident: str, statut: str, conclusion: str) -> bool:
    if not ident or statut == "inconnu":
        return False
    if conclusion in _CONCLUSIONS_IGNOREES:
        return False
    if statut in _STATUTS_ATTENTE and sans_job(depot, ident):
        return False
    return True


def _attendre_backoff_avec_verification(
    depot: str,
    cree_ref: str,
    run_id_actuel: str,
    backoff_s: int,
    *,
    workflow: str = WORKFLOW,
    poll_s: int = 30,
) -> bool:
    """Attend backoff_s par tranches en vérifiant si un run précédent s'est réveillé entre-temps."""
    if backoff_s <= 0 or poll_s <= 0:
        return False
    print(
        f"Pause progressive de {backoff_s}s avant la prochaine tentative de relance de {workflow}...",
        flush=True,
    )
    restant = backoff_s
    while restant > 0:
        tranche = min(poll_s, restant)
        time.sleep(tranche)
        restant -= tranche
        ident, statut, conclusion = etat_dernier_apres(depot, cree_ref, run_id_actuel, workflow=workflow)
        if _statut_est_demarre(depot, ident, statut, conclusion):
            print(
                f"Une exécution précédente de {workflow} a finalement démarré ({conclusion or statut}).",
                flush=True,
            )
            return True
    return False


def verifier_demarrage(
    depot: str,
    ref: str,
    cree_ref: str,
    run_id_actuel: str = "",
    *,
    workflow: str = WORKFLOW,
    poll_s: int = 30,
    max_relances: int | None = None,
    delais_backoff: tuple[int, ...] = DELAIS_BACKOFF_FANTOME_S,
) -> int:
    """Contrôle que l'exécution suivante démarre réellement et relance avec backoff progressif."""
    limite = len(delais_backoff) if max_relances is None else max_relances
    tours_fantome = (
        FANTOME_MINUTES
        if poll_s <= 0
        else max(1, (FANTOME_SECONDES + poll_s - 1) // poll_s)
    )
    relances = 0
    attente = 0
    while True:
        if poll_s > 0:
            time.sleep(poll_s)
        attente += 1
        ident, statut, conclusion = etat_dernier_apres(depot, cree_ref, run_id_actuel, workflow=workflow)
        if conclusion in _CONCLUSIONS_IGNOREES:
            motif = f"a échoué au démarrage ({conclusion})"
        elif statut in _STATUTS_ATTENTE and ident and sans_job(depot, ident):
            if attente < tours_fantome:
                continue
            duree_min = max(1, (attente * poll_s) // 60) if poll_s > 0 else attente
            motif = f"reste dans la file sans job depuis {duree_min} min (fantôme GitHub)"
        elif not ident or statut == "inconnu":
            if attente < tours_fantome:
                continue
            duree_min = max(1, (attente * poll_s) // 60) if poll_s > 0 else attente
            motif = f"n'apparaît pas dans les runs après {duree_min} min"
        else:
            print(f"Cycle suivant ({workflow}) démarré ({conclusion or statut}).", flush=True)
            return 0

        if relances >= limite:
            print(
                f"::error::L'exécution suivante de {workflow} {motif} malgré {limite} relances.",
                file=sys.stderr,
                flush=True,
            )
            return 1

        backoff_s = delais_backoff[min(relances, len(delais_backoff) - 1)] if delais_backoff else 0
        if _attendre_backoff_avec_verification(
            depot,
            cree_ref,
            run_id_actuel,
            backoff_s,
            workflow=workflow,
            poll_s=poll_s,
        ):
            return 0

        relances += 1
        print(
            f"::warning title=Relance::Le cycle suivant ({workflow}) {motif} : nouvelle relance ({relances}/{limite}).",
            flush=True,
        )
        res = _executer_gh(["workflow", "run", workflow, "--repo", depot, "--ref", ref])
        if res.returncode != 0:
            print(f"Avertissement lors de la relance de secours : {_erreur_cmd(res)}", flush=True)
        attente = 0


def assurer_surveillance_active(
    depot: str,
    ref: str,
    *,
    seuil_s: int = SEUIL_SURVEILLANCE_MORTE_S,
    maintenant: float | None = None,
) -> bool:
    """Réveille surveillance.yml si sa chaîne indépendante est inactive (best-effort, ne fait jamais échouer)."""
    actif, code, _err = workflow_actif(depot, workflow=WORKFLOW_SURVEILLANCE)
    if code != 0 or not actif:
        return False

    runs, code, _err = lister_runs(depot, workflow=WORKFLOW_SURVEILLANCE, limit=10)
    if code != 0:
        return False

    now = time.time() if maintenant is None else maintenant
    derniere_reelle_ts: float | None = None

    for run in runs:
        concl = str(run.get("conclusion") or "").lower()
        if concl in _CONCLUSIONS_IGNOREES:
            continue
        statut = str(run.get("status") or "").lower()
        if statut in _STATUTS_ACTIFS:
            if _est_run_fantome(depot, run, maintenant=now):
                continue
            return False
        if statut == "completed":
            ts = _parse_iso_epoch(str(run.get("createdAt") or ""))
            if ts is not None and (derniere_reelle_ts is None or ts > derniere_reelle_ts):
                derniere_reelle_ts = ts

    if derniere_reelle_ts is not None and (now - derniere_reelle_ts) < seuil_s:
        return False

    print(
        f"Chaîne {WORKFLOW_SURVEILLANCE} inactive (>= {seuil_s}s) : réveil du garde-fou indépendant.",
        flush=True,
    )
    res = _executer_gh(["workflow", "run", WORKFLOW_SURVEILLANCE, "--repo", depot, "--ref", ref])
    if res.returncode != 0:
        print(
            f"Avertissement : impossible de réveiller {WORKFLOW_SURVEILLANCE} ({_erreur_cmd(res)}).",
            flush=True,
        )
        return False
    return True


def verifier_et_reprendre_cycle(
    depot: str,
    ref: str,
    *,
    seuil_inactivite_s: int = SEUIL_INACTIVITE_SURVEILLANCE_S,
    poll_s: int = 30,
    max_relances: int = 4,
    maintenant: float | None = None,
) -> int:
    """Vérifie la santé de cycle.yml en ignorant les fantômes, et relance + vérifie le démarrage si arrêté."""
    max_tentatives = 1 + len(DELAIS_RETRY)
    runs: list[dict] = []

    for tentative in range(1, max_tentatives + 1):
        actif, categorie, erreur = workflow_actif(depot, workflow=WORKFLOW)
        if categorie == 0 and not actif:
            print(f"Workflow {WORKFLOW} non actif ({erreur}) : aucune relance.")
            return 0
        if categorie == 0:
            runs, categorie, erreur = lister_runs(depot, workflow=WORKFLOW, limit=20)
        if categorie == 0:
            break
        print(
            f"Erreur lecture état {WORKFLOW} (tentative {tentative}/{max_tentatives}) : {erreur}",
            flush=True,
        )
        if categorie == ARRET_PROPRE:
            return 0
        if categorie == ECHEC or tentative >= max_tentatives:
            print(f"::error::Surveillance impossible : {erreur}", file=sys.stderr, flush=True)
            return 1
        time.sleep(DELAIS_RETRY[tentative - 1])

    now = time.time() if maintenant is None else maintenant
    actives = 0
    derniere_reelle_ts: float | None = None
    cree_max = ""

    for run in runs:
        cree = str(run.get("createdAt") or "")
        if cree and cree > cree_max:
            cree_max = cree
        concl = str(run.get("conclusion") or "").lower()
        if concl in _CONCLUSIONS_IGNOREES:
            continue
        statut = str(run.get("status") or "").lower()
        rid = str(run.get("databaseId") or "")
        if statut in _STATUTS_ACTIFS:
            if _est_run_fantome(depot, run, maintenant=now):
                ts = _parse_iso_epoch(cree)
                age_s = int(now - ts) if ts is not None else 0
                print(f"Run {rid} queued sans job depuis {age_s}s : fantôme ignoré.", flush=True)
                continue
            actives += 1
        elif statut == "completed":
            ts = _parse_iso_epoch(cree)
            if ts is not None and (derniere_reelle_ts is None or ts > derniere_reelle_ts):
                derniere_reelle_ts = ts

    if actives > 0:
        print(f"Cycle déjà en cours ou en file ({actives} actif(s) réel(s)) : aucune relance.", flush=True)
        return 0

    if derniere_reelle_ts is not None:
        age = int(now - derniere_reelle_ts)
        if age < seuil_inactivite_s:
            print(
                f"Dernier cycle réel lancé il y a {age}s (< {seuil_inactivite_s}s) : délai normal.",
                flush=True,
            )
            return 0
        print(
            f"Aucun cycle actif réel et dernier cycle réel il y a {age}s (>= {seuil_inactivite_s}s) : relance de secours.",
            flush=True,
        )
    else:
        print(f"Aucun cycle réel trouvé : relance de secours de {WORKFLOW}.", flush=True)

    cree_ref = cree_max or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(max(0.0, now - 10.0)))

    for tentative in range(1, max_tentatives + 1):
        res = _executer_gh(["workflow", "run", WORKFLOW, "--repo", depot, "--ref", ref])
        if res.returncode == 0:
            print(f"Relance de secours de {WORKFLOW} envoyée sur {depot} ({ref}).", flush=True)
            return verifier_demarrage(
                depot,
                ref,
                cree_ref,
                "",
                workflow=WORKFLOW,
                poll_s=poll_s,
                max_relances=max_relances,
            )
        erreur = _erreur_cmd(res, f"Échec de gh workflow run {WORKFLOW}")
        categorie = classer(erreur)
        print(
            f"Erreur relance de secours {WORKFLOW} (tentative {tentative}/{max_tentatives}) : {erreur}",
            flush=True,
        )
        if categorie == ARRET_PROPRE:
            return 0
        if categorie == ECHEC or tentative >= max_tentatives:
            print(f"::error::Relance de secours échouée : {erreur}", file=sys.stderr, flush=True)
            return 1
        time.sleep(DELAIS_RETRY[tentative - 1])

    return 1


def relancer(
    *,
    depot: str | None = None,
    debut: int | None = None,
    intervalle_s: int | None = None,
    ref: str | None = None,
    run_id: str | None = None,
    workflow: str = WORKFLOW,
    poll_s: int = 30,
    reveiller_surveillance: bool = False,
) -> int:
    """Attend l'échéance puis déclenche la prochaine exécution du workflow cible sans lire actions/variables."""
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

    defaut_intervalle = INTERVALLE_SURVEILLANCE_S if workflow == WORKFLOW_SURVEILLANCE else INTERVALLE_DEFAUT_S
    if intervalle_s is None:
        intervalle_env = os.environ.get("INTERVALLE_S", "").strip()
        intervalle_s = int(intervalle_env) if intervalle_env.isdigit() else defaut_intervalle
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
        print(f"Attente de {attente:.0f}s avant la prochaine relance de {workflow}...", flush=True)
        time.sleep(attente)

    max_tentatives = 1 + len(DELAIS_RETRY)
    rc = 1
    for tentative in range(1, max_tentatives + 1):
        actif, categorie, erreur = workflow_actif(depot_cible, workflow=workflow)
        if categorie == 0 and not actif:
            print(f"Workflow {workflow} non actif ({erreur}) : pas de relance.")
            return 0

        cree_actuel = ""
        if categorie == 0 and run_id_actuel:
            cree_actuel, categorie, erreur = date_creation_run(depot_cible, run_id_actuel)

        if categorie == 0:
            etat_recent, categorie, erreur = inspecter_plus_recent(
                depot_cible,
                run_id_actuel,
                cree_actuel,
                workflow=workflow,
            )
            if categorie == 0 and etat_recent == "demarre":
                print(f"Un lancement plus récent de {workflow} existe déjà : relance ignorée.")
                rc = 0
                break
            if categorie == 0 and etat_recent == "en_attente":
                print(
                    f"Un lancement plus récent de {workflow} est en attente sans job : contrôle du démarrage...",
                    flush=True,
                )
                cree_ref = cree_actuel or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(max(0.0, time.time() - 5.0)))
                rc = verifier_demarrage(
                    depot_cible,
                    ref_cible,
                    cree_ref,
                    run_id_actuel,
                    workflow=workflow,
                    poll_s=poll_s,
                )
                break

        if categorie == 0:
            cree_ref = cree_actuel or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(max(0.0, time.time() - 5.0)))
            res = _executer_gh(
                [
                    "workflow",
                    "run",
                    workflow,
                    "--repo",
                    depot_cible,
                    "--ref",
                    ref_cible,
                ]
            )
            if res.returncode == 0:
                print(f"Cycle suivant ({workflow}) lancé sur {depot_cible} ({ref_cible}).", flush=True)
                rc = verifier_demarrage(
                    depot_cible,
                    ref_cible,
                    cree_ref,
                    run_id_actuel,
                    workflow=workflow,
                    poll_s=poll_s,
                )
                break
            erreur = _erreur_cmd(res, "Échec de gh workflow run")
            categorie = classer(erreur)

        print(f"Erreur relance {workflow} (tentative {tentative}/{max_tentatives}) : {erreur}", flush=True)
        if categorie == ARRET_PROPRE:
            print(f"Arrêt propre lors du déclenchement de {workflow} : {erreur}")
            return 0
        if categorie == ECHEC:
            print(f"::error::Relance refusée par l'API GitHub ({erreur}).", file=sys.stderr, flush=True)
            return 1
        if tentative < max_tentatives:
            delai = DELAIS_RETRY[tentative - 1]
            print(f"Erreur passagère — nouvel essai dans {delai}s...", flush=True)
            time.sleep(delai)
            continue

        print(f"::error::Échec définitif relance {workflow} après {max_tentatives} essais : {erreur}", file=sys.stderr)
        return 1

    if reveiller_surveillance and workflow == WORKFLOW:
        assurer_surveillance_active(depot_cible, ref_cible)

    return rc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Relance automatique (5 min) et surveillance mutuelle.")
    parser.add_argument("--mode", choices=("relancer", "surveillance"), default="relancer")
    parser.add_argument("--workflow", default=WORKFLOW)
    parser.add_argument("--depot", default=None)
    parser.add_argument("--debut", type=int, default=None)
    parser.add_argument("--intervalle", type=int, default=None)
    parser.add_argument("--ref", default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--poll-s", type=int, default=30)
    parser.add_argument("--seuil-s", type=int, default=SEUIL_INACTIVITE_SURVEILLANCE_S)
    parser.add_argument("--reveiller-surveillance", action="store_true")
    args = parser.parse_args(argv)

    if args.mode == "surveillance":
        depot_cible = args.depot or os.environ.get("DEPOT") or os.environ.get("GITHUB_REPOSITORY") or ""
        if not depot_cible:
            print("Dépôt cible manquant (DEPOT / GITHUB_REPOSITORY).", file=sys.stderr)
            return 1
        ref_cible = args.ref or os.environ.get("REF") or os.environ.get("GITHUB_REF_NAME") or "main"
        return verifier_et_reprendre_cycle(
            depot_cible,
            ref_cible,
            seuil_inactivite_s=args.seuil_s,
            poll_s=args.poll_s,
        )

    return relancer(
        depot=args.depot,
        debut=args.debut,
        intervalle_s=args.intervalle,
        ref=args.ref,
        run_id=args.run_id,
        workflow=args.workflow,
        poll_s=args.poll_s,
        reveiller_surveillance=args.reveiller_surveillance,
    )


if __name__ == "__main__":
    raise SystemExit(main())
