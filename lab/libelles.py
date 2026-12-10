"""Libellés lisibles des paris : événement, description en français clair et résultat vérifié.

Exemples :
  TOTAL PLUS 3.5 (football)        → « Plus de 3,5 buts dans le match »
  HANDICAP DOM -1.5 (Liverpool)    → « Liverpool gagne par 2 buts d'écart ou plus (handicap −1,5) »
  VAINQUEUR EXT (hockey)           → « San Jose Barracuda gagne (prolongation et tirs au but inclus) »
  TENNIS_TIEBREAK NO               → « Aucun tie-break dans le match »
  SIMPLE_PLACE #4 (Top 2)          → « n°4 MAXIMILIEN termine dans les 2 premiers »
"""

from __future__ import annotations

import math
import re
from typing import Any

from .correspondance import nom_affichage_equipe

_UNITES = {
    "football": ("but", "buts"),
    "hockey": ("but", "buts"),
    "basket": ("point", "points"),
    "tennis": ("jeu", "jeux"),
    "rugby": ("point", "points"),
    "handball": ("but", "buts"),
}

_STATS_JOUEUR = {
    "Points": "points",
    "Rebounds": "rebonds",
    "Assists": "passes décisives",
    "ThreePoints": "paniers à 3 points",
    "ShotsOnGoal": "tirs cadrés",
    "HockeyPoints": "points",
    "HockeyAssists": "passes décisives",
    "Goals": "buts",
}


