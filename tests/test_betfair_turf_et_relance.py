"""Tests du flux Betfair Exchange Hippique et du script d'auto-relance 15 min."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from lab.sources.pmu_turf import _nettoyer_nom_cheval, parser_bymarket_betfair_turf
from lab.strategies import mutualise_pmu_turf

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import relancer_cycle  # noqa: E402


def _iso(heures: float = 0.25) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=heures)).isoformat(timespec="seconds")


def test_nettoyer_nom_cheval():
    assert _nettoyer_nom_cheval("1. Kelso (GB)") == "Kelso"
    assert _nettoyer_nom_cheval("12) Ouragan de la Côte (FR) ") == "Ouragan de la Côte"
    assert _nettoyer_nom_cheval("  Blue   Moon (IRE) (FR) ") == "Blue Moon"
    assert _nettoyer_nom_cheval(None) == ""


def test_parser_bymarket_betfair_turf_normalise_et_filtre():
    depart = _iso(0.3)
    doc = {
        "eventTypes": [
            {
                "eventId": 7,
                "eventNodes": [
                    {
                        "eventId": 33001122,
                        "event": {
                            "venue": "Newcastle",
                            "countryCode": "GB",
                            "openDate": depart,
                        },
                        "marketNodes": [
                            {
                                "marketId": "1.23456789",
                                "state": {"status": "OPEN", "inplay": False, "totalMatched": 14288.8},
                                "description": {"marketTime": depart, "marketName": "7f Hcap"},
                                "runners": [
                                    {
                                        "selectionId": 101,
                                        "state": {"status": "ACTIVE"},
                                        "description": {"runnerName": "1. Silver Arrow (GB)"},
                                        "exchange": {
                                            "availableToBack": [{"price": 2.9}],
                                            "availableToLay": [{"price": 3.1}],
                                        },
                                    },
                                    {
                                        "selectionId": 102,
                                        "state": {"status": "ACTIVE"},
                                        "description": {"runnerName": "2. Dark Horse (IRE)"},
                                        "exchange": {
                                            "availableToBack": [{"price": 2.4}],
                                            "availableToLay": [{"price": 2.6}],
                                        },
                                    },
                                    {
                                        "selectionId": 103,
                                        "state": {"status": "ACTIVE"},
                                        "description": {"runnerName": "3. Long Shot (FR)"},
                                        "exchange": {
                                            "availableToBack": [{"price": 3.4}],
                                            "availableToLay": [{"price": 3.6}],
                                        },
                                    },
                                    {
                                        # Écart trop large (> 25 %) -> exclu
                                        "selectionId": 104,
                                        "state": {"status": "ACTIVE"},
                                        "description": {"runnerName": "4. Wide Spread (GB)"},
                                        "exchange": {
                                            "availableToBack": [{"price": 10.0}],
                                            "availableToLay": [{"price": 15.0}],
                                        },
                                    },
                                    {
                                        # Non-partant -> exclu
                                        "selectionId": 105,
                                        "state": {"status": "REMOVED"},
                                        "description": {"runnerName": "5. Non Runner (GB)"},
                                        "exchange": {
                                            "availableToBack": [{"price": 4.0}],
                                            "availableToLay": [{"price": 4.2}],
                                        },
                                    },
                                ],
                            },
                            {
                                # En direct -> exclu
                                "marketId": "1.99999999",
                                "state": {"status": "OPEN", "inplay": True, "totalMatched": 50000.0},
                                "description": {"marketTime": depart, "marketName": "Live Race"},
                                "runners": [
                                    {
                                        "selectionId": 201,
                                        "state": {"status": "ACTIVE"},
                                        "description": {"runnerName": "1. Live Runner"},
                                        "exchange": {
                                            "availableToBack": [{"price": 2.0}],
                                            "availableToLay": [{"price": 2.02}],
                                        },
                                    }
                                ],
                            },
                        ],
                    }
                ],
            }
        ]
    }

    res = parser_bymarket_betfair_turf(doc)
    assert len(res) == 1
    mkt = res[0]
    assert mkt["market_id"] == "1.23456789"
    assert mkt["venue"] == "Newcastle"
    assert mkt["total_matched"] == 14288.8
    assert [r["nom"] for r in mkt["runners"]] == ["Silver Arrow", "Dark Horse", "Long Shot"]
    somme_p = sum(r["proba_juste"] for r in mkt["runners"])
    assert 0.999 <= somme_p <= 1.001


def _course_pmu(depart_iso: str, hippodrome: str = "NEWCASTLE") -> dict:
    return {
        "date_pmu": "05122026",
        "reunion": 2,
        "course": 4,
        "pays": "GBR",
        "hippodrome": hippodrome,
        "libelle": "PRIX HANDICAP",
        "depart": depart_iso,
        "minutes_avant_depart": 18.0,
        "nb_partants": 5,
        "partants": [
            {"num": 1, "nom": "SILVER ARROW", "cote_direct": 4.4, "cote_ref": 4.3, "grosse_prise": False},
            {"num": 2, "nom": "DARK HORSE", "cote_direct": 2.5, "cote_ref": 2.5, "grosse_prise": False},
            {"num": 3, "nom": "LONG SHOT", "cote_direct": 3.6, "cote_ref": 3.5, "grosse_prise": False},
            {"num": 4, "nom": "OUTSIDER QUATRE", "cote_direct": 15.0, "cote_ref": 14.5, "grosse_prise": False},
            {"num": 5, "nom": "OUTSIDER CINQ", "cote_direct": 22.0, "cote_ref": 21.0, "grosse_prise": False},
        ],
    }


def test_mutualise_pmu_turf_appariement_betfair_heure_et_liquidite():
    deb = _iso(0.3)
    deb_loin = _iso(3.3)
    runners_bf = [
        {"nom": "Silver Arrow", "proba_juste": 0.34, "back": 2.8, "lay": 2.9},
        {"nom": "Dark Horse", "proba_juste": 0.39, "back": 2.5, "lay": 2.6},
        {"nom": "Long Shot", "proba_juste": 0.27, "back": 3.6, "lay": 3.7},
    ]

    # 1. Course appariée dans ±20 min et liquidité >= 150 -> signal émis avec champs Betfair
    ctx_ok = {
        "pmu_turf": {
            "courses": [_course_pmu(deb)],
            "betfair_turf": [
                {
                    "market_id": "1.111",
                    "venue": "Newcastle",
                    "start_time": deb,
                    "total_matched": 6200.0,
                    "runners": runners_bf,
                }
            ],
        }
    }
    paris_ok = mutualise_pmu_turf.detecter(ctx_ok)
    assert len(paris_ok) == 1
    assert paris_ok[0]["issue"] == "1"
    assert paris_ok[0]["betfair_cote"] == round(1.0 / 0.34, 2)
    assert paris_ok[0]["betfair_matched"] == 6200.0

    # 2. Même nom de cheval mais course à 3 h d'écart -> rejeté
    ctx_heure = {
        "pmu_turf": {
            "courses": [_course_pmu(deb)],
            "betfair_turf": [
                {
                    "market_id": "1.222",
                    "venue": "Newcastle",
                    "start_time": deb_loin,
                    "total_matched": 6200.0,
                    "runners": runners_bf,
                }
            ],
        }
    }
    assert mutualise_pmu_turf.detecter(ctx_heure) == []

    # 3. Liquidité Betfair < 150 -> rejeté
    ctx_liq = {
        "pmu_turf": {
            "courses": [_course_pmu(deb)],
            "betfair_turf": [
                {
                    "market_id": "1.333",
                    "venue": "Newcastle",
                    "start_time": deb,
                    "total_matched": 85.0,
                    "runners": runners_bf,
                }
            ],
        }
    }
    assert mutualise_pmu_turf.detecter(ctx_liq) == []


def test_relancer_cycle_classer_et_existe_plus_recent(monkeypatch):
    assert relancer_cycle.classer("HTTP 422: workflow does not have workflow_dispatch") == relancer_cycle.ARRET_PROPRE
    assert relancer_cycle.classer("workflow cycle.yml is disabled") == relancer_cycle.ARRET_PROPRE
    assert relancer_cycle.classer("HTTP 502 Bad Gateway") == relancer_cycle.PASSAGER
    assert relancer_cycle.classer("API rate limit exceeded (429)") == relancer_cycle.PASSAGER
    assert relancer_cycle.classer("connection timed out") == relancer_cycle.PASSAGER
    assert relancer_cycle.classer("HTTP 403 Forbidden") == relancer_cycle.ECHEC

    def fake_run_newer(cmd, **_kwargs):
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout=json.dumps([
                {"databaseId": 1004, "createdAt": "2026-12-05T18:20:00Z", "status": "completed", "conclusion": "cancelled"},
                {"databaseId": 1003, "createdAt": "2026-12-05T18:19:00Z", "status": "completed", "conclusion": "startup_failure"},
                {"databaseId": 1002, "createdAt": "2026-12-05T18:18:00Z", "status": "queued", "conclusion": None},
                {"databaseId": 1000, "createdAt": "2026-12-05T18:00:00Z", "status": "in_progress", "conclusion": None},
            ]),
            stderr="",
        )

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_run_newer)
    assert relancer_cycle.existe_plus_recent("Matttgic/cotes-lab", "1000", "2026-12-05T18:00:00Z") == (True, 0, "")
    assert relancer_cycle.existe_plus_recent("Matttgic/cotes-lab", "1002", "2026-12-05T18:18:00Z") == (False, 0, "")

    # Si gh échoue, l'erreur est propagée au lieu d'être avalée silencieusement
    def fake_run_fail(cmd, **_kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="network timeout")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_run_fail)
    existe, code, err = relancer_cycle.existe_plus_recent("Matttgic/cotes-lab", "1000")
    assert existe is False
    assert code == relancer_cycle.PASSAGER
    assert "timeout" in err


def test_relancer_cycle_arret_et_retry(monkeypatch):
    monkeypatch.setattr(relancer_cycle.time, "sleep", lambda _s: None)
    monkeypatch.delenv("COLLECTE_AUTO", raising=False)
    appels = []

    def fake_run_dispatch(cmd, **_kwargs):
        appels.append(cmd)
        assert not any("actions/variables" in str(x) for x in cmd), "Ne doit jamais appeler actions/variables"
        if cmd[:3] == ["gh", "api", "repos/Matttgic/cotes-lab/actions/workflows/cycle.yml"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="active\n", stderr="")
        if cmd[:3] == ["gh", "api", "repos/Matttgic/cotes-lab/actions/runs/500"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="2026-12-05T18:00:00Z\n", stderr="")
        if cmd[:3] == ["gh", "run", "list"]:
            nb_dispatches = len([c for c in appels if c[:3] == ["gh", "workflow", "run"]])
            if nb_dispatches >= 2:
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    stdout=json.dumps([
                        {"databaseId": 501, "createdAt": "2026-12-05T18:14:35Z", "status": "in_progress", "conclusion": None},
                        {"databaseId": 500, "createdAt": "2026-12-05T18:00:00Z", "status": "completed", "conclusion": "success"},
                    ]),
                    stderr="",
                )
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps([
                    {"databaseId": 500, "createdAt": "2026-12-05T18:00:00Z", "status": "completed", "conclusion": "success"}
                ]),
                stderr="",
            )
        if cmd[:3] == ["gh", "workflow", "run"]:
            if len([c for c in appels if c[:3] == ["gh", "workflow", "run"]]) == 1:
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="HTTP 503 Service Unavailable")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=f"unexpected cmd: {cmd}")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_run_dispatch)
    rc = relancer_cycle.relancer(
        depot="Matttgic/cotes-lab",
        debut=0,
        intervalle_s=900,
        ref="main",
        run_id="500",
        poll_s=0,
    )
    assert rc == 0
    assert len([c for c in appels if c[:3] == ["gh", "workflow", "run"]]) == 2

    # Arrêt propre si COLLECTE_AUTO env != oui
    monkeypatch.setenv("COLLECTE_AUTO", "non")
    appels.clear()
    assert relancer_cycle.relancer(depot="Matttgic/cotes-lab", debut=0, intervalle_s=900, run_id="500", poll_s=0) == 0
    assert appels == []


def test_verifier_demarrage_fantome_et_startup_failure(monkeypatch):
    # Cas 1 : startup_failure -> relance puis succès
    dispatches = []
    etats_startup = iter([
        ("701", "completed", "startup_failure"),
        ("702", "in_progress", ""),
    ])
    monkeypatch.setattr(relancer_cycle, "etat_dernier_apres", lambda *_a, **_kw: next(etats_startup))
    monkeypatch.setattr(
        relancer_cycle,
        "_executer_gh",
        lambda args: dispatches.append(args) or subprocess.CompletedProcess(args, 0, stdout="", stderr=""),
    )
    rc1 = relancer_cycle.verifier_demarrage("Matttgic/cotes-lab", "main", "2026-12-05T18:00:00Z", "700", poll_s=0)
    assert rc1 == 0
    assert len(dispatches) == 1

    # Cas 2 : fantôme (queued avec 0 job pendant FANTOME_MINUTES tours) -> relance puis démarre
    dispatches.clear()
    etats_fantome = iter([
        ("801", "queued", ""),
        ("801", "queued", ""),
        ("801", "queued", ""),
        ("802", "in_progress", ""),
    ])
    monkeypatch.setattr(relancer_cycle, "etat_dernier_apres", lambda *_a, **_kw: next(etats_fantome))
    monkeypatch.setattr(relancer_cycle, "sans_job", lambda *_a, **_kw: True)
    rc2 = relancer_cycle.verifier_demarrage("Matttgic/cotes-lab", "main", "2026-12-05T18:00:00Z", "800", poll_s=0)
    assert rc2 == 0
    assert len(dispatches) == 1


def test_enrichir_pari_turf_betfair_vs_chute():
    from lab.pedagogie import enrichir_pari

    bf_hausse = enrichir_pari({
        "strategie": "mutualise_pmu_turf",
        "match_nom": "R4C3 AUTEUIL - MORGEX",
        "selection": "#1 MISTRAL MORIVIERE (Simple Gagnant)",
        "cote": 7.2,
        "cote_ref": 6.2,
        "ratio_chute": 0.86,
        "ev": 0.2414,
        "betfair_cote": 5.8,
        "betfair_matched": 2281.0,
    })
    assert "Betfair Exchange" in bf_hausse["explication_simple"]
    assert "5.80" in bf_hausse["explication_simple"]
    assert "montée de 6.20 à 7.20" in bf_hausse["explication_simple"]
    assert "Chute tardive" not in bf_hausse["explication_simple"]
    assert "pas une chute PMU" in bf_hausse["comment_jouer"]

    chute_pmu = enrichir_pari({
        "strategie": "mutualise_pmu_turf",
        "match_nom": "R3C5 MONT DE MARSAN - ESTAMPON",
        "selection": "#2 BALMORAL (Simple Gagnant)",
        "cote": 3.9,
        "cote_ref": 5.3,
        "ratio_chute": 1.36,
        "ev": 0.0732,
        "grosse_prise": True,
    })
    assert "Chute tardive" in chute_pmu["explication_simple"]
    assert "5.30 → 3.90" in chute_pmu["explication_simple"]
    assert "Grosse Prise PMU" in chute_pmu["explication_simple"]


def test_existe_plus_recent_ignore_fantome_et_detecte_attente(monkeypatch):
    # Maintenant = 2026-12-07T20:00:00Z
    now_ts = datetime(2026, 12, 7, 20, 0, 0, tzinfo=timezone.utc).timestamp()

    # 1. Run fantôme (queued > 3 min avec 0 job) ignoré
    def fake_fantome(cmd, **_kwargs):
        if cmd[:3] == ["gh", "run", "list"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps([
                    {"databaseId": 2002, "createdAt": "2026-12-07T19:50:00Z", "status": "queued", "conclusion": None},
                    {"databaseId": 2000, "createdAt": "2026-12-07T19:40:00Z", "status": "in_progress", "conclusion": None},
                ]),
                stderr="",
            )
        if cmd[:2] == ["gh", "api"] and "/jobs" in cmd[2]:
            return subprocess.CompletedProcess(cmd, 0, stdout="0\n", stderr="")
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_fantome)
    assert relancer_cycle.inspecter_plus_recent(
        "Matttgic/cotes-lab", "2000", "2026-12-07T19:40:00Z", maintenant=now_ts
    ) == ("aucun", 0, "")
    assert relancer_cycle.existe_plus_recent(
        "Matttgic/cotes-lab", "2000", "2026-12-07T19:40:00Z", maintenant=now_ts
    ) == (False, 0, "")

    # 2. Run récent (< 3 min) queued sans job -> 'en_attente' (à surveiller au lieu d'abandonner la chaîne)
    def fake_attente(cmd, **_kwargs):
        if cmd[:3] == ["gh", "run", "list"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps([
                    {"databaseId": 2003, "createdAt": "2026-12-07T19:59:00Z", "status": "queued", "conclusion": None},
                    {"databaseId": 2000, "createdAt": "2026-12-07T19:40:00Z", "status": "in_progress", "conclusion": None},
                ]),
                stderr="",
            )
        if cmd[:2] == ["gh", "api"] and "/jobs" in cmd[2]:
            return subprocess.CompletedProcess(cmd, 0, stdout="0\n", stderr="")
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_attente)
    assert relancer_cycle.inspecter_plus_recent(
        "Matttgic/cotes-lab", "2000", "2026-12-07T19:40:00Z", maintenant=now_ts
    ) == ("en_attente", 0, "")


def test_etat_dernier_apres_priorise_demarre_et_verifier_cancelled(monkeypatch):
    # etat_dernier_apres doit préférer un candidat plus ancien déjà 'in_progress' à un plus récent 'queued'
    def fake_multi(cmd, **_kwargs):
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout=json.dumps([
                {"databaseId": 3003, "createdAt": "2026-12-07T20:10:00Z", "status": "queued", "conclusion": None},
                {"databaseId": 3002, "createdAt": "2026-12-07T20:06:00Z", "status": "in_progress", "conclusion": None},
                {"databaseId": 3000, "createdAt": "2026-12-07T20:00:00Z", "status": "completed", "conclusion": "success"},
            ]),
            stderr="",
        )

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_multi)
    assert relancer_cycle.etat_dernier_apres("Matttgic/cotes-lab", "2026-12-07T20:00:00Z", "3000") == (
        "3002",
        "in_progress",
        "",
    )

    # verifier_demarrage doit relancer en cas de conclusion 'cancelled' (ne pas croire qu'il a démarré)
    dispatches = []
    etats = iter([
        ("3101", "completed", "cancelled"),
        ("3102", "in_progress", ""),
    ])
    monkeypatch.setattr(relancer_cycle, "etat_dernier_apres", lambda *_a, **_kw: next(etats))
    monkeypatch.setattr(
        relancer_cycle,
        "_executer_gh",
        lambda args: dispatches.append(args) or subprocess.CompletedProcess(args, 0, stdout="", stderr=""),
    )
    assert relancer_cycle.verifier_demarrage("Matttgic/cotes-lab", "main", "2026-12-07T20:00:00Z", "3100", poll_s=0) == 0
    assert len(dispatches) == 1

    # _attendre_backoff_avec_verification sort dès qu'un run précédent se réveille
    monkeypatch.setattr(relancer_cycle.time, "sleep", lambda _s: None)
    etats_bo = iter([
        ("3201", "queued", ""),
        ("3201", "in_progress", ""),
    ])
    monkeypatch.setattr(relancer_cycle, "etat_dernier_apres", lambda *_a, **_kw: next(etats_bo))
    monkeypatch.setattr(relancer_cycle, "sans_job", lambda *_a, **_kw: True)
    assert relancer_cycle._attendre_backoff_avec_verification(
        "Matttgic/cotes-lab", "2026-12-07T20:00:00Z", "3200", 120, poll_s=30
    ) is True


def test_surveillance_ignore_fantomes_et_relance_avec_verification(monkeypatch):
    monkeypatch.setattr(relancer_cycle.time, "sleep", lambda _s: None)
    now_ts = datetime(2026, 12, 7, 20, 0, 0, tzinfo=timezone.utc).timestamp()

    # Scénario réel du 7 déc : 3 runs fantômes récents (5-10 min) + dernier cycle réel il y a 50 min
    dispatches = []

    def fake_surv(cmd, **_kwargs):
        if cmd[:3] == ["gh", "api", "repos/Matttgic/cotes-lab/actions/workflows/cycle.yml"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="active\n", stderr="")
        if cmd[:3] == ["gh", "run", "list"]:
            runs = [
                {"databaseId": 4003, "createdAt": "2026-12-07T19:55:00Z", "status": "queued", "conclusion": None},
                {"databaseId": 4002, "createdAt": "2026-12-07T19:52:00Z", "status": "queued", "conclusion": None},
                {"databaseId": 4001, "createdAt": "2026-12-07T19:49:00Z", "status": "completed", "conclusion": "startup_failure"},
                {"databaseId": 4000, "createdAt": "2026-12-07T19:10:00Z", "status": "completed", "conclusion": "success"},
            ]
            if dispatches:
                runs.insert(0, {"databaseId": 4004, "createdAt": "2026-12-07T20:00:02Z", "status": "in_progress", "conclusion": None})
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(runs), stderr="")
        if cmd[:2] == ["gh", "api"] and "/jobs" in cmd[2]:
            return subprocess.CompletedProcess(cmd, 0, stdout="0\n", stderr="")
        if cmd[:3] == ["gh", "workflow", "run"]:
            dispatches.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_surv)
    rc = relancer_cycle.verifier_et_reprendre_cycle(
        "Matttgic/cotes-lab", "main", seuil_inactivite_s=720, poll_s=0, maintenant=now_ts
    )
    assert rc == 0
    assert len(dispatches) == 1
    assert dispatches[0][:4] == ["gh", "workflow", "run", "cycle.yml"]

    # Si un cycle réel est déjà in_progress -> aucune relance
    dispatches.clear()

    def fake_actif(cmd, **_kwargs):
        if cmd[:3] == ["gh", "api", "repos/Matttgic/cotes-lab/actions/workflows/cycle.yml"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="active\n", stderr="")
        if cmd[:3] == ["gh", "run", "list"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps([
                    {"databaseId": 4010, "createdAt": "2026-12-07T19:58:00Z", "status": "in_progress", "conclusion": None},
                ]),
                stderr="",
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_actif)
    assert relancer_cycle.verifier_et_reprendre_cycle(
        "Matttgic/cotes-lab", "main", seuil_inactivite_s=720, poll_s=0, maintenant=now_ts
    ) == 0
    assert dispatches == []


def test_assurer_surveillance_active_reveille_si_morte(monkeypatch):
    now_ts = datetime(2026, 12, 7, 20, 0, 0, tzinfo=timezone.utc).timestamp()
    dispatches = []

    def fake_morte(cmd, **_kwargs):
        if cmd[:3] == ["gh", "api", "repos/Matttgic/cotes-lab/actions/workflows/surveillance.yml"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="active\n", stderr="")
        if cmd[:3] == ["gh", "run", "list"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps([
                    {"databaseId": 5002, "createdAt": "2026-12-07T19:50:00Z", "status": "queued", "conclusion": None},
                    {"databaseId": 5001, "createdAt": "2026-12-07T09:01:00Z", "status": "completed", "conclusion": "success"},
                ]),
                stderr="",
            )
        if cmd[:2] == ["gh", "api"] and "/jobs" in cmd[2]:
            return subprocess.CompletedProcess(cmd, 0, stdout="0\n", stderr="")
        if cmd[:3] == ["gh", "workflow", "run"]:
            dispatches.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_morte)
    assert relancer_cycle.assurer_surveillance_active("Matttgic/cotes-lab", "main", maintenant=now_ts) is True
    assert len(dispatches) == 1
    assert dispatches[0][:4] == ["gh", "workflow", "run", "surveillance.yml"]

    # Si surveillance.yml a tourné il y a 10 min (< 30 min) -> aucun réveil
    dispatches.clear()

    def fake_vivante(cmd, **_kwargs):
        if cmd[:3] == ["gh", "api", "repos/Matttgic/cotes-lab/actions/workflows/surveillance.yml"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="active\n", stderr="")
        if cmd[:3] == ["gh", "run", "list"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps([
                    {"databaseId": 5010, "createdAt": "2026-12-07T19:50:00Z", "status": "completed", "conclusion": "success"},
                ]),
                stderr="",
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_vivante)
    assert relancer_cycle.assurer_surveillance_active("Matttgic/cotes-lab", "main", maintenant=now_ts) is False
    assert dispatches == []

