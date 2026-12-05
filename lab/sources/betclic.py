"""Collecteur Betclic.fr direct (API publique gRPC-web, sans authentification).

Collecte avec concurrence et timeouts stricts :
- Matchs pré-match (Football, Tennis, Basket NBA, Hockey NHL)
- Marchés : 1N2, Vainqueur, EarlyWin (+2 buts d'avance), Totaux, BTTS, Scores Exacts,
  Double Chance + BTTS, Double Chance + Plus de 2,5 buts, Résultat + BTTS / Over 2,5 & Win to Nil.
"""
from __future__ import annotations

import re
import struct
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from ..correspondance import instant_utc, normaliser_nom

BASE = "https://offering.begmedia.com/web/offering.access.api/offering.access.api.MatchService"
ENTETES = {
    "Content-Type": "application/grpc-web+proto",
    "Accept": "*/*",
    "x-grpc-web": "1",
    "x-bg-ref-platform": "DESKTOP",
    "x-bg-regulation": "FR",
    "x-bg-ref-brand": "BETCLIC",
    "x-bg-ref-regulator-zone": "FR",
    "Origin": "https://www.betclic.fr",
    "Referer": "https://www.betclic.fr/",
    "User-Agent": "Mozilla/5.0",
    "Accept-Language": "fr-FR,fr;q=0.9",
}

SPORTS_BETCLIC: tuple[tuple[str, str, int], ...] = (
    ("football", "football", 18),
    ("tennis", "tennis", 8),
    ("basket", "basketball", 8),
    ("hockey", "ice_hockey", 8),
)

_RE_TOTAL = re.compile(r"([0-9]+(?:[.,][0-9]+)?)")
_RE_SCORE = re.compile(r"^\s*(\d+)\s*[-:]\s*(\d+)\s*$")


# ---------- Protobuf / gRPC-web minimal ----------
def _encode_varint(val: int) -> bytes:
    out = bytearray()
    while val > 0x7F:
        out.append((val & 0x7F) | 0x80)
        val >>= 7
    out.append(val & 0x7F)
    return bytes(out)


def _champ_varint(num: int, val: int) -> bytes:
    return _encode_varint((num << 3) | 0) + _encode_varint(val)


def _champ_octets(num: int, val: str | bytes) -> bytes:
    b = val.encode("utf-8") if isinstance(val, str) else val
    return _encode_varint((num << 3) | 2) + _encode_varint(len(b)) + b


def _trame_grpc(charge: bytes) -> bytes:
    return b"\x00" + struct.pack(">I", len(charge)) + charge


def _decode_varint(data: bytes, pos: int) -> tuple[int, int]:
    res, dec = 0, 0
    while pos < len(data):
        oct_ = data[pos]
        res |= (oct_ & 0x7F) << dec
        pos += 1
        if not (oct_ & 0x80) or dec > 70:
            break
        dec += 7
    return res, pos


def _decode_pb(data: bytes) -> dict[int, list[Any]]:
    champs: dict[int, list[Any]] = {}
    pos = 0
    while pos < len(data):
        tag, pos = _decode_varint(data, pos)
        num, wire = tag >> 3, tag & 0x07
        if num == 0:
            break
        if wire == 0:
            val, pos = _decode_varint(data, pos)
        elif wire == 1:
            if pos + 8 > len(data):
                break
            val, pos = data[pos:pos + 8], pos + 8
        elif wire == 2:
            ln, pos = _decode_varint(data, pos)
            if ln < 0 or pos + ln > len(data):
                break
            val, pos = data[pos:pos + ln], pos + ln
        elif wire == 5:
            if pos + 4 > len(data):
                break
            val, pos = data[pos:pos + 4], pos + 4
        else:
            break
        champs.setdefault(num, []).append(val)
    return champs


def _texte(v: Any) -> str | None:
    if not isinstance(v, (bytes, bytearray)):
        return None
    try:
        return v.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _double(v: Any) -> float | None:
    if not isinstance(v, (bytes, bytearray)) or len(v) != 8:
        return None
    val = struct.unpack("<d", v)[0]
    return round(val, 4) if 1.0 < val < 10000.0 else None


