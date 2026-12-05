"""Registre des 9 stratégies simulées du laboratoire."""
from __future__ import annotations

from . import (
    combo_freebets_outrights,
    derives_modeles,
    live_pauses,
    mutualise_fdj,
    mutualise_pmu_turf,
    news_shocks,
    props_us,
    regles_speciales,
    sgp_correlation,
)

STRATEGIES = [
    mutualise_fdj,
    mutualise_pmu_turf,
    derives_modeles,
    props_us,
    regles_speciales,
    sgp_correlation,
    live_pauses,
    news_shocks,
    combo_freebets_outrights,
]
