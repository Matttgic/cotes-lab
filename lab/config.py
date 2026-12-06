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


STRATEGIES_META: dict[str, MetaStrategie] = {
    "mutualise_fdj": MetaStrategie(
        id="mutualise_fdj",
        nom="Grilles Mutualisées (FDJ & Winamax)",
        categorie="Mutualisé",
        description="Grilles FDJ Loto Foot et Winamax (7/9/12) ciblées sur pactoles, reports et ratios contrariens Pinnacle vs public.",
        limitation_anj="Nulle (jeu mutualisé)",
        mise_mode="grille_unitaire",
    ),
    "mutualise_pmu_turf": MetaStrategie(
        id="mutualise_pmu_turf",
        nom="PMU Hippique — Simple Gagnant",
        categorie="Mutualisé",
        description="Surcotes Betfair Exchange WIN (toutes réunions, ≥ 250 €) et chutes tardives R1–R5 (≤ 15 min avant départ).",
        limitation_anj="Nulle (jeu mutualisé)",
        mise_mode="kelly_1_8",
    ),
    "mutualise_pmu_place": MetaStrategie(
        id="mutualise_pmu_place",
        nom="PMU Hippique — Simple Placé",
        categorie="Mutualisé",
        description="Croisement Betfair Exchange PLACE + modèle Harville sur le Simple Placé PMU (zéro limitation, variance réduite).",
        limitation_anj="Nulle (jeu mutualisé)",
        mise_mode="kelly_1_8",
    ),
    "derives_modeles": MetaStrategie(
        id="derives_modeles",
        nom="Dérivés Dixon-Coles & Markov",
        categorie="Modèles",
        description="Comparaison multi-books FR (PMU, Winamax, Betclic, OlyBet, Vbet) sur marchés dérivés Foot & Tennis ancrés sur Pinnacle.",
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
    "steam_tardif": MetaStrategie(
        id="steam_tardif",
        nom="Steam Tardif (Chutes Pinnacle H-60)",
        categorie="Information",
        description="Détection des chutes nettes de cotes Pinnacle (-7 %+) dans les 6 h avant coup d'envoi avant réalignement des 5 bookmakers FR.",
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
