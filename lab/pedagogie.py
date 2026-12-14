"""Contenus pédagogiques en français clair, enquête ANJ déc. 2026 et enrichissement des paris.

Aucune dépendance tierce : ce module est importé directement par ``lab/site.py`` lors du
déploiement GitHub Pages (``site.yml``) sans installer ``requests`` ni ``curl_cffi``.
"""
from __future__ import annotations

from .libelles import enrichir_libelles

from typing import Any


FICHES_STRATEGIES: dict[str, dict[str, Any]] = {
    "mutualise_fdj": {
        "id": "mutualise_fdj",
        "nom": "Grilles Mutualisées (FDJ & Winamax)",
        "titre_court": "Grilles FDJ & Winamax",
        "groupe": "mutualise",
        "groupe_label": "Jeux mutualisés · Zéro limitation",
        "tagline": "Battre la foule sur les grilles FDJ Loto Foot et Winamax (7/9/12) grâce à Pinnacle.",
        "risque_limitation_label": "Nulle (jeu mutualisé)",
        "risque_limitation_niveau": 1,
        "principe_simple": (
            "Au Loto Foot FDJ comme sur les Grilles Winamax (7, 9 Ligue 1, 12), tu joues contre la masse des "
            "autres parieurs, pas contre un trader. Comme la foule surjoue les favoris télévisés, les grilles "
            "légèrement contrariennes identifiées face aux cotes Pinnacle — et plus encore les soirs de gros "
            "pactole ou de report ajouté (carryover) sur Winamax — obtiennent une espérance de gain positive."
        ),
        "comment_ca_marche": [
            "FDJ : on lit la répartition publique exacte des % joués sur Parions Sport Point de Vente. Winamax : on récupère en direct les grilles collectives publiques partagées (jusqu'à 80–100+ tickets) pour estimer empiriquement les choix du public.",
            "On compare match par match avec la probabilité réelle sans marge calculée depuis Pinnacle.",
            "Un algorithme de recherche (« beam search ») construit les meilleures grilles simples maximisant P(Pinnacle) / Q(Public).",
            "On calcule l'espérance de gain multi-rangs (y compris reports ajoutés Winamax et pactoles FDJ) et on suit le règlement officiel rang par rang.",
        ],
        "exemple_concret": {
            "titre": "Exemple réel type : foule FDJ/Winamax vs Pinnacle + Report",
            "lignes": [
                "Sur Winamax Grille 12 n°417 : +3 942 € de report s'ajoutent à la cagnotte, et 87 % des grilles collectives cochent Lyon à l'extérieur alors que Pinnacle le donne nettement plus bas.",
                "Un nul ou léger contre-pied contrarien fait passer P/Q au-dessus de 2,0× : en cas de rang 11 ou 12/12, très peu d'autres tickets partagent la cagnotte.",
                "Le simulateur suit et règle aussi bien les grilles FDJ (rapports winranks) que les grilles Winamax (rapports officiels payout).",
            ],
            "conclusion": "Zéro risque de limitation : la FDJ et Winamax prennent une commission fixe sur la masse et ne limitent jamais sur les grilles.",
        },
        "ou_jouer_france": [
            {"bookmaker": "Parions Sport Point de Vente (FDJ)", "statut": "Collecté en direct", "detail": "Loto Foot 7/8/12/15, Loto Rugby 7. Prépare ta grille en ligne puis scanne le QR code chez un buraliste."},
            {"bookmaker": "Winamax Grilles", "statut": "Collecté en direct", "detail": "Seul opérateur 100 % en ligne en déc. 2026 : Grille 7, Grille 9 Ligue 1, Grille 12 (reports fréquents) et grilles collectives."},
            {"bookmaker": "NetBet / OlyBet / Betclic", "statut": "Arrêté", "detail": "NetBet, OlyBet, Feelingbet et Genybet ont fermé leurs grilles en avril 2026 ; Betclic a arrêté en 2019."},
        ],
        "pieges": [
            "Sur les grilles Winamax tout juste ouvertes (peu de grilles publiques disponibles), l'algorithme filtre automatiquement pour éviter de faux signaux sans volume.",
            "Variance élevée sur les 12 et 15 matchs : ne pas juger sur 2 ou 3 grilles, et diversifier ou jouer en groupe collectif si tu mises en réel.",
        ],
        "quand_ca_sonne": "Dès qu'une grille FDJ ou Winamax (7/9/12) ouverte présente une couverture Pinnacle suffisante avec P/Q élevé, un report ajouté ou un gros garanti.",
        "lecture_metriques": [
            {"terme": "P/Q", "sens": "Rapport entre probabilité réelle (Pinnacle) et popularité publique (FDJ ou Winamax). À partir de 1,8×, tu bats fortement la foule."},
            {"terme": "Report ajouté", "sens": "Cagnotte reportée d'une grille Winamax précédente sans gagnant au rang 1 (baisse mécaniquement la marge et crée des overlays)."},
            {"terme": "Garanti / Pactole", "sens": "Cagnotte minimale garantie au partage entre gagnants."},
        ],
    },
    "mutualise_pmu_turf": {
        "id": "mutualise_pmu_turf",
        "nom": "PMU Hippique — Simple Gagnant",
        "titre_court": "PMU Simple Gagnant",
        "groupe": "mutualise",
        "groupe_label": "Jeux mutualisés · Zéro limitation",
        "tagline": "Croiser Betfair Exchange WIN (≥ 250 €) et les chutes tardives liquides R1–R5 sur le Simple Gagnant PMU.",
        "risque_limitation_label": "Nulle (masse mutualisée)",
        "risque_limitation_niveau": 1,
        "principe_simple": (
            "Au PMU hippique, les cotes évoluent jusqu'au départ selon l'argent misé dans la masse commune. "
            "Deux signaux sont exploités sans aucun risque de limitation : (1) le croisement direct face au carnet "
            "Betfair Exchange WIN (toutes réunions dès 250 € de volume, cotes ≤ 10), et (2) les chutes tardives "
            "sur les grandes réunions R1 à R5 dans les 15 dernières minutes (cotes ≤ 8)."
        ),
        "comment_ca_marche": [
            "Croisement Betfair Exchange WIN via notre relais en Irlande (eu-west-1) : chaque course PMU est appariée par heure (±20 min), hippodrome et noms de partants avec ≥ 250 € échangés.",
            "Chutes PMU filtrées : seules les réunions majeures R1–R5 à moins de 15 minutes du départ et à cote ≤ 8,0 sont conservées afin d'éviter les faux signaux sur petites réunions régionales.",
            "Dimensionnement Kelly ⅛ dégressif au-dessus de cote 5,0 (plafonné à 1,5 %) pour lisser les gros outsiders.",
            "Chaque ticket marque son sous-signal exact (Betfair Exchange vs Chute PMU) pour mesurer séparément les deux sources.",
        ],
        "exemple_concret": {
            "titre": "Exemple réel : surcote Betfair Exchange ou chute R1–R5 à T-10 min",
            "lignes": [
                "Betfair Exchange affiche 4,80 (20,8 % réel, 1 200 € échangés) alors que la masse PMU reste à 5,60 (+16,7 % d'EV).",
                "Ou à Vincennes R1C3 à 10 min du départ, un trotteur passe de 6,20 le matin à 4,50 avec pastille Grosse Prise.",
                "La stratégie enregistre le Simple Gagnant et règle automatiquement au rapport officiel définitif PMU.",
            ],
            "conclusion": "PMU ne limite jamais un gagnant au turf car la cagnotte est payée par les autres parieurs, pas par le bookmaker.",
        },
        "ou_jouer_france": [
            {"bookmaker": "PMU.fr / PMU Point de Vente", "statut": "Principal", "detail": "Masse commune la plus liquide d'Europe. Préférer l'horaire T-5 à T-15 min sur R1–R5."},
            {"bookmaker": "ZEturf (FDJ)", "statut": "Alternatif", "detail": "Autre masse mutualisée : utile si la cote y a moins chuté que sur PMU avant le départ."},
        ],
        "pieges": [
            "Ne plus jouer les chutes isolées sur petites réunions R7–R12 ou cotes > 8–10 qui gonflent artificiellement la variance.",
            "Seul le rapport définitif à l'arrivée fait foi au PMU : éviter les toutes dernières secondes si la cote s'effondre déjà.",
        ],
        "quand_ca_sonne": "Sur toute course où Betfair Exchange WIN (≥ 250 €, cote ≤ 10) bat PMU de ≥ +8 %, ou dans les 15 dernières minutes d'une R1–R5 lors d'une forte chute PMU (cote ≤ 8).",
        "lecture_metriques": [
            {"terme": "Betfair Exchange", "sens": "Prix sans commission du carnet anglais (relais Irlande eu-west-1) avec contrôle strict de liquidité ≥ 250 €."},
            {"terme": "Chute R1–R5 (≤ 15m)", "sens": "Baisse tardive de cote sur réunion principale liquide, là où la masse reflète un véritable argent informé."},
            {"terme": "Harville Placé", "sens": "Probabilité mathématique de podium associée à la course."},
        ],
    },
    "mutualise_pmu_place": {
        "id": "mutualise_pmu_place",
        "nom": "PMU Hippique — Simple Placé",
        "titre_court": "PMU Simple Placé",
        "groupe": "mutualise",
        "groupe_label": "Jeux mutualisés · Zéro limitation",
        "tagline": "Capturer les surcotes sur le podium PMU via Betfair Exchange PLACE, Harville et chutes R1–R5 (variance divisée par 3).",
        "risque_limitation_label": "Nulle (masse mutualisée)",
        "risque_limitation_niveau": 1,
        "principe_simple": (
            "Le Simple Placé (Top 3 dès 8 partants, sinon Top 2) encaisse 2 à 3 fois plus souvent que le Simple Gagnant "
            "tout en restant 100 % mutualisé sans aucune limitation. En croisant directement le carnet Betfair Exchange "
            "PLACE (puis Betfair WIN projeté par Harville), l'algorithme repère les chevaux sous-estimés pour le podium."
        ),
        "comment_ca_marche": [
            "On estime le rapport Placé PMU net de prélèvement (~16 % de marge) à partir des probabilités Harville sur la masse PMU.",
            "Signal 1 (Betfair PLACE) : comparaison directe contre le carnet Betfair PLACE homologue (même nombre de places payées, ≥ 150 € de volume, EV ≥ +8 %).",
            "Signal 2 (Betfair WIN → Harville) : si le carnet PLACE manque de volume mais que ≥ 4 partants ont un prix WIN fiable (≥ 250 €), Harville calcule la vraie proba de podium Betfair (EV ≥ +10 %).",
            "Signal 3 (Chute R1–R5) : chute tardive ≤ 15 min sur réunion majeure avec probabilité de podium ≥ 35 % et EV ≥ +6 %.",
        ],
        "exemple_concret": {
            "titre": "Pourquoi le Simple Placé lisse la courbe de bankroll",
            "lignes": [
                "Un cheval à 7/1 Gagnant a ~42 % de finir dans les 3 premiers (rapport Placé estimé ~2,00 après marge PMU).",
                "Si Betfair Exchange PLACE (ou Harville WIN) lui accorde 51 % de chance de podium → EV réelle de +10 % à cote ~2,00.",
                "Règlement automatique sur le rapport officiel définitif ``E_SIMPLE_PLACE`` du PMU.",
            ],
            "conclusion": "Un complément naturel au Simple Gagnant pour encaisser plus régulièrement dans la même masse mutualisée.",
        },
        "ou_jouer_france": [
            {"bookmaker": "PMU.fr / PMU Point de Vente", "statut": "Principal", "detail": "Jouer en Simple Placé (top 3 si ≥ 8 partants, top 2 entre 5 et 7 partants)."},
            {"bookmaker": "ZEturf (Simple Placé)", "statut": "Alternatif", "detail": "Comparer si la répartition ZEturf offre parfois un léger bonus sur les places."},
        ],
        "pieges": [
            "La marge PMU sur le Placé avoisine 16 % : l'algo exige donc un écart net (≥ +6 % à +10 %) après prise en compte de ce prélèvement.",
            "Vérifier qu'un non-partant de dernière minute n'a pas fait passer la course sous 8 partants (passage de 3 à 2 places payées).",
        ],
        "quand_ca_sonne": "Avant le départ d'une course (≥ 5 partants) lorsque Betfair PLACE (≥ 150 €), Betfair WIN→Harville ou une chute R1–R5 ≤ 15 min donne une EV Placé nette ≥ +6–10 %.",
        "lecture_metriques": [
            {"terme": "Cote Placé est.", "sens": "Rapport Placé attendu au PMU après déduction des ~16 % de prélèvement mutualisé (0,84 / P_Harville)."},
            {"terme": "Top 2 / Top 3", "sens": "Nombre de places payées selon le nombre de partants (3 places si ≥ 8 chevaux, 2 sinon)."},
        ],
    },
    "derives_modeles": {
        "id": "derives_modeles",
        "nom": "Dérivés Dixon-Coles & Markov",
        "titre_court": "Modèles Dérivés",
        "groupe": "modeles",
        "groupe_label": "Modèles & Marchés Dérivés",
        "tagline": "Comparer les prix des marchés annexes (Win to Nil, BTTS, DC+O2.5) entre 5 books FR face à Pinnacle.",
        "risque_limitation_label": "Faible à moyenne",
        "risque_limitation_niveau": 2,
        "principe_simple": (
            "Pinnacle ne cote souvent que le 1N2 et les totaux de buts/jeux. Les 5 principaux opérateurs français "
            "collectés en direct (PMU, Winamax, Betclic, OlyBet, Vbet) proposent chacun leurs propres cotes sur les "
            "marchés dérivés (« Gagne sans encaisser », « Résultat + Les 2 marquent », « Double Chance + Plus 2,5 »). "
            "Le simulateur compare les 5 et retient automatiquement la meilleure cote disponible."
        ),
        "comment_ca_marche": [
            "Pour le Football, on calibre le modèle bivarié de Dixon-Coles (λ domicile, λ extérieur, correction ρ sur les petits scores) sur le 1N2 et les Over/Under Pinnacle sans marge.",
            "Pour le Tennis, une chaîne de Markov propagée point par point / jeu par jeu est calibrée sur le Vainqueur et le Total de jeux Pinnacle.",
            "On scanne en parallèle PMU Kambi, Winamax, Betclic, OlyBet et Vbet sur chaque marché dérivé disponible.",
            "Seul le bookmaker proposant la meilleure cote est retenu (avec le détail comparatif des autres books) si son EV atteint ≥ +4 %.",
        ],
        "exemple_concret": {
            "titre": "Comment la comparaison multi-bookmakers révèle les écarts",
            "lignes": [
                "Dixon-Coles calcule la vraie cote juste d'un « Domicile & Les 2 marquent » à 3,10 (32,3 %).",
                "PMU affiche 2,95 (-4,8 %), Betclic 3,15 (+1,6 %), tandis qu'OlyBet ou Winamax laisse 3,35 (+8,1 %).",
                "Au lieu de te limiter à PMU, l'algo garde directement le 3,35 et t'affiche les autres cotes FR à côté pour preuve.",
            ],
            "conclusion": "Tu joues toujours au meilleur prix français sans jamais dupliquer le pari sur plusieurs comptes.",
        },
        "ou_jouer_france": [
            {"bookmaker": "PMU / Winamax / Betclic / OlyBet / Vbet", "statut": "Comparés en direct", "detail": "Les 5 flux sont collectés en temps réel à chaque cycle ; la carte opportunité indique toujours quel opérateur détient le meilleur multiplicateur."},
        ],
        "pieges": [
            "Un modèle reste une approximation : vérifier qu'il n'y a pas d'absent majeur non encore reflété ou un changement tactique extrême.",
            "Penser à vérifier l'historique de limites sur son compte avant de poser un marché secondaire isolé.",
        ],
        "quand_ca_sonne": "En pré-match (horizon 48 h) dès qu'au moins un des 5 bookmakers FR s'écarte de +4 % ou plus du prix théorique Dixon-Coles / Markov.",
        "lecture_metriques": [
            {"terme": "λ (lambda)", "sens": "Nombre moyen de buts attendus par chaque équipe selon Pinnacle."},
            {"terme": "Comparateur FR", "sens": "Liste les cotes réelles relevées au même instant chez les autres opérateurs français."},
        ],
    },
    "props_us": {
        "id": "props_us",
        "nom": "Props Joueurs (US + Chocs NBA)",
        "titre_court": "Props Joueurs US",
        "groupe": "modeles",
        "groupe_label": "Modèles & Marchés Dérivés",
        "tagline": "Consensus FanDuel + DraftKings + Pinnacle, 1 seul pari/joueur, interpolation NegBin recalibrée ±2 et tag Chocs NBA.",
        "risque_limitation_label": "Faible à moyenne",
        "risque_limitation_niveau": 2,
        "principe_simple": (
            "En NBA et NHL, les bookmakers américains (FanDuel, DraftKings, Pinnacle Props) ajustent les lignes joueurs "
            "à la minute près. L'algo calcule le consensus US sans marge, recalibre une loi Binomiale Négative "
            "(sur-dispersion NBA renforcée à ±2 unités max), dédoublonne à 1 seul pari actif par joueur/stat/match "
            "et signale d'un tag [Choc NBA] les coéquipiers profitant d'un forfait confirmé."
        ),
        "comment_ca_marche": [
            "Consensus direct : moyenne des probabilités sans marge FanDuel, DraftKings et Pinnacle sur la même ligne exacte (Kelly plafonné à 3 %).",
            "Interpolation Binomiale Négative recalibrée (Points 1,75 · Rebonds 1,40 · Passes 1,35 · 3-pts 1,20) bornée strictement à ±2 unités et dimensionnée prudemment (Kelly 0,08, max 1,5 %).",
            "Dédoublonnage strict : un seul pari maximum par (sport, match, joueur, statistique) au sein du cycle ET tant qu'un ticket est déjà en cours (fini le empilement d'alternatifs sur le même joueur).",
            "Fusion Chocs NBA : si un coéquipier majeur est déclaré Out dans les bulletins NBA, les props PLUS du joueur reçoivent le marqueur ``[Choc NBA]``.",
        ],
        "exemple_concret": {
            "titre": "Consensus strict sans empilement de lignes alternatives",
            "lignes": [
                "FanDuel + DraftKings donnent Tatum Plus de 25,5 pts à 56 %, contre 26,5 FR à 2,18.",
                "Avec la sur-dispersion Points = 1,75 et l'écart ≤ ±2, la proba interpolée reste réaliste (~49,5 % → cote juste 2,02, EV +7,9 %).",
                "Si un autre palier (27,5 ou 24,5 Moins) existe au même moment, seul le meilleur rapport EV est conservé.",
            ],
            "conclusion": "Élimine les extrapolations extrêmes (±3/±4) et concentre le risque sur un unique ticket optimal par joueur.",
        },
        "ou_jouer_france": [
            {"bookmaker": "Winamax / Betclic / Unibet / PMU", "statut": "Tous actifs", "detail": "En NBA, Unibet et Winamax ont le plus de paliers ; le simulateur conserve uniquement la meilleure ligne FR."},
        ],
        "pieges": [
            "Les paliers alternatifs très éloignés de la ligne principale US ont une variance élevée : ils sont désormais exclus au-delà de ±2 unités.",
            "Toujours vérifier la composition officielle avant le coup d'envoi (en France, « Did Not Play » est généralement annulé à 0 minute).",
        ],
        "quand_ca_sonne": "Principalement entre 17 h et 02 h (heure de Paris) les soirs de NBA et NHL lorsque les cotes US et/ou un forfait NBA majeur créent ≥ +4 % EV.",
        "lecture_metriques": [
            {"terme": "Consensus US", "sens": "Moyenne des probas sans marge FanDuel / DraftKings / Pinnacle sur la ligne exacte."},
            {"terme": "Interpolé NegBin (±2)", "sens": "Décalage calibré par statistique dans la limite de ±2 unités avec mise réduite (max 1,5 %)."},
            {"terme": "[Choc NBA]", "sens": "Coéquipier identifié Out en NBA pouvant augmenter l'usage du joueur ciblé."},
        ],
    },
    "regles_speciales": {
        "id": "regles_speciales",
        "nom": "Règles Spéciales (Early Payout +2 / Abandon)",
        "titre_court": "Règles Spéciales",
        "groupe": "regles_info",
        "groupe_label": "Règles FR, Live & Information",
        "tagline": "Comparer Early Payout +2 buts (Winamax, Betclic, OlyBet, Vbet) et Abandon Tennis — Super Sub non référencé supprimé.",
        "risque_limitation_label": "Faible (paris standards)",
        "risque_limitation_niveau": 2,
        "principe_simple": (
            "Certaines règles contractuelles augmentent mathématiquement la probabilité de gagner : Winamax inclut "
            "le « +2 buts d'avance » sur son 1N2, tandis que Betclic (« EarlyWin +2 »), Vbet et OlyBet "
            "(« MatchResultEP ») cotent des marchés +2 buts explicites. L'option Super Sub sans référence externe a "
            "été coupée après audit statistique ; seuls restent Early Payout +2 et Abandon Tennis."
        ),
        "comment_ca_marche": [
            "Football EP+2 : croise les 1N2 Winamax avec garantie ``TWO_GOALS_AHEAD_GUARANTEE`` et les marchés explicites ``EarlyWin +2`` / ``MatchResultEP`` de Betclic, Vbet et OlyBet.",
            "À partir des buts attendus Pinnacle (λ_dom, λ_ext), le modèle stochastique minute par minute calcule le bonus exact +2 buts (seuil abaissé à +2,0 % EV et bonus ≥ +1,2 pt).",
            "Tennis Abandon : compare Vainqueur PMU et Winamax (qui remboursent tous deux tout abandon match entier, y compris après le 1er set).",
        ],
        "exemple_concret": {
            "titre": "Comparer Winamax 1N2 vs Betclic EarlyWin & Vbet EP+2",
            "lignes": [
                "Winamax cote Nice (1N2 + EP2 inclus) à 3,45 ; Betclic EarlyWin à 3,30 et Vbet EP+2 à 3,55.",
                "Notre modèle calcule P(Nice gagne OU mène de +2) = 30,8 % (cote juste 3,25 → EV +9,2 % sur Vbet).",
                "Les marchés sans référence Pinnacle fiable (ex. buteurs Super Sub isolés) sont désormais écartés.",
            ],
            "conclusion": "Focus à 100 % sur les deux avantages réglementaires mesurés précisément face à Pinnacle.",
        },
        "ou_jouer_france": [
            {"bookmaker": "Winamax", "statut": "Inclus par défaut (1N2)", "detail": "Sur le 1N2 Football classique (drapeau 2 buts d'avance) + Abandon Tennis match entier."},
            {"bookmaker": "Betclic EarlyWin / Vbet & OlyBet EP+2", "statut": "Comparés en direct", "detail": "Marchés dédiés Early Payout +2 mis en concurrence face au 1N2 Winamax."},
            {"bookmaker": "PMU", "statut": "Abandon Tennis", "detail": "Rembourse tout abandon match entier au tennis (contrairement aux books limités au 1er set)."},
        ],
        "pieges": [
            "Ne jamais jouer une alerte « Early Payout +2 » sur le 1N2 classique d'un autre site : utiliser exactement le marché indiqué (« EarlyWin +2 », « EP+2 »).",
            "Au Tennis, s'assurer que le ticket est bien placé sur PMU ou Winamax pour bénéficier du remboursement sur abandon.",
        ],
        "quand_ca_sonne": "Dès qu'une cote EP+2 (Winamax, Betclic, Vbet, OlyBet) offre ≥ +2,0 % EV (bonus EP ≥ +1,2 pt) ou un Vainqueur Tennis PMU/Winamax dépasse Pinnacle.",
        "lecture_metriques": [
            {"terme": "P(victoire) → P(EP+2)", "sens": "Probabilité de gagner à la fin vs avec la sécurité « +2 buts à tout moment »."},
            {"terme": "Bonus EP+2", "sens": "Points de probabilité offerts par la règle (≥ +1,2 pt requis)."},
        ],
    },
    "live_pauses": {
        "id": "live_pauses",
        "nom": "Live aux Pauses (PMU, OlyBet, Vbet)",
        "titre_court": "Live aux Pauses",
        "groupe": "regles_info",
        "groupe_label": "Règles FR, Live & Information",
        "tagline": "Capturer les cotes live bloquées uniquement aux pauses (mi-temps, inter-tiers, sets) sur PMU, OlyBet et Vbet.",
        "risque_limitation_label": "Moyenne",
        "risque_limitation_niveau": 3,
        "principe_simple": (
            "En direct pendant l'action, un robot en ligne perd contre les bots au stade à cause du délai d'acceptation. "
            "À la mi-temps (Foot/Basket), entre les tiers-temps (Hockey) ou entre les sets (Tennis), le chrono est arrêté : "
            "aucun piège de latence, et Pinnacle Live reprice souvent plus vite que PMU, OlyBet et Vbet."
        ),
        "comment_ca_marche": [
            "Le filtre est strict : un match Live sur PMU, OlyBet ou Vbet est IGNORÉ tant qu'il n'est pas en pause officielle (« Mi-temps », « Pause », « Fin de set »).",
            "Pendant la pause, on compare les lignes Live de PMU, OlyBet et Vbet face au même marché / même ligne Pinnacle Live sans marge.",
            "Si le meilleur des opérateurs FR affiche un écart ≥ +4 %, le pari optimal est enregistré avec le comparateur.",
        ],
        "exemple_concret": {
            "titre": "Mi-temps à 0-0 où le marché asiatique voit des buts",
            "lignes": [
                "Pause mi-temps (horloge figée 15 min) : Pinnacle bascule déjà le Plus de 1,5 buts à 1,85 (54 % juste).",
                "OlyBet ou PMU tarde encore 2 minutes à 2,05 → tu poses tranquillement ton pari sans risque de but refusant le ticket.",
            ],
            "conclusion": "Fonctionne uniquement pendant la fenêtre précise des pauses (idéal avec alertes Pushover activées sur mobile).",
        },
        "ou_jouer_france": [
            {"bookmaker": "PMU Live / OlyBet Live / Vbet Live", "statut": "Comparés en pause", "detail": "Sur ces flux, les délais d'acceptation de 5–8 s ne gênent pas puisque le jeu est arrêté."},
        ],
        "pieges": [
            "Un cycle toutes les 5 minutes capte mieux les mi-temps, mais certaines pauses courtes peuvent encore échapper : sur serveur continu, la fréquence descend encore plus bas.",
            "Ne jamais valider une fois la seconde mi-temps reprise si la cote a déjà bougé.",
        ],
        "quand_ca_sonne": "Uniquement lorsqu'un match suivi sur Pinnacle ET un book FR (PMU / OlyBet / Vbet) est exactement en pause au moment du scan (EV ≥ +4 %).",
        "lecture_metriques": [
            {"terme": "Pause", "sens": "État exact détecté (Mi-temps, Pause QT, Fin de set) garantissant le chrono arrêté."},
        ],
    },
    "steam_tardif": {
        "id": "steam_tardif",
        "nom": "Steam Tardif (Chutes Pinnacle H-60)",
        "titre_court": "Steam Tardif",
        "groupe": "regles_info",
        "groupe_label": "Règles FR, Live & Information",
        "tagline": "Capturer les chutes nettes d'argent sharp sur Pinnacle (-7 %+) dans les 6 h avant départ face aux 5 books FR.",
        "risque_limitation_label": "Moyenne à élevée",
        "risque_limitation_niveau": 3,
        "principe_simple": (
            "Entre 6 h et 10 min avant le coup d'envoi, l'arrivée d'informations de dernière minute (compos officielles, "
            "blessures, météo, syndicats asiatiques) fait chuter sèchement la cote sans marge sur Pinnacle. Certains "
            "opérateurs français (PMU, Winamax, Betclic, OlyBet, Vbet) réagissent 10 à 45 minutes plus tard : le bot "
            "enregistre l'historique Pinnacle et pique le meilleur prix FR en retard."
        ),
        "comment_ca_marche": [
            "À chaque cycle, le collecteur sauvegarde les prix Pinnacle sans marge des matchs à moins de 12 h du départ dans ``pinnacle_histo.json`` (fenêtre glissante 5 à 120 min).",
            "Dès qu'un match entre 10 min et 6 h du départ subit une chute Pinnacle ≥ 7 % ET un gain d'au moins +3,5 points de probabilité réelle, le signal Steam Tardif s'arme.",
            "L'algorithme compare simultanément les 5 books FR sur ce marché exact (1N2, Vainqueur, Handicap, Total, BTTS) entre cotes 1,20 et 6,50.",
            "Si la meilleure cote FR offre encore +3,0 % à +30 % d'EV face au nouveau prix Pinnacle, le pari est pris (Kelly ⅛ plafonné à 2,5 %).",
        ],
        "exemple_concret": {
            "titre": "Chute Pinnacle de 2,40 → 2,12 avant réalignement d'OlyBet / Winamax",
            "lignes": [
                "À H-45 min, une info d'effectif fait basculer la cote Pinnacle sans marge de 2,40 (41,7 %) à 2,12 (47,2 %, soit +5,5 pts).",
                "Winamax, Betclic et PMU suivent en quelques minutes autour de 2,05, mais Vbet ou OlyBet reste à 2,25.",
                "Gain mathématique instantané de +6,1 % avant même le coup d'envoi.",
            ],
            "conclusion": "Plus efficace et généraliste que le parsing fragile de flux news isolés, car Pinnacle agrège instantanément toutes les infos mondiales.",
        },
        "ou_jouer_france": [
            {"bookmaker": "Winamax / Betclic / OlyBet / Vbet / PMU", "statut": "Comparés en direct", "detail": "Valider rapidement si la cote FR reste au-dessus du nouveau juste prix Pinnacle avant la mise à jour locale."},
        ],
        "pieges": [
            "Ne pas courir après la cote si le bookmaker FR vient déjà de la baisser sous la cote juste affichée.",
            "Enchaîner trop de paris tardifs à mises maximales sur des championnats mineurs accélère le profilage : respecter le plafond Kelly 2,5 %.",
        ],
        "quand_ca_sonne": "Dans les 6 heures avant le coup d'envoi (jusqu'à T-10 min) lorsqu'un marché Pinnacle chute d'au moins 7 % (+3,5 pts) et qu'un des 5 books FR traîne (EV ≥ +3 %).",
        "lecture_metriques": [
            {"terme": "Steam Pinnacle", "sens": "Variation mesurée entre l'ancien snapshot Pinnacle (5–120 min plus tôt) et la cote actuelle."},
            {"terme": "Δ Proba Pin", "sens": "Hausse de probabilité implicite sans marge sur Pinnacle (au moins +3,5 points exigés)."},
        ],
    },
    "combo_freebets_outrights": {
        "id": "combo_freebets_outrights",
        "nom": "Combo Booster, Freebets & Outrights",
        "titre_court": "Boosters & Outrights",
        "groupe": "regles_info",
        "groupe_label": "Règles FR, Live & Information",
        "tagline": "Combo Booster dédoublonné sur les 5 books FR, conversion Freebets au Score Exact et Outrights Polymarket.",
        "risque_limitation_label": "Très faible (combinés) / Moyenne (outrights)",
        "risque_limitation_niveau": 2,
        "principe_simple": (
            "Trois leviers d'ingénierie réunis : (1) le Combo Booster est calculé séparément sur chacun des 5 books FR "
            "(en excluant les matchs déjà engagés dans un combiné en cours afin de ne jamais empiler le même match !) ; "
            "(2) les Freebets comparent tous les Scores Exacts ≥ 5 sur PMU, Winamax, Betclic, OlyBet et Vbet ; "
            "(3) Polymarket challenge PMU sur les Outrights."
        ),
        "comment_ca_marche": [
            "Combo Booster : assemble 4 à 5 jambes peu margées (≥ -2,0 % par jambe) sur un même bookmaker FR, hors matchs déjà présents dans les tickets Combo Booster ouverts.",
            "Conversion Freebet : calcule `(Cote_FR - 1) × P_juste` sur les scores exacts Dixon-Coles des 5 opérateurs FR et retient le meilleur rendement (≥ 82 %).",
            "Outrights : rapproche les titres de compétitions (vainqueur Ligue des Champions, NBA) entre Polymarket et PMU.",
        ],
        "exemple_concret": {
            "titre": "Pourquoi dédoublonner les matchs en Combo Booster",
            "lignes": [
                "Auparavant, chaque cycle pouvait réassembler les 4 mêmes matchs déjà retenus dans un ticket en cours sur OlyBet ou Winamax.",
                "Désormais, tout match présent dans un combiné actif est bloqué jusqu'à son règlement : zéro corrélation cachée entre vos tickets.",
                "Sur un score exact 2-1 à 8,5 %, OlyBet ou Winamax à 11,50 donne toujours 89 % de conversion Freebet.",
            ],
            "conclusion": "Toujours vérifier la cote mini par jambe (souvent 1,10 à 1,50 selon le book) pour activer le palier Combo Booster.",
        },
        "ou_jouer_france": [
            {"bookmaker": "Winamax / Betclic / OlyBet / Vbet / PMU", "statut": "Comparés en direct", "detail": "Combinés par bookmaker (dédoublonnés) et Scores Exacts comparés en parallèle sur les 5 opérateurs."},
            {"bookmaker": "Polymarket vs PMU", "statut": "Outrights", "detail": "Les marchés long terme (« Vainqueur final ») réagissent lentement face au carnet Polymarket."},
        ],
        "pieges": [
            "Sur les Combo Boosters, certaines sélections en dessous de la cote plancher (souvent 1,10 ou 1,50 selon le book) ne comptent pas dans le palier.",
            "Sur les Outrights, le capital est bloqué plusieurs semaines ou mois : à dimensionner petit.",
        ],
        "quand_ca_sonne": "Dès qu'un des 5 books forme un Combo Booster inédit +EV, qu'un score exact offre ≥ 82 % de rendement Freebet, ou qu'un Outright Polymarket devance PMU de ≥ 6 %.",
        "lecture_metriques": [
            {"terme": "Conversion Freebet", "sens": "Pourcentage de la valeur faciale d'un pari gratuit réellement récupéré en espérance mathématique."},
            {"terme": "Liq Polymarket", "sens": "Montant en $ échangé sur le contrat Polymarket : plus c'est élevé, plus le prix est crédible."},
        ],
    },
    "mutualise_fdj_v2": {
        "id": "mutualise_fdj_v2",
        "groupe": "mutualise",
        "titre_court": "Grilles FDJ/Wina V2",
        "tagline": "Challenger V2 discipliné : fenêtre finale H-2h, 4 grilles max/tirage (Hamming ≥ 2), Winamax ≥ 30 grilles publiques.",
        "risque_limitation_niveau": 1,
        "risque_limitation_label": "Nul (mutualisé)",
        "verdict_terrain": "Challenger V2 issu de l'audit semaine 1 : coupe l'empilement de 50–110 tickets/grille de la V1 et filtre les grilles Winamax peu liquides.",
        "pourquoi_ca_marche": (
            "En V1, l'absence de plafond horaire et par tirage empilait jusqu'à 110 tickets sur la même grille dès H-36h. "
            "La V2 attend la fenêtre de clôture (≤ 4h FDJ, ≤ 2,5h Winamax), exige au moins 30 grilles publiques sur Winamax "
            "pour stabiliser Q_pub, et se limite à 4 combinaisons vraiment diversifiées (distance de Hamming ≥ 2)."
        ),
        "comment_ca_marche": [
            "Attente de la fenêtre finale : ≤ 4 h avant fermeture (FDJ PdV) et ≤ 2,5 h (Winamax).",
            "Seuil de liquidité publique relevé à ≥ 30 grilles sur Winamax et couverture Pinnacle ≥ 55–60 %.",
            "Plafond strict de 4 grilles par tirage (tous cycles confondus) avec distance de Hamming ≥ 2 entre tickets.",
            "Comparaison directe en parallèle face à la V1 sur les mêmes grilles ouvertes.",
        ],
        "exemple_concret": {
            "titre": "Loto Foot 8 à H-2h : 4 combinaisons diversifiées au lieu de 99 clones",
            "lignes": [
                "À H-2h, les compos et tendances publiques sont stabilisées ; 4 grilles distinctes d'au moins 2 signes couvrent l'avantage contrarien pour 4 € au lieu de 99 €.",
            ],
            "conclusion": "Réduit drastiquement la dépense par tirage et la variance tout en captant les pactoles et reports.",
        },
        "ou_jouer_france": [
            {"bookmaker": "FDJ Point de Vente", "statut": "Principal V2", "detail": "Loto Foot 7/8/12/15 validé dans les 4 dernières heures avant la fin de prise de jeu."},
            {"bookmaker": "Winamax Grilles", "statut": "Filtré ≥ 30 pub.", "detail": "Uniquement dans les 2h30 finales quand la tendance publique est assez fournie."},
        ],
        "pieges": [
            "Reste un jeu à forte variance (gains concentrés sur les grilles touchées) : juger sur plusieurs semaines.",
        ],
        "quand_ca_sonne": "Dans les 2,5 à 4 heures avant fermeture d'une grille FDJ/Winamax liquide (EV ≥ +12 %, max 4 tickets).",
        "lecture_metriques": [
            {"terme": "Hamming ≥ 2", "sens": "Chaque grille V2 diffère d'au moins 2 pronostics par rapport aux autres tickets déjà pris sur le même tirage."},
        ],
    },
    "mutualise_pmu_turf_v2": {
        "id": "mutualise_pmu_turf_v2",
        "groupe": "mutualise",
        "titre_court": "PMU Turf SG V2",
        "tagline": "Challenger V2 100 % Betfair Exchange WIN avec décote slippage -22 %, timing tardif ≤ 10 min et cotes ≥ 2,60.",
        "risque_limitation_niveau": 1,
        "risque_limitation_label": "Nul (mutualisé)",
        "verdict_terrain": "Challenger V2 issu de l'audit semaine 1 : la V1 Betfair WIN faisait +45 % à mise fixe mais seulement +2,3 % en Kelly à cause d'une compression PMU moyenne de -22 %.",
        "pourquoi_ca_marche": (
            "Au PMU pari mutuel, on touche le rapport définitif au départ, pas la cote relevée 15 min avant. "
            "La V2 retire le signal bruité Chute PMU, applique directement la décote empirique (-22 % sur cote-1) avant le calcul "
            "d'EV et de Kelly, attend T ≤ 10 min (pool formé) et évite les favoris écrasés < 2,60."
        ),
        "comment_ca_marche": [
            "Signal 100 % Betfair Exchange WIN (liquidité ≥ 250 €), sans chutes PMU non confirmées.",
            "Cote projetée = 1 + 0,78 × (cote PMU relevée − 1) pour intégrer la compression pari-mutuel.",
            "Déclenchement tardif (≤ 10 min avant départ, ou ≤ 18 min si liquidité ≥ 5 000 € et EV nette ≥ +15 %) et cote ∈ [2,60 ; 12,0].",
            "Kelly prudent (fraction 6 %, plafond 1,5 %) calculé sur la cote nette après slippage.",
        ],
        "exemple_concret": {
            "titre": "Outsider à 6,00 PMU vs 3,90 Betfair à T-6 min",
            "lignes": [
                "Cote PMU relevée 6,00 → cote attendue après -22 % slippage = 4,90.",
                "Face à Betfair 3,90 (25,6 %), l'EV nette reste +25,6 % → mise Kelly calibrée sans sur-miser les petits favoris.",
            ],
            "conclusion": "Conserve l'edge Betfair pur tout en protégeant la bankroll de la compression de fin de masse.",
        },
        "ou_jouer_france": [
            {"bookmaker": "PMU.fr / PMU Point de Vente", "statut": "Principal V2", "detail": "Valider dans les 5 à 10 dernières minutes avant le départ."},
        ],
        "pieges": [
            "Sur les très petits pools étrangers, même à T-6 min la cote finale peut encore bouger si une grosse mise tombe à T-1 min.",
        ],
        "quand_ca_sonne": "À ≤ 10 min du départ dès que Betfair WIN (≥ 250 €) dégage ≥ +8 % d'EV NETTE après décote -22 % sur cote [2,60 ; 12,0].",
        "lecture_metriques": [
            {"terme": "Glissement PMU", "sens": "Écart réel (rapport définitif / cote relevée − 1) mesuré sur gagnants ET perdants."},
        ],
    },
    "mutualise_pmu_place_v2": {
        "id": "mutualise_pmu_place_v2",
        "groupe": "mutualise",
        "titre_court": "PMU Placé V2",
        "tagline": "Challenger V2 100 % Betfair PLACE/Harville à T ≤ 10 min avec décote slippage -18 %.",
        "risque_limitation_niveau": 1,
        "risque_limitation_label": "Nul (mutualisé)",
        "verdict_terrain": "Challenger V2 issu de l'audit semaine 1 : corrige la compression PMU Placé (-19 %) et élimine la zone perdante T-12..25 min (-90 % ROI en V1).",
        "pourquoi_ca_marche": (
            "En V1, les paris pris entre 12 et 25 min avant le départ ont perdu -90 % et le slippage (-19 %) a fait sur-miser le Kelly. "
            "La V2 ne joue que les signaux Betfair Exchange (PLACE direct ou WIN→Harville), strictement à T ≤ 10 min, "
            "avec une décote de -18 % appliquée à la cote placée estimée avant le calcul d'EV et de mise."
        ),
        "comment_ca_marche": [
            "Signal 100 % Betfair Exchange (PLACE direct ≥ 150 € ou WIN ≥ 250 € projeté via Harville).",
            "Fenêtre stricte T ≤ 10 min avant le départ (pool PMU quasi stabilisé).",
            "Cote placée attendue = 1 + 0,82 × (cote placée estimée − 1), EV nette ≥ +8 % et Kelly prudent (6 %, cap 1,5 %).",
        ],
        "exemple_concret": {
            "titre": "Simple Placé à T-5 min après décote slippage",
            "lignes": [
                "PMU Placé estimé 2,50 → attendu 2,23 après -18 % slippage ; Betfair PLACE 1,90 (52,6 %) → EV nette +17,3 %.",
            ],
            "conclusion": "Évite les faux signaux précoces tout en gardant la faible variance du Simple Placé.",
        },
        "ou_jouer_france": [
            {"bookmaker": "PMU.fr / PMU Point de Vente", "statut": "Principal V2", "detail": "Simple Placé (Top 2 ou Top 3 selon partants), validé à ≤ 10 min du départ."},
        ],
        "pieges": [
            "Le rapport Placé PMU dépend aussi de la cote des autres chevaux sur le podium : surveiller le glissement moyen.",
        ],
        "quand_ca_sonne": "À ≤ 10 min du départ quand Betfair PLACE ou WIN→Harville dégage ≥ +8–10 % d'EV nette post-slippage.",
        "lecture_metriques": [
            {"terme": "Slippage -18 %", "sens": "Décote conservatrice intégrée à l'estimation PMU Placé avant de dimensionner la mise Kelly."},
        ],
    },
    "props_us_v2": {
        "id": "props_us_v2",
        "groupe": "modeles",
        "titre_court": "Props US V2",
        "tagline": "Challenger V2 : NegBin recalibré (Rebonds d=1,60), rétraction sur sauts ≥ 1,5 et EV ≥ 6 % interpolé.",
        "risque_limitation_niveau": 2,
        "risque_limitation_label": "Faible à moyen",
        "verdict_terrain": "Challenger V2 issu de l'audit semaine 1 : la V1 gagne +121 € (+9,1 % ROI) mais annonçait +16,4 % d'EV sur les Rebonds +2 (sur-optimisme ~2×).",
        "pourquoi_ca_marche": (
            "L'audit des 88 paris V1 montre un vrai edge sur les lignes alternatives PMU (notamment Rebonds MOINS), "
            "mais la sur-dispersion NegBin d=1,40 sous-estimait légèrement la variance des rebonds NBA sur un saut de +2 paliers. "
            "La V2 relève les dispersions (Rebonds 1,60, Points 1,85, Assists 1,45), applique une rétraction de 15 % sur les sauts ≥ 1,5 "
            "et exige EV ≥ +6 % avec un Kelly plus prudent."
        ),
        "comment_ca_marche": [
            "Consensus US identique (FanDuel + DraftKings + Pinnacle) face aux lignes FR.",
            "Interpolation Binomiale Négative recalibrée (Rebonds d=1,60 vs 1,40 en V1) + rétraction 15 % vers l'implicite sur sauts ≥ 1,5.",
            "Seuil EV ≥ +6 % sur lignes interpolées (≥ +4 % sur lignes exactes) et Kelly 6 % plafonné à 1,5 %.",
        ],
        "exemple_concret": {
            "titre": "Rebounds MOINS 5,5 (PMU) interpolé depuis FanDuel 3,5",
            "lignes": [
                "V1 estimait +16 % d'EV ; la V2 recalibrée estime +8–9 % d'EV (proche du +7,6 % réalisé) et évite de sur-miser les écarts marginaux.",
            ],
            "conclusion": "Meilleur Brier score et drawdown réduit à espérance comparable.",
        },
        "ou_jouer_france": [
            {"bookmaker": "PMU / Winamax / Unibet", "statut": "Comparés en direct", "detail": "Privilégier les paliers Under/Over décalés de 1 à 2 unités par rapport aux lignes US."},
        ],
        "pieges": [
            "Surveiller le risque de limitation PMU si les mises réelles sur Rebonds NBA deviennent trop répétitives.",
        ],
        "quand_ca_sonne": "Dès qu'une prop US exacte (EV ≥ +4 %) ou interpolée NegBin V2 (EV ≥ +6 %) dépasse le prix FR.",
        "lecture_metriques": [
            {"terme": "Dispersion V2", "sens": "Rapport Variance/Moyenne relevé (Rebonds 1,60) pour éviter de surestimer l'edge lors des sauts de paliers."},
        ],
    },
    "live_pauses_v2": {
        "id": "live_pauses_v2",
        "groupe": "regles_info",
        "titre_court": "Live Pauses V2",
        "tagline": "Challenger V2 : seuil EV ≥ 10 % (≥ 14 % Foot Over), max 1 pari/match et filtrage strict par ligue.",
        "risque_limitation_niveau": 3,
        "risque_limitation_label": "Moyen",
        "verdict_terrain": "Challenger V2 issu de l'audit semaine 1 : la tranche EV 4–10 % a perdu -90 € (-21,7 % ROI), tandis que EV ≥ 10 % est à +47,5 € et le Hockey à +7,9 %.",
        "pourquoi_ca_marche": (
            "En live, un écart apparent de 4 à 9 % est absorbé par la latence de collecte et le délai d'acceptation bookmaker. "
            "La V2 coupe tout signal sous +10 % d'EV (+14 % sur Football TOTAL PLUS), limite à 1 seul pari par match "
            "pour supprimer la corrélation multi-totaux, et sécurise l'appariement par catégorie de ligue (2h max)."
        ),
        "comment_ca_marche": [
            "Détection strictement pendant une pause confirmée (mi-temps, inter-tiers Hockey, fin de set).",
            "Seuil relevé à EV ≥ +10 % (et ≥ +14 % sur Football TOTAL PLUS, segment le plus bruité en V1).",
            "Dédoublonnage strict intra- et inter-cycle : au maximum 1 pari actif (meilleure EV) par match.",
        ],
        "exemple_concret": {
            "titre": "Inter-tiers Hockey (18 min) ou mi-temps Foot à grosse décote",
            "lignes": [
                "OlyBet/Vbet ou PMU reste en retard de +12 % à +20 % sur Pinnacle Live pendant la pause : seul le meilleur marché du match est retenu.",
            ],
            "conclusion": "Filtre le bruit de latence et concentre le capital sur les vraies anomalies de pause.",
        },
        "ou_jouer_france": [
            {"bookmaker": "OlyBet Live / Vbet Live / PMU Live", "statut": "Comparés en pause", "detail": "Les inter-tiers Hockey (18 min) offrent le meilleur confort d'exécution manuelle."},
        ],
        "pieges": [
            "Toujours vérifier que le jeu n'a pas repris avant de valider manuellement.",
        ],
        "quand_ca_sonne": "Uniquement en pause confirmée avec EV ≥ +10 % (≥ +14 % Foot Over) et aucun autre pari V2 déjà ouvert sur le match.",
        "lecture_metriques": [
            {"terme": "1 pari / match", "sens": "Élimine l'empilement de 2–3 totaux corrélés (O2.5 + O3.5) sur la même mi-temps."},
        ],
    },
}


