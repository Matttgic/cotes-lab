"""Module d'alertes multi-canaux (Web Push Chrome/PWA, ntfy, Telegram, Discord, Pushover) pour les nouveaux paris.

Inactif par défaut tant qu'aucun canal et aucun filtre de stratégies ne sont configurés.

Canaux supportés (activables indépendamment ou ensemble via secrets / variables d'environnement) :
- **Web Push natif Chrome / PWA** (gratuit, zéro appli à installer, écran verrouillé) :
  - ``VAPID_PRIVATE_KEY`` (Secret) + ``VAPID_PUBLIC_KEY`` (Variable)
  - ``WEBPUSH_SUBSCRIPTIONS`` (Secret : objet JSON d'abonnement ou tableau d'abonnements, avec filtres embarqués optionnels ``strategies``, ``sports``, ``ev_min``)
- **ntfy** (gratuit, sans compte, iOS / Android / Desktop) :
  - ``NTFY_TOPIC`` : nom de topic privé (ex. ``cotes-lab-a8f3k9x2``)
  - ``NTFY_URL`` : serveur ntfy (défaut ``https://ntfy.sh``)
  - ``NTFY_TOKEN`` : jeton Bearer optionnel si serveur privé
- **Telegram** (gratuit) :
  - ``TELEGRAM_BOT_TOKEN`` + ``TELEGRAM_CHAT_ID``
- **Discord** (gratuit) :
  - ``DISCORD_WEBHOOK_URL``
- **Pushover** :
  - ``PUSHOVER_TOKEN`` + ``PUSHOVER_USER``

Filtres unifiés :
- ``ALERTES_STRATEGIES`` (ou rétro-compatible ``PUSHOVER_STRATEGIES``) :
  liste séparée par virgules d'IDs de stratégies (ex. ``props_us_v2,props_us``),
  ou ``actives`` (toutes les stratégies actives), ou ``toutes``.
- ``ALERTES_SPORTS`` (optionnel, vide = tous) :
  ex. ``nba``, ``basket``, ``nhl``, ``hockey``, ``football``, ``tennis``, ``hippisme``.
- ``ALERTES_EV_MIN`` (optionnel, défaut 0) :
  seuil minimal d'EV en pourcentage (ex. ``6`` pour +6 %) ou décimal (``0.06``).
- ``ALERTES_SITE_URL`` (défaut ``https://matttgic.github.io/cotes-lab/``) :
  URL publique utilisée pour les liens cliquables dans les notifications.
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import requests

from .config import STRATEGIES_META
from .correspondance import instant_utc
from .libelles import evenement_pari, libelle_pari
from .pedagogie import FICHES_STRATEGIES
from .stockage import ecrire_json, lire_json

logger = logging.getLogger(__name__)

PUSHOVER_API = "https://api.pushover.net/1/messages.json"
NTFY_DEFAULT_URL = "https://ntfy.sh"
DEFAULT_SITE_URL = "https://matttgic.github.io/cotes-lab/"
DEFAULT_VAPID_SUBJECT = "mailto:cotes-lab@users.noreply.github.com"
_TZ_PARIS = ZoneInfo("Europe/Paris")

_ALIAS_SPORTS: dict[str, str] = {
    "basket": "basket",
    "basketball": "basket",
    "foot": "football",
    "football": "football",
    "soccer": "football",
    "hockey": "hockey",
    "tennis": "tennis",
    "turf": "hippisme",
    "pmu": "hippisme",
    "hippisme": "hippisme",
    "nba": "nba",
    "nhl": "nhl",
}

_EMOJI_SPORT: dict[str, str] = {
    "basket": "🏀",
    "football": "⚽",
    "hockey": "🏒",
    "tennis": "🎾",
    "hippisme": "🐎",
}

_TAG_NTFY_SPORT: dict[str, str] = {
    "basket": "basketball",
    "football": "soccer",
    "hockey": "ice_hockey",
    "tennis": "tennis",
    "hippisme": "horse_racing",
}


def _normaliser_liste_strats(val: Any) -> set[str]:
    if isinstance(val, str):
        return {s.strip().lower() for s in val.split(",") if s.strip()}
    if isinstance(val, (list, tuple, set)):
        return {str(s).strip().lower() for s in val if str(s).strip()}
    return set()


def _normaliser_liste_sports(val: Any) -> set[str]:
    items = val.split(",") if isinstance(val, str) else (list(val) if isinstance(val, (list, tuple, set)) else [])
    out: set[str] = set()
    for tok in items:
        k = str(tok).strip().lower()
        if not k or k in ("tous", "all", "*"):
            return set()
        out.add(_ALIAS_SPORTS.get(k, k))
    return out


def _normaliser_ev_min(val: Any) -> float:
    brut = str(val if val is not None else "").strip().replace(",", ".").replace("%", "")
    if not brut:
        return 0.0
    try:
        num = float(brut)
    except ValueError:
        return 0.0
    if num <= 0.0:
        return 0.0
    return (num / 100.0) if num >= 1.0 else num


def strategies_actives(environ=None) -> set[str]:
    """Retourne les identifiants de stratégies éligibles aux alertes (ou ``{"actives"}`` / ``{"toutes"}``)."""
    env = os.environ if environ is None else environ
    brut = str(env.get("ALERTES_STRATEGIES") or env.get("PUSHOVER_STRATEGIES") or "").strip()
    return _normaliser_liste_strats(brut)


def sports_filtres(environ=None) -> set[str]:
    """Retourne le filtre de sports/ligues normalisé (vide = tous les sports)."""
    env = os.environ if environ is None else environ
    brut = str(env.get("ALERTES_SPORTS") or "").strip()
    return _normaliser_liste_sports(brut)


def ev_min_alerte(environ=None) -> float:
    """Seuil EV minimal en décimal (ex. ``"6"`` ou ``"0.06"`` -> ``0.06``)."""
    env = os.environ if environ is None else environ
    return _normaliser_ev_min(env.get("ALERTES_EV_MIN"))


def abonnements_webpush(environ=None) -> list[dict[str, Any]]:
    """Parse ``WEBPUSH_SUBSCRIPTIONS`` (ou ``WEBPUSH_SUBSCRIPTION``) en liste d'abonnements valides."""
    env = os.environ if environ is None else environ
    brut = str(env.get("WEBPUSH_SUBSCRIPTIONS") or env.get("WEBPUSH_SUBSCRIPTION") or "").strip()
    if not brut:
        return []
    candidats: list[Any] = []
    try:
        parsed = json.loads(brut)
        candidats = parsed if isinstance(parsed, list) else [parsed]
    except ValueError:
        # Tolère plusieurs objets JSON séparés par des retours à la ligne
        for ligne in brut.splitlines():
            ligne = ligne.strip()
            if not ligne:
                continue
            try:
                obj = json.loads(ligne)
                if isinstance(obj, list):
                    candidats.extend(obj)
                else:
                    candidats.append(obj)
            except ValueError:
                continue
    valides: list[dict[str, Any]] = []
    vus: set[str] = set()
    for item in candidats:
        if not isinstance(item, dict):
            continue
        endpoint = str(item.get("endpoint") or "").strip()
        keys = item.get("keys")
        if not endpoint.startswith("https://") or not isinstance(keys, dict):
            continue
        p256dh = str(keys.get("p256dh") or "").strip()
        auth = str(keys.get("auth") or "").strip()
        if not p256dh or not auth or endpoint in vus:
            continue
        vus.add(endpoint)
        propre: dict[str, Any] = {
            "endpoint": endpoint,
            "keys": {"p256dh": p256dh, "auth": auth},
        }
        if "strategies" in item:
            propre["strategies"] = item["strategies"]
        if "sports" in item:
            propre["sports"] = item["sports"]
        if "ev_min" in item:
            propre["ev_min"] = item["ev_min"]
        valides.append(propre)
    return valides


