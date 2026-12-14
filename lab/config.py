"""Configuration centrale du laboratoire cotes-lab."""
from __future__ import annotations

from dataclasses import dataclass


BANKROLL_INITIALE = 1000.0
FRACTION_KELLY = 0.125        # Kelly 1/8 conservateur
PLAFOND_MISE_PCT = 0.03       # 3 % max par ticket simulé
MISE_FIXE_REF = 10.0          # Mise fixe de référence (pour comparaison ROI pur)
HORIZON_HEURES = 48.0         # Fenêtre pré-match par défaut

# Seuils d'évaluation statistique
SEUIL_N_JUGEABLE = 30
SEUIL_Z_PROMETTEUR = 1.5
SEUIL_Z_SOUS_PERF = -1.5

# Paramètres généraux des stratégies
ECART_MIN_DERIVES = 0.03      # +3 % EV min sur marchés dérivés Dixon-Coles / Markov
ECART_MIN_PROPS = 0.04        # +4 % EV min sur props US vs FR
ECART_MIN_LIVE_PAUSE = 0.04   # +4 % EV min sur live pendant pause confirmée
ECART_MIN_OUTRIGHT = 0.06     # +6 % EV min sur outrights Polymarket vs FR
ECART_MIN_SGP = 0.05          # +5 % EV min sur SGP / combinés corrélés
COTE_MIN = 1.15
COTE_MAX_STANDARD = 12.0
COTE_MAX_FREEBET = 25.0
COTE_MIN_FREEBET = 5.0


@dataclass(frozen=True)
class MetaStrategie:
    id: str
    nom: str
    categorie: str
    description: str
    limitation_anj: str
    mise_mode: str = "kelly_1_8"
    version: str = "v1"
    base_id: str | None = None


