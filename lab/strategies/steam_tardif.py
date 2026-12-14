"""Stratégie : Steam Tardif Pinnacle (H-6h à H-10min) vs tous les bookmakers FR."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..correspondance import instant_utc
from ..marge import esperance, mise_kelly
from ..stockage import ecrire_json, lire_json
from ._index import choisir_meilleur_book, construire_cache_multi_books

ID = "steam_tardif"

_MARCHES_CIBLES = {"RESULTAT_1N2", "VAINQUEUR", "HANDICAP", "TOTAL", "BOTH_TEAMS_TO_SCORE"}
_FENETRE_HISTO_S = 7200  # 120 min (garde les snapshots jusqu'à 90–120 min)
_MIN_LAG_S = 300         # au moins 5 min entre l'ancienne cote Pinnacle et l'actuelle
_MAX_LAG_S = 7200        # au plus 120 min
_MAX_SNAPSHOTS = 6


def _inverser_issue(marche: str, issue: str, ligne: Any) -> tuple[str, Any]:
    if marche in ("RESULTAT_1N2", "VAINQUEUR", "HANDICAP"):
        iss = {"DOM": "EXT", "EXT": "DOM"}.get(issue, issue)
        lg = -ligne if (marche == "HANDICAP" and isinstance(ligne, (int, float))) else ligne
        return iss, lg
    return issue, ligne


def _cle_ligne(marche: str, periode: str, ligne: Any, issue: str) -> str:
    if isinstance(ligne, (int, float)) and not isinstance(ligne, bool):
        val = 0.0 if abs(float(ligne)) < 1e-9 else float(ligne)
        lg_str = f"{val:g}"
    else:
        lg_str = ""
    return f"{marche}|{periode}|{lg_str}|{issue}"


def _fmt_selection(l_fr: dict[str, Any], dom: str, ext: str) -> str:
    marche = str(l_fr.get("marche") or "")
    iss = str(l_fr.get("issue") or "")
    lg = l_fr.get("ligne")
    if marche in ("RESULTAT_1N2", "VAINQUEUR"):
        if iss == "DOM":
            return f"Victoire {dom}"
        if iss == "EXT":
            return f"Victoire {ext}"
        return "Match Nul"
    if marche == "HANDICAP" and isinstance(lg, (int, float)):
        eq = dom if iss == "DOM" else ext
        return f"Handicap {eq} ({lg:+g})"
    if marche == "TOTAL" and isinstance(lg, (int, float)):
        return f"Total {iss} {lg:g}"
    if marche == "BOTH_TEAMS_TO_SCORE":
        return "Les 2 équipes marquent : OUI" if iss == "YES" else "Les 2 équipes marquent : NON"
    return f"{marche} {iss}"


def _maj_historique_pinnacle(
    chemin_histo: Path | None,
    pin_matchs: dict[str, dict],
    now_dt: datetime,
) -> dict[str, dict]:
    """Lit les snapshots précédents, compare l'état courant et enregistre la nouvelle photo."""
    now_ts = int(now_dt.timestamp())
    ancien = lire_json(chemin_histo, {"matches": {}}) if chemin_histo else {"matches": {}}
    anciens_matchs: dict[str, dict] = dict(ancien.get("matches") or {})

    # Conserve une copie immuable de l'historique antérieur pour le cycle courant
    snapshot_avant: dict[str, dict] = {
        mid: {
            "debut": m.get("debut"),
            "lignes": {k: list(v) for k, v in (m.get("lignes") or {}).items()},
        }
        for mid, m in anciens_matchs.items()
        if isinstance(m, dict)
    }

    nouveaux_matchs: dict[str, dict] = {}
    # 1. Conserve les matchs historiques récents non expirés (<= +2h après début, <= 2h sans update)
    for mid, m in anciens_matchs.items():
        if not isinstance(m, dict):
            continue
        deb_dt = instant_utc(m.get("debut"))
        if deb_dt is not None and (now_dt - deb_dt).total_seconds() > 7200.0:
            continue
        lignes_prune: dict[str, list[dict]] = {}
        for k, pts in (m.get("lignes") or {}).items():
            pts_valides = [pt for pt in (pts or []) if isinstance(pt, dict) and 0 <= now_ts - int(pt.get("ts") or 0) <= _FENETRE_HISTO_S]
            if pts_valides:
                lignes_prune[k] = pts_valides[-_MAX_SNAPSHOTS:]
        if lignes_prune:
            nouveaux_matchs[mid] = {"debut": m.get("debut"), "lignes": lignes_prune}

    # 2. Ajoute les cotes actuelles des matchs Pinnacle entre [-1h, +12h]
    for pin_mid, pm in pin_matchs.items():
        deb_dt = pm.get("debut_dt") or instant_utc(pm.get("debut"))
        if deb_dt is None:
            continue
        diff_s = (deb_dt - now_dt).total_seconds()
        if not (-3600.0 <= diff_s <= 43200.0):
            continue
        m_entry = nouveaux_matchs.setdefault(str(pin_mid), {"debut": pm.get("debut"), "lignes": {}})
        m_entry["debut"] = pm.get("debut")
        lignes_map = m_entry["lignes"]
        for lp in pm.get("lignes") or []:
            marche = str(lp.get("marche") or "")
            periode = str(lp.get("periode") or "MATCH")
            if periode != "MATCH" or marche not in _MARCHES_CIBLES:
                continue
            p_now = lp.get("proba_juste")
            if not isinstance(p_now, (int, float)) or not (0.05 <= float(p_now) <= 0.95):
                continue
            c_now = float(lp.get("cote") or (1.0 / float(p_now)))
            if c_now <= 1.01:
                continue
            k_out = _cle_ligne(marche, periode, lp.get("ligne"), str(lp.get("issue") or ""))
            pts = lignes_map.setdefault(k_out, [])
            pt_courant = {"ts": now_ts, "cote": round(c_now, 4), "p": round(float(p_now), 5)}
            if pts and abs(now_ts - int(pts[-1].get("ts") or 0)) < 120:
                pts[-1] = pt_courant
            else:
                pts.append(pt_courant)
            if len(pts) > _MAX_SNAPSHOTS:
                lignes_map[k_out] = pts[-_MAX_SNAPSHOTS:]

    if chemin_histo is not None:
        ecrire_json(
            chemin_histo,
            {"maj": now_dt.isoformat(timespec="seconds"), "matches": nouveaux_matchs},
            indent=None,
        )

    return snapshot_avant