def canaux_configures(environ=None) -> list[str]:
    """Liste des canaux serveur prêts à envoyer (sans jamais exposer les secrets)."""
    env = os.environ if environ is None else environ
    canaux: list[str] = []
    if str(env.get("VAPID_PRIVATE_KEY") or "").strip() and abonnements_webpush(env):
        canaux.append("webpush")
    if str(env.get("NTFY_TOPIC") or "").strip():
        canaux.append("ntfy")
    if str(env.get("TELEGRAM_BOT_TOKEN") or "").strip() and str(env.get("TELEGRAM_CHAT_ID") or "").strip():
        canaux.append("telegram")
    if str(env.get("DISCORD_WEBHOOK_URL") or "").strip():
        canaux.append("discord")
    if str(env.get("PUSHOVER_TOKEN") or "").strip() and str(env.get("PUSHOVER_USER") or "").strip():
        canaux.append("pushover")
    return canaux


def pari_correspond_filtres(
    pari: dict[str, Any],
    *,
    strats: set[str],
    sports: set[str] | None = None,
    ev_min: float = 0.0,
) -> bool:
    """Vérifie si un pari satisfait les filtres de stratégie, sport/ligue et EV minimale."""
    if not strats:
        return False
    strat = str(pari.get("strategie") or "").strip().lower()
    if not strat:
        return False
    if "toutes" in strats:
        pass
    elif "actives" in strats:
        meta = STRATEGIES_META.get(strat)
        if not (meta and meta.active):
            return False
    elif strat not in strats:
        return False

    if sports:
        sp = _ALIAS_SPORTS.get(str(pari.get("sport") or "").strip().lower(), str(pari.get("sport") or "").strip().lower())
        ligue = str(pari.get("ligue") or "").strip().lower()
        ok_sport = False
        for cible in sports:
            if cible == "nba":
                if "nba" in ligue or sp == "nba":
                    ok_sport = True
                    break
            elif cible == "nhl":
                if "nhl" in ligue or sp == "nhl":
                    ok_sport = True
                    break
            elif sp == cible or cible in ligue:
                ok_sport = True
                break
        if not ok_sport:
            return False

    ev = float(pari.get("ev") or 0.0)
    if ev_min > 0.0 and ev + 1e-9 < ev_min:
        return False
    return True


