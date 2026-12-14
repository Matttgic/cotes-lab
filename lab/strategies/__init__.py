"""Registre des stratégies simulées du laboratoire (actives uniquement dans STRATEGIES ; anciennes versions archivées)."""
from __future__ import annotations

from ..config import STRATEGIES_META
from . import (
    combo_freebets_outrights,
    derives_modeles,
    live_pauses,
    live_pauses_v2,
    mutualise_fdj,
    mutualise_fdj_v2,
    mutualise_pmu_place,
    mutualise_pmu_place_v2,
    mutualise_pmu_turf,
    mutualise_pmu_turf_v2,
    props_us,
    props_us_v2,
    regles_speciales,
    steam_tardif,
)

STRATEGIES_TOUTES = [
    mutualise_fdj,
    mutualise_fdj_v2,
    mutualise_pmu_turf,
    mutualise_pmu_turf_v2,
    mutualise_pmu_place,
    mutualise_pmu_place_v2,
    derives_modeles,
    props_us,
    props_us_v2,
    regles_speciales,
    live_pauses,
    live_pauses_v2,
    steam_tardif,
    combo_freebets_outrights,
]

STRATEGIES = [m for m in STRATEGIES_TOUTES if STRATEGIES_META[m.ID].active]
