from __future__ import annotations

from lab.alertes import envoyer_alertes
from lab.site import construire_site
from lab.stats import calculer_bilans
from lab.stockage import fusionner_paris


def test_dedoublonnage_et_stats():
    p1 = {
        "id": "k1", "strategie": "derives_modeles", "cote": 2.2, "proba_juste": 0.5,
        "ev": 0.10, "mise": 10.0, "statut": "gagne", "profit": 12.0,
        "detecte_le": "2026-12-05T10:00:00+00:00", "regle_le": "2026-12-05T14:00:00+00:00",
    }
    p2 = {
        "id": "k2", "strategie": "derives_modeles", "cote": 2.0, "proba_juste": 0.55,
        "ev": 0.10, "mise": 10.0, "statut": "perdu", "profit": -10.0,
        "detecte_le": "2026-12-05T11:00:00+00:00", "regle_le": "2026-12-05T15:00:00+00:00",
    }
    merged, ajouts = fusionner_paris([p1], [p1, p2])
    assert ajouts == 1
    assert len(merged) == 2

    bilan = calculer_bilans(merged)
    st = next(s for s in bilan["strategies"] if s["id"] == "derives_modeles")
    assert st["nb_decides"] == 2
    assert st["gain_net"] == 2.0
    assert st["statut"] == "En collecte"
    assert len(st["courbe"]) == 3


def test_alertes_desactivees_par_defaut(tmp_path):
    res = envoyer_alertes([{"id": "x1", "strategie": "derives_modeles"}], tmp_path, environ={})
    assert res["envoyes"] == 0


def test_site_echappement_script(tmp_path):
    import json

    donnees = tmp_path / "donnees"
    sortie = tmp_path / "site"
    donnees.mkdir()
    (donnees / "paris_papier.json").write_text(
        '[{"id":"x","strategie":"derives_modeles","note":"</script>test","statut":"en_cours","mise":5,"cote":2}]',
        encoding="utf-8",
    )
    (donnees / "sante.json").write_text(
        '{"dernier_cycle":"2026-12-05T19:00:00+00:00","duree_s":12.3,"sources":[]}',
        encoding="utf-8",
    )
    construire_site(donnees, sortie)
    html = (sortie / "index.html").read_text(encoding="utf-8")
    assert "<\\/script>test" in html
    assert 'id="mobile-tabbar"' in html
    assert 'id="mobile-search-toggle"' in html
    assert (sortie / ".nojekyll").exists()
    assert (sortie / "app.js").exists()
    assert (sortie / "style.css").exists()
    assert (sortie / "sw.js").exists()
    assert (sortie / "manifest.webmanifest").exists()
    assert (sortie / "icon-192.png").exists()
    assert (sortie / "icon-512.png").exists()
    assert (sortie / "badge-96.png").exists()

    assert (sortie / "version.json").exists()
    assert (sortie / "data.json").exists()
    ver = json.loads((sortie / "version.json").read_text(encoding="utf-8"))
    assert ver["dernier_cycle"] == "2026-12-05T19:00:00+00:00"
    assert ver["nb_paris"] == 1
    assert ver["nb_opportunites"] == 0
    data = json.loads((sortie / "data.json").read_text(encoding="utf-8"))
    for cle in ("bilan", "sante", "opportunites", "paris", "vapid_public_key"):
        assert cle in data
    assert data["sante"]["dernier_cycle"] == "2026-12-05T19:00:00+00:00"