GUIDE_FRANCE_ANJ: dict[str, Any] = {
    "maj": "Décembre 2026",
    "fdj_vs_unibet": {
        "titre": "FDJ & Unibet en 2026 : ce qui a vraiment changé",
        "resume": (
            "Oui, il y a bien eu une fusion majeure : fin mars 2026, le site en ligne « Parions Sport en Ligne » a "
            "officiellement fusionné avec Unibet.fr (groupe FDJ United). En revanche, « Parions Sport Point de Vente » "
            "(le réseau des ~27 000 buralistes FDJ) reste totalement indépendant et demeure l'UNIQUE endroit où "
            "jouer au Loto Foot officiel."
        ),
        "points": [
            {
                "entite": "Unibet.fr (ex Parions Sport en Ligne)",
                "statut": "Paris en ligne à cotes fixes",
                "detail": "Réunit les comptes en ligne Unibet et Parions Sport. N'offre PAS les grilles mutualisées Loto Foot FDJ ; propose MultiMax (combinés), Assurance 2+ (sur marché séparé) et Garantie Buteur.",
            },
            {
                "entite": "Parions Sport Point de Vente (FDJ)",
                "statut": "Monopole des grilles Loto Foot 7 / 8 / 12 / 15",
                "detail": "Tu prépares ta grille sur pointdevente.parionssport.fdj.fr (ou appli), génères un QR code puis la valides en tabac. C'est ce flux officiel en direct que collecte cotes-lab.",
            },
        ],
    },
    "grilles_france": [
        {
            "operateur": "FDJ Parions Sport Point de Vente",
            "statut": "ACTIF (Référence)",
            "type": "Mutualisé (tabac via QR code)",
            "produits": "Loto Foot 7, 8, 12, 15 · Loto Rugby 7 · Loto Basket",
            "detail": "Plus gros pactoles de France (100 000 € à 1,5 M€) et publication transparente des % joués par le public en temps réel.",
        },
        {
            "operateur": "Winamax Grilles",
            "statut": "ACTIF (Seul en ligne · Collecté)",
            "type": "Mutualisé 100 % en ligne",
            "produits": "Grille 7 · Grille 9 Ligue 1 · Grille 12 · Grilles collectives",
            "detail": "Dernier opérateur en ligne ANJ à maintenir de vraies grilles parimutuel en déc. 2026 (reports/carryovers fréquents et cagnottes garanties). Collecté en direct par cotes-lab via les grilles collectives publiques et réglé sur les rapports officiels.",
        },
        {
            "operateur": "NetBet / OlyBet / Feelingbet / Genybet",
            "statut": "ARRÊTÉ (Avril 2026)",
            "type": "Anciennes grilles",
            "produits": "—",
            "detail": "Ces 4 opérateurs ont tous supprimé leur section Grilles en avril 2026.",
        },
        {
            "operateur": "Betclic / ZEbet",
            "statut": "ARRÊTÉ (2019 / 2022)",
            "type": "Anciennes grilles",
            "produits": "—",
            "detail": "Betclic Colossus / grilles fermées depuis 2019, ZEbet en 2022.",
        },
        {
            "operateur": "PMU / Unibet",
            "statut": "PAS DE GRILLES",
            "type": "Combinés cotes fixes",
            "produits": "PMU CombiMax · Unibet MultiMax",
            "detail": "Boostent les combinés classiques à cotes fixes mais ne fonctionnent pas en cagnotte partagée contre le public.",
        },
    ],
    "matrice_bookmakers": [
        {
            "bookmaker": "Winamax",
            "grilles": True,
            "grilles_txt": "Oui (7, 9, 12 + collectives)",
            "ep_2buts": True,
            "ep_mode": "Inclus par défaut (1N2 standard)",
            "ep_note": "Seul book FR où le +2 buts est gratuit sur tout le 1N2 Foot (+15 pts Rugby) sans baisse de cote ! Collecté en direct par cotes-lab.",
            "super_sub": True,
            "super_sub_txt": "Garantie remplaçant + buteur",
            "combo": "Combo Booster",
            "builder": "MyMatch",
            "limitation": "Rapide sur petites value isolées, tolérant sur 1N2/MyMatch",
        },
        {
            "bookmaker": "Bet365.fr",
            "grilles": False,
            "grilles_txt": "Non",
            "ep_2buts": True,
            "ep_mode": "Marché / promo dédiée (ANJ mai 2026)",
            "ep_note": "Licencié ANJ en avril 2026, live depuis mai 2026. Offre EP +2 buts (Foot/NBA/Tennis) selon marchés éligibles.",
            "super_sub": True,
            "super_sub_txt": "Remplaçant+ (inclut prolongations)",
            "combo": "Multi-Boost",
            "builder": "Créer un pari+",
            "limitation": "Moyenne (nouvel entrant ANJ très compétitif)",
        },
        {
            "bookmaker": "Unibet (fusion ParionsSport)",
            "grilles": False,
            "grilles_txt": "Non",
            "ep_2buts": True,
            "ep_mode": "Marché dédié « Assurance 2+ » (cote réduite)",
            "ep_note": "Attention : l'option 2+ se sélectionne sur un marché spécifique avec cote plus basse que le 1N2 classique.",
            "super_sub": True,
            "super_sub_txt": "Garantie buteur + 5 majeur NBA",
            "combo": "MultiMax",
            "builder": "MyBet",
            "limitation": "Moyenne à rapide selon volume props",
        },
        {
            "bookmaker": "Betclic",
            "grilles": False,
            "grilles_txt": "Non (arrêt 2019)",
            "ep_2buts": True,
            "ep_mode": "Marché dédié « EarlyWin » (cote réduite)",
            "ep_note": "Flux gRPC collecté et comparé en direct (incl. EarlyWin +2, MyCombi et marchés dérivés). Ne pas confondre EarlyWin avec le 1N2 standard.",
            "super_sub": True,
            "super_sub_txt": "Garantie buteur",
            "combo": "Multi+",
            "builder": "MyCombi",
            "limitation": "Rapide sur props isolées, faible sur MyCombi",
        },
        {
            "bookmaker": "PMU Sport / Turf",
            "grilles": False,
            "grilles_txt": "Non (Turf = mutualisé chevaux)",
            "ep_2buts": True,
            "ep_mode": "Marché dédié « PMU Play » (cote réduite)",
            "ep_note": "Flux Kambi collecté et comparé en direct. Le 1N2 standard Kambi/PMU n'inclut PAS EP+2 ; zéro limitation sur PMU Turf.",
            "super_sub": False,
            "super_sub_txt": "Non automatique",
            "combo": "CombiMax",
            "builder": "BetBuilder",
            "limitation": "Nulle au Turf · Moyenne en Sport",
        },
        {
            "bookmaker": "FDJ Point de Vente",
            "grilles": True,
            "grilles_txt": "Oui (Loto Foot 7/8/12/15)",
            "ep_2buts": False,
            "ep_mode": "Non applicable",
            "ep_note": "Réseau physique buraliste (QR code) : aucun profilage de compte sur les grilles Loto Foot.",
            "super_sub": False,
            "super_sub_txt": "Non",
            "combo": "Multiples grilles",
            "builder": "Non",
            "limitation": "Nulle (anonyme en point de vente)",
        },
        {
            "bookmaker": "NetBet",
            "grilles": False,
            "grilles_txt": "Non (arrêt avril 2026)",
            "ep_2buts": False,
            "ep_mode": "Non",
            "ep_note": "A fermé ses grilles Loto Foot en avril 2026.",
            "super_sub": False,
            "super_sub_txt": "Non",
            "combo": "CombiBoost",
            "builder": "BetBuilder",
            "limitation": "Moyenne",
        },
        {
            "bookmaker": "OlyBet",
            "grilles": False,
            "grilles_txt": "Non (arrêt avril 2026)",
            "ep_2buts": True,
            "ep_mode": "Marché dédié EP +2 (MatchResultEP)",
            "ep_note": "Flux BetConstruct Swarm collecté et comparé en direct (totaux, BTTS, Win to Nil, SGP, EP+2 et pauses Live). Grilles fermées avril 2026.",
            "super_sub": False,
            "super_sub_txt": "Non",
            "combo": "Multi-Boost",
            "builder": "Oui",
            "limitation": "Moyenne",
        },
        {
            "bookmaker": "Vbet",
            "grilles": False,
            "grilles_txt": "Non",
            "ep_2buts": True,
            "ep_mode": "Marché dédié EP +2 (MatchResultEP)",
            "ep_note": "Flux BetConstruct Swarm collecté et comparé en direct (dérivés, SGP, EP+2 et pauses Live) face à PMU, Winamax, Betclic et OlyBet.",
            "super_sub": False,
            "super_sub_txt": "Variable",
            "combo": "Combi Boost",
            "builder": "Oui",
            "limitation": "Modérée sur petits comptes",
        },
    ],
    "lexique": [
        {"terme": "EV (Espérance Mathématique)", "simple": "Gain moyen espéré en % si tu répétais exactement ce pari 1 000 fois. +8 % d'EV veut dire que 100 € misés rapportent en moyenne 108 € sur le long terme."},
        {"terme": "Pinnacle (Référence mondiale)", "simple": "Bookmaker pro à marge très basse (~2 %) et mises géantes acceptées : ses cotes sans marge sont la meilleure estimation connue de la vraie probabilité d'un match."},
        {"terme": "Cote juste", "simple": "Cote d'équilibre (1 / probabilité réelle). Parier au-dessus de la cote juste rapporte de l'argent ; parier en dessous coûte de l'argent."},
        {"terme": "P/Q (Ratio Contrarien FDJ)", "simple": "Probabilité Pinnacle divisée par popularité publique FDJ. Si P/Q = 2,2×, ta grille a 2,2 fois plus de chances de passer que la part du public qui l'a jouée."},
        {"terme": "Modèle Dixon-Coles", "simple": "Formule mathématique référence du football : à partir des forces d'attaque/défense (λ), elle génère la proba de chaque score exact (0-0, 1-0, 2-1…) pour pricer les paris dérivés."},
        {"terme": "Formule de Harville", "simple": "Permet de calculer la chance qu'un cheval termine dans les 3 premiers (Simple Placé) connaissant les cotes Simple Gagnant de toute la course."},
        {"terme": "Kelly 1/8 (Gestion de mise)", "simple": "Règle mathématique qui adapte ta mise à la taille de ton avantage tout en divisant la mise agressive par 8 (plafonnée à 3 % max par pari) pour éviter de gros creux."},
        {"terme": "CLV (Closing Line Value)", "simple": "Est-ce que tu as pris une MEILLEURE cote que la cote de clôture Pinnacle juste avant le coup d'envoi ? Une CLV positive sur 30+ paris prouve que l'avantage est réel avant même le résultat."},
    ],
}