def _heure_paris(iso_str: Any) -> str:
    dt = instant_utc(iso_str)
    if not dt:
        return ""
    return dt.astimezone(_TZ_PARIS).strftime("%d/%m %H:%M")


def _bookmaker_court(bk: str) -> str:
    """Nom court du bookmaker pour tenir sur 1 ligne de prévisualisation mobile."""
    nom = re.sub(r"\s*\([^)]*\)", "", str(bk or "FR")).strip()
    nom = re.sub(r"\s+en\s+ligne$", "", nom, flags=re.IGNORECASE).strip()
    nom = re.sub(r"\s+FR$", "", nom, flags=re.IGNORECASE).strip()
    if nom.lower() == "pmu sport":
        return "PMU"
    return nom or "FR"


def _mise_arrondie_dessus(mise: float) -> int:
    """Arrondit la mise papier à l'euro supérieur (ex. 11,50 € -> 12 €)."""
    if mise <= 0.0:
        return 0
    return int(math.ceil(mise - 1e-9))


def _compacter_libelle_notif(lib: str) -> str:
    """Compacte « plus de » / « moins de » en « + » / « - » pour afficher tout le pari en prévisualisation mobile."""
    txt = str(lib or "").strip()
    if not txt:
        return ""
    txt = re.sub(r"\s*(?::|—|–|-)\s*plus\s+de\s+", " +", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s*(?::|—|–|-)\s*moins\s+de\s+", " -", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\bplus\s+de\s+", "+", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\bmoins\s+de\s+", "-", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\bpasses\s+décisives\b", "passes", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\bpaniers\s+à\s+3\s+points\b", "3 pts", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s+dans\s+le\s+match\b", "", txt, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", txt).strip()


def formater_message_alerte(pari: dict[str, Any], *, site_url: str = DEFAULT_SITE_URL) -> dict[str, Any]:
    """Construit un message lisible en français clair optimisé pour la prévisualisation mobile + lien profond."""
    strat = str(pari.get("strategie") or "")
    fiche = FICHES_STRATEGIES.get(strat) or {}
    meta = STRATEGIES_META.get(strat)
    nom_strat = str(fiche.get("titre_court") or (meta.nom if meta else strat) or strat)

    sport = str(pari.get("sport") or "").lower()
    emoji = _EMOJI_SPORT.get(sport, "🎯")
    ev_pct = round(float(pari.get("ev") or 0.0) * 100.0, 1)
    ev_txt = f"+{ev_pct:.1f}".replace(".", ",") + " %"

    ev_titre = evenement_pari(pari) or str(pari.get("match_nom") or "")
    lib_brut = libelle_pari(pari) or str(pari.get("selection") or "")
    lib = _compacter_libelle_notif(lib_brut)
    bk = str(pari.get("bookmaker") or "FR")
    bk_court = _bookmaker_court(bk)
    cote = float(pari.get("cote") or 0.0)
    cote_juste = pari.get("cote_juste")
    proba = float(pari.get("proba_juste") or 0.0)
    mise = float(pari.get("mise") or 0.0)
    mise_arr = _mise_arrondie_dessus(mise)
    depart = _heure_paris(pari.get("debut"))
    ligue = str(pari.get("ligue") or "").strip()

    base_url = (site_url or DEFAULT_SITE_URL).rstrip("/")
    url_fiche = f"{base_url}/#/strategie/{strat}" if strat else f"{base_url}/#/opportunites"

    # Titre compact (<= 30 car.) : cote + mise arrondie au-dessus + bookmaker directement visibles sur l'écran verrouillé
    if mise_arr > 0:
        titre_complet = f"{emoji} @{cote:.2f} · Mise {mise_arr} € · {bk_court}"
        titre = titre_complet if len(titre_complet) <= 30 else f"{emoji} @{cote:.2f} · {mise_arr} € · {bk_court}"
    else:
        titre = f"{emoji} @{cote:.2f} · {bk_court} · EV {ev_txt}"

    # 1re ligne continue sans saut de ligne prématuré : le pari compact (+ / -) + l'EV tiennent dans la prévisualisation repliée
    lignes = [
        f"{lib} · EV {ev_txt}",
        f"{nom_strat} · {ev_titre}" + (f" · {ligue}" if ligue else "") + (f" · Départ {depart}" if depart else ""),
    ]
    if cote_juste and proba > 0:
        mise_txt = f" · Mise exacte : {mise:.2f} € (arr. {mise_arr} €)" if mise_arr > 0 else ""
        lignes.append(f"Juste prix : {float(cote_juste):.2f} ({proba * 100:.1f} %){mise_txt}".replace(".", ","))
    elif mise_arr > 0:
        lignes.append(f"Mise papier : {mise:.2f} € (arr. {mise_arr} €)".replace(".", ","))
    note = str(pari.get("note") or "").strip()
    if note:
        lignes.append(note[:220])

    corps = "\n".join(lignes)

    html_telegram = (
        f"<b>{html.escape(titre)}</b>\n"
        f"<b>{html.escape(lib)}</b> · EV <code>{html.escape(ev_txt)}</code>\n"
        f"{html.escape(nom_strat)} · {html.escape(ev_titre)}"
        + (f" · <i>{html.escape(ligue)}</i>" if ligue else "")
        + (f" · Départ {html.escape(depart)}" if depart else "")
        + "\n"
        + (
            f"Juste prix <code>{float(cote_juste):.2f}</code> ({proba * 100:.1f} %) · Mise papier <code>{mise:.2f} €</code> (arr. <b>{mise_arr} €</b>)\n"
            if (cote_juste and proba > 0) else ""
        )
        + (f"<i>{html.escape(note[:200])}</i>\n" if note else "")
        + f'<a href="{html.escape(url_fiche)}">Ouvrir dans COTES·LAB ↗</a>'
    )

    return {
        "titre": titre,
        "corps": corps,
        "html_telegram": html_telegram,
        "url": url_fiche,
        "strategie": strat,
        "ev_pct": ev_pct,
        "ev_txt": ev_txt,
        "nom_strat": nom_strat,
        "evenement": ev_titre,
        "libelle": lib,
        "bookmaker": bk,
        "cote": cote,
        "cote_juste": cote_juste,
        "mise": mise,
        "mise_arrondie": mise_arr,
        "depart": depart,
        "sport": sport,
        "ntfy_tags": [_TAG_NTFY_SPORT.get(sport, "bell"), "chart_with_upwards_trend"],
    }


def _id_abonnement_webpush(sub: dict[str, Any]) -> str:
    """Identifiant court anonymisé (SHA-256) pour le dédoublonnage sans jamais exposer l'endpoint FCM."""
    return hashlib.sha256(str(sub.get("endpoint") or "").encode("utf-8")).hexdigest()[:12]


def _filtres_webpush(
    sub: dict[str, Any],
    *,
    defaut_strats: set[str],
    defaut_sports: set[str],
    defaut_ev_min: float,
) -> tuple[set[str], set[str], float]:
    """Résout les filtres propres à un abonnement Chrome (ou hérite des variables globales)."""
    if "strategies" in sub:
        strats = _normaliser_liste_strats(sub.get("strategies"))
        sports = _normaliser_liste_sports(sub.get("sports")) if "sports" in sub else set()
        ev_min = _normaliser_ev_min(sub.get("ev_min")) if "ev_min" in sub else 0.0
        return strats, sports, ev_min
    return defaut_strats, defaut_sports, defaut_ev_min


def _envoyer_un_webpush(sub: dict[str, Any], msg: dict[str, Any], env: dict[str, Any]) -> bool:
    """Envoie une notification Web Push chiffrée (RFC 8291 + VAPID) vers Chrome / PWA."""
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        logger.warning("pywebpush non installé : impossible d'envoyer les notifications Web Push")
        return False

    vapid_priv = str(env.get("VAPID_PRIVATE_KEY") or "").strip()
    if not vapid_priv:
        return False
    subject = str(env.get("VAPID_SUBJECT") or DEFAULT_VAPID_SUBJECT).strip() or DEFAULT_VAPID_SUBJECT
    payload = json.dumps(
        {
            "title": msg["titre"][:180],
            "body": msg["corps"][:800],
            "url": msg["url"],
            "tag": f"cotes-lab-{msg.get('strategie') or 'pari'}",
        },
        ensure_ascii=False,
    )
    sub_info = {
        "endpoint": sub["endpoint"],
        "keys": sub["keys"],
    }
    try:
        resp = webpush(
            subscription_info=sub_info,
            data=payload,
            vapid_private_key=vapid_priv,
            vapid_claims={"sub": subject},
            ttl=3600,
            headers={"Urgency": "high"},
            timeout=10,
        )
    except WebPushException as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None)
        if code in (404, 410):
            logger.warning("WebPush HTTP %s : abonnement expiré (réactiver sur #/alertes)", code)
        else:
            logger.warning("WebPush erreur HTTP %s", code or "inconnue")
        return False
    except Exception as exc:
        logger.warning("WebPush erreur : %s", type(exc).__name__)
        return False
    status = getattr(resp, "status_code", 201)
    if 200 <= int(status) < 300:
        return True
    logger.warning("WebPush HTTP %s", status)
    return False