def _premiere_trame(chunks) -> bytes | None:
    buf = bytearray()
    for morceau in chunks:
        if not morceau:
            continue
        buf.extend(morceau)
        if len(buf) < 5:
            continue
        longueur = struct.unpack(">I", buf[1:5])[0]
        if longueur > 2_000_000:
            return None
        if len(buf) >= 5 + longueur:
            return bytes(buf[:5 + longueur])
    return None


def _charge(trame: bytes | None) -> bytes:
    if not trame or len(trame) < 5 or trame[0] == 0x80:
        return b""
    longueur = struct.unpack(">I", trame[1:5])[0]
    return trame[5:5 + longueur]


def _parser_match_liste(data: bytes, sport: str) -> dict | None:
    c = _decode_pb(data)
    mid = c.get(1, [None])[0]
    if not isinstance(mid, int):
        return None
    nom = None
    for val in c.get(2, []):
        txt = _texte(val)
        if txt and " - " in txt:
            nom = txt
            break
        if txt and not nom:
            nom = txt
    debut_raw = None
    for val in c.get(3, []):
        txt = _texte(val)
        if txt and ("T" in txt or "-" in txt):
            debut_raw = txt
            break
    comp = ""
    if 8 in c and isinstance(c[8][0], (bytes, bytearray)):
        comp = _texte(_decode_pb(c[8][0]).get(2, [None])[0]) or ""
    equipes = []
    for eq in c.get(12, []):
        if isinstance(eq, (bytes, bytearray)):
            nm = _texte(_decode_pb(eq).get(3, [b""])[0])
            if nm:
                equipes.append(nm.strip())
    dom, ext = (equipes + [None, None])[:2]
    if (not dom or not ext) and nom and " - " in nom:
        gauche, droite = nom.split(" - ", 1)
        dom = dom or gauche.strip()
        ext = ext or droite.strip()
    if not dom or not ext:
        return None
    deb_dt = instant_utc(debut_raw)
    if not deb_dt:
        return None
    return {
        "id": mid,
        "sport": sport,
        "domicile": dom,
        "exterieur": ext,
        "debut": deb_dt.isoformat(),
        "debut_dt": deb_dt,
        "competition": comp,
    }


def _liste_matchs_trame(trame: bytes | None, sport: str) -> list[dict]:
    racine = _decode_pb(_charge(trame))
    out = []
    for env in racine.get(1, []):
        if not isinstance(env, (bytes, bytearray)):
            continue
        for raw_m in _decode_pb(env).get(3, []):
            if isinstance(raw_m, (bytes, bytearray)):
                m = _parser_match_liste(raw_m, sport)
                if m:
                    out.append(m)
    return out


def _categories_trame(trame: bytes | None) -> list[tuple[str, str]]:
    racine = _decode_pb(_charge(trame))
    out: list[tuple[str, str]] = []
    for env in racine.get(1, []):
        if not isinstance(env, (bytes, bytearray)):
            continue
        for match_pb in _decode_pb(env).get(1, []):
            if not isinstance(match_pb, (bytes, bytearray)):
                continue
            for brut in _decode_pb(match_pb).get(10, []):
                if not isinstance(brut, (bytes, bytearray)):
                    continue
                cs = _decode_pb(brut)
                ident = _texte(cs.get(2, [b""])[0])
                libelle = _texte(cs.get(3, [b""])[0])
                if ident and libelle:
                    out.append((ident, libelle.strip()))
    return out


