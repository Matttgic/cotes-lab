"""Point d'entrée CLI : ``python -m lab cycle|regler|verifier|site|bilan``."""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from .site import construire_site
from .stats import calculer_bilans
from .stockage import lire_json


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(prog="lab", description="Laboratoire de stratégies paris sportifs (France ANJ)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cycle = sub.add_parser("cycle", help="Collecte live, simulation papier des 9 stratégies et règlement")
    p_cycle.add_argument("--donnees", default="donnees", help="Dossier de stockage JSON")
    p_cycle.add_argument("--sans-pushover", action="store_true", help="Désactive l'envoi Pushover même si configuré")

    p_reg = sub.add_parser("regler", help="Règle uniquement les paris papier en cours")
    p_reg.add_argument("--donnees", default="donnees", help="Dossier de stockage JSON")

    p_verif = sub.add_parser("verifier", help="Audite tous les paris réglés contre les sources officielles")
    p_verif.add_argument("--donnees", default="donnees", help="Dossier de stockage JSON")
    p_verif.add_argument("--jours", type=float, default=30.0, help="Fenêtre d'audit en jours (défaut 30)")
    p_verif.add_argument("--corriger", action="store_true", help="Écrit les preuves et corrige les règlements erronés")

    p_site = sub.add_parser("site", help="Génère le tableau de bord HTML statique")
    p_site.add_argument("--donnees", default="donnees", help="Dossier de données")
    p_site.add_argument("--sortie", default="site", help="Dossier de sortie GitHub Pages")

    p_bilan = sub.add_parser("bilan", help="Affiche le bilan statistique JSON dans la console")
    p_bilan.add_argument("--donnees", default="donnees", help="Dossier de données")

    sub.add_parser("tester-alerte", help="Envoie une alerte de test (exemple Prop NBA) sur les canaux configurés")

    args = parser.parse_args(argv)
    if args.cmd == "cycle":
        from .pipeline import executer_cycle
        res = executer_cycle(Path(args.donnees), envoyer_pushover=not args.sans_pushover)
        s = res["sante"]
        print(
            f"Cycle terminé en {s['duree_s']}s : {s['nb_opportunites_cycle']} opportunités, "
            f"{s['nb_nouveaux_paris']} nouveaux paris papier, {s['nb_paris_regles']} réglés."
        )
        for src in s["sources"]:
            print(f"  - {src['source']:28s} | ok={src['ok']} | {src['details']} ({src['duree_s']}s)")
        return 0
    if args.cmd == "regler":
        from .pipeline import executer_reglement_seul
        res = executer_reglement_seul(Path(args.donnees))
        print(f"Règlement terminé : {res['nb_regles']} paris réglés.")
        return 0
    if args.cmd == "verifier":
        from .pipeline import verifier_resultats
        rap = verifier_resultats(Path(args.donnees), corriger=args.corriger, jours=args.jours)
        print(
            f"Audit : {rap['verifies']} paris vérifiés, {rap['confirmes']} confirmés, "
            f"{rap['corriges']} erronés, {rap['introuvables']} sans source exploitable."
        )
        for c in rap["corrections"]:
            print(f"  ✗ {c['evenement']} ({c['score']}) · {c['libelle']} : {c['avant']} → {c['apres']} · {c.get('url') or c.get('source')}")
        if rap["corrections"] and not args.corriger:
            print("Relancer avec --corriger pour appliquer les corrections.")
        return 0
    if args.cmd == "site":
        out = construire_site(Path(args.donnees), Path(args.sortie))
        print(f"Site généré dans {out}")
        return 0
    if args.cmd == "bilan":
        paris = lire_json(Path(args.donnees) / "paris_papier.json", [])
        bilan = calculer_bilans(paris)
        print(json.dumps(bilan, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "tester-alerte":
        from .alertes import envoyer_alerte_test
        res = envoyer_alerte_test()
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["erreurs"] == 0 else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
