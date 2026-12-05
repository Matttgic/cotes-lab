"""Boucle continue pour exécuter cotes-lab sur un VPS (ex. Contabo US) et pousser sur GitHub."""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import time
from pathlib import Path

from lab.pipeline import executer_cycle
from lab.site import construire_site

logger = logging.getLogger(__name__)


def _git_push_donnees(donnees_dir: Path, message: str) -> None:
    if not (donnees_dir / ".git").exists():
        return
    try:
        subprocess.run(["git", "-C", str(donnees_dir), "add", "-A"], check=True)
        diff = subprocess.run(["git", "-C", str(donnees_dir), "diff", "--cached", "--quiet"])
        if diff.returncode == 0:
            return
        subprocess.run(["git", "-C", str(donnees_dir), "commit", "-m", message], check=True)
        subprocess.run(["git", "-C", str(donnees_dir), "push", "origin", "donnees"], check=True)
    except subprocess.CalledProcessError as exc:
        logger.warning("Push donnees échoué : %s", exc)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Serveur continu cotes-lab")
    parser.add_argument("--donnees", default="donnees", help="Chemin du clone de la branche donnees")
    parser.add_argument("--sortie", default="site", help="Dossier du site généré")
    parser.add_argument("--cadence", type=int, default=300, help="Secondes entre deux débuts de cycle (défaut 300)")
    args = parser.parse_args()

    donnees = Path(args.donnees)
    sortie = Path(args.sortie)

    while True:
        debut = time.monotonic()
        try:
            res = executer_cycle(donnees)
            construire_site(donnees, sortie)
            s = res["sante"]
            logger.info(
                "Cycle %s ok (%ss) : %s opportunités, %s nouveaux, %s réglés",
                s["dernier_cycle"], s["duree_s"], s["nb_opportunites_cycle"],
                s["nb_nouveaux_paris"], s["nb_paris_regles"],
            )
            _git_push_donnees(donnees, f"Cycle {s['dernier_cycle']}")
        except KeyboardInterrupt:
            logger.info("Arrêt demandé.")
            return 0
        except Exception:
            logger.exception("Erreur inattendue pendant le cycle")

        ecoule = time.monotonic() - debut
        pause = max(10.0, args.cadence - ecoule)
        time.sleep(pause)


if __name__ == "__main__":
    sys.exit(main())