def _detail_offres_trame(trame: bytes | None) -> list[dict]:
    racine = _decode_pb(_charge(trame))
    out = []
    for env in racine.get(1, []):
        if not isinstance(env, (bytes, bytearray)):
            continue
        for match_pb in _decode_pb(env).get(1, []):
            if not isinstance(match_pb, (bytes, bytearray)):
                continue
            for env_mkt in _decode_pb(match_pb).get(11, []):
                if not isinstance(env_mkt, (bytes, bytearray)):
                    continue
                ce = _decode_pb(env_mkt)
                for brut in ce.get(3, []) + ce.get(1, []):
                    if not isinstance(brut, (bytes, bytearray)):
                        continue
                    cm = _decode_pb(brut)
                    if 9 in cm and cm[9][0] == 3:
                        continue
                    nom = _texte(cm.get(2, [None])[0]) or _texte(cm.get(3, [None])[0])
                    if not nom or len(nom) <= 2:
                        continue
                    sels = []
                    for sb in cm.get(16, []):
                        if not isinstance(sb, (bytes, bytearray)):
                            continue
                        cs = _decode_pb(sb)
                        if 14 in cs and cs[14][0] != 1:
                            continue
                        snom = None
                        for k in (10, 11, 2, 3):
                            if k in cs:
                                snom = _texte(cs[k][0])
                                if snom:
                                    break
                        cote = _double(cs.get(12, [None])[0])
                        if snom and cote:
                            sels.append({"nom": snom.strip(), "cote": cote})
                    if not sels:
                        for grp in cm.get(10, []):
                            if not isinstance(grp, (bytes, bytearray)):
                                continue
                            for item in _decode_pb(grp).get(1, []):
                                if not isinstance(item, (bytes, bytearray)):
                                    continue
                                for cand in (_decode_pb(item).get(1, []) or [item]):
                                    if not isinstance(cand, (bytes, bytearray)):
                                        continue
                                    cs = _decode_pb(cand)
                                    if 14 in cs and cs[14][0] != 1:
                                        continue
                                    snom = None
                                    for k in (10, 11, 2, 3):
                                        if k in cs:
                                            snom = _texte(cs[k][0])
                                            if snom:
                                                break
                                    cote = _double(cs.get(12, [None])[0])
                                    if snom and cote:
                                        sels.append({"nom": snom.strip(), "cote": cote})
                    if sels:
                        out.append({"nom": nom.strip(), "selections": sels})
    return out


def _qui(nom: str, dom_n: str, ext_n: str) -> str | None:
    n = normaliser_nom(nom)
    if n in ("nul", "match nul", "draw", "x", "n"):
        return "NUL"
    if n == dom_n or (len(dom_n) >= 4 and dom_n in n and ext_n not in n):
        return "DOM"
    if n == ext_n or (len(ext_n) >= 4 and ext_n in n and dom_n not in n):
        return "EXT"
    return None