def _n(x: Any) -> str:
    """2.5 → « 2,5 » ; 2.0 → « 2 » ; −1.5 → « −1,5 » (vrai signe moins)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    txt = f"{abs(v):g}".replace(".", ",")
    return f"−{txt}" if v < 0 else txt


def _signe(x: float) -> str:
    return _n(x) if x < 0 else f"+{_n(x)}"


def _unite(sport: str, nb: float | int | None = None) -> str:
    sing, plur = _UNITES.get(sport, ("point", "points"))
    return sing if nb is not None and abs(float(nb)) < 2 else plur


_PETITS_MOTS = {"de", "du", "des", "la", "le", "les", "et", "d", "l", "au", "aux", "sur"}


def _titre(txt: str) -> str:
    """« CHANTILLY (FRA) » → « Chantilly (FRA) » ; « PRIX DE LA SEINE » → « Prix de la Seine »."""
    mots = []
    for i, m in enumerate(str(txt or "").split()):
        if m.startswith("(") or not m.isupper():
            mots.append(m)
            continue
        bas = m.lower()
        if i > 0 and bas in _PETITS_MOTS:
            mots.append(bas)
        else:
            morceaux = [x.capitalize() for x in bas.split("'")]
            if i > 0 and len(morceaux) > 1 and morceaux[0].lower() in _PETITS_MOTS:
                morceaux[0] = morceaux[0].lower()
            mots.append("'".join(morceaux))
    return " ".join(mots)


def noms_equipes(p: dict) -> tuple[str, str]:
    return nom_affichage_equipe(p.get("domicile")), nom_affichage_equipe(p.get("exterieur"))


def _equipe(p: dict, issue: str) -> str:
    dom, ext = noms_equipes(p)
    return dom if issue == "DOM" else ext if issue == "EXT" else issue


def _handicap(equipe: str, h: float, sport: str) -> str:
    """Handicap ``h`` appliqué à ``equipe`` (h < 0 : elle doit gagner avec un écart)."""
    if abs(h * 2 - round(h * 2)) > 1e-6:  # lignes asiatiques en quart (−0,25, −0,75…)
        return f"{equipe} handicap {_signe(h)}"
    k = math.floor(-h) + 1  # écart minimal (équipe − adversaire) pour gagner
    if k >= 2:
        coeur = f"{equipe} gagne par {k} {_unite(sport, k)} d'écart ou plus"
    elif k == 1:
        coeur = f"{equipe} gagne"
    elif k == 0:
        coeur = f"{equipe} gagne ou fait match nul"
    else:
        coeur = f"{equipe} gagne ou perd de {-k} {_unite(sport, -k)} maximum"
    rembourse = ""
    if abs(h - round(h)) < 1e-6:
        m = int(round(-h))
        if m > 0:
            rembourse = f", remboursé si victoire de {m} {_unite(sport, m)}"
        elif m == 0:
            rembourse = ", remboursé si match nul"
        else:
            rembourse = f", remboursé si défaite de {-m} {_unite(sport, -m)}"
    return f"{coeur} (handicap {_signe(h)}{rembourse})"


def _suffixe_periode(p: dict) -> str:
    periode = str(p.get("periode") or "")
    if periode == "TEMPS_REG":
        return " (temps réglementaire, prolongation exclue)"
    if periode == "SET1":
        return " (1er set)"
    if periode in ("MI_TEMPS", "HT", "1MT"):
        return " (1re mi-temps)"
    return ""


def _total(issue: str, ligne: Any, sport: str, cible: str = "dans le match") -> str:
    if not isinstance(ligne, (int, float)):
        return f"Total {issue.lower()}"
    sens = "Plus" if issue == "PLUS" else "Moins"
    txt = f"{sens} de {_n(ligne)} {_unite(sport, ligne)} {cible}".rstrip()
    if abs(float(ligne) - round(float(ligne))) < 1e-6:
        txt += f" (remboursé si {_n(ligne)} pile)"
    return txt


def libelle_jambe(p: dict) -> str:
    """Description en français d'une sélection (pari simple ou jambe de combiné)."""
    marche = str(p.get("marche") or "")
    issue = str(p.get("issue") or "")
    ligne = p.get("ligne")
    sport = str(p.get("sport") or "")
    dom, ext = noms_equipes(p)
    eq = _equipe(p, issue)
    per = _suffixe_periode(p)

    if marche == "RESULTAT_1N2":
        if issue == "NUL":
            base = "Match nul"
        else:
            base = f"{eq} gagne"
        if not per and sport in ("hockey", "basket"):
            per = " (temps réglementaire, prolongation exclue)"
        return base + per
    if marche in ("VAINQUEUR", "RETIREMENT_OPTION"):
        if sport == "tennis":
            extra = " (remboursé si abandon)" if marche == "RETIREMENT_OPTION" else ""
            return f"{eq} gagne le match{extra}"
        if sport == "hockey":
            return f"{eq} gagne (prolongation et tirs au but inclus)"
        if sport == "basket":
            return f"{eq} gagne (prolongations incluses)"
        return f"{eq} gagne (remboursé si match nul)"
    if marche == "HANDICAP" and isinstance(ligne, (int, float)):
        h = float(ligne) if issue == "DOM" else -float(ligne)
        return _handicap(eq, h, sport) + per
    if marche == "TOTAL":
        return _total(issue, ligne, sport) + per
    if marche in ("TOTAL_DOM", "TOTAL_EXT"):
        cible = dom if marche == "TOTAL_DOM" else ext
        return f"{cible} : " + _total(issue, ligne, sport, "").lower() + per
    if marche in ("BOTH_TEAMS_TO_SCORE", "BTTS"):
        return ("Les deux équipes marquent" if issue == "YES" else "Au moins une équipe ne marque pas") + per
    if marche == "WIN_TO_NIL":
        return f"{eq} gagne sans encaisser de but"
    if marche == "RESULTAT_BTTS":
        quoi = {"DOM_YES": f"{dom} gagne", "EXT_YES": f"{ext} gagne", "ANY_WIN_YES": "Une équipe gagne (pas de nul)"}
        return f"{quoi.get(issue, issue)} et les deux équipes marquent"
    if marche == "RESULTAT_OVER25":
        quoi = {"DOM_OVER25": f"{dom} gagne", "EXT_OVER25": f"{ext} gagne", "ANY_WIN_OVER25": "Une équipe gagne (pas de nul)"}
        return f"{quoi.get(issue, issue)} et plus de 2,5 buts"
    if marche == "DC_BTTS":
        quoi = {"DC_1X_YES": f"{dom} ou nul", "DC_X2_YES": f"{ext} ou nul"}
        return f"{quoi.get(issue, issue)}, et les deux équipes marquent"
    if marche == "DC_OVER25":
        quoi = {"DC_1X_OVER25": f"{dom} ou nul", "DC_X2_OVER25": f"{ext} ou nul"}
        return f"{quoi.get(issue, issue)}, et plus de 2,5 buts"
    if marche == "CORRECT_SCORE" and "-" in issue:
        a, b = issue.split("-", 1)
        return f"Score exact : {dom} {a}-{b} {ext}"
    if marche in ("EARLY_PAYOUT_2BUTS", "EARLY_PAYOUT_2BUTS_BOOK"):
        return f"{eq} gagne (payé d'avance dès 2 buts d'avance)"
    if marche == "TENNIS_TIEBREAK":
        return "Au moins un tie-break dans le match" if issue == "YES" else "Aucun tie-break dans le match"
    if marche == "TENNIS_SETS_EXACT" and "-" in issue:
        a, b = issue.split("-", 1)
        return f"Score en sets : {dom} {a}-{b} {ext}"
    if marche == "TENNIS_GAGNE_SET":
        return f"{eq} gagne au moins un set"
    if marche == "JEUX_TOTAL":
        cible = "dans le 1er set" if str(p.get("periode")) == "SET1" else "dans le match"
        return _total(issue, ligne, "tennis", cible)
    if marche.startswith("JOUEUR:"):
        stat = marche.split(":", 1)[1]
        joueur = str(p.get("joueur") or "").strip() or str(p.get("selection") or "").split(" · ")[0]
        if stat == "But":
            return f"{joueur} marque au moins un but"
        nom = _STATS_JOUEUR.get(stat, stat)
        sens = "plus de" if issue == "PLUS" else "moins de"
        return f"{joueur} : {sens} {_n(ligne)} {nom}"
    if marche == "OUTRIGHT":
        return f"Vainqueur final : {nom_affichage_equipe(issue)}"
    if marche == "SIMPLE_GAGNANT":
        return f"{_cheval(p)} gagne la course"
    if marche == "SIMPLE_PLACE":
        n = int(p.get("places_payees") or 3)
        return f"{_cheval(p)} termine dans les {n} premiers"
    if marche == "GRILLE_1N2":
        pronos = p.get("pronos") or list(str(issue))
        return f"Grille {len(pronos)} matchs : " + "-".join(str(x) for x in pronos)
    if marche == "COMBO_BOOSTER":
        legs = p.get("legs") or []
        return f"Combiné de {len(legs)} sélections, toutes doivent passer"
    return str(p.get("selection") or marche)


