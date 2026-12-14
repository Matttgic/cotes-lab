"""Registre des stratégies simulées du laboratoire (9 V1 de base + 5 challengers V2 en comparatif)."""
from __future__ import annotations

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

STRATEGIES = [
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