def parser_offres_betclic(match: dict[str, Any], offres: list[dict[str, Any]]) -> tuple[list[dict], list[dict]]:
    """Traduit les offres Betclic brutes d'un match en ``(lignes, sgps)`` normalisés."""
    dom = str(match["domicile"])
    ext = str(match["exterieur"])
    dom_n, ext_n = normaliser_nom(dom), normaliser_nom(ext)
    sport = str(match["sport"])
    base = {
        "sport": sport,
        "ligue": str(match.get("competition") or ""),
        "match_id": f"betclic|{match['id']}",
        "domicile": dom,
        "exterieur": ext,
        "debut": match.get("debut"),
        "bookmaker": "Betclic",
    }

    lignes: list[dict] = []
    sgps: list[dict] = []
    vus: set = set()

    def add_line(Lst, m_nom, iss, cote, ligne=None, periode="MATCH", extra=None):
        cle = (m_nom, iss, ligne, periode, extra.get("bookmaker") if extra else "Betclic")
        if cle in vus:
            return
        vus.add(cle)
        row = {**base, "marche": m_nom, "periode": periode, "ligne": ligne, "issue": iss, "cote": cote}
        if extra:
            row.update(extra)
        Lst.append(row)

    for o in offres:
        nom_m = str(o.get("nom") or "").strip()
        bn = normaliser_nom(nom_m)
        sels = o.get("selections") or []

        # 1. EarlyWin (+2 buts d'avance) explicite
        if "possede 2 buts d avance ou gagne" in bn and sport == "football":
            for s in sels:
                q = _qui(s["nom"], dom_n, ext_n)
                if q in ("DOM", "EXT"):
                    add_line(
                        lignes,
                        "EARLY_PAYOUT_2BUTS_BOOK",
                        q,
                        float(s["cote"]),
                        ligne=2.0,
                        extra={"bookmaker": "Betclic (EarlyWin +2)", "ep_inclus": True},
                    )
            continue

        # Exclut sous-périodes pour le reste
        if any(x in bn for x in ("1ere mi temps", "2eme mi temps", "qt", "periode", "1er set", "2eme set", "extra gains")):
            continue

        # 2. Résultat du match / Vainqueur
        if bn.startswith("resultat du match") and "rembours" not in bn:
            for s in sels:
                q = _qui(s["nom"], dom_n, ext_n)
                if q in ("DOM", "NUL", "EXT"):
                    add_line(lignes, "RESULTAT_1N2", q, float(s["cote"]), periode="TEMPS_REG" if sport == "hockey" else "MATCH")

        elif bn.startswith("vainqueur du match"):
            for s in sels:
                q = _qui(s["nom"], dom_n, ext_n)
                if q in ("DOM", "EXT"):
                    add_line(lignes, "VAINQUEUR", q, float(s["cote"]))

        # 3. Les 2 équipes marquent
        elif bn.startswith("les 2 equipes marquent") and "ou" not in bn and "et" not in bn:
            for s in sels:
                sn = normaliser_nom(s["nom"])
                iss = "YES" if sn == "oui" else ("NO" if sn == "non" else None)
                if iss:
                    add_line(lignes, "BOTH_TEAMS_TO_SCORE", iss, float(s["cote"]))

        # 4. Total de buts
        elif bn.startswith(("nombre total de buts", "total de points", "nombre total de points")) and "equipe" not in bn and " - " not in nom_m:
            for s in sels:
                sn = s["nom"].strip().lower()
                m_l = _RE_TOTAL.search(sn)
                if not m_l:
                    continue
                lg = float(m_l.group(1).replace(",", "."))
                iss = "PLUS" if (sn.startswith("+") or sn.startswith("plus")) else ("MOINS" if (sn.startswith("-") or sn.startswith("moins")) else None)
                if iss:
                    add_line(lignes, "TOTAL", iss, float(s["cote"]), ligne=lg)

        # 5. Score exact (Freebets)
        elif bn.startswith("score exact") and sport == "football":
            for s in sels:
                ms = _RE_SCORE.match(str(s["nom"]))
                if ms:
                    add_line(lignes, "CORRECT_SCORE", f"{ms.group(1)}-{ms.group(2)}", float(s["cote"]))

        # 6. Double Chance + BTTS
        elif "double chance" in bn and "equipes marquent" in bn and sport == "football":
            for s in sels:
                sn = str(s["nom"])
                if "& Oui" in sn or "/ Oui" in sn:
                    avant = sn.split("&", 1)[0] if "&" in sn else sn.split("/", 1)[0]
                    av_n = normaliser_nom(avant)
                    if "nul" in av_n and dom_n in av_n:
                        add_line(lignes, "DC_BTTS", "DC_1X_YES", float(s["cote"]), extra={"critere": sn})
                    elif "nul" in av_n and ext_n in av_n:
                        add_line(lignes, "DC_BTTS", "DC_X2_YES", float(s["cote"]), extra={"critere": sn})

        # 7. Double Chance + Plus de 2,5 buts
        elif "double chance" in bn and "nombre" in bn and "buts" in bn and sport == "football":
            for s in sels:
                sn = str(s["nom"]).strip()
                if "+ de 2,5" not in sn and "+ de 2.5" not in sn:
                    continue
                av_n = normaliser_nom(sn.split("&", 1)[0])
                if "nul" in av_n and dom_n in av_n:
                    add_line(lignes, "DC_OVER25", "DC_1X_OVER25", float(s["cote"]), extra={"critere": sn})
                elif "nul" in av_n and ext_n in av_n:
                    add_line(lignes, "DC_OVER25", "DC_X2_OVER25", float(s["cote"]), extra={"critere": sn})

        # 8. Résultat + BTTS / Win to Nil / Résultat + Over 2,5
        elif "resultat" in bn and "equipes marquent" in bn and sport == "football":
            for s in sels:
                sn = str(s["nom"])
                sn_l = sn.lower()
                if any(sep in sn_l for sep in ("& oui", "/ oui", "et oui")):
                    avant = sn.split("&", 1)[0].split("/", 1)[0].split(" et ", 1)[0]
                    q = _qui(avant, dom_n, ext_n)
                    if q in ("DOM", "EXT"):
                        add_line(lignes, "RESULTAT_BTTS", f"{q}_YES", float(s["cote"]), extra={"critere": sn})
                        add_line(sgps, "SGP_RESULT_BTTS", q, float(s["cote"]), extra={"critere": sn})
                elif any(sep in sn_l for sep in ("& non", "/ non", "et non")):
                    avant = sn.split("&", 1)[0].split("/", 1)[0].split(" et ", 1)[0]
                    q = _qui(avant, dom_n, ext_n)
                    if q in ("DOM", "EXT"):
                        add_line(lignes, "WIN_TO_NIL", q, float(s["cote"]), extra={"critere": sn})

        elif "resultat" in bn and "nombre total de buts" in bn and sport == "football":
            for s in sels:
                sn = str(s["nom"])
                if "+ de 2,5" not in sn and "+ de 2.5" not in sn:
                    continue
                avant = sn.split("&", 1)[0].split("/", 1)[0].split(" et ", 1)[0]
                q = _qui(avant, dom_n, ext_n)
                if q in ("DOM", "EXT"):
                    add_line(lignes, "RESULTAT_OVER25", f"{q}_OVER25", float(s["cote"]), extra={"critere": sn})
                    add_line(sgps, "SGP_RESULT_OVER25", q, float(s["cote"]), extra={"critere": sn})

    return lignes, sgps


