"""Registre des 9 stratégies simulées du laboratoire."""
from __future__ import annotations

from . import (
    combo_freebets_outrights,
    derives_modeles,
    live_pauses,
    mutualise_fdj,
    mutualise_pmu_place,
    mutualise_pmu_turf,
    props_us,
    regles_speciales,
    steam_tardif,
)

STRATEGIES = [
    mutualise_fdj,
    mutualise_pmu_turf,
    mutualise_pmu_place,
    derives_modeles,
    props_us,
    regles_speciales,
    live_pauses,
    steam_tardif,
    combo_freebets_outrights,
]
