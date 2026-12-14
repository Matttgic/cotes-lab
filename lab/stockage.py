"""Stockage atomique JSON, dédoublonnage des paris papier et suivi santé."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def lire_json(chemin: Path, defaut: Any) -> Any:
    if not chemin.exists():
        return defaut
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaut


def ecrire_json(chemin: Path, contenu: Any, indent: int | None = 1) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    texte = (
        json.dumps(contenu, ensure_ascii=False, indent=indent)
        if indent is not None
        else json.dumps(contenu, ensure_ascii=False, separators=(",", ":"))
    )
    fd, tmp_name = tempfile.mkstemp(dir=str(chemin.parent), prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texte)
            f.write("\n")
        os.replace(tmp_name, chemin)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def fusionner_paris(existants: list[dict], nouveaux: list[dict]) -> tuple[list[dict], int]:
    """Ajoute les nouveaux paris dont l'id n'est pas encore présent.

    Retourne (liste complète triée, nombre d'ajouts).
    """
    par_id: dict[str, dict] = {}
    for p in existants:
        pid = str(p.get("id") or "")
        if pid:
            par_id[pid] = p
    ajouts = 0
    for p in nouveaux:
        pid = str(p.get("id") or "")
        if not pid or pid in par_id:
            continue
        par_id[pid] = p
        ajouts += 1
    tous = sorted(par_id.values(), key=lambda x: str(x.get("detecte_le") or ""), reverse=True)
    return tous, ajouts


def compacter_paris_regles(paris: list[dict]) -> int:
    """Allège les grilles FDJ/Winamax déjà réglées en retirant ``events_detail`` redondant.

    Les grilles ``en_cours`` conservent intégralement ``events_detail`` pour l'explorateur de bulletins.
    Retourne le nombre d'entrées compactées.
    """
    nb = 0
    for p in paris:
        if p.get("statut") not in ("gagne", "perdu", "rembourse"):
            continue
        if p.get("type_pari") in ("grille_fdj", "grille_winamax") and "events_detail" in p:
            del p["events_detail"]
            nb += 1
    return nb