def _poster_grpc(sess: requests.Session, methode: str, charge: bytes, timeout: float = 5.5) -> bytes | None:
    try:
        r = sess.post(f"{BASE}/{methode}", data=_trame_grpc(charge), headers=ENTETES, timeout=(3.5, timeout), stream=True)
        if r.status_code != 200:
            r.close()
            return None
        tr = _premiere_trame(r.iter_content(65536))
        r.close()
        return tr
    except (requests.RequestException, OSError):
        return None


def collecter(horizon_heures: float = 48.0, timeout_s: float = 18.0) -> dict[str, Any]:
    """Collecte Betclic pré-match multi-sports + EarlyWin (+2) + dérivés foot."""
    t0 = time.monotonic()
    fin = t0 + max(5.0, timeout_s)
    lignes: list[dict] = []
    sgps: list[dict] = []
    erreurs: list[str] = []
    matchs_cibles: list[dict] = []

    maintenant = datetime.now(timezone.utc)
    max_dt = maintenant + timedelta(hours=horizon_heures)

    sess = requests.Session()
    for sport, slug, max_m in SPORTS_BETCLIC:
        if time.monotonic() >= fin - 2.5:
            break
        charge = _champ_octets(1, slug) + _champ_octets(2, "fr") + _champ_varint(4, 0) + _champ_varint(5, 40)
        tr = _poster_grpc(sess, "GetMatchesBySportWithNotifications", charge, timeout=4.5)
        if not tr:
            erreurs.append(f"{sport}: liste vide")
            continue
        ms = [
            m for m in _liste_matchs_trame(tr, sport)
            if maintenant < m["debut_dt"] <= max_dt
        ]
        ms.sort(key=lambda x: x["debut_dt"])
        matchs_cibles.extend(ms[:max_m])

    def _lire_un(m: dict) -> tuple[list[dict], list[dict]]:
        if time.monotonic() >= fin - 0.5:
            return [], []
        local_sess = requests.Session()
        ch = _champ_varint(1, int(m["id"])) + _champ_octets(2, "fr")
        offres: list[dict] = []
        tr_top = _poster_grpc(local_sess, "GetMatchWithNotification", ch, timeout=4.0)
        if tr_top:
            offres.extend(_detail_offres_trame(tr_top))
            cibles_onglets = {"résultats"} if m["sport"] == "football" else {"points", "sets"}
            vus_tabs: set[str] = set()
            for tab_id, tab_lbl in _categories_trame(tr_top):
                if tab_lbl.lower() in cibles_onglets and tab_id not in vus_tabs:
                    if time.monotonic() >= fin - 0.8:
                        break
                    vus_tabs.add(tab_id)
                    tr_tab = _poster_grpc(local_sess, "GetMatchWithNotification", ch + _champ_octets(3, tab_id), timeout=3.5)
                    if tr_tab:
                        offres.extend(_detail_offres_trame(tr_tab))
        return parser_offres_betclic(m, offres)

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(_lire_un, m) for m in matchs_cibles]
        for fut in as_completed(futs):
            try:
                l_m, s_m = fut.result()
                lignes.extend(l_m)
                sgps.extend(s_m)
            except Exception:  # noqa: BLE001
                continue

    return {
        "lignes": lignes,
        "sgps": sgps,
        "sante": {
            "source": "Betclic Direct",
            "ok": len(lignes) > 0,
            "nb_items": len(lignes) + len(sgps),
            "details": f"{len(matchs_cibles)} matchs lus, {len(lignes)} lignes (dont EarlyWin +2), {len(sgps)} SGP",
            "erreurs": erreurs,
            "duree_s": round(time.monotonic() - t0, 2),
        },
    }
