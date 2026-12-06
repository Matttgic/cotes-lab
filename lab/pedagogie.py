"""Contenus pédagogiques en français clair, enquête ANJ déc. 2026 et enrichissement des paris.

Aucune dépendance tierce : ce module est importé directement par ``lab/site.py`` lors du
déploiement GitHub Pages (``site.yml``) sans installer ``requests`` ni ``curl_cffi``.
"""
from __future__ import annotations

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
        "nom": "PMU Hippique (Chutes & Harville)",
        "titre_court": "PMU Hippique",
        "groupe": "mutualise",
        "groupe_label": "Jeux mutualisés · Zéro limitation",
        "tagline": "Suivre l'argent informé en piste juste avant le départ des courses PMU.",
        "risque_limitation_label": "Nulle (masse mutualisée)",
        "risque_limitation_niveau": 1,
        "principe_simple": (
            "Au PMU hippique, les cotes évoluent jusqu'au départ selon l'argent misé dans la masse commune. "
            "Lorsqu'un cheval voit sa cote chuter brutalement dans les 15–45 dernières minutes (ou reçoit une "
            "« Grosse Prise » déclarée par le PMU), les informations de dernière minute (bruit d'écurie, piste, "
            "driver) créent parfois une inefficacité sur le Simple Gagnant et le Simple Placé."
        ),
        "comment_ca_marche": [
            "À chaque cycle, le collecteur interroge le programme officiel PMU Turf (réunions du jour) pour toutes les courses à moins de 45 minutes du départ.",
            "On compare la cote en direct (``direct``) à la cote de référence matinale (``cote_ref``) et on vérifie l'indicateur officiel PMU ``grosse_prise``.",
            "En parallèle, le modèle mathématique de Harville (gamma 0,85) calcule la probabilité théorique de podium à partir des probabilités de victoire sans marge.",
            "Croisement actif via le relais Betfair Exchange en Irlande (région eu-west-1, endpoints scan-inbf + bymarket) : chaque course PMU est appariée par horaire (±20 min), hippodrome, partants et liquidité échangée (≥ 150 £) pour repérer les chevaux sous-cotés sur la masse anglaise.",
        ],
        "exemple_concret": {
            "titre": "Exemple réel du 1er cycle : R1C2 Vincennes — Ouragan de la Côte",
            "lignes": [
                "Cote de référence le matin : 2,70 → Cote à 15 min du départ : 2,00 (chute de ×1,35).",
                "Le modèle Harville estime à 82,4 % sa probabilité de terminer dans les 3 premiers (Placé).",
                "La stratégie enregistre un pari papier Simple Gagnant et suivra le rapport officiel définitif après la course.",
            ],
            "conclusion": "PMU ne limite jamais un gagnant au turf car la cagnotte est payée par les autres parieurs, pas par le bookmaker.",
        },
        "ou_jouer_france": [
            {"bookmaker": "PMU.fr / PMU Point de Vente", "statut": "Principal", "detail": "Masse commune la plus liquide d'Europe. Surveiller l'écart entre masse internet (e-PMU) et masse physique en point de vente."},
            {"bookmaker": "ZEturf (FDJ)", "statut": "Alternatif", "detail": "Autre masse mutualisée en ligne : utile si la cote y a moins chuté que sur PMU dans les 5 dernières minutes."},
        ],
        "pieges": [
            "La cote affichée au moment du pari n'est pas garantie : seul compte le rapport définitif à l'arrivée (la chute continue parfois jusqu'au départ).",
            "Privilégier les grosses réunions (R1/R2) où la masse suffit à éviter les faux signaux d'un unique gros ticket.",
        ],
        "quand_ca_sonne": "Dans les 45 minutes avant le départ d'une course (≥ 5 partants) quand une cote ≤ 16 chute d'au moins 28 % (ou 15 % avec Grosse Prise PMU), ou lorsqu'un cheval apparié sur Betfair Exchange (≥ 150 £ de volume) affiche une surcote PMU significative.",
        "lecture_metriques": [
            {"terme": "Chute (×1,35)", "sens": "Ratio entre la cote de référence du matin et la cote actuelle en direct."},
            {"terme": "Harville Placé", "sens": "Probabilité estimée de finir sur le podium (top 3 si ≥ 8 partants, sinon top 2)."},
            {"terme": "Grosse Prise", "sens": "Indicateur officiel PMU signalant un afflux de mise inhabituel."},
            {"terme": "Betfair Exchange", "sens": "Cote de référence du carnet anglais (relais Irlande eu-west-1) après contrôle de liquidité et appariement de la course."},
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
        "nom": "Props Joueurs (Consensus US)",
        "titre_court": "Props Joueurs US",
        "groupe": "modeles",
        "groupe_label": "Modèles & Marchés Dérivés",
        "tagline": "Utiliser les cotes NBA/NHL américaines ultra-liquides pour battre la meilleure cote joueurs en France.",
        "risque_limitation_label": "Faible à moyenne",
        "risque_limitation_niveau": 2,
        "principe_simple": (
            "En NBA et NHL, les bookmakers américains (FanDuel, DraftKings, Pinnacle Props) ajustent les lignes joueurs "
            "à la minute près. Les opérateurs français (PMU, Unibet, Winamax, Betclic via cotes-value) ont souvent "
            "du retard sur les lignes décalées (ex. +24,5 pts vs +25,5 pts)."
        ),
        "comment_ca_marche": [
            "On collecte les cotes joueurs en direct de Pinnacle, FanDuel et DraftKings (+ les lignes joueurs FR PMU et cotes-value).",
            "Pour chaque joueur et statistique (Points, Rebonds, Passes, 3-points, Tirs cadrés NHL), on calcule le consensus américain sans marge.",
            "Si la ligne américaine et française diffèrent d'1 ou 2 unités (ex. 25,5 US vs 26,5 FR), une loi Binomiale Négative / Poisson interpole la probabilité exacte sur le seuil français.",
            "En cas d'offres multiples sur plusieurs books FR pour le même joueur et palier, on retient uniquement la meilleure cote FR ≥ +4 % EV.",
        ],
        "exemple_concret": {
            "titre": "Exemple d'interpolation sur seuil décalé NBA",
            "lignes": [
                "FanDuel + DraftKings donnent Jayson Tatum Plus de 25,5 pts à 58 %.",
                "Un bookmaker FR propose Tatum Plus de 26,5 pts à 2,25 (44,4 % implicite).",
                "La distribution Binomiale Négative montre ~51,5 % pour 27+ pts → cote juste 1,94 vs 2,25 = +15,8 % d'EV !",
            ],
            "conclusion": "Méthode redoutable en NBA/NHL dès l'ouverture des props joueurs en fin d'après-midi.",
        },
        "ou_jouer_france": [
            {"bookmaker": "Winamax / Betclic / Unibet / PMU", "statut": "Tous actifs", "detail": "En NBA, Unibet et Winamax ont le plus de paliers alternatifs ; le simulateur conserve le meilleur prix FR."},
        ],
        "pieges": [
            "L'API DraftKings est parfois capricieuse : l'alerte mentionne toujours quelles sources US ont confirmé (FanDuel, DraftKings, Pinnacle).",
            "Attention aux forfaits tardifs NBA (règle « Did Not Play » remboursée sur quasi tous les books ANJ si 0 minute jouée).",
        ],
        "quand_ca_sonne": "Principalement entre 17 h et 02 h (heure de Paris) les soirs de NBA et NHL quand les marchés joueurs US sont ouverts.",
        "lecture_metriques": [
            {"terme": "Consensus US", "sens": "Moyenne pondérée des probas sans marge FanDuel / DraftKings / Pinnacle."},
            {"terme": "Interpolé NegBin", "sens": "Indique que la proba a été mathématiquement décalée entre deux lignes différentes."},
        ],
    },
    "regles_speciales": {
        "id": "regles_speciales",
        "nom": "Règles Spéciales (EP +2 multi-books / Super Sub)",
        "titre_court": "Règles Spéciales",
        "groupe": "regles_info",
        "groupe_label": "Règles FR, Live & Information",
        "tagline": "Comparer Early Payout +2 (Winamax, Betclic, Vbet, OlyBet), Abandon Tennis et Garantie Buteur en direct.",
        "risque_limitation_label": "Faible (paris standards)",
        "risque_limitation_niveau": 2,
        "principe_simple": (
            "Certaines règles promotionnelles augmentent directement la probabilité réelle de gagner : Winamax inclut "
            "le « +2 buts d'avance » gratuitement sur son 1N2 standard, tandis que Betclic (« EarlyWin +2 »), Vbet et "
            "OlyBet (« MatchResultEP ») cotent des marchés explicites +2 buts d'avance. L'algo compare toutes ces cotes EP+2 "
            "en direct et ne retient que la meilleure cote réelle."
        ),
        "comment_ca_marche": [
            "Football EP+2 : croise les 1N2 Winamax porteurs du drapeau officiel ``TWO_GOALS_AHEAD_GUARANTEE`` ET les marchés explicites ``EarlyWin +2`` de Betclic et ``EP +2`` de Vbet/OlyBet.",
            "À partir des buts attendus Pinnacle (λ_dom, λ_ext), notre modèle stochastique minute par minute calcule le bonus exact P(mène de +2 puis nul/défaite) — souvent +1,8 à +3,2 pts.",
            "Tennis Abandon : compare les cotes Vainqueur PMU et Winamax (qui remboursent tous deux tout abandon pré-match simple, contrairement aux books ne remboursant qu'avant la fin du 1er set).",
            "Super Sub Football : détecte sur les matchs offensifs (λ ≥ 2,75) les cotes buteurs Winamax (« Garantie Remplaçant ») et PMU/Kambi bénéficiant du transfert sur le remplaçant.",
        ],
        "exemple_concret": {
            "titre": "Comparer Winamax 1N2 vs Betclic EarlyWin & Vbet EP+2",
            "lignes": [
                "Winamax cote Nice (1N2 + EP2 inclus par défaut) à 3,45 ; Betclic EarlyWin cote Nice à 3,30 et Vbet EP+2 à 3,55.",
                "Notre modèle calcule P(Nice gagne OU mène de +2) = 30,8 % (cote juste 3,25).",
                "Le simulateur ignore automatiquement les 1N2 classiques sans garantie (PMU standard) et compare uniquement les vrais marchés EP+2.",
            ],
            "conclusion": "Zéro confusion possible entre 1N2 normal et marché Early Payout : chaque livre ne participe qu'avec sa vraie offre garantie.",
        },
        "ou_jouer_france": [
            {"bookmaker": "Winamax", "statut": "Inclus par défaut (1N2)", "detail": "Sur le 1N2 Football classique (drapeau 2 buts d'avance) + Garantie Buteur Remplaçant + Abandon Tennis."},
            {"bookmaker": "Betclic EarlyWin / Vbet & OlyBet EP+2", "statut": "Comparés en direct", "detail": "Marchés dédiés Early Payout +2 scannés et mis en concurrence directe face au 1N2 Winamax."},
            {"bookmaker": "PMU", "statut": "Abandon Tennis", "detail": "Rembourse tout abandon match entier au tennis (y compris après le 1er set)."},
        ],
        "pieges": [
            "Ne jamais jouer une alerte « Early Payout +2 » sur le 1N2 classique d'un autre site : utiliser exactement le bookmaker et le libellé affichés (ex. « EarlyWin +2 » sur Betclic).",
            "Au Tennis, vérifier que le book utilisé pour l'option abandon est bien PMU ou Winamax (seuls inclus dans cette règle).",
        ],
        "quand_ca_sonne": "Dès qu'une cote EP+2 (Winamax, Betclic, Vbet, OlyBet), Super Sub ou Abandon Tennis (PMU/Winamax) offre une EV ≥ +2,5–3 %.",
        "lecture_metriques": [
            {"terme": "P(victoire) → P(EP+2)", "sens": "Probabilité de gagner à la fin vs avec la sécurité « +2 buts à tout moment »."},
            {"terme": "Bonus EP+2", "sens": "Points de probabilité offerts par la règle (ex. +2,6 pts sur un match ouvert)."},
        ],
    },
    "sgp_correlation": {
        "id": "sgp_correlation",
        "nom": "SGP / Bet Builder (5 Books FR)",
        "titre_court": "Bet Builder / SGP",
        "groupe": "modeles",
        "groupe_label": "Modèles & Marchés Dérivés",
        "tagline": "Comparer PMU BetBuilder, Winamax MyMatch, Betclic MyCombi, OlyBet et Vbet face à Dixon-Coles.",
        "risque_limitation_label": "Très faible (profil récréatif)",
        "risque_limitation_niveau": 1,
        "principe_simple": (
            "Quand tu combines dans un même match « Victoire + Plus de 2,5 buts » ou « Victoire + Les 2 marquent », "
            "les deux événements sont corrélés positivement. Chaque bookmaker français (MyMatch sur Winamax, MyCombi sur Betclic, "
            "BetBuilder sur PMU, combinés pré-calculés sur OlyBet/Vbet) applique sa propre formule — le simulateur les compare tous."
        ),
        "comment_ca_marche": [
            "Les collecteurs extraient les combinés pré-packagés sur PMU, Winamax, Betclic, OlyBet et Vbet pour un même match.",
            "Dixon-Coles calcule la vraie probabilité jointe des deux conditions simultanées sur la matrice de scores exacts Pinnacle.",
            "On classe tous les opérateurs proposant le même SGP et on ne simule que la meilleure cote FR si son EV dépasse +5 %.",
        ],
        "exemple_concret": {
            "titre": "Profil récréatif apprécié + écarts massifs entre builders FR",
            "lignes": [
                "Sur un combiné « Lyon gagne ET + de 2,5 buts » (proba réelle 24,0 %, cote juste 4,17) :",
                "PMU sort 4,05 (-2,8 %), Winamax MyMatch 4,35 (+4,4 %), mais Betclic MyCombi ou Vbet affiche 4,60 (+10,4 %).",
                "Tu vois immédiatement quel générateur SGP paie le plus sans avoir à ouvrir 5 onglets manuellement.",
            ],
            "conclusion": "Excellente couverture anti-limitation pour garder un compte sain tout en prenant le meilleur multiplicateur du marché ANJ.",
        },
        "ou_jouer_france": [
            {"bookmaker": "PMU BetBuilder / Winamax MyMatch / Betclic MyCombi / OlyBet / Vbet", "statut": "Tous comparés", "detail": "Chaque ticket affiche la cote retenue et la comparaison face aux autres opérateurs français."},
        ],
        "pieges": [
            "Les Bet Builders ont par défaut une grosse marge cachée : il ne faut jouer que l'opérateur qui sort ≥ +5 % EV au comparateur.",
        ],
        "quand_ca_sonne": "Dès qu'au moins un des 5 opérateurs FR propose un SGP « Résultat + BTTS » ou « Résultat + Plus 2,5 » à ≥ +5 % du modèle Dixon-Coles.",
        "lecture_metriques": [
            {"terme": "P_jointe (DC)", "sens": "Probabilité que les deux jambes se réalisent ensemble selon la matrice de scores."},
            {"terme": "Comparateur FR", "sens": "Écart exact entre le meilleur builder et ses concurrents sur le même combiné."},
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
            "Un cycle toutes les 15 minutes rate parfois certaines mi-temps : sur serveur continu (ou en week-end intense), la fréquence est bien meilleure.",
            "Ne jamais valider une fois la seconde mi-temps reprise si la cote a déjà bougé.",
        ],
        "quand_ca_sonne": "Uniquement lorsqu'un match suivi sur Pinnacle ET un book FR (PMU / OlyBet / Vbet) est exactement en pause au moment du scan (EV ≥ +4 %).",
        "lecture_metriques": [
            {"terme": "Pause", "sens": "État exact détecté (Mi-temps, Pause QT, Fin de set) garantissant le chrono arrêté."},
        ],
    },
    "news_shocks": {
        "id": "news_shocks",
        "nom": "Chocs d'Information (NBA / NHL)",
        "titre_court": "News Shocks",
        "groupe": "regles_info",
        "groupe_label": "Règles FR, Live & Information",
        "tagline": "Réagir avant les 5 books FR aux forfaits NBA tardifs et aux gardiens NHL confirmés.",
        "risque_limitation_label": "Moyenne à élevée",
        "risque_limitation_niveau": 3,
        "principe_simple": (
            "En NBA, quand une superstar passe « OUT » 1 heure avant le match, ses coéquipiers prennent immédiatement "
            "plus de tirs et de rebonds (+15 à +25 % d'usage). En NHL, la confirmation d'un gardien remplaçant fait "
            "grimper les buts attendus. On capte ces infos en croisant les 5 bookmakers FR pour prendre le plus lent à ajuster."
        ),
        "comment_ca_marche": [
            "Le collecteur interroge les bulletins blessures officiels NBA (ESPN Injuries) et les gardiens titulaires NHL (DailyFaceoff).",
            "Quand un joueur clé passe OUT depuis peu, les lignes props de ses coéquipiers sur les books FR sont croisées contre le marché US en retenant la meilleure cote.",
            "En NHL, si une équipe aligne son gardien #2 faible (< 0.895 SV%), on compare les Total Plus de buts sur PMU, Winamax, Betclic, OlyBet et Vbet vs Pinnacle.",
        ],
        "exemple_concret": {
            "titre": "Meneur star annoncé OUT à 23h40 pour un match à 01h00",
            "lignes": [
                "Les books US coupent ou montent instantanément la ligne Passes du meneur remplaçant.",
                "Un des opérateurs FR qui met 5–10 minutes de plus à réagir laisse une cote avec +6 % à +12 % d'avantage mathématique.",
            ],
            "conclusion": "Comparer tous les books FR maximise la probabilité d'en attraper au moins un encore en retard.",
        },
        "ou_jouer_france": [
            {"bookmaker": "Winamax / Betclic / OlyBet / Vbet / PMU", "statut": "Comparés en direct", "detail": "Vérifier impérativement la compo officielle dans les 30 minutes précédant le coup d'envoi."},
        ],
        "pieges": [
            "Prendre trop souvent la traîne tardive après annonce officielle est repéré rapidement si les mises sont grosses sur des props isolés.",
        ],
        "quand_ca_sonne": "Avant les matchs NBA (forfait majeur récent avec décalage FR) ou NHL (gardien remplaçant confirmé créant un Over sur un des 5 books FR).",
        "lecture_metriques": [
            {"terme": "Tag frais", "sens": "Indique si le forfait vient d'être détecté récemment ou était déjà connu."},
        ],
    },
    "combo_freebets_outrights": {
        "id": "combo_freebets_outrights",
        "nom": "Combo Booster, Freebets & Outrights",
        "titre_court": "Boosters & Outrights",
        "groupe": "regles_info",
        "groupe_label": "Règles FR, Live & Information",
        "tagline": "Optimiser Combo Booster sur les 5 books FR, convertir les Freebets au meilleur Score Exact et croiser Polymarket.",
        "risque_limitation_label": "Très faible (combinés) / Moyenne (outrights)",
        "risque_limitation_niveau": 2,
        "principe_simple": (
            "Trois leviers d'ingénierie réunis : (1) le Combo Booster est calculé séparément sur chacun des 5 books FR "
            "(pour n'assembler que des sélections d'un même compte !) et seul le meilleur book est simulé ; (2) les Freebets "
            "comparent tous les Scores Exacts ≥ 5 sur PMU, Winamax, Betclic, OlyBet et Vbet ; (3) Polymarket challenge PMU sur les Outrights."
        ),
        "comment_ca_marche": [
            "Combo Booster : sélectionne 4 à 5 matchs indépendants à faible perte sur un même bookmaker FR afin que le bonus cash (+10 à +15 %) rende le ticket EV+, puis compare entre les books.",
            "Conversion Freebet : calcule `(Cote_FR - 1) × P_juste` sur les scores exacts Dixon-Coles de tous les opérateurs FR collectés et retient le meilleur multiplicateur (rendement ≥ 82 %).",
            "Outrights : rapproche les titres de compétitions (vainqueur Ligue des Champions, NBA) entre Polymarket et PMU.",
        ],
        "exemple_concret": {
            "titre": "Pourquoi comparer les Scores Exacts et Combinés par bookmaker",
            "lignes": [
                "Sur un score exact 2-1 à 8,5 % de chance réelle : PMU affiche 9,50 (72 % de conversion), Betclic 10,00 (76 %), Winamax ou OlyBet 11,50 (89 % de conversion Freebet) !",
                "Côté Combo Booster, toutes les sélections restent chez le même opérateur afin que le combiné soit réellement jouable tel quel.",
            ],
            "conclusion": "Toujours vérifier la cote mini par jambe (souvent 1,10 à 1,50 selon le book) pour activer le palier Combo Booster.",
        },
        "ou_jouer_france": [
            {"bookmaker": "Winamax / Betclic / OlyBet / Vbet / PMU", "statut": "Comparés en direct", "detail": "Combinés par bookmaker et Scores Exacts comparés en parallèle sur les 5 opérateurs."},
            {"bookmaker": "Polymarket vs PMU", "statut": "Outrights", "detail": "Les marchés long terme (« Vainqueur final ») réagissent lentement face au carnet Polymarket."},
        ],
        "pieges": [
            "Sur les Combo Boosters, certaines sélections en dessous de la cote plancher (souvent 1,10 ou 1,50 selon le book) ne comptent pas dans le palier.",
            "Sur les Outrights, le capital est bloqué plusieurs semaines ou mois : à dimensionner petit.",
        ],
        "quand_ca_sonne": "Dès qu'un des 5 books forme un Combo Booster +EV, qu'un score exact offre ≥ 82 % de rendement Freebet, ou qu'un Outright Polymarket devance PMU de ≥ 6 %.",
        "lecture_metriques": [
            {"terme": "Conversion Freebet", "sens": "Pourcentage de la valeur faciale d'un pari gratuit réellement récupéré en espérance mathématique."},
            {"terme": "Liq Polymarket", "sens": "Montant en $ échangé sur le contrat Polymarket : plus c'est élevé, plus le prix est crédible."},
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
    marche = str(p.get("marche") or "")
    cote = float(p.get("cote") or 0.0)
    ev = float(p.get("ev") or 0.0)
    ev_txt = f"+{ev*100:.1f} %" if ev >= 0 else f"{ev*100:.1f} %"
    bk = str(p.get("bookmaker") or "Bookmaker FR")

    if strat == "mutualise_fdj":
        rpq = p.get("ratio_pq")
        pact = p.get("pactole_eur")
        rpq_txt = f" ({rpq:.2f}× plus probable que sa popularité)" if rpq else ""
        pact_txt = f" avec cagnotte de {int(pact):,} €".replace(",", " ") if pact else ""
        if p.get("type_pari") == "grille_winamax" or "Winamax" in bk:
            rep = float(p.get("report_eur") or 0.0)
            rep_txt = f" et report de +{int(rep):,} €".replace(",", " ") if rep > 0 else ""
            nb_pub = int(p.get("nb_grilles_pub") or 0)
            src_txt = f" ({nb_pub} grilles collectives observées)" if nb_pub > 0 else ""
            p["explication_simple"] = (
                f"Grille Winamax optimisée contre le public{src_txt}{rpq_txt}{rep_txt}{pact_txt} → EV estimée {ev_txt}."
            )
            p["comment_jouer"] = (
                f"Ouvrir {p.get('produit') or 'Grilles'} n°{p.get('grid_number') or ''} sur Winamax (section Paris sportifs → Grilles), "
                "cocher les signes du bulletin ci-dessous pour 1 € (ou partager en grille collective)."
            )
        else:
            p["explication_simple"] = (
                f"Combinaison construite contre les biais du public FDJ{rpq_txt}{pact_txt} → EV estimée {ev_txt}."
            )
            p["comment_jouer"] = (
                f"Ouvrir {p.get('produit') or 'Loto Foot'} #{p.get('grid_number') or ''} sur Parions Sport Point de Vente, "
                "cocher les signes du bulletin ci-dessous et scanner le QR code en tabac (1 € la grille simple)."
            )
    elif strat == "mutualise_pmu_turf":
        cote_ref = p.get("cote_ref")
        ratio = p.get("ratio_chute")
        if p.get("betfair_cote") is not None:
            bf_c = float(p["betfair_cote"])
            liq = p.get("betfair_matched")
            liq_txt = f" ({int(round(float(liq))):,} € échangés)".replace(",", " ") if liq else ""
            evol_txt = ""
            if isinstance(cote_ref, (int, float)) and not isinstance(cote_ref, bool):
                cref_val = float(cote_ref)
                if cote > cref_val:
                    evol_txt = f" (cote PMU montée de {cref_val:.2f} à {cote:.2f}, ce qui crée la surcote)"
                elif cote < cref_val:
                    evol_txt = f" (cote PMU passée de {cref_val:.2f} à {cote:.2f})"
            p["explication_simple"] = (
                f"Surcote PMU face à Betfair Exchange : le carnet anglais le cote {bf_c:.2f}{liq_txt} "
                f"contre {cote:.2f} au PMU{evol_txt} → EV estimée {ev_txt}."
            )
            p["comment_jouer"] = (
                f"Signal Betfair Exchange (pas une chute PMU) : sur PMU Turf ({p.get('match_nom')}), "
                f"jouer {p.get('selection')} tant que la cote PMU reste nettement au-dessus de {bf_c:.2f}."
            )
        else:
            gp_txt = " avec Grosse Prise PMU" if p.get("grosse_prise") else ""
            if isinstance(cote_ref, (int, float)) and not isinstance(cote_ref, bool) and cote > 0:
                cref_val = float(cote_ref)
                ratio_txt = f" (×{float(ratio):.2f})" if isinstance(ratio, (int, float)) else ""
                p["explication_simple"] = (
                    f"Chute tardive de cote avant le départ : {cref_val:.2f} → {cote:.2f}{ratio_txt}{gp_txt} "
                    f"sur un cheval soutenu dans la masse PMU (EV estimée {ev_txt})."
                )
            else:
                p["explication_simple"] = (
                    f"Chute tardive de cote avant le départ{gp_txt} sur un cheval soutenu dans la masse PMU (EV estimée {ev_txt})."
                )
            p["comment_jouer"] = (
                f"Sur PMU Turf ({p.get('match_nom')}), jouer {p.get('selection')} (ou vérifier le rapport Placé Harville si la course part bientôt)."
            )
    elif strat == "regles_speciales":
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
        elif marche == "RETIREMENT_OPTION":
            p["explication_simple"] = (
                f"Cote tennis légèrement au-dessus de Pinnacle avec avantage supplémentaire si l'adversaire abandonne ({ev_txt} d'EV)."
            )
            p["comment_jouer"] = f"Jouer Vainqueur match sur {bk} ({p.get('selection')}) à cote ≥ {cote:.2f}."
        else:
            p["explication_simple"] = (
                f"Match offensif où le transfert sur le remplaçant (« Super Sub ») augmente de ~18 % la probabilité que le pari buteur gagne ({ev_txt} d'EV)."
            )
            p["comment_jouer"] = (
                f"Jouer {p.get('joueur') or 'ce buteur'} sur {bk} (Winamax « Garantie remplaçant » / Bet365.fr / Unibet) à ≥ {cote:.2f}."
            )
    elif strat == "derives_modeles":
        p["explication_simple"] = (
            f"Le modèle calibré sur Pinnacle estime la cote juste à {p.get('cote_juste') or '—'}, contre {cote:.2f} sur {bk} ({ev_txt} d'EV)."
        )
        p["comment_jouer"] = f"Jouer en priorité sur {bk} à ≥ {cote:.2f} ({p.get('selection')})."
    elif strat == "props_us":
        p["explication_simple"] = (
            f"Écart détecté face au consensus américain FanDuel + DraftKings + Pinnacle (EV {ev_txt})."
        )
        p["comment_jouer"] = f"Vérifier la ligne {p.get('selection')} sur {bk} avant l'ajustement."
    elif strat == "sgp_correlation":
        p["explication_simple"] = (
            f"Combiné même-match dont la corrélation réelle (Dixon-Coles) vaut plus que le multiplicateur affiché à {cote:.2f} ({ev_txt} d'EV)."
        )
        p["comment_jouer"] = f"Construire ou sélectionner {p.get('selection')} sur {bk} à cote ≥ {cote:.2f}."
    elif strat == "live_pauses":
        p["explication_simple"] = (
            f"Cote capturée pendant une pause de match (chrono bloqué) en retard sur Pinnacle Live ({ev_txt} d'EV)."
        )
        p["comment_jouer"] = f"Valider rapidement pendant la pause sur {bk} tant que la cote reste ≥ {cote:.2f}."
    elif strat == "news_shocks":
        p["explication_simple"] = (
            f"Choc d'effectif récent (forfait NBA ou gardien NHL) pas encore pleinement absorbé par la cote française ({ev_txt} d'EV)."
        )
        p["comment_jouer"] = f"Vérifier la compo officielle puis jouer {p.get('selection')} sur {bk}."
    else:
        p["explication_simple"] = (
            f"Opportunité d'ingénierie (Combo Booster / Freebet haute cote / Outright Polymarket) estimée à {ev_txt} d'EV."
        )
        p["comment_jouer"] = f"Reproduire l'assemblage {p.get('selection')} sur {bk} en vérifiant les paliers de bonus."

    comp = p.get("comparaison_books") or []
    if isinstance(comp, list) and len(comp) >= 2 and p.get("comment_jouer"):
        res_comp = " vs ".join(f"{c.get('bookmaker')} @ {float(c.get('cote') or 0):.2f}" for c in comp[:4])
        p["comment_jouer"] = f"{p['comment_jouer']} · Comparé sur {len(comp)} books : {res_comp}."

    return p