def enrichir_pari(pari: dict) -> dict:
    """Retourne une copie du pari avec ``explication_simple`` et ``comment_jouer`` en français clair."""
    p = dict(pari)
    strat = str(p.get("strategie") or "")
    est_v2 = strat.endswith("_v2")
    strat_base = strat[:-3] if est_v2 else strat
    marche = str(p.get("marche") or "")
    cote = float(p.get("cote") or 0.0)
    ev = float(p.get("ev") or 0.0)
    ev_txt = f"+{ev*100:.1f} %" if ev >= 0 else f"{ev*100:.1f} %"
    bk = str(p.get("bookmaker") or "Bookmaker FR")

    if strat_base == "mutualise_fdj":
        rpq = p.get("ratio_pq")
        pact = p.get("pactole_eur")
        rpq_txt = f" ({rpq:.2f}× plus probable que sa popularité)" if rpq else ""
        pact_txt = f" avec cagnotte de {int(pact):,} €".replace(",", " ") if pact else ""
        tag_v2 = " [V2 discipliné]" if est_v2 else ""
        if p.get("type_pari") == "grille_winamax" or "Winamax" in bk:
            rep = float(p.get("report_eur") or 0.0)
            rep_txt = f" et report de +{int(rep):,} €".replace(",", " ") if rep > 0 else ""
            nb_pub = int(p.get("nb_grilles_pub") or 0)
            src_txt = f" ({nb_pub} grilles collectives observées)" if nb_pub > 0 else ""
            p["explication_simple"] = (
                f"Grille Winamax{tag_v2} optimisée contre le public{src_txt}{rpq_txt}{rep_txt}{pact_txt} → EV estimée {ev_txt}."
            )
            p["comment_jouer"] = (
                f"Ouvrir {p.get('produit') or 'Grilles'} n°{p.get('grid_number') or ''} sur Winamax (section Paris sportifs → Grilles), "
                "cocher les signes du bulletin ci-dessous pour 1 € (ou partager en grille collective)."
            )
        else:
            p["explication_simple"] = (
                f"Combinaison{tag_v2} construite contre les biais du public FDJ{rpq_txt}{pact_txt} → EV estimée {ev_txt}."
            )
            p["comment_jouer"] = (
                f"Ouvrir {p.get('produit') or 'Loto Foot'} #{p.get('grid_number') or ''} sur Parions Sport Point de Vente, "
                "cocher les signes du bulletin ci-dessous et scanner le QR code en tabac (1 € la grille simple)."
            )
    elif strat_base in ("mutualise_pmu_turf", "mutualise_pmu_place"):
        cote_ref = p.get("cote_ref")
        ratio = p.get("ratio_chute")
        est_place = strat_base == "mutualise_pmu_place" or marche == "SIMPLE_PLACE"
        label_type = "Simple Placé" if est_place else "Simple Gagnant"
        places_n = p.get("places_payees")
        places_txt = f" (Top {places_n})" if est_place and places_n else ""
        slip_c = p.get("cote_attendue_slippage")
        slip_txt = f" (cote nette attendue {float(slip_c):.2f} après slippage)" if isinstance(slip_c, (int, float)) else ""
        if p.get("betfair_cote") is not None:
            bf_c = float(p["betfair_cote"])
            liq = p.get("betfair_matched")
            liq_txt = f" ({int(round(float(liq))):,} € échangés)".replace(",", " ") if liq else ""
            evol_txt = ""
            if not est_place and isinstance(cote_ref, (int, float)) and not isinstance(cote_ref, bool):
                cref_val = float(cote_ref)
                if cote > cref_val:
                    evol_txt = f" (cote PMU montée de {cref_val:.2f} à {cote:.2f}, ce qui crée la surcote)"
                elif cote < cref_val:
                    evol_txt = f" (cote PMU passée de {cref_val:.2f} à {cote:.2f})"
            p["explication_simple"] = (
                f"Surcote {label_type} PMU{places_txt} face à Betfair Exchange : juste prix estimé {bf_c:.2f}{liq_txt} "
                f"contre {cote:.2f} au PMU{slip_txt}{evol_txt} → EV estimée {ev_txt}."
            )
            p["comment_jouer"] = (
                f"Signal Betfair Exchange ({label_type}, pas une chute PMU) : sur PMU Turf ({p.get('match_nom')}), "
                f"jouer {p.get('selection')} tant que la cote PMU reste au-dessus de {bf_c:.2f}."
            )
        else:
            gp_txt = " avec Grosse Prise PMU" if p.get("grosse_prise") else ""
            c_dir_pmu = float(p.get("cote_win_pmu") or cote) if est_place else cote
            if isinstance(cote_ref, (int, float)) and not isinstance(cote_ref, bool) and c_dir_pmu > 0:
                cref_val = float(cote_ref)
                ratio_txt = f" (×{float(ratio):.2f})" if isinstance(ratio, (int, float)) else ""
                p["explication_simple"] = (
                    f"Chute tardive R{p.get('reunion') or ''} avant le départ : WIN {cref_val:.2f} → {c_dir_pmu:.2f}{ratio_txt}{gp_txt} "
                    f"créant une valeur en {label_type}{places_txt} (EV estimée {ev_txt})."
                )
            else:
                p["explication_simple"] = (
                    f"Chute tardive avant le départ{gp_txt} sur un cheval soutenu dans la masse PMU en {label_type} (EV estimée {ev_txt})."
                )
            p["comment_jouer"] = (
                f"Sur PMU Turf ({p.get('match_nom')}), jouer {p.get('selection')}."
            )
    elif strat_base == "regles_speciales":
        if marche == "EARLY_PAYOUT_2BUTS":
            pw = p.get("p_win")
            pe = p.get("p_ep2") or p.get("proba_juste")
            if isinstance(pw, (int, float)) and isinstance(pe, (int, float)):
                p["explication_simple"] = (
                    f"La règle « +2 buts d'avance » ({bk}) fait passer la proba de gain de {pw*100:.1f} % à {pe*100:.1f} %, "
                    f"rendant la cote {cote:.2f} rentable ({ev_txt} d'EV)."
                )
            else:
                p["explication_simple"] = (
                    f"La règle gratuite « +2 buts d'avance » rend la cote {cote:.2f} positive ({ev_txt} d'EV)."
                )
            if "Winamax" in bk:
                p["comment_jouer"] = (
                    f"Sur Winamax, jouer le 1N2 classique sur {p.get('selection')} à ≥ {cote:.2f} "
                    "(vérifier la pastille « 2 buts d'avance » incluse)."
                )
            elif any(x in bk for x in ("Betclic", "Vbet", "OlyBet")):
                p["comment_jouer"] = (
                    f"Sur {bk}, sélectionner le marché dédié « +2 buts d'avance » sur {p.get('selection')} à ≥ {cote:.2f} "
                    "(attention : ce n'est pas le 1N2 classique sans garantie)."
                )
            else:
                p["comment_jouer"] = (
                    f"Jouer sur {bk} le marché éligible Early Payout +2 à cote ≥ {cote:.2f}."
                )
        else:
            p["explication_simple"] = (
                f"Cote tennis légèrement au-dessus de Pinnacle avec avantage supplémentaire si l'adversaire abandonne ({ev_txt} d'EV)."
            )
            p["comment_jouer"] = f"Jouer Vainqueur match sur {bk} ({p.get('selection')}) à cote ≥ {cote:.2f}."
    elif strat_base == "derives_modeles":
        p["explication_simple"] = (
            f"Le modèle calibré sur Pinnacle estime la cote juste à {p.get('cote_juste') or '—'}, contre {cote:.2f} sur {bk} ({ev_txt} d'EV)."
        )
        p["comment_jouer"] = f"Jouer en priorité sur {bk} à ≥ {cote:.2f} ({p.get('selection')})."
    elif strat_base == "props_us":
        choc_txt = " (avec bonus usage forfait NBA détecté)" if "[Choc NBA" in str(p.get("note") or "") or "[Choc NBA" in str(p.get("selection") or "") else ""
        v2_txt = " [NegBin V2 recalibré]" if est_v2 else ""
        p["explication_simple"] = (
            f"Écart détecté face au consensus américain FanDuel + DraftKings + Pinnacle{v2_txt}{choc_txt} (EV {ev_txt})."
        )
        p["comment_jouer"] = f"Vérifier la ligne {p.get('selection')} sur {bk} avant l'ajustement."
    elif strat_base == "steam_tardif":
        c_av = p.get("cote_pin_avant")
        c_ap = p.get("cote_pin_actuelle")
        fen = p.get("steam_fenetre_min")
        if isinstance(c_av, (int, float)) and isinstance(c_ap, (int, float)):
            fen_txt = f" en {float(fen):.0f} min" if isinstance(fen, (int, float)) else ""
            p["explication_simple"] = (
                f"Chute marquée sur Pinnacle ({float(c_av):.2f} → {float(c_ap):.2f}{fen_txt}) "
                f"pas encore répercutée par {bk} à {cote:.2f} ({ev_txt} d'EV)."
            )
        else:
            p["explication_simple"] = (
                f"Mouvement tardif net sur Pinnacle non absorbé par {bk} à {cote:.2f} ({ev_txt} d'EV)."
            )
        p["comment_jouer"] = f"Valider rapidement sur {bk} ({p.get('selection')}) tant que la cote reste ≥ {cote:.2f}."
    elif strat_base == "live_pauses":
        v2_txt = " [V2 EV≥10%, 1/match]" if est_v2 else ""
        p["explication_simple"] = (
            f"Cote capturée pendant une pause de match (chrono bloqué) en retard sur Pinnacle Live{v2_txt} ({ev_txt} d'EV)."
        )
        p["comment_jouer"] = f"Valider rapidement pendant la pause sur {bk} tant que la cote reste ≥ {cote:.2f}."
    elif strat == "sgp_correlation":
        p["explication_simple"] = (
            f"Combiné même-match dont la corrélation réelle (Dixon-Coles) vaut plus que le multiplicateur affiché à {cote:.2f} ({ev_txt} d'EV)."
        )
        p["comment_jouer"] = f"Construire ou sélectionner {p.get('selection')} sur {bk} à cote ≥ {cote:.2f}."
    elif strat == "news_shocks":
        p["explication_simple"] = (
            f"Choc d'effectif récent pas encore pleinement absorbé par la cote française ({ev_txt} d'EV)."
        )
        p["comment_jouer"] = f"Vérifier la compo officielle puis jouer {p.get('selection')} sur {bk}."
    else:
        p["explication_simple"] = (
            f"Opportunité d'ingénierie (Combo Booster / Freebet haute cote / Outright Polymarket) estimée à {ev_txt} d'EV."
        )
        p["comment_jouer"] = f"Reproduire l'assemblage {p.get('selection')} sur {bk} en vérifiant les paliers de bonus."

    try:
        enrichir_libelles(p)
    except Exception:  # noqa: BLE001 - un libellé raté ne doit jamais casser le site
        pass

    comp = p.get("comparaison_books") or []
    if isinstance(comp, list) and len(comp) >= 2 and p.get("comment_jouer"):
        res_comp = " vs ".join(f"{c.get('bookmaker')} @ {float(c.get('cote') or 0):.2f}" for c in comp[:4])
        p["comment_jouer"] = f"{p['comment_jouer']} · Comparé sur {len(comp)} books : {res_comp}."

    return p