STRATEGIES_META: dict[str, MetaStrategie] = {
    "mutualise_fdj": MetaStrategie(
        id="mutualise_fdj",
        nom="Grilles Mutualisées (FDJ & Winamax)",
        categorie="Mutualisé",
        description="Grilles FDJ Loto Foot et Winamax (7/9/12) ciblées sur pactoles, reports et ratios contrariens Pinnacle vs public.",
        limitation_anj="Nulle (jeu mutualisé)",
        mise_mode="grille_unitaire",
    ),
    "mutualise_fdj_v2": MetaStrategie(
        id="mutualise_fdj_v2",
        nom="Grilles Mutualisées V2 (Discipliné H-2h)",
        categorie="Mutualisé",
        description="Version V2 plafonnée à 4 grilles diversifiées (Hamming ≥ 2) en fenêtre finale (≤ 4h FDJ / ≤ 2,5h Winamax) et ≥ 30 grilles publiques.",
        limitation_anj="Nulle (jeu mutualisé)",
        mise_mode="grille_unitaire",
        version="v2",
        base_id="mutualise_fdj",
    ),
    "mutualise_pmu_turf": MetaStrategie(
        id="mutualise_pmu_turf",
        nom="PMU Hippique — Simple Gagnant",
        categorie="Mutualisé",
        description="Surcotes Betfair Exchange WIN (toutes réunions, ≥ 250 €) et chutes tardives R1–R5 (≤ 15 min avant départ).",
        limitation_anj="Nulle (jeu mutualisé)",
        mise_mode="kelly_1_8",
    ),
    "mutualise_pmu_turf_v2": MetaStrategie(
        id="mutualise_pmu_turf_v2",
        nom="PMU Hippique SG V2 (Betfair · Slippage -22%)",
        categorie="Mutualisé",
        description="Version V2 100 % Betfair Exchange WIN avec décote pari-mutuel empirique -22 %, timing tardif (≤ 10 min) et cotes ≥ 2,60.",
        limitation_anj="Nulle (jeu mutualisé)",
        mise_mode="kelly_1_8",
        version="v2",
        base_id="mutualise_pmu_turf",
    ),
    "mutualise_pmu_place": MetaStrategie(
        id="mutualise_pmu_place",
        nom="PMU Hippique — Simple Placé",
        categorie="Mutualisé",
        description="Croisement Betfair Exchange PLACE + modèle Harville sur le Simple Placé PMU (zéro limitation, variance réduite).",
        limitation_anj="Nulle (jeu mutualisé)",
        mise_mode="kelly_1_8",
    ),
    "mutualise_pmu_place_v2": MetaStrategie(
        id="mutualise_pmu_place_v2",
        nom="PMU Hippique Placé V2 (Betfair · T≤10m)",
        categorie="Mutualisé",
        description="Version V2 100 % Betfair PLACE/Harville avec décote slippage -18 %, fenêtre tardive ≤ 10 min et Kelly prudent.",
        limitation_anj="Nulle (jeu mutualisé)",
        mise_mode="kelly_1_8",
        version="v2",
        base_id="mutualise_pmu_place",
    ),
    "derives_modeles": MetaStrategie(
        id="derives_modeles",
        nom="Dérivés Dixon-Coles & Markov",
        categorie="Modèles",
        description="Comparaison multi-books FR (PMU, Winamax, Betclic, OlyBet, Vbet) sur marchés dérivés Foot & Tennis classiques ancrés sur Pinnacle.",
        limitation_anj="Faible à moyenne",
        mise_mode="kelly_1_8",
    ),
    "props_us": MetaStrategie(
        id="props_us",
        nom="Props Joueurs (US + Chocs NBA)",
        categorie="Props",
        description="Consensus FanDuel + DraftKings + Pinnacle, 1 seul pari/joueur, interpolation NegBin recalibrée ±2 et détection forfaits NBA.",
        limitation_anj="Faible à moyenne",
        mise_mode="kelly_1_8",
    ),
    "props_us_v2": MetaStrategie(
        id="props_us_v2",
        nom="Props Joueurs V2 (NegBin recalibré)",
        categorie="Props",
        description="Version V2 avec sur-dispersion NegBin relevée (Rebonds 1,60), rétraction sur sauts ≥ 1,5, seuil EV ≥ 6 % interpolé et Kelly prudent.",
        limitation_anj="Faible à moyenne",
        mise_mode="kelly_1_8",
        version="v2",
        base_id="props_us",
    ),
    "regles_speciales": MetaStrategie(
        id="regles_speciales",
        nom="Règles Spéciales (Early Payout +2 / Abandon)",
        categorie="Règlements",
        description="Meilleure cote FR sur Early Payout +2 buts (Winamax, Betclic, OlyBet, Vbet) et Abandon Tennis (Super Sub non référencé coupé).",
        limitation_anj="Faible",
        mise_mode="kelly_1_8",
    ),
    "live_pauses": MetaStrategie(
        id="live_pauses",
        nom="Live aux Pauses (Zero-Latency)",
        categorie="Live",
        description="Détection strictement pendant les pauses de jeu (mi-temps, inter-tiers, sets) sur PMU, OlyBet et Vbet vs Pinnacle Live.",
        limitation_anj="Moyenne",
        mise_mode="kelly_1_8",
    ),
    "live_pauses_v2": MetaStrategie(
        id="live_pauses_v2",
        nom="Live aux Pauses V2 (EV ≥ 10% · 1/match)",
        categorie="Live",
        description="Version V2 filtrée EV ≥ 10 % (≥ 14 % Foot Over), max 1 pari par match et appariement strict par catégorie de ligue.",
        limitation_anj="Moyenne",
        mise_mode="kelly_1_8",
        version="v2",
        base_id="live_pauses",
    ),
    "steam_tardif": MetaStrategie(
        id="steam_tardif",
        nom="Steam Tardif (Chutes Pinnacle H-60)",
        categorie="Information",
        description="Détection des chutes nettes de cotes Pinnacle (-5 %+, +2,5 pts) dans les 6 h avant coup d'envoi, dédoublonné 1 pari/match.",
        limitation_anj="Moyenne à élevée",
        mise_mode="kelly_1_8",
    ),
    "combo_freebets_outrights": MetaStrategie(
        id="combo_freebets_outrights",
        nom="Combo Booster, Freebets & Outrights",
        categorie="Ingénierie",
        description="Combo Booster dédoublonné par match actif (5 books FR), conversion Freebets Exact Score et Outrights Polymarket.",
        limitation_anj="Très faible (combinés) / Moyenne",
        mise_mode="kelly_1_8",
    ),
}