def _envoyer_ntfy(msg: dict[str, Any], env: dict[str, Any]) -> bool:
    topic = str(env.get("NTFY_TOPIC") or "").strip().strip("/")
    base = str(env.get("NTFY_URL") or NTFY_DEFAULT_URL).strip().rstrip("/")
    token = str(env.get("NTFY_TOKEN") or "").strip()
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = {
        "topic": topic,
        "title": msg["titre"][:250],
        "message": msg["corps"][:1500],
        "click": msg["url"],
        "tags": msg["ntfy_tags"],
        "priority": 4 if msg["ev_pct"] >= 12.0 else 3,
    }
    r = requests.post(base, json=payload, headers=headers, timeout=10)
    if 200 <= r.status_code < 300:
        return True
    logger.warning("ntfy HTTP %s", r.status_code)
    return False


def _envoyer_telegram(msg: dict[str, Any], env: dict[str, Any]) -> bool:
    token = str(env.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = str(env.get("TELEGRAM_CHAT_ID") or "").strip()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": msg["html_telegram"][:4000],
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    r = requests.post(url, json=payload, timeout=10)
    if r.status_code == 200:
        return True
    logger.warning("Telegram HTTP %s", r.status_code)
    return False


def _envoyer_discord(msg: dict[str, Any], env: dict[str, Any]) -> bool:
    webhook = str(env.get("DISCORD_WEBHOOK_URL") or "").strip()
    couleur = 0x146346 if msg["ev_pct"] >= 10.0 else 0x6B21A8
    fields = [
        {"name": "Bookmaker & Cote", "value": f"{msg['bookmaker']} @ **{msg['cote']:.2f}**", "inline": True},
        {"name": "EV estimée", "value": f"**{msg['ev_txt']}**", "inline": True},
        {"name": "Mise papier", "value": f"{msg['mise']:.2f} €", "inline": True},
    ]
    if msg["depart"]:
        fields.append({"name": "Départ (Paris)", "value": msg["depart"], "inline": True})
    payload = {
        "embeds": [{
            "title": msg["titre"][:256],
            "url": msg["url"],
            "description": f"**{msg['libelle']}**\n{msg['evenement']}",
            "color": couleur,
            "fields": fields,
            "footer": {"text": "COTES·LAB · Simulation papier ANJ"},
        }]
    }
    r = requests.post(webhook, json=payload, timeout=10)
    if 200 <= r.status_code < 300:
        return True
    logger.warning("Discord HTTP %s", r.status_code)
    return False


def _envoyer_pushover(msg: dict[str, Any], env: dict[str, Any]) -> bool:
    token = str(env.get("PUSHOVER_TOKEN") or "").strip()
    user = str(env.get("PUSHOVER_USER") or "").strip()
    r = requests.post(
        PUSHOVER_API,
        data={
            "token": token,
            "user": user,
            "title": msg["titre"][:250],
            "message": msg["corps"][:1024],
            "url": msg["url"],
            "url_title": "Ouvrir dans COTES·LAB",
        },
        timeout=10,
    )
    if r.status_code == 200:
        return True
    logger.warning("Pushover HTTP %s", r.status_code)
    return False


_ENVOIS = {
    "ntfy": _envoyer_ntfy,
    "telegram": _envoyer_telegram,
    "discord": _envoyer_discord,
    "pushover": _envoyer_pushover,
}


def _charger_envoyes(dossier_donnees: Path) -> tuple[Path, set[str]]:
    chemin = dossier_donnees / "alertes_envoyees.json"
    cles = set(lire_json(chemin, []))
    # Rétro-compatibilité : importe les anciens IDs Pushover pour éviter tout doublon
    ancien = dossier_donnees / "pushover_envoyes.json"
    if ancien.exists():
        for pid in lire_json(ancien, []):
            cles.add(f"pushover|{pid}")
    return chemin, cles


def envoyer_alertes(
    nouveaux_paris: Iterable[dict],
    dossier_donnees: Path,
    *,
    environ=None,
) -> dict[str, Any]:
    """Envoie les alertes sur tous les canaux configurés pour les paris correspondant aux filtres."""
    env = os.environ if environ is None else environ
    canaux = canaux_configures(env)
    actives = strategies_actives(env)
    sports = sports_filtres(env)
    ev_min = ev_min_alerte(env)
    site_url = str(env.get("ALERTES_SITE_URL") or DEFAULT_SITE_URL).strip() or DEFAULT_SITE_URL

    subs_wp = abonnements_webpush(env) if "webpush" in canaux else []
    wp_configs = [
        (sub, *_filtres_webpush(sub, defaut_strats=actives, defaut_sports=sports, defaut_ev_min=ev_min))
        for sub in subs_wp
    ]
    strats_resume = set(actives)
    sports_resume = set(sports)
    for _, st_sub, sp_sub, _ in wp_configs:
        strats_resume.update(st_sub)
        sports_resume.update(sp_sub)

    canaux_standards = [c for c in canaux if c != "webpush"]
    a_un_filtre = bool(actives) or any(bool(st_sub) for _, st_sub, _, _ in wp_configs)

    base_res: dict[str, Any] = {
        "envoyes": 0,
        "ignores": 0,
        "erreurs": 0,
        "canaux": canaux,
        "webpush_appareils": len(subs_wp),
        "strategies": sorted(strats_resume),
        "sports": sorted(sports_resume),
        "ev_min": round(ev_min, 4),
    }
    if not canaux or not a_un_filtre:
        if canaux and not a_un_filtre:
            base_res["avertissement"] = "Canal configuré mais ALERTES_STRATEGIES est vide (aucune alerte envoyée)."
        return base_res

    chemin_envoyes, envoyes_cles = _charger_envoyes(dossier_donnees)
    envoyes = ignores = erreurs = 0
    modifie = False

    for p in nouveaux_paris:
        pid = str(p.get("id") or "")
        if not pid:
            continue

        msg: dict[str, Any] | None = None
        correspond_au_moins_un = False

        # 1. Web Push Chrome / PWA (filtres par appareil ou globaux)
        for sub, st_sub, sp_sub, ev_sub in wp_configs:
            if not pari_correspond_filtres(p, strats=st_sub, sports=sp_sub, ev_min=ev_sub):
                continue
            correspond_au_moins_un = True
            cle = f"webpush:{_id_abonnement_webpush(sub)}|{pid}"
            if cle in envoyes_cles:
                continue
            if msg is None:
                msg = formater_message_alerte(p, site_url=site_url)
            if _envoyer_un_webpush(sub, msg, env):
                envoyes_cles.add(cle)
                envoyes += 1
                modifie = True
            else:
                erreurs += 1

        # 2. Canaux classiques (ntfy, Telegram, Discord, Pushover)
        if canaux_standards and pari_correspond_filtres(p, strats=actives, sports=sports, ev_min=ev_min):
            correspond_au_moins_un = True
            if msg is None:
                msg = formater_message_alerte(p, site_url=site_url)
            for canal in canaux_standards:
                cle = f"{canal}|{pid}"
                if cle in envoyes_cles:
                    continue
                try:
                    ok = _ENVOIS[canal](msg, env)
                except requests.RequestException as exc:
                    ok = False
                    logger.warning("Alerte %s erreur réseau : %s", canal, exc)
                if ok:
                    envoyes_cles.add(cle)
                    envoyes += 1
                    modifie = True
                else:
                    erreurs += 1

        if not correspond_au_moins_un:
            ignores += 1

    if modifie:
        ecrire_json(chemin_envoyes, sorted(envoyes_cles)[-10000:])

    base_res["envoyes"] = envoyes
    base_res["ignores"] = ignores
    base_res["erreurs"] = erreurs
    return base_res


def envoyer_alerte_test(*, environ=None) -> dict[str, Any]:
    """Envoie une notification de test réaliste (exemple Prop NBA) sur tous les canaux configurés."""
    env = os.environ if environ is None else environ
    canaux = canaux_configures(env)
    if not canaux:
        return {"envoyes": 0, "erreurs": 0, "canaux": [], "webpush_appareils": 0}
    site_url = str(env.get("ALERTES_SITE_URL") or DEFAULT_SITE_URL).strip() or DEFAULT_SITE_URL
    pari_exemple = {
        "id": f"test|{int(datetime.now(timezone.utc).timestamp())}",
        "strategie": "props_us_v2",
        "type_pari": "simple",
        "sport": "basket",
        "ligue": "NBA",
        "domicile": "Boston Celtics",
        "exterieur": "Denver Nuggets",
        "debut": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "bookmaker": "Unibet FR",
        "marche": "JOUEUR:Rebounds",
        "joueur": "Nikola Jokic",
        "ligne": 11.5,
        "issue": "PLUS",
        "cote": 2.15,
        "cote_juste": 1.88,
        "proba_juste": 0.532,
        "ev": 0.1438,
        "mise": 11.5,
        "note": "Test COTES·LAB — vos notifications fonctionnent !",
    }
    msg = formater_message_alerte(pari_exemple, site_url=site_url)
    envoyes = erreurs = 0
    subs_wp = abonnements_webpush(env) if "webpush" in canaux else []
    for sub in subs_wp:
        if _envoyer_un_webpush(sub, msg, env):
            envoyes += 1
        else:
            erreurs += 1
    for canal in [c for c in canaux if c != "webpush"]:
        try:
            ok = _ENVOIS[canal](msg, env)
        except requests.RequestException as exc:
            ok = False
            logger.warning("Test alerte %s erreur réseau : %s", canal, exc)
        if ok:
            envoyes += 1
        else:
            erreurs += 1
    return {"envoyes": envoyes, "erreurs": erreurs, "canaux": canaux, "webpush_appareils": len(subs_wp)}
