from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import requests

from lab.alertes import (
    canaux_configures,
    envoyer_alerte_test,
    envoyer_alertes,
    ev_min_alerte,
    formater_message_alerte,
    pari_correspond_filtres,
    sports_filtres,
    strategies_actives,
)


def _pari_nba_prop(pid: str = "nba1", strategie: str = "props_us_v2", ev: float = 0.14) -> dict:
    return {
        "id": pid,
        "strategie": strategie,
        "type_pari": "simple",
        "sport": "basket",
        "ligue": "NBA",
        "domicile": "Boston Celtics",
        "exterieur": "Denver Nuggets",
        "debut": "2026-12-16T23:30:00+00:00",
        "bookmaker": "Unibet FR",
        "marche": "JOUEUR:Rebounds",
        "joueur": "Nikola Jokic",
        "ligne": 11.5,
        "issue": "PLUS",
        "cote": 2.15,
        "cote_juste": 1.88,
        "proba_juste": 0.532,
        "ev": ev,
        "mise": 11.5,
        "note": "Consensus 3 books US (FD/DK/MGM)",
    }


def test_parseurs_configuration():
    assert canaux_configures({}) == []
    assert canaux_configures({
        "NTFY_TOPIC": "cotes-lab-xyz",
        "TELEGRAM_BOT_TOKEN": "123:abc",
        "TELEGRAM_CHAT_ID": "999",
        "DISCORD_WEBHOOK_URL": "https://discord.com/api/webhooks/1/2",
        "PUSHOVER_TOKEN": "tok",
        "PUSHOVER_USER": "usr",
    }) == ["ntfy", "telegram", "discord", "pushover"]
    # Telegram incomplet ignoré
    assert canaux_configures({"TELEGRAM_BOT_TOKEN": "123:abc"}) == []

    # Stratégies + rétro-compatibilité PUSHOVER_STRATEGIES
    assert strategies_actives({"ALERTES_STRATEGIES": " props_us_v2 , PROPS_US "}) == {"props_us_v2", "props_us"}
    assert strategies_actives({"PUSHOVER_STRATEGIES": "props_us"}) == {"props_us"}
    assert strategies_actives({}) == set()

    # Sports & alias
    assert sports_filtres({"ALERTES_SPORTS": "NBA, foot, turf"}) == {"nba", "football", "hippisme"}
    assert sports_filtres({"ALERTES_SPORTS": "basketball,nhl"}) == {"basket", "nhl"}
    assert sports_filtres({"ALERTES_SPORTS": "tous"}) == set()
    assert sports_filtres({}) == set()

    # EV minimale (% ou décimal)
    assert ev_min_alerte({"ALERTES_EV_MIN": "6"}) == 0.06
    assert ev_min_alerte({"ALERTES_EV_MIN": "6,5%"}) == 0.065
    assert ev_min_alerte({"ALERTES_EV_MIN": "0.08"}) == 0.08
    assert ev_min_alerte({"ALERTES_EV_MIN": "invalide"}) == 0.0
    assert ev_min_alerte({}) == 0.0


def test_pari_correspond_filtres_nba_actives_ev():
    p_nba = _pari_nba_prop()
    p_euro = {**p_nba, "id": "euro1", "ligue": "Euroleague"}
    p_nhl = {**p_nba, "id": "nhl1", "sport": "hockey", "ligue": "NHL"}
    p_archive = {**p_nba, "id": "arch1", "strategie": "mutualise_fdj", "sport": "football", "ligue": "Ligue 1"}

    # Filtre ciblé Props NBA
    assert pari_correspond_filtres(p_nba, strats={"props_us_v2", "props_us"}, sports={"nba"}, ev_min=0.05)
    assert not pari_correspond_filtres(p_euro, strats={"props_us_v2", "props_us"}, sports={"nba"})
    assert not pari_correspond_filtres(p_nhl, strats={"props_us_v2", "props_us"}, sports={"nba"})
    assert not pari_correspond_filtres(p_nba, strats={"props_us_v2"}, sports={"nba"}, ev_min=0.20)

    # Filtre "basket" inclut NBA et Euroleague mais pas NHL
    assert pari_correspond_filtres(p_nba, strats={"props_us_v2"}, sports={"basket"})
    assert pari_correspond_filtres(p_euro, strats={"props_us_v2"}, sports={"basket"})
    assert not pari_correspond_filtres(p_nhl, strats={"props_us_v2"}, sports={"basket"})

    # Filtre "actives" inclut props_us_v2 (active) et exclut mutualise_fdj (archivée)
    assert pari_correspond_filtres(p_nba, strats={"actives"})
    assert not pari_correspond_filtres(p_archive, strats={"actives"})
    assert pari_correspond_filtres(p_archive, strats={"toutes"})