def detecter(contexte: dict, bankroll: float = 1000.0) -> list[dict]:
    cache = construire_cache_multi_books(contexte)
    pin_matchs = cache.get("pin_matchs") or {}
    paires = cache.get("paires") or {}
    if not pin_matchs:
        return []

    now_dt = instant_utc(contexte.get("maintenant")) or datetime.now(timezone.utc)
    now_ts = int(now_dt.timestamp())
    maintenant_iso = now_dt.isoformat(timespec="seconds")

    donnees_dir = contexte.get("donnees_dir")
    chemin_histo = Path(donnees_dir) / "pinnacle_histo.json" if donnees_dir else None
    snapshot_avant = _maj_historique_pinnacle(chemin_histo, pin_matchs, now_dt)

    if not paires or not snapshot_avant:
        return []

    # Cache (marche, periode, ligne, issue) par match Pinnacle pour lookup O(1)
    pin_index: dict[str, dict[str, dict]] = {}
    for pin_mid, pm in pin_matchs.items():
        d_lines: dict[str, dict] = {}
        for lp in pm.get("lignes") or []:
            marche = str(lp.get("marche") or "")
            periode = str(lp.get("periode") or "MATCH")
            if periode == "MATCH" and marche in _MARCHES_CIBLES and lp.get("proba_juste"):
                k = _cle_ligne(marche, periode, lp.get("ligne"), str(lp.get("issue") or ""))
                d_lines[k] = lp
        pin_index[str(pin_mid)] = d_lines

    groupes: dict[tuple[str, str], list[dict]] = {}

    for (_bk_root, _fr_mid), (fr_m, pin_m, est_inv) in paires.items():
        pin_mid = str(pin_m["match_id"])
        m_hist = snapshot_avant.get(pin_mid)
        if not m_hist:
            continue
        hist_lignes = m_hist.get("lignes") or {}
        if not hist_lignes:
            continue

        deb_dt = pin_m.get("debut_dt") or instant_utc(pin_m.get("debut"))
        if deb_dt is None:
            continue
        reste_h = (deb_dt - now_dt).total_seconds() / 3600.0
        if not (0.15 <= reste_h <= 6.0):
            continue

        pin_lignes_now = pin_index.get(pin_mid) or {}
        dom_fr = str(fr_m.get("domicile") or "")
        ext_fr = str(fr_m.get("exterieur") or "")

        for l_fr in fr_m.get("lignes") or []:
            marche = str(l_fr.get("marche") or "")
            periode = str(l_fr.get("periode") or "MATCH")
            if periode != "MATCH" or marche not in _MARCHES_CIBLES:
                continue
            cote_fr = float(l_fr.get("cote") or 0.0)
            if not (1.20 <= cote_fr <= 6.50):
                continue

            iss_fr = str(l_fr.get("issue") or "")
            lg_fr = l_fr.get("ligne")
            iss_cible, lg_cible = _inverser_issue(marche, iss_fr, lg_fr) if est_inv else (iss_fr, lg_fr)
            k_out = _cle_ligne(marche, periode, lg_cible, iss_cible)

            lp_now = pin_lignes_now.get(k_out)
            if not lp_now:
                continue
            p_now = float(lp_now.get("proba_juste") or 0.0)
            if not (0.08 <= p_now <= 0.90):
                continue
            cote_now = float(lp_now.get("cote") or (1.0 / p_now))
            if cote_now <= 1.01:
                continue

            pts_prev = [
                pt for pt in (hist_lignes.get(k_out) or [])
                if _MIN_LAG_S <= (now_ts - int(pt.get("ts") or 0)) <= _MAX_LAG_S
                and float(pt.get("cote") or 0.0) > 1.01
            ]
            if not pts_prev:
                continue

            # Prend l'ancienne cote Pinnacle la plus haute dans la fenêtre [5 min, 120 min]
            pt_ref = max(pts_prev, key=lambda pt: float(pt["cote"]))
            cote_ref = float(pt_ref["cote"])
            p_ref = float(pt_ref.get("p") or (1.0 / cote_ref))
            ratio_steam = cote_ref / cote_now
            delta_p = p_now - p_ref
            if ratio_steam < 1.05 or delta_p < 0.025:
                continue

            ev = esperance(cote_fr, p_now)
            bk = str(l_fr.get("bookmaker") or fr_m.get("bookmaker") or "FR")
            fen_min = round((now_ts - int(pt_ref["ts"])) / 60.0, 1)
            groupes.setdefault((pin_mid, k_out), []).append({
                "bookmaker": bk,
                "cote": cote_fr,
                "ev": ev,
                "p_now": p_now,
                "cote_ref": cote_ref,
                "cote_now": cote_now,
                "ratio_steam": ratio_steam,
                "delta_p": delta_p,
                "fen_min": fen_min,
                "reste_h": reste_h,
                "marche": marche,
                "periode": periode,
                "lg_fr": lg_fr,
                "iss_fr": iss_fr,
                "fr_m": fr_m,
                "pin_m": pin_m,
                "selection": _fmt_selection(l_fr, dom_fr, ext_fr),
            })

    # Inter-cycle : 1 seul pari steam_tardif actif par match Pinnacle (évite O2.5 + O3.0 + O3.5 corrélés)
    matchs_actifs: set[str] = set()
    for ex in (contexte.get("paris_existants") or []):
        if ex.get("strategie") != ID or ex.get("statut") != "en_cours":
            continue
        ex_id = str(ex.get("id") or "")
        parts = ex_id.split("|")
        if len(parts) >= 3 and parts[0] == ID:
            # Formats possibles : steam_tardif|pinnacle|12345|... ou steam_tardif|pin1|...
            matchs_actifs.add(f"{parts[1]}|{parts[2]}" if parts[1] == "pinnacle" else parts[1])

    meilleur_par_match: dict[str, tuple[float, dict]] = {}
    for (pin_mid, k_out), cands in groupes.items():
        if pin_mid in matchs_actifs:
            continue
        best, comp = choisir_meilleur_book(cands)
        if not best:
            continue
        ev = float(best["ev"])
        if not (0.03 <= ev <= 0.30):
            continue
        cote_fr = float(best["cote"])
        p_now = float(best["p_now"])
        mise = mise_kelly(cote_fr, p_now, bankroll=bankroll, fraction=0.125, plafond_pct=0.025)
        if mise <= 0:
            continue

        fr_m = best["fr_m"]
        bk = best["bookmaker"]
        drop_pct = (1.0 - (best["cote_now"] / best["cote_ref"])) * 100.0
        pid = f"{ID}|{pin_mid}|{k_out}"
        pari = {
            "id": pid,
            "strategie": ID,
            "type_pari": "simple",
            "sport": str(fr_m.get("sport") or ""),
            "ligue": fr_m.get("ligue") or "",
            "match_nom": f"{fr_m.get('domicile')} - {fr_m.get('exterieur')}",
            "domicile": fr_m.get("domicile"),
            "exterieur": fr_m.get("exterieur"),
            "debut": fr_m.get("debut"),
            "bookmaker": bk,
            "marche": best["marche"],
            "periode": best["periode"],
            "ligne": best["lg_fr"],
            "issue": best["iss_fr"],
            "selection": best["selection"],
            "cote": cote_fr,
            "cote_pin_avant": round(best["cote_ref"], 3),
            "cote_pin_actuelle": round(best["cote_now"], 3),
            "steam_ratio": round(best["ratio_steam"], 3),
            "delta_proba_pin": round(best["delta_p"], 4),
            "steam_fenetre_min": best["fen_min"],
            "proba_juste": round(p_now, 5),
            "cote_juste": round(1.0 / p_now, 3),
            "ev": round(ev, 4),
            "mise": mise,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": maintenant_iso,
            "note": (
                f"Steam Pinnacle {best['cote_ref']:.2f}->{best['cote_now']:.2f} "
                f"(-{drop_pct:.1f}%, +{best['delta_p']*100:.1f} pts en {best['fen_min']:.0f} min) "
                f"| T-{best['reste_h']:.1f}h vs {bk} {cote_fr:.2f}"
            ),
        }
        if len(comp) >= 2:
            pari["comparaison_books"] = comp
        prev = meilleur_par_match.get(pin_mid)
        if prev is None or ev > prev[0]:
            meilleur_par_match[pin_mid] = (ev, pari)

    return [p for _ev, p in meilleur_par_match.values()]
