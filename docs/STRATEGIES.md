# Documentation mathématique des 9 stratégies (`cotes-lab`)

Chaque stratégie démarre avec une **bankroll virtuelle dédiée de 1 000 €**, dimensione ses mises au **Kelly ⅛** (plafonné à 3 % par ticket, sauf grilles FDJ à 1 € unitaire et freebets à 10 €), et est jugée statistiquement à partir de **N ≥ 30 paris décidés** sur :
- le **ROI net**,
- la **calibration** (gagnés réels vs $\sum p_{\text{juste}}$, score de Brier),
- le **Z-score** et la **p-value** bilatérale contre $H_0 : \text{ROI} = 0$,
- la **CLV moyenne** quand la cote de clôture Pinnacle / PMU est capturée.

---

## 1. Grilles FDJ (`mutualise_fdj`)
- **Principe :** Les jeux mutualisés FDJ (Loto Foot 7/8/12/15, Loto Rugby) publient la répartition des mises du public $q_i$ sur chaque match. On compare $q_i$ aux probabilités justes Pinnacle sans marge $p_i$ (retrait de marge méthode *power*).
- **Sélection :** Un *beam search* construit les combinaisons simples maximisant le contraste $P(c)/Q(c)$ tout en conservant une probabilité réaliste. L'espérance parimutuelle intègre le pactole garanti $J$ et le partage Poissonien :
  $$\mathbb{E}[\text{gain}(c)] = P(c) \cdot \max(J, M \cdot r_1) \cdot \frac{1 - e^{-M Q(c)}}{M Q(c)}$$
- **Règlement :** Lecture automatique des résultats officiels (`1`/`N`/`2`) et des rapports par rang (`winranks`) sur `/grilles/resultats`.

## 2. PMU Hippique (`mutualise_pmu_turf`)
- **Principe :** Suivi des courses partant dans moins de 45 minutes via l'API TurfInfo (`dernierRapportDirect`, `dernierRapportReference`, `grossePrise`). Calcul des probabilités Placé via Harville/Stern ($\gamma = 0.85$) et détection des chutes tardives marquées (`ratio >= 1.28` ou `grosse_prise` avec `ratio >= 1.15`). Si `BETFAIR_RELAIS_URL` est défini, croise directement les cotes Betfair Exchange UK/IE/FR contre le PMU.
- **Règlement :** Dividendes officiels `rapports-definitifs` (`E_SIMPLE_GAGNANT` / `E_SIMPLE_PLACE`).

## 3. Dérivés Dixon-Coles & Markov (`derives_modeles`)
- **Football (Dixon-Coles) :** Calibration de $(\lambda_H, \lambda_A, \rho)$ sur les cotes Pinnacle `1N2` + `Total` + `BTTS` (MAE < 0.015). En déduit la probabilité exacte de marchés secondaires PMU Kambi : `WIN_TO_NIL`, `RESULTAT_BTTS`, `RESULTAT_OVER25`, `DC_BTTS`, `DC_OVER25`.
- **Tennis (Chaîne de Markov) :** Calibre $(s_A, s_B)$ (probabilité de point au service) sur `Vainqueur` + distribution bimodale exacte du `Total de jeux` Pinnacle, puis en déduit `Tie-break Oui/Non`, `Score exact en sets`, `Gagne au moins 1 set` et `Total 1er set`.

## 4. Props Joueurs US + Interpolation (`props_us`)
- **Principe :** Consensus sans marge FanDuel + DraftKings + Pinnacle. Lorsque le bookmaker FR cote une ligne décalée $L_{\text{FR}} \neq L_{\text{US}}$, la moyenne $\mu$ est inversée par dichotomie sous une loi Binomiale Négative calibrée par statistique (sur-dispersion `Points=1.45`, `Rebounds/Assists=1.15`, `ThreePoints/Shots=1.08`), permettant de pricer exactement la ligne FR.

## 5. Règles Spéciales (`regles_speciales`)
- **Early Payout +2 buts :** Calcule par programmation dynamique sur les permutations de buts la probabilité exacte qu'une équipe gagne OU mène de 2 buts à n'importe quel instant du match (`proba_early_payout_2buts`). Règlement vérifié sur la chronologie réelle des buts ESPN.
- **Super Sub / Garantie Buteur :** Cible les buteurs favoris sur les matchs offensifs ($\lambda_H + \lambda_A \ge 2.75$). Règlement ESPN vérifiant le joueur OU son remplaçant.
- **Abandon Tennis :** Mesure l'avantage caché de l'option « remboursé si abandon » des books FR face à Pinnacle.

## 6. SGP / Bet Builder (`sgp_correlation`)
- Compare les cotes des combinés pré-construits PMU (`Equipe gagne + BTTS`, `Equipe gagne + Over 2.5`) au multiplicateur de corrélation exacte issu de Dixon-Coles :
  $$\text{mult}_{\text{réel}} = \frac{P(A \cap B)}{P(A)P(B)}$$

## 7. Live aux Pauses (`live_pauses`)
- Scanne uniquement les événements dont l'horloge Kambi confirme une pause réelle (`mi-temps`, `intermission`, `break`, `fin de set`, `running == False`) et les compare à Pinnacle Live sans course de latence.

## 8. News Shocks (`news_shocks`)
- Détecte en amont les transitions `-> Out` sur le rapport officiel NBA ESPN (effet *Usage Rate* sur coéquipiers) et les gardiens titulaires confirmés faibles (`SV% < 0.895`) ou changements de gardiens NHL sur DailyFaceoff.

## 9. Combo Booster, Freebets & Outrights (`combo_freebets_outrights`)
- **Combo Booster :** Assemble 4 à 5 sélections indépendantes à très faible marge bénéficiant d'un bonus cash (+10 % à +15 %).
- **Freebets :** Cible les scores exacts Dixon-Coles entre 5,00 et 25,00 offrant un rendement cash net $\ge 82\,\%$.
- **Outrights :** Compare les probabilités liquides Polymarket ($\ge 3\,000\,\$$) aux cotes long terme PMU Kambi.
