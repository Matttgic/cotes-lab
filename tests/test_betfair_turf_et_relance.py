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
                {"databaseId": 1002, "status": "queued"},
                {"databaseId": 1000, "status": "in_progress"},
            ]),
            stderr="",
        )

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_run_newer)
    assert relancer_cycle.existe_plus_recent("Matttgic/cotes-lab", "1000") is True
    assert relancer_cycle.existe_plus_recent("Matttgic/cotes-lab", "1002") is False

    def fake_run_fail(cmd, **_kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="network timeout")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_run_fail)
    assert relancer_cycle.existe_plus_recent("Matttgic/cotes-lab", "1000") is False


def test_relancer_cycle_arret_et_retry(monkeypatch):
    monkeypatch.setattr(relancer_cycle.time, "sleep", lambda _s: None)
    appels = []

    def fake_run_dispatch(cmd, **_kwargs):
        appels.append(cmd)
        if cmd[:3] == ["gh", "api", "repos/Matttgic/cotes-lab/actions/variables/COLLECTE_AUTO"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="oui\n", stderr="")
        if cmd[:3] == ["gh", "run", "list"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout='[{"databaseId": 500, "status": "in_progress"}]', stderr=""
            )
        if cmd[:3] == ["gh", "workflow", "run"]:
            if len([c for c in appels if c[:3] == ["gh", "workflow", "run"]]) == 1:
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="HTTP 503 Service Unavailable")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="unexpected")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_run_dispatch)
    rc = relancer_cycle.relancer(
        depot="Matttgic/cotes-lab",
        debut=0,
        intervalle_s=900,
        ref="main",
        run_id="500",
    )
    assert rc == 0
    assert len([c for c in appels if c[:3] == ["gh", "workflow", "run"]]) == 2

    # Arrêt propre si COLLECTE_AUTO != oui
    def fake_run_off(cmd, **_kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="non\n", stderr="")

    monkeypatch.setattr(relancer_cycle.subprocess, "run", fake_run_off)
    assert relancer_cycle.relancer(depot="Matttgic/cotes-lab", debut=0, intervalle_s=900, run_id="500") == 0
