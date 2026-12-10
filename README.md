# cotes-lab

**Laboratoire autonome de simulation papier, calibration et alertes pour 9 stratégies avancées de paris sportifs et mutualisés (100 % compatibles ANJ / France).**

Ce dépôt complète [`Matttgic/cotes-value`](https://github.com/Matttgic/cotes-value) sans modifier sa stratégie principale : il teste en parallèle 9 approches complémentaires — des jeux mutualisés impossibles à limiter (Grilles FDJ, PMU Hippique) aux marchés dérivés synthétiques (Dixon-Coles, Markov Tennis, Props US interpolés, Règles Spéciales, SGP, Live aux pauses, News Shocks, Combo Booster & Outrights).

---

## Les 9 stratégies simulées

| # | Identifiant | Stratégie | Risque limitation ANJ | Sources principales |
|---|---|---|---|---|
| 1 | `mutualise_fdj` | Grilles FDJ (Loto Foot 7/8/12/15, Loto Rugby) | **Nul** (mutualisé) | FDJ Point de Vente vs Pinnacle 1N2 |
| 2 | `mutualise_pmu_turf` | PMU Hippique (Chutes tardives, Grosses prises, Harville / Betfair) | **Nul** (mutualisé) | PMU TurfInfo (+ Betfair Exchange si configuré) |
| 3 | `derives_modeles` | Marchés dérivés Foot (Dixon-Coles) & Tennis (Markov) | Faible à moyen | Pinnacle + PMU Kambi |
| 4 | `props_us` | Props Joueurs NBA/NHL (Consensus US + NegBin) | Faible à moyen | FanDuel, DraftKings, Pinnacle vs PMU / `cotes-value` |
| 5 | `regles_speciales` | Règles Spéciales (Early Payout +2, Super Sub, Abandon Tennis) | Faible | Pinnacle, Dixon-Coles, PMU Kambi |
| 6 | `sgp_correlation` | SGP / Bet Builder (corrélation sous-estimée) | Très faible | PMU Kambi BetBuilder vs Dixon-Coles |
| 7 | `live_pauses` | Live « Zero-Latency » strictement aux pauses | Moyen | PMU Live vs Pinnacle Live |
| 8 | `news_shocks` | News Shocks (NBA Injuries -> Usage, NHL Goalies confirmés) | Moyen à élevé | ESPN Injuries, DailyFaceoff, Props US/FR |
| 9 | `combo_freebets_outrights` | Combo Booster (+10–20%), Freebets haute cote & Outrights | Très faible / Moyen | Pinnacle, Polymarket, PMU Kambi |

Détail mathématique complet dans [docs/STRATEGIES.md](docs/STRATEGIES.md).

---

## Commandes CLI

```bash
pip install -r requirements-dev.txt

# Lancer les tests unitaires
pytest -v

# Exécuter un cycle complet en direct (collecte -> 9 stratégies -> règlement -> bilan)
python -m lab cycle --donnees donnees --sans-pushover

# Régler uniquement les paris papier en cours
python -m lab regler --donnees donnees

# Auditer tous les paris réglés contre les sources officielles (rapport seul)
python -m lab verifier --donnees donnees
# … puis appliquer preuves et corrections (journalisées dans donnees/corrections.json)
python -m lab verifier --donnees donnees --corriger

# Construire le tableau de bord statique GitHub Pages
python -m lab site --donnees donnees --sortie site

# Afficher le bilan JSON
python -m lab bilan --donnees donnees
```

---

## Vérification des résultats

Chaque pari réglé garde sa **preuve** (`resultat`) : source, lien, score, détail.

| Type de pari | Source |
|---|---|
| Grilles Loto Foot | FDJ (résultats officiels) |
| Grilles Winamax | Winamax (bonnes réponses + rangs payés) |
| Turf | PMU (rapports définitifs + arrivée et partants) |
| Football, basket, hockey, tennis, props NBA | ESPN, puis LiveScore en secours |

Garde-fous : un match n'est réglé que **terminé** (prolongation en cours exclue) ; équipes de jeunes (U19…), féminines et réserves jamais confondues avec l'équipe première ; homonymes de ville (Manchester United/City, Inter/AC Milan, Paris SG/Paris FC…) rejetés ; non-partant PMU remboursé.

À chaque cycle, les paris réglés sans preuve (10 derniers jours) sont relus. Un écart corrige le pari et laisse une trace `correction` (ancien → nouveau statut), visible dans le Journal et la page Collecteurs.

---

## Automatisation GitHub Actions & Pushover

Par défaut, toutes les stratégies tournent **silencieusement en mode papier** (`PUSHOVER_STRATEGIES` vide).

1. **Activer la collecte automatique toutes les 5 minutes :**
   - *Settings → Secrets and variables → Actions → Variables* → `COLLECTE_AUTO` = `oui` (optionnel : `INTERVALLE_CYCLE_S` en secondes, défaut `300`)
2. **Activer les alertes Pushover pour les stratégies validées :**
   - Secrets : `PUSHOVER_USER`, `PUSHOVER_TOKEN`
   - Variable : `PUSHOVER_STRATEGIES` = `mutualise_fdj,derives_modeles` (ou `toutes`)
3. **Optionnel — Betfair Exchange Hippique :**
   - Secrets : `BETFAIR_RELAIS_URL`, `BETFAIR_RELAIS_SECRET`
4. **Serveur continu (VPS Contabo) :**
   ```bash
   python -m serveur.serveur_continu --donnees donnees --sortie site --cadence 300
   ```