def test_formater_message_alerte_fr_et_lien():
    msg = formater_message_alerte(_pari_nba_prop(), site_url="https://example.test/lab/")
    assert msg["titre"] == "🏀 @2.15 · Mise 12 € · Unibet"
    assert len(msg["titre"]) <= 30
    assert msg["mise_arrondie"] == 12
    assert msg["libelle"] == "Nikola Jokic +11,5 rebonds"
    premiere_ligne = msg["corps"].splitlines()[0]
    assert premiere_ligne == "Nikola Jokic +11,5 rebonds · EV +14,0 %"
    assert "Boston Celtics" in msg["corps"]
    assert msg["url"] == "https://example.test/lab/#/strategie/props_us_v2"
    assert '<a href="https://example.test/lab/#/strategie/props_us_v2">' in msg["html_telegram"]

    # Moins de -> "-" + abréviation passes décisives / 3 points
    p_moins = {**_pari_nba_prop(), "joueur": "LeBron James", "marche": "JOUEUR:Assists", "ligne": 7.5, "issue": "MOINS"}
    msg_m = formater_message_alerte(p_moins)
    assert msg_m["libelle"] == "LeBron James -7,5 passes"
    p_3pts = {**_pari_nba_prop(), "joueur": "Stephen Curry", "marche": "JOUEUR:ThreePoints", "ligne": 3.5, "issue": "PLUS"}
    msg_3 = formater_message_alerte(p_3pts)
    assert msg_3["libelle"] == "Stephen Curry +3,5 3 pts"

    # Arrondi au-dessus exact (10.0 -> 10, 7.01 -> 8) + bookmaker long compacté
    p_exact = {**_pari_nba_prop(), "mise": 10.0, "bookmaker": "ParionsSport en Ligne"}
    msg_ex = formater_message_alerte(p_exact)
    assert msg_ex["mise_arrondie"] == 10
    assert msg_ex["titre"] == "🏀 @2.15 · 10 € · ParionsSport"
    assert len(msg_ex["titre"]) <= 30
    p_ceil = {**_pari_nba_prop(), "mise": 7.01, "bookmaker": "Winamax (Garantie Remplaçant)"}
    msg_c = formater_message_alerte(p_ceil)
    assert msg_c["mise_arrondie"] == 8
    assert msg_c["titre"] == "🏀 @2.15 · Mise 8 € · Winamax"


def test_envoyer_alertes_multi_canaux_et_dedoublonnage(tmp_path):
    env = {
        "NTFY_TOPIC": "cotes-lab-secret123",
        "TELEGRAM_BOT_TOKEN": "bot-tok",
        "TELEGRAM_CHAT_ID": "4242",
        "DISCORD_WEBHOOK_URL": "https://discord.com/api/webhooks/1/tok",
        "PUSHOVER_TOKEN": "po-tok",
        "PUSHOVER_USER": "po-usr",
        "ALERTES_STRATEGIES": "props_us_v2,props_us",
        "ALERTES_SPORTS": "nba",
        "ALERTES_EV_MIN": "5",
    }
    p_nba = _pari_nba_prop("nba-ok", ev=0.14)
    p_nhl = {**_pari_nba_prop("nhl-skip", ev=0.14), "sport": "hockey", "ligue": "NHL"}

    ok_resp = MagicMock(status_code=200)
    with patch("lab.alertes.requests.post", return_value=ok_resp) as mock_post:
        res1 = envoyer_alertes([p_nba, p_nhl], tmp_path, environ=env)
        assert res1["envoyes"] == 4
        assert res1["ignores"] == 1
        assert res1["erreurs"] == 0
        assert res1["canaux"] == ["ntfy", "telegram", "discord", "pushover"]
        assert mock_post.call_count == 4

        # Vérifie le payload ntfy JSON (UTF-8 natif + topic + lien)
        ntfy_call = mock_post.call_args_list[0]
        assert ntfy_call.args[0] == "https://ntfy.sh"
        assert ntfy_call.kwargs["json"]["topic"] == "cotes-lab-secret123"
        assert ntfy_call.kwargs["json"]["priority"] == 4
        assert "#/strategie/props_us_v2" in ntfy_call.kwargs["json"]["click"]

        # Deuxième passe : déjà envoyés sur les 4 canaux -> 0 envoi
        res2 = envoyer_alertes([p_nba], tmp_path, environ=env)
        assert res2["envoyes"] == 0
        assert res2["erreurs"] == 0
        assert mock_post.call_count == 4


def test_retro_compat_pushover_envoyes_et_erreur_reseau(tmp_path):
    # Ancien fichier pushover_envoyes.json existant
    (tmp_path / "pushover_envoyes.json").write_text(json.dumps(["nba-legacy"]), encoding="utf-8")
    env = {
        "NTFY_TOPIC": "cotes-lab-topic",
        "PUSHOVER_TOKEN": "po-tok",
        "PUSHOVER_USER": "po-usr",
        "PUSHOVER_STRATEGIES": "props_us_v2",
    }
    p = _pari_nba_prop("nba-legacy")
    ok_resp = MagicMock(status_code=200)
    with patch("lab.alertes.requests.post", return_value=ok_resp) as mock_post:
        # Pushover déjà envoyé (dédup), mais ntfy envoie 1 fois
        res = envoyer_alertes([p], tmp_path, environ=env)
        assert res["envoyes"] == 1
        assert mock_post.call_count == 1

    # Erreur réseau : comptée en erreur et non marquée comme envoyée
    p_err = _pari_nba_prop("nba-neterr")
    with patch("lab.alertes.requests.post", side_effect=requests.Timeout("timeout")):
        res_err = envoyer_alertes([p_err], tmp_path, environ={"NTFY_TOPIC": "t", "ALERTES_STRATEGIES": "props_us_v2"})
        assert res_err["envoyes"] == 0
        assert res_err["erreurs"] == 1


