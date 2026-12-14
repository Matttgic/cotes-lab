"""Normalisation et appariement flou de noms d'équipes, joueurs et rencontres."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from functools import lru_cache


_STOP_EQUIPES = {
    "fc", "cf", "ac", "as", "sc", "rc", "us", "og", "olympique", "sporting",
    "club", "athletic", "atletico", "real",
    "saint", "st", "de", "la", "le", "les", "du", "des", "el", "al", "los",
    "las", "bk", "fk", "if", "sk", "ik", "sv", "vfb", "vfl", "tsg", "rb", "ssc",
    "ss", "calcio", "cf", "bc", "hc", "basket", "hockey",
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
    "inter": "inter milan",
    "inter milano": "inter milan",
    "fc internazionale": "inter milan",
    "milan ac": "milan",
    "atl madrid": "atletico",
    "atl de madrid": "atletico",
    "atletico de madrid": "atletico",
    "ath bilbao": "bilbao",
    "man city": "manchester city",
    "man utd": "manchester united",
    "manchester utd": "manchester united",
    "man united": "manchester united",
    "sheffield utd": "sheffield united",
    "newcastle utd": "newcastle",
    "west ham utd": "west ham",
    "leeds utd": "leeds",
}

# Mots qui identifient un club parmi ceux d'une même ville : « Paris FC » ≠ « Paris Saint-Germain »,
# « Inter » ≠ « Milan », « Lazio Rome » ≠ « AS Rome ». Ils bloquent les raccourcis d'inclusion.
_MOTS_IDENTITE = {"inter", "germain", "lazio", "atl", "ath", "cercle", "wednesday", "rovers", "wanderers"}


def sans_accents(texte: str | None) -> str:
    s = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode("ascii")
    return s


@lru_cache(maxsize=8192)
def normaliser_nom(texte: str | None) -> str:
    s = sans_accents(_developper_abreviation_us(texte)).lower()
    s = s.replace("’", "'").replace("`", "'")
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = _ALIAS_EQUIPES.get(s, s)
    return s


def _developper_abreviation_us(texte: str | None) -> str | None:
    mots = str(texte or "").split()
    if len(mots) >= 2 and mots[0].isupper() and mots[0].isalpha() and mots[0] in _VILLES_US:
        return " ".join([_VILLES_US[mots[0]], *mots[1:]])
    return texte


@lru_cache(maxsize=8192)
def tokens_equipe(nom: str | None) -> tuple[str, ...]:
    norm = normaliser_nom(nom)
    mots = [m for m in norm.split() if m not in _STOP_EQUIPES and len(m) > 1]
    return tuple(mots or norm.split())


_RE_JEUNES = re.compile(r"\b(?:u|under|sub)[\s\-]?(1[5-9]|2[0-3])\b|\b(1[5-9]|2[0-3])\s?(?:ans|y)\b|\byouth\b|\bjuniors?\b|\bprimavera\b|\bespoirs?\b")
_RE_FEMININ = re.compile(r"\b(?:women|womens|woman|ladies|feminin|feminine|femenino|femmes|frauen|damen|fem|wfc)\b|\(\s*w\s*\)|\s+w$|\(\s*f\s*\)")
_RE_RESERVE = re.compile(r"(?:\s+(?:ii|b|reserves?|res|amateurs?)$)|\bjong\b|\bcastilla\b|\(\s*(?:ii|b|res|reserves?)\s*\)")


@lru_cache(maxsize=8192)
def categorie_equipe(nom: str | None) -> tuple[str, ...]:
    """Catégorie d'une équipe : jeunes (U17-U23), féminine ou réserve.

    Calculée sur le nom brut (avant suppression des parenthèses) pour qu'un « Arsenal (W) »,
    un « Lille U19 » ou un « Barcelona B » ne soient jamais confondus avec l'équipe première.
    """
    s = sans_accents(nom).lower().strip()
    if not s:
        return ()
    cats: list[str] = []
    m = _RE_JEUNES.search(s)
    if m:
        age = m.group(1) or m.group(2)
        cats.append(f"u{age}" if age else "jeunes")
    if _RE_FEMININ.search(s):
        cats.append("feminin")
    if _RE_RESERVE.search(s):
        cats.append("reserve")
    return tuple(cats)


@lru_cache(maxsize=16384)
def ressemblance_equipe(a: str | None, b: str | None) -> float:
    na, nb = normaliser_nom(a), normaliser_nom(b)
    if not na or not nb:
        return 0.0
    if categorie_equipe(a) != categorie_equipe(b):
        # « VfB Stuttgart » ≠ « VfB Stuttgart U19 » : jamais au-dessus d'un seuil d'appariement.
        return min(0.5, SequenceMatcher(None, na, nb).ratio())
    if na == nb:
        return 1.0
    nums_a = {int(x) for x in re.findall(r"\d+", na) if int(x) >= 100}
    nums_b = {int(x) for x in re.findall(r"\d+", nb) if int(x) >= 100}
    if nums_a != nums_b:
        return min(0.55, SequenceMatcher(None, na, nb).ratio())
    ta, tb = tokens_equipe(na), tokens_equipe(nb)
    plafond = 1.0
    if ta and tb:
        sa, sb = set(ta), set(tb)
        if sa == sb:
            return 0.98
        petit, grand = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
        if petit.issubset(grand) and not ((grand - petit) & _MOTS_IDENTITE):
            if len(petit) == 1:
                return 0.92
            # « UJAP Quimper » ⊂ « Beliers de Kemper Ujap Quimper » (nom commercial complet)
            return 0.9
        priv_a, priv_b = sa - sb, sb - sa
        if priv_a and priv_b and (sa & sb):
            # Même ville, club différent : « Manchester United » / « Manchester City »,
            # « Slovan Bratislava » / « Inter Bratislava », « Sparta Prague » / « Slavia Prague ».
            j_a, j_b = " ".join(sorted(priv_a)), " ".join(sorted(priv_b))
            abreviation = any(x.startswith(y) or y.startswith(x) for x in priv_a for y in priv_b)
            if not abreviation and SequenceMatcher(None, j_a, j_b).ratio() < 0.7:
                plafond = 0.6
        elif (grand - petit) & _MOTS_IDENTITE:
            plafond = 0.6
    r1 = SequenceMatcher(None, na, nb).ratio()
    r2 = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio() if (ta and tb) else 0.0
    # Règle stricte pour abréviations US courtes : "MIL Bucks" vs "Milwaukee Bucks"
    if ta and tb and len(ta[-1]) >= 4 and ta[-1] == tb[-1]:
        if (len(ta) == 2 and len(ta[0]) <= 3) or (len(tb) == 2 and len(tb[0]) <= 3):
            return min(plafond, max(r1, r2, 0.88))
    return min(plafond, max(r1, r2))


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


def categorie_match(dom: str | None, ext: str | None, ligue: str | None = None) -> tuple[str, ...]:
    """Catégorie globale d'un match déduite des noms d'équipes ET du nom de la compétition."""
    cats: set[str] = set()
    for txt in (dom, ext, ligue):
        if txt:
            cats.update(categorie_equipe(txt))
    return tuple(sorted(cats))


def _sans_categorie(nom: str | None) -> str:
    s = sans_accents(nom).lower().strip()
    s = _RE_JEUNES.sub(" ", s)
    s = _RE_FEMININ.sub(" ", s)
    s = _RE_RESERVE.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def memes_matchs(
    dom_a: str, ext_a: str, debut_a,
    dom_b: str, ext_b: str, debut_b,
    seuil: float = 0.78,
    tolerance_heures: float = 4.0,
    ligue_a: str | None = None,
    ligue_b: str | None = None,
) -> tuple[bool, bool]:
    """Retourne (correspondance_ok, est_inverse)."""
    da, db = instant_utc(debut_a), instant_utc(debut_b)
    if da is not None and db is not None:
        if abs((da - db).total_seconds()) > tolerance_heures * 3600:
            return False, False
    cmp_dom_a, cmp_ext_a, cmp_dom_b, cmp_ext_b = dom_a, ext_a, dom_b, ext_b
    if ligue_a is not None or ligue_b is not None:
        cat_a = categorie_match(dom_a, ext_a, ligue_a)
        cat_b = categorie_match(dom_b, ext_b, ligue_b)
        if cat_a != cat_b:
            return False, False
        if cat_a:
            # Catégorie déjà vérifiée à l'identique (ex: FR "Göztepe U19" vs Pinnacle ligue "U19 Super Lig")
            cmp_dom_a, cmp_ext_a = _sans_categorie(dom_a), _sans_categorie(ext_a)
            cmp_dom_b, cmp_ext_b = _sans_categorie(dom_b), _sans_categorie(ext_b)
    direct = min(ressemblance_equipe(cmp_dom_a, cmp_dom_b), ressemblance_equipe(cmp_ext_a, cmp_ext_b))
    inverse = min(ressemblance_equipe(cmp_dom_a, cmp_ext_b), ressemblance_equipe(cmp_ext_a, cmp_dom_b))
    if direct >= seuil and direct >= inverse:
        return True, False
    if inverse >= seuil:
        return True, True
    return False, False


# Préfixes abrégés utilisés par FDJ / Kambi / Unibet pour les franchises US (« CHI Bulls », « NO Pelicans »).
_VILLES_US = {
    "ATL": "Atlanta", "BOS": "Boston", "BKN": "Brooklyn", "CHA": "Charlotte", "CHI": "Chicago",
    "CLE": "Cleveland", "DAL": "Dallas", "DEN": "Denver", "DET": "Detroit", "GS": "Golden State",
    "GSW": "Golden State", "HOU": "Houston", "IND": "Indiana", "LA": "Los Angeles", "LAC": "Los Angeles",
    "LAL": "Los Angeles", "LAK": "Los Angeles", "MEM": "Memphis", "MIA": "Miami", "MIL": "Milwaukee",
    "MIN": "Minnesota", "NO": "New Orleans", "NOP": "New Orleans", "NY": "New York", "NYK": "New York",
    "NYR": "New York", "NYI": "New York", "OKC": "Oklahoma City", "ORL": "Orlando", "PHI": "Philadelphia",
    "PHX": "Phoenix", "POR": "Portland", "SAC": "Sacramento", "SA": "San Antonio", "SAS": "San Antonio",
    "TOR": "Toronto", "UTA": "Utah", "WAS": "Washington", "WSH": "Washington", "ANA": "Anaheim",
    "BUF": "Buffalo", "CGY": "Calgary", "CAR": "Carolina", "CBJ": "Columbus", "COL": "Colorado",
    "EDM": "Edmonton", "FLA": "Florida", "MTL": "Montréal", "NSH": "Nashville", "NJ": "New Jersey",
    "NJD": "New Jersey", "OTT": "Ottawa", "PIT": "Pittsburgh", "SJ": "San Jose", "SJS": "San Jose",
    "SEA": "Seattle", "STL": "St. Louis", "TB": "Tampa Bay", "TBL": "Tampa Bay", "VAN": "Vancouver",
    "VGK": "Vegas", "WPG": "Winnipeg",
}
_SURNOMS_US = {"tblazers": "Trail Blazers", "twolves": "Timberwolves", "blazers": "Trail Blazers"}


def nom_affichage_equipe(nom: str | None) -> str:
    """Nom lisible pour l'affichage : « CHI Bulls » → « Chicago Bulls », entités FDJ décodées."""
    brut = str(nom or "").strip()
    if not brut:
        return ""
    brut = (
        brut.replace("&s;", "'").replace("&q;", '"').replace("&a;", "&")
        .replace("&l;", "<").replace("&g;", ">").replace("&#39;", "'").replace("&amp;", "&")
    )
    mots = brut.split()
    if len(mots) >= 2 and mots[0].isupper() and mots[0].isalpha() and mots[0] in _VILLES_US:
        surnom = " ".join(mots[1:])
        surnom = _SURNOMS_US.get(surnom.lower(), surnom)
        return f"{_VILLES_US[mots[0]]} {surnom}"
    return brut
