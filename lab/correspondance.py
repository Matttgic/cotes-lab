"""Normalisation et appariement flou de noms d'équipes, joueurs et rencontres."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from functools import lru_cache


_STOP_EQUIPES = {
    "fc", "cf", "ac", "as", "sc", "rc", "us", "og", "olympique", "sporting",
    "club", "athletic", "atletico", "real", "inter", "united", "city", "town",
    "saint", "st", "de", "la", "le", "les", "du", "des", "el", "al", "los",
    "las", "bk", "fk", "if", "sk", "ik", "sv", "vfb", "vfl", "tsg", "rb", "ssc",
    "ss", "calcio", "cf", "bc", "hc", "basket", "hockey", "womens", "women",
    "ladies", "f", "u21", "u23", "u19",
}

_ALIAS_EQUIPES = {
    "paris sg": "paris saint germain",
    "psg": "paris saint germain",
    "om": "marseille",
    "ol": "lyon",
    "olympique lyonnais": "lyon",
    "olympique de marseille": "marseille",
    "stade rennais": "rennes",
    "stade brestois": "brest",
    "stade brestois 29": "brest",
    "losc lille": "lille",
    "losc": "lille",
    "angers sco": "angers",
    "havre ac": "le havre",
    "stade de reims": "reims",
    "asse": "saint etienne",
    "st etienne": "saint etienne",
    "as saint etienne": "saint etienne",
    "man utd": "manchester united",
    "man united": "manchester united",
    "man city": "manchester city",
    "spurs": "tottenham",
    "tottenham hotspur": "tottenham",
    "wolves": "wolverhampton",
    "wolverhampton wanderers": "wolverhampton",
    "nottm forest": "nottingham forest",
    "nott forest": "nottingham forest",
    "brighton hove albion": "brighton",
    "west ham united": "west ham",
    "newcastle united": "newcastle",
    "leeds united": "leeds",
    "bayern munchen": "bayern munich",
    "bayern munich": "bayern munich",
    "borussia monchengladbach": "monchengladbach",
    "bayer leverkusen": "leverkusen",
    "rb leipzig": "leipzig",
    "internazionale": "inter milan",
    "inter": "inter milan",
    "ac milan": "milan",
    "as roma": "roma",
    "ss lazio": "lazio",
    "atletico madrid": "atletico",
    "athletic bilbao": "bilbao",
    "athletic club": "bilbao",
    "racing 92": "racing",
    "stade toulousain": "toulouse",
    "stade francais": "stade francais paris",
    "la clippers": "los angeles clippers",
    "la lakers": "los angeles lakers",
    "ny knicks": "new york knicks",
    "ny rangers": "new york rangers",
    "ny islanders": "new york islanders",
    "nj devils": "new jersey devils",
    "tb lightning": "tampa bay lightning",
    "sj sharks": "san jose sharks",
    "vgk": "vegas golden knights",
    "okc thunder": "oklahoma city thunder",
    "gs warriors": "golden state warriors",
    "sa spurs": "san antonio spurs",
    "utah hockey club": "utah",
}


def sans_accents(texte: str | None) -> str:
    s = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode("ascii")
    return s


@lru_cache(maxsize=8192)
def normaliser_nom(texte: str | None) -> str:
    s = sans_accents(texte).lower()
    s = s.replace("’", "'").replace("`", "'")
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = _ALIAS_EQUIPES.get(s, s)
    return s


@lru_cache(maxsize=8192)
def tokens_equipe(nom: str | None) -> tuple[str, ...]:
    norm = normaliser_nom(nom)
    mots = [m for m in norm.split() if m not in _STOP_EQUIPES and len(m) > 1]
    return tuple(mots or norm.split())


@lru_cache(maxsize=16384)
def ressemblance_equipe(a: str | None, b: str | None) -> float:
    na, nb = normaliser_nom(a), normaliser_nom(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    nums_a = {int(x) for x in re.findall(r"\d+", na) if int(x) >= 100}
    nums_b = {int(x) for x in re.findall(r"\d+", nb) if int(x) >= 100}
    if nums_a != nums_b:
        return min(0.55, SequenceMatcher(None, na, nb).ratio())
    ta, tb = tokens_equipe(na), tokens_equipe(nb)
    if ta and tb:
        sa, sb = set(ta), set(tb)
        if sa == sb:
            return 0.98
        if len(sa) == 1 and sa.issubset(sb) or len(sb) == 1 and sb.issubset(sa):
            return 0.92
    r1 = SequenceMatcher(None, na, nb).ratio()
    r2 = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio() if (ta and tb) else 0.0
    # Règle stricte pour abréviations US courtes : "MIL Bucks" vs "Milwaukee Bucks"
    if ta and tb and len(ta[-1]) >= 4 and ta[-1] == tb[-1]:
        if (len(ta) == 2 and len(ta[0]) <= 3) or (len(tb) == 2 and len(tb[0]) <= 3):
            return max(r1, r2, 0.88)
    return max(r1, r2)


def cle_joueur(nom: str | None) -> str:
    """Clé normalisée « nom|initiale_prenom » pour rapprocher les joueurs US/FR."""
    brut = str(nom or "").strip()
    if "," in brut:
        gauche, droite = [p.strip() for p in brut.split(",", 1)]
        if droite and gauche:
            brut = f"{droite} {gauche}"
    s = normaliser_nom(brut)
    mots = [m for m in s.split() if m not in {"jr", "sr", "ii", "iii", "iv"}]
    if not mots:
        return ""
    if len(mots) == 1:
        return f"{mots[0]}||"
    return f"{mots[-1]}|{mots[0][0]}|"


def memes_joueurs(a: str | None, b: str | None) -> bool:
    ka, kb = cle_joueur(a), cle_joueur(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    na, nb = normaliser_nom(a), normaliser_nom(b)
    return SequenceMatcher(None, na, nb).ratio() >= 0.88


def instant_utc(valeur) -> datetime | None:
    if isinstance(valeur, datetime):
        return valeur if valeur.tzinfo else valeur.replace(tzinfo=timezone.utc)
    if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
        # Timestamp secondes ou millisecondes
        ts = float(valeur)
        if ts > 1e12:
            ts /= 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    if not isinstance(valeur, str) or not valeur.strip():
        return None
    try:
        dt = datetime.fromisoformat(valeur.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def memes_matchs(
    dom_a: str, ext_a: str, debut_a,
    dom_b: str, ext_b: str, debut_b,
    seuil: float = 0.78,
    tolerance_heures: float = 4.0,
) -> tuple[bool, bool]:
    """Retourne (correspondance_ok, est_inverse)."""
    da, db = instant_utc(debut_a), instant_utc(debut_b)
    if da is not None and db is not None:
        if abs((da - db).total_seconds()) > tolerance_heures * 3600:
            return False, False
    direct = min(ressemblance_equipe(dom_a, dom_b), ressemblance_equipe(ext_a, ext_b))
    inverse = min(ressemblance_equipe(dom_a, ext_b), ressemblance_equipe(ext_a, dom_b))
    if direct >= seuil and direct >= inverse:
        return True, False
    if inverse >= seuil:
        return True, True
    return False, False