def test_avertissement_canal_sans_strategies_et_test_alerte(tmp_path):
    res = envoyer_alertes([_pari_nba_prop()], tmp_path, environ={"NTFY_TOPIC": "cotes-lab-only"})
    assert res["envoyes"] == 0
    assert res["canaux"] == ["ntfy"]
    assert "avertissement" in res

    ok_resp = MagicMock(status_code=200)
    with patch("lab.alertes.requests.post", return_value=ok_resp) as mock_post:
        t_res = envoyer_alerte_test(environ={"NTFY_TOPIC": "cotes-lab-only"})
        assert t_res == {"envoyes": 1, "erreurs": 0, "canaux": ["ntfy"], "webpush_appareils": 0}
        assert mock_post.call_count == 1


def test_webpush_chrome_chiffrement_filtres_embarques_et_dedup_anonyme(tmp_path):
    import base64
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid
    from lab.alertes import abonnements_webpush

    # Génère une vraie paire VAPID serveur + une vraie clé publique client P-256
    srv_v = Vapid()
    srv_v.generate_keys()
    priv_b64 = base64.urlsafe_b64encode(
        srv_v.private_key.private_numbers().private_value.to_bytes(32, "big")
    ).rstrip(b"=").decode()

    cli_v = Vapid()
    cli_v.generate_keys()
    cli_pub = base64.urlsafe_b64encode(
        cli_v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    ).rstrip(b"=").decode()
    cli_auth = base64.urlsafe_b64encode(b"0123456789abcdef").rstrip(b"=").decode()

    endpoint_secret = "https://fcm.googleapis.com/fcm/send/secret-device-token-xyz"
    sub_obj = {
        "endpoint": endpoint_secret,
        "keys": {"p256dh": cli_pub, "auth": cli_auth},
        "strategies": ["props_us_v2"],
        "sports": ["nba"],
        "ev_min": 5,
    }
    env = {
        "VAPID_PRIVATE_KEY": priv_b64,
        "WEBPUSH_SUBSCRIPTIONS": json.dumps(sub_obj),
        # Volontairement AUCUNE variable ALERTES_STRATEGIES : les filtres embarqués doivent suffire
    }

    assert len(abonnements_webpush(env)) == 1
    assert canaux_configures(env) == ["webpush"]
    # Alias singulier WEBPUSH_SUBSCRIPTION + rejet HTTP non sécurisé
    assert len(abonnements_webpush({"WEBPUSH_SUBSCRIPTION": json.dumps(sub_obj)})) == 1
    assert abonnements_webpush({"WEBPUSH_SUBSCRIPTIONS": json.dumps({**sub_obj, "endpoint": "http://insecure"})}) == []

    p_nba = _pari_nba_prop("nba-wp-1", strategie="props_us_v2", ev=0.14)
    p_nhl = {**_pari_nba_prop("nhl-wp-skip", strategie="props_us_v2", ev=0.14), "sport": "hockey", "ligue": "NHL"}

    ok_resp = MagicMock(status_code=201)
    with patch("requests.post", return_value=ok_resp) as mock_post:
        res1 = envoyer_alertes([p_nba, p_nhl], tmp_path, environ=env)
        assert res1["envoyes"] == 1
        assert res1["ignores"] == 1
        assert res1["erreurs"] == 0
        assert res1["canaux"] == ["webpush"]
        assert res1["webpush_appareils"] == 1
        assert "avertissement" not in res1
        assert mock_post.call_count == 1

        # Vérifie chiffrement aes128gcm + en-tête Urgency: high (mode veille Android) + VAPID
        headers = {k.lower(): v for k, v in mock_post.call_args.kwargs["headers"].items()}
        assert headers.get("content-encoding") == "aes128gcm"
        assert headers.get("urgency") == "high"
        assert "authorization" in headers

        # Vérifie que l'endpoint FCM brut n'est JAMAIS écrit dans alertes_envoyees.json
        contenu_dedup = (tmp_path / "alertes_envoyees.json").read_text(encoding="utf-8")
        assert endpoint_secret not in contenu_dedup
        assert "webpush:" in contenu_dedup

        # Deuxième passe : dédoublonné -> 0 envoi
        res2 = envoyer_alertes([p_nba], tmp_path, environ=env)
        assert res2["envoyes"] == 0
        assert mock_post.call_count == 1

        # Test alerte Web Push
        t_res = envoyer_alerte_test(environ=env)
        assert t_res == {"envoyes": 1, "erreurs": 0, "canaux": ["webpush"], "webpush_appareils": 1}
        assert mock_post.call_count == 2