def test_app_js_rendu_toutes_vues(tmp_path):
    import json
    import shutil
    import subprocess

    if not shutil.which("node"):
        return

    donnees = tmp_path / "donnees"
    sortie = tmp_path / "site"
    donnees.mkdir()
    paris = [
        {
            "id": "t1",
            "strategie": "mutualise_pmu_turf",
            "match_nom": "R4C5 PORNICHET - DR. ROGER SIMON",
            "selection": "#1 MARIA JOANA (Simple Gagnant)",
            "bookmaker": "PMU Turf",
            "cote": 5.5,
            "proba_juste": 0.33,
            "ev": 0.81,
            "mise": 7.98,
            "statut": "gagne",
            "profit": 35.93,
            "detecte_le": "2026-12-05T17:56:00+00:00",
            "regle_le": "2026-12-05T19:47:05+00:00",
        },
        {
            "id": "t2",
            "strategie": "regles_speciales",
            "match_nom": "Manchester United - Coventry City",
            "selection": "Super Sub Buteur · Bryan Mbeumo",
            "bookmaker": "Winamax (Garantie Remplaçant)",
            "cote": 2.4,
            "proba_juste": 0.44,
            "ev": 0.056,
            "mise": 5.17,
            "statut": "perdu",
            "profit": -5.17,
            "detecte_le": "2026-12-05T18:00:00+00:00",
            "regle_le": "2026-12-05T19:47:05+00:00",
        },
        {
            "id": "t3",
            "strategie": "mutualise_fdj",
            "match_nom": "Loto Foot 7 #151",
            "selection": "Combinaison contrarienne #1",
            "bookmaker": "FDJ",
            "cote": 12.0,
            "proba_juste": 0.1,
            "ev": 0.2,
            "mise": 1.0,
            "statut": "en_cours",
            "profit": None,
            "detecte_le": "2026-12-05T20:00:00+00:00",
        },
        {
            "id": "t4",
            "strategie": "mutualise_pmu_turf_v2",
            "sous_signal": "betfair_exchange",
            "match_nom": "R4C5 PORNICHET - DR. ROGER SIMON",
            "selection": "#1 MARIA JOANA (Simple Gagnant)",
            "bookmaker": "PMU Turf",
            "cote": 5.5,
            "cote_attendue_slippage": 4.51,
            "cote_cloture": 4.6,
            "proba_juste": 0.33,
            "ev": 0.4883,
            "mise": 7.5,
            "statut": "gagne",
            "profit": 27.0,
            "detecte_le": "2026-12-05T17:58:00+00:00",
            "regle_le": "2026-12-05T19:47:05+00:00",
        },
        {
            "id": "t5",
            "strategie": "props_us_v2",
            "type_pari": "simple",
            "sport": "basket",
            "ligue": "NBA",
            "domicile": "Boston Celtics",
            "exterieur": "Denver Nuggets",
            "match_nom": "Boston Celtics - Denver Nuggets",
            "joueur": "Nikola Jokic",
            "marche": "JOUEUR:Rebounds",
            "ligne": 11.5,
            "issue": "PLUS",
            "selection": "Nikola Jokic Over 11.5 Rebounds",
            "bookmaker": "Unibet FR",
            "cote": 2.15,
            "proba_juste": 0.532,
            "ev": 0.1438,
            "mise": 11.5,
            "statut": "gagne",
            "profit": 13.23,
            "detecte_le": "2026-12-05T21:00:00+00:00",
            "regle_le": "2026-12-06T03:00:00+00:00",
        },
    ]
    opps = [
        {
            "id": "o1",
            "strategie": "regles_speciales",
            "match_nom": "Lyon - Nantes",
            "selection": "Lyon +2 buts",
            "bookmaker": "Winamax",
            "cote": 2.1,
            "proba_juste": 0.52,
            "ev": 0.092,
            "mise": 6.5,
            "sport": "football",
        },
        {
            "id": "o2",
            "strategie": "mutualise_pmu_turf",
            "sous_signal": "betfair_exchange",
            "match_nom": "R4C3 AUTEUIL - MORGEX",
            "selection": "#1 MISTRAL MORIVIERE (Simple Gagnant)",
            "bookmaker": "PMU Turf",
            "cote": 7.2,
            "cote_ref": 6.2,
            "ratio_chute": 0.86,
            "proba_juste": 0.17241,
            "cote_juste": 5.8,
            "ev": 0.2414,
            "mise": 4.02,
            "betfair_cote": 5.8,
            "betfair_matched": 2281.0,
            "p_place_harville": 0.2895,
            "minutes_avant_depart": 4.0,
            "sport": "hippisme",
        },
        {
            "id": "o2v2",
            "strategie": "mutualise_pmu_turf_v2",
            "sous_signal": "betfair_exchange",
            "match_nom": "R4C3 AUTEUIL - MORGEX",
            "selection": "#1 MISTRAL MORIVIERE (Simple Gagnant)",
            "bookmaker": "PMU Turf",
            "cote": 7.2,
            "cote_attendue_slippage": 5.84,
            "cote_ref": 6.2,
            "ratio_chute": 0.86,
            "proba_juste": 0.22,
            "cote_juste": 4.55,
            "ev": 0.2848,
            "mise": 3.5,
            "betfair_cote": 4.55,
            "betfair_matched": 2281.0,
            "p_place_harville": 0.2895,
            "minutes_avant_depart": 4.0,
            "sport": "hippisme",
        },
        {
            "id": "o3",
            "strategie": "mutualise_pmu_place",
            "sous_signal": "betfair_exchange",
            "match_nom": "R1C4 VINCENNES - PRIX D'AMERIQUE",
            "selection": "#3 IDAO DE TILLARD (Simple Placé · Top 3)",
            "bookmaker": "PMU Turf",
            "marche": "SIMPLE_PLACE",
            "cote": 2.15,
            "cote_win_pmu": 6.5,
            "places_payees": 3,
            "proba_juste": 0.54,
            "cote_juste": 1.85,
            "ev": 0.161,
            "mise": 6.8,
            "betfair_cote": 1.85,
            "betfair_matched": 450.0,
            "p_place_harville": 0.39,
            "minutes_avant_depart": 8.0,
            "sport": "hippisme",
        },
        {
            "id": "o4",
            "strategie": "steam_tardif",
            "match_nom": "Monaco - Lille",
            "selection": "Victoire Monaco",
            "bookmaker": "Winamax",
            "cote": 2.38,
            "cote_pin_avant": 2.50,
            "cote_pin_actuelle": 2.10,
            "steam_fenetre_min": 25.0,
            "proba_juste": 0.476,
            "cote_juste": 2.10,
            "ev": 0.1329,
            "mise": 9.6,
            "sport": "football",
        },
    ]
    sante = {
        "dernier_cycle": "2026-12-05T20:31:35+00:00",
        "duree_s": 34.26,
        "alertes": {
            "envoyes": 1,
            "ignores": 0,
            "erreurs": 0,
            "canaux": ["webpush", "ntfy"],
            "webpush_appareils": 1,
            "strategies": ["props_us", "props_us_v2"],
            "sports": ["nba"],
            "ev_min": 0.0,
        },
        "sources": [
            {"source": "Pinnacle", "ok": True, "nb_items": 65000, "details": "OK", "erreurs": [], "duree_s": 3.5},
            {"source": "PMU Turf", "ok": True, "nb_items": 100, "details": "Betfair=8 courses", "erreurs": [], "duree_s": 4.2},
        ],
    }
    (donnees / "paris_papier.json").write_text(json.dumps(paris), encoding="utf-8")
    (donnees / "opportunites_actuelles.json").write_text(json.dumps(opps), encoding="utf-8")
    (donnees / "sante.json").write_text(json.dumps(sante), encoding="utf-8")
    construire_site(donnees, sortie)

    script_node = r"""
const fs = require("fs");
const vm = require("vm");
const dataJson = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
const appCode = fs.readFileSync(process.argv[2], "utf8");

function makeEl(id = "") {
  const attrs = {};
  const listeners = {};
  return {
    id,
    value: "",
    textContent: "",
    innerHTML: "",
    checked: false,
    disabled: false,
    classList: {
      toggle() {},
      add() {},
      remove() {},
      contains() { return false; },
    },
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return attrs[k] ?? null; },
    addEventListener(ev, fn) { (listeners[ev] ||= []).push(fn); },
    trigger(ev, e = { preventDefault() {} }) { (listeners[ev] || []).forEach((fn) => fn(e)); },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    focus() {},
  };
}

let appButtons = {};
const appEl = makeEl("app");
appEl.querySelectorAll = (sel) => {
  const m = /^\[([a-z0-9-]+)\]$/.exec(sel);
  if (!m) return [];
  const attr = m[1];
  const re = new RegExp(`${attr}="([^"]+)"`, "g");
  const list = [];
  let match;
  while ((match = re.exec(appEl.innerHTML)) !== null) {
    const btn = makeEl();
    btn.setAttribute(attr, match[1]);
    list.push(btn);
  }
  appButtons[sel] = list;
  return list;
};

const byId = {
  "app": appEl,
  "masthead": makeEl("masthead"),
  "theme-toggle": makeEl("theme-toggle"),
  "theme-label": makeEl("theme-label"),
  "theme-icon": makeEl("theme-icon"),
  "cycle-ticker": makeEl("cycle-ticker"),
  "nav-opps-count": makeEl("nav-opps-count"),
  "mobile-opps-count": makeEl("mobile-opps-count"),
  "mobile-strat-link": makeEl("mobile-strat-link"),
  "mobile-search-toggle": makeEl("mobile-search-toggle"),
  "refresh-btn": makeEl("refresh-btn"),
  "alerts-btn": makeEl("alerts-btn"),
  "alerts-dot": makeEl("alerts-dot"),
  "nav-alerts-badge": makeEl("nav-alerts-badge"),
  "toast-stack": makeEl("toast-stack"),
  "alert-browser-test": makeEl("alert-browser-test"),
  "global-search-form": makeEl("global-search-form"),
  "global-search-input": makeEl("global-search-input"),
};

const navLinks = ["home", "strategie", "opportunites", "guide-france", "journal", "alertes", "sante"].map((r) => {
  const e = makeEl();
  e.setAttribute("data-route", r);
  return e;
});
const mobileTabs = ["home", "strategie", "opportunites", "journal", "guide-france"].map((r) => {
  const e = makeEl();
  e.setAttribute("data-route", r);
  return e;
});

const winListeners = {};
const docListeners = {};
const storage = {};
const htmlEl = makeEl("html");

const sandbox = {
  console,
  Date,
  Math,
  Number,
  String,
  Boolean,
  Array,
  Object,
  JSON,
  URLSearchParams,
  encodeURIComponent,
  decodeURIComponent,
  setTimeout() { return 1; },
  clearTimeout() {},
  setInterval() { return 1; },
  localStorage: {
    getItem(k) { return k in storage ? storage[k] : null; },
    setItem(k, v) { storage[k] = String(v); },
  },
  document: {
    documentElement: htmlEl,
    activeElement: null,
    visibilityState: "visible",
    getElementById(id) { return byId[id] || makeEl(id); },
    querySelector() { return null; },
    querySelectorAll(sel) {
      if (sel === "#main-nav .nav-link") return navLinks;
      if (sel === "#mobile-tabbar .mobile-tab") return mobileTabs;
      return [];
    },
    addEventListener(ev, fn) { (docListeners[ev] ||= []).push(fn); },
  },
  window: {
    LAB_DATA: dataJson,
    location: { hash: "#/", protocol: "file:" },
    scrollX: 0,
    scrollY: 0,
    scrollTo() {},
    addEventListener(ev, fn) { (winListeners[ev] ||= []).push(fn); },
    setInterval() { return 1; },
  },
};
sandbox.window.document = sandbox.document;
vm.runInNewContext(appCode, sandbox, { filename: "web/app.js" });

function clickTab(sel, attr, val) {
  const btn = (appButtons[sel] || []).find((b) => b.getAttribute(attr) === val);
  if (!btn) throw new Error(`Bouton introuvable: ${sel} ${attr}=${val}`);
  btn.trigger("click");
}

const routes = [
  "#/",
  "#/sante",
  "#/",
  "#/strategie/mutualise_fdj",
  "#/strategie/mutualise_fdj_v2",
  "#/strategie/mutualise_pmu_turf",
  "#/strategie/mutualise_pmu_turf_v2",
  "#/strategie/mutualise_pmu_place",
  "#/strategie/mutualise_pmu_place_v2",
  "#/strategie/props_us_v2",
  "#/strategie/live_pauses_v2",
  "#/strategie/steam_tardif",
  "#/opportunites",
  "#/guide-france",
  "#/journal",
  "#/alertes",
  "#/",
];
for (const h of routes) {
  sandbox.window.location.hash = h;
  (winListeners["hashchange"] || []).forEach((fn) => fn());
  const html = byId.app.innerHTML;
  if (!html || html.length < 100) {
    throw new Error(`Contenu vide pour la route ${h}`);
  }
  if (h === "#/") {
    for (const marker of ["bilan-cockpit", "cockpit-inspector", "settled-feed", "2 / 2", "Actives (10"]) {
      if (!html.includes(marker)) {
        throw new Error(`Marqueur manquant sur #/: ${marker}`);
      }
    }
  }
  if (h === "#/strategie/mutualise_pmu_turf") {
    for (const marker of ["archived-banner", "Betfair Exchange : 5.80 vs PMU 7.20", "PMU en hausse : 6.20 → 7.20", "Répartition par sous-signal : Betfair Exchange vs Chute PMU", "duel-banner"]) {
      if (!html.includes(marker)) {
        throw new Error(`Marqueur turf manquant sur ${h}: ${marker}`);
      }
    }
    for (const interdit of ["Chute PMU : 6.20", "Chute : 6.20"]) {
      if (html.includes(interdit)) {
        throw new Error(`Texte erroné trouvé sur ${h}: ${interdit}`);
      }
    }
    clickTab("[data-strat-tab]", "data-strat-tab", "historique");
    if (!byId.app.innerHTML.includes("MARIA JOANA") || !byId.app.innerHTML.includes("bet-card")) {
      throw new Error("Onglet historique stratégie non rendu");
    }
    clickTab("[data-strat-tab]", "data-strat-tab", "guide");
    if (!byId.app.innerHTML.includes("pedago-card")) {
      throw new Error("Onglet comprendre stratégie non rendu");
    }
  }
  if (h === "#/strategie/mutualise_pmu_turf_v2") {
    for (const marker of ["duel-banner", "Attendue après gliss. : 5.84", "tag-v2", "Gliss."]) {
      if (!html.includes(marker)) {
        throw new Error(`Marqueur V2 turf manquant sur ${h}: ${marker}`);
      }
    }
  }
  if (h === "#/strategie/mutualise_pmu_place") {
    for (const marker of ["archived-banner", "Répartition par sous-signal : Betfair Exchange vs Chute PMU", "Top 3 payés", "IDAO DE TILLARD"]) {
      if (!html.includes(marker)) {
        throw new Error(`Marqueur Simple Placé manquant sur ${h}: ${marker}`);
      }
    }
  }
  if (h === "#/strategie/steam_tardif") {
    for (const marker of ["Victoire Monaco", "Chute marquée sur Pinnacle"]) {
      if (!html.includes(marker)) {
        throw new Error(`Marqueur Steam Tardif manquant sur ${h}: ${marker}`);
      }
    }
  }
  if (h === "#/guide-france") {
    clickTab("[data-guide-tab]", "data-guide-tab", "comparatif");
    if (!byId.app.innerHTML.includes("Bookmaker ANJ") || !byId.app.innerHTML.includes("bet-card")) {
      throw new Error("Onglet comparatif guide non rendu");
    }
    clickTab("[data-guide-tab]", "data-guide-tab", "lexique");
    if (!byId.app.innerHTML.includes("lexique-grid")) {
      throw new Error("Onglet lexique guide non rendu");
    }
  }
  if (h === "#/alertes") {
    for (const marker of [
      "Notifications Push Chrome (téléphone)",
      "Push Chrome 24h/24 actif !",
      "WEBPUSH_SUBSCRIPTIONS",
      "Push 24h/24 actif :",
      "NTFY_TOPIC",
      "ALERTES_STRATEGIES",
      "props_us_v2,props_us",
      "Nikola Jokic",
    ]) {
      if (!html.includes(marker)) {
        throw new Error(`Marqueur alertes manquant sur #/alertes: ${marker}`);
      }
    }
    if (byId["nav-alerts-badge"].textContent !== "ON") {
      throw new Error("Badge nav-alerts-badge attendu à ON quand sante.alertes.canaux est actif");
    }
    clickTab("[data-alert-channel]", "data-alert-channel", "telegram");
    if (!byId.app.innerHTML.includes("TELEGRAM_BOT_TOKEN")) {
      throw new Error("Onglet Telegram non rendu sur #/alertes");
    }
    clickTab("[data-alert-channel]", "data-alert-channel", "discord");
    if (!byId.app.innerHTML.includes("DISCORD_WEBHOOK_URL")) {
      throw new Error("Onglet Discord non rendu sur #/alertes");
    }
    clickTab("[data-alert-preset]", "data-alert-preset", "all_active");
    if (!byId.app.innerHTML.includes("actives")) {
      throw new Error("Préréglage Toutes actives non appliqué");
    }
    byId["alert-browser-test"].trigger("click");
    if (!byId["toast-stack"].innerHTML.includes("Nikola Jokic +11,5 rebonds") || !byId["toast-stack"].innerHTML.includes("Mise 12 €") || !byId["toast-stack"].innerHTML.includes("@2.15")) {
      throw new Error("Toast de test navigateur incomplet (pari compact + cote + mise arrondie attendus)");
    }
  }
}

// Vérifie aussi les 2 sous-onglets de #/ dont le comparatif V1 vs V2 et le tiroir Archives
clickTab("[data-home-tab]", "data-home-tab", "strategies");
for (const marker of ["strat-grid", "strat-card", "comparatif-v1-v2", "archives-strategies", "V1 coupée → V2", "Duel actif", "ROI fixe"]) {
  if (!byId.app.innerHTML.includes(marker)) {
    throw new Error(`Marqueur manquant sur l'onglet stratégies: ${marker}`);
  }
}
clickTab("[data-home-tab]", "data-home-tab", "radar");
if (!byId.app.innerHTML.includes("opp-card")) {
  throw new Error("Onglet En direct de la home non rendu");
}
clickTab("[data-home-tab]", "data-home-tab", "regles");
if (!byId.app.innerHTML.includes("settled-feed")) {
  throw new Error("Retour onglet Derniers réglés de la home non rendu");
}
"""
    proc = subprocess.run(
        ["node", "-e", script_node, str(sortie / "data.json"), str(sortie / "app.js")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Échec rendu JS:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