def _cheval(p: dict) -> str:
    m = re.match(r"#?(\d+)\s+(.+?)\s*(\(|$)", str(p.get("selection") or ""))
    if m:
        return f"n°{m.group(1)} {m.group(2).strip()}"
    num = p.get("cheval_num") or p.get("issue")
    return f"n°{num}"


def evenement_pari(p: dict) -> str:
    """Nom lisible de l'événement (match, course, grille, compétition)."""
    tp = str(p.get("type_pari") or "")
    marche = str(p.get("marche") or "")
    if tp == "pmu_turf":
        r, c = p.get("reunion"), p.get("course")
        hippo = _titre(str(p.get("domicile") or "").strip())
        prix = _titre(str(p.get("exterieur") or "").strip())
        code = f"R{r}C{c} " if r and c else ""
        return f"{code}{hippo}" + (f" · {prix}" if prix else "")
    if tp in ("grille_fdj", "grille_winamax"):
        produit = str(p.get("produit") or p.get("ligue") or "Grille")
        if tp == "grille_winamax" and not produit.lower().startswith("winamax"):
            produit = f"Winamax {produit}"
        num = p.get("grid_number")
        return f"{produit} n°{num}" if num else produit
    if tp == "combo" or marche == "COMBO_BOOSTER":
        legs = p.get("legs") or []
        return f"Combiné {len(legs)} sélections" if legs else str(p.get("match_nom") or "Combiné")
    if marche == "OUTRIGHT":
        return str(p.get("ligue") or p.get("match_nom") or "")
    dom, ext = noms_equipes(p)
    if dom and ext:
        return f"{dom} – {ext}"
    return nom_affichage_equipe(p.get("match_nom"))


def libelle_pari(p: dict) -> str:
    return libelle_jambe(p)


def _grille_detail(p: dict) -> list[dict]:
    """Pronostic par match d'une grille, avec les noms d'équipes lisibles."""
    out = []
    pronos = p.get("pronos") or []
    for i, ev in enumerate(p.get("events_detail") or []):
        choix = ev.get("choix") or (pronos[i] if i < len(pronos) else "")
        dom = nom_affichage_equipe(ev.get("domicile"))
        ext = nom_affichage_equipe(ev.get("exterieur"))
        sens = {"1": f"{dom} gagne", "N": "match nul", "2": f"{ext} gagne"}.get(str(choix), str(choix))
        out.append({"num": ev.get("num") or i + 1, "match": f"{dom} – {ext}", "choix": choix, "sens": sens})
    return out


def resultat_texte(p: dict) -> str:
    """Résumé d'une ligne du résultat vérifié : « 3-4 · Temps réglementaire 3-3 · après prolongation »."""
    r = p.get("resultat") or {}
    if not isinstance(r, dict) or not (r.get("score") or r.get("detail")):
        return ""
    morceaux = [str(x) for x in (r.get("score"), r.get("detail")) if x]
    return " · ".join(morceaux)


def enrichir_libelles(p: dict) -> dict:
    """Ajoute ``evenement``, ``libelle`` (+ ``jambes`` / ``grille_detail``) et ``resultat_txt``."""
    p["evenement"] = evenement_pari(p)
    p["libelle"] = libelle_pari(p)
    dom, ext = noms_equipes(p)
    if p.get("type_pari") == "simple" and dom and ext:
        p["domicile_affiche"], p["exterieur_affiche"] = dom, ext
    if p.get("legs"):
        p["jambes"] = []
        for j in p["legs"]:
            info = {
                "evenement": evenement_pari({**j, "type_pari": "simple"}),
                "libelle": libelle_jambe(j),
                "cote": j.get("cote"),
            }
            if j.get("statut"):
                info["statut"] = j["statut"]
            res = j.get("resultat") or {}
            for k in ("score", "detail", "source", "url"):
                if res.get(k):
                    info[k] = res[k]
            p["jambes"].append(info)
    if p.get("events_detail") and str(p.get("type_pari") or "").startswith("grille"):
        p["grille_detail"] = _grille_detail(p)
    txt = resultat_texte(p)
    if txt:
        p["resultat_txt"] = txt
    return p
