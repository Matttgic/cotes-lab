"""Générateur du tableau de bord statique pour GitHub Pages."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .stats import calculer_bilans
from .stockage import lire_json


def _json_html_sur(obj) -> str:
    """Sérialise en JSON sûr à injecter dans une balise <script>."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def construire_site(dossier_donnees: Path, dossier_sortie: Path) -> Path:
    racine = Path(__file__).resolve().parent.parent
    dossier_web = racine / "web"

    paris: list[dict] = lire_json(dossier_donnees / "paris_papier.json", [])
    bilan = lire_json(dossier_donnees / "bilan.json", None) or calculer_bilans(paris)
    opportunites = lire_json(dossier_donnees / "opportunites_actuelles.json", [])
    sante = lire_json(
        dossier_donnees / "sante.json",
        {"dernier_cycle": None, "duree_s": 0, "sources": []},
    )

    payload = {
        "bilan": bilan,
        "sante": sante,
        "opportunites": opportunites[:400],
        "paris": paris[:1500],
    }

    template = (dossier_web / "template.html").read_text(encoding="utf-8")
    html_final = template.replace("__LAB_DATA_JSON__", _json_html_sur(payload))

    dossier_sortie.mkdir(parents=True, exist_ok=True)
    (dossier_sortie / "index.html").write_text(html_final, encoding="utf-8")
    (dossier_sortie / ".nojekyll").write_text("", encoding="utf-8")
    shutil.copy2(dossier_web / "style.css", dossier_sortie / "style.css")
    shutil.copy2(dossier_web / "app.js", dossier_sortie / "app.js")
    return dossier_sortie
