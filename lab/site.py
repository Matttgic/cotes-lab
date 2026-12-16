"""Générateur du tableau de bord statique pour GitHub Pages."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from .config import STRATEGIES_META
from .pedagogie import FICHES_STRATEGIES, GUIDE_FRANCE_ANJ, enrichir_pari
from .stats import calculer_bilans
from .stockage import lire_json


def _json_html_sur(obj) -> str:
    """Sérialise en JSON sûr à injecter dans une balise <script>."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def construire_site(dossier_donnees: Path, dossier_sortie: Path) -> Path:
    racine = Path(__file__).resolve().parent.parent
    dossier_web = racine / "web"

    paris_raw: list[dict] = lire_json(dossier_donnees / "paris_papier.json", [])
    bilan = lire_json(dossier_donnees / "bilan.json", None)
    if (
        not isinstance(bilan, dict)
        or "comparatif_v1_v2" not in bilan
        or "global_actives" not in bilan
        or len(bilan.get("strategies") or []) != len(STRATEGIES_META)
    ):
        bilan = calculer_bilans(paris_raw)
    opportunites_raw: list[dict] = lire_json(dossier_donnees / "opportunites_actuelles.json", [])
    grilles_fdj: list[dict] = lire_json(dossier_donnees / "grilles_fdj.json", [])
    grilles_winamax: list[dict] = lire_json(dossier_donnees / "grilles_winamax.json", [])
    sante = lire_json(
        dossier_donnees / "sante.json",
        {"dernier_cycle": None, "duree_s": 0, "sources": []},
    )

    corrections: list[dict] = lire_json(dossier_donnees / "corrections.json", [])

    opportunites = [enrichir_pari(o) for o in opportunites_raw[:400]]
    paris = [enrichir_pari(p) for p in paris_raw[:1500]]

    payload = {
        "bilan": bilan,
        "sante": sante,
        "opportunites": opportunites,
        "paris": paris,
        "grilles_fdj": grilles_fdj,
        "grilles_winamax": grilles_winamax,
        "corrections": corrections[:100],
        "fiches": FICHES_STRATEGIES,
        "guide_france": GUIDE_FRANCE_ANJ,
        "vapid_public_key": str(os.environ.get("VAPID_PUBLIC_KEY") or "").strip(),
    }

    template = (dossier_web / "template.html").read_text(encoding="utf-8")
    html_final = template.replace("__LAB_DATA_JSON__", _json_html_sur(payload))
    version_payload = {
        "dernier_cycle": sante.get("dernier_cycle"),
        "duree_s": sante.get("duree_s", 0),
        "nb_opportunites": len(opportunites),
        "nb_paris": len(paris),
    }

    dossier_sortie.mkdir(parents=True, exist_ok=True)
    (dossier_sortie / "index.html").write_text(html_final, encoding="utf-8")
    (dossier_sortie / "data.json").write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (dossier_sortie / "version.json").write_text(
        json.dumps(version_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (dossier_sortie / ".nojekyll").write_text("", encoding="utf-8")
    for fichier in ("style.css", "app.js", "sw.js", "manifest.webmanifest", "icon-192.png", "icon-512.png", "badge-96.png"):
        src = dossier_web / fichier
        if src.exists():
            shutil.copy2(src, dossier_sortie / fichier)
    return dossier_sortie
