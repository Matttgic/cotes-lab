(function () {
  "use strict";

  let DATA = {};
  let FICHES = {};
  let GUIDE = {};
  let STRATS = [];
  let STRAT_MAP = {};
  let OPPS = [];
  let PARIS = [];
  let GRILLES_FDJ = [];
  let GRILLES_WINA = [];
  let sante = { sources: [] };
  let srcs = [];

  function hydrateData(payload) {
    DATA = payload || {
      bilan: { global: {}, strategies: [] },
      sante: { sources: [] },
      opportunites: [],
      paris: [],
      grilles_fdj: [],
      grilles_winamax: [],
      fiches: {},
      guide_france: {},
    };
    window.LAB_DATA = DATA;
    FICHES = DATA.fiches || {};
    GUIDE = DATA.guide_france || {};
    STRATS = (DATA.bilan && DATA.bilan.strategies) || [];
    STRAT_MAP = Object.fromEntries(STRATS.map((s) => [s.id, s]));
    OPPS = DATA.opportunites || [];
    PARIS = DATA.paris || [];
    GRILLES_FDJ = DATA.grilles_fdj || [];
    GRILLES_WINA = DATA.grilles_winamax || [];
    sante = DATA.sante || { sources: [] };
    srcs = sante.sources || [];
  }

  hydrateData(window.LAB_DATA);

  const GROUP_ORDER = [
    { id: "mutualise", short: "Mutualisé · 0 lim.", titre: "I · Jeux mutualisés — Zéro limitation", desc: "Tu joues contre la foule, jamais contre un trader bookmaker." },
    { id: "modeles", short: "Modèles & Props", titre: "II · Modèles mathématiques & Props US", desc: "Recalcul du juste prix à partir de Pinnacle, FanDuel et DraftKings." },
    { id: "regles_info", short: "Règles, Live & Steam", titre: "III · Règles FR, Live aux pauses & Steam", desc: "Avantages structurels (Early Payout +2, Abandon), pauses live et chutes Pinnacle." },
  ];

  const PALETTE = [
    "#146346", "#c8431a", "#1d4b7a", "#8f5804", "#7b2cbf", "#0f766e", "#b45309", "#334155", "#be123c",
    "#6b21a8", "#0369a1", "#15803d", "#a16207", "#db2777",
  ];

  const state = {
    homeChartMode: "actives",
    homeTab: "regles",
    homeStratGroup: "all",
    homeFeedFilter: "all",
    homeFeedLimit: 6,
    homeActivePoint: null,
    stratTab: "live",
    lastStratId: "mutualise_pmu_turf_v2",
    fdjOpFilter: "all",
    fdjGridKey: null,
    fdjComboIdx: 0,
    oppsQ: "",
    oppsStrat: "",
    oppsSport: "",
    oppsBook: "",
    oppsMinEv: 0,
    oppsZeroLimit: false,
    oppsOnlyV2: false,
    oppsSort: "ev",
    radarFiltersOpen: false,
    guideTab: "anj",
    guideFilter: "all",
    journalStrat: "",
    journalStatus: "",
    journalQ: "",
    journalLimit: 30,
  };

  let currentCockpitSeries = [];
  let prevRouteKey = "";

  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtEur(v, signed = true) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    const n = Number(v);
    const s = signed && n > 0 ? "+" : "";
    return `${s}${n.toFixed(2).replace(".", ",")} €`;
  }

  function fmtIntEur(v) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    return `${Math.round(Number(v)).toLocaleString("fr-FR")} €`;
  }

  function fmtPct(v, signed = true) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    const n = Number(v) * 100;
    const s = signed && n > 0 ? "+" : "";
    return `${s}${n.toFixed(1).replace(".", ",")} %`;
  }

  function fmtCote(v) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    return Number(v).toFixed(2);
  }

  function fmtDateParis(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      return d.toLocaleString("fr-FR", {
        timeZone: "Europe/Paris",
        day: "2-digit",
        month: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch (_) {
      return String(iso).slice(0, 16);
    }
  }

  function fmtAgeRelatif(iso) {
    if (!iso) return "";
    const ts = Date.parse(iso);
    if (Number.isNaN(ts)) return "";
    const diffMin = Math.max(0, Math.floor((Date.now() - ts) / 60000));
    if (diffMin < 1) return "à l'instant";
    if (diffMin < 60) return `il y a ${diffMin} min`;
    const h = Math.floor(diffMin / 60);
    const m = diffMin % 60;
    return `il y a ${h}h${String(m).padStart(2, "0")}`;
  }

  function tagStatutHtml(statut) {
    const st = String(statut || "");
    if (st === "Prometteur" || st === "gagne" || st.startsWith("ACTIF (Réf")) {
      return `<span class="tag tag-turf">${esc(statut)}</span>`;
    }
    if (st.startsWith("ACTIF")) {
      return `<span class="tag tag-plan">${esc(statut)}</span>`;
    }
    if (st === "Sous-performant" || st === "perdu" || st.startsWith("ARRÊTÉ")) {
      return `<span class="tag tag-terra">${esc(statut)}</span>`;
    }
    if (st === "Archivée") {
      return `<span class="tag tag-archive">${esc(st)}</span>`;
    }
    if (st === "En collecte" || st === "en_cours") {
      return `<span class="tag tag-ochre">${esc(st === "en_cours" ? "En cours" : st)}</span>`;
    }
    return `<span class="tag">${esc(st || "—")}</span>`;
  }

  // ---------- Libellés lisibles & résultat vérifié (source officielle) ----------
  const STATUT_FR = { gagne: "gagné", perdu: "perdu", rembourse: "remboursé", en_cours: "en cours" };

  function titrePari(p) {
    return p.evenement || p.match_nom || "—";
  }

  function libellePari(p) {
    return p.libelle || p.selection || "";
  }

  function safeUrl(u) {
    return /^https?:\/\//i.test(String(u || "")) ? String(u) : "";
  }

  function lienSource(r) {
    const url = safeUrl(r.url);
    const api = safeUrl(r.api);
    const src = esc(r.source || "Source");
    const main = url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${src} ↗</a>` : src;
    const brut = api && api !== url ? ` <a class="muted" href="${esc(api)}" target="_blank" rel="noopener">(données)</a>` : "";
    return main + brut;
  }

  function correctionHtml(p) {
    const c = p.correction;
    if (!c) return "";
    const av = STATUT_FR[c.ancien_statut] || c.ancien_statut;
    const ap = STATUT_FR[c.nouveau_statut] || c.nouveau_statut;
    const tip = `Ancien profit ${fmtEur(c.ancien_profit)} → ${fmtEur(c.nouveau_profit)} · ${c.motif || ""}`;
    return `<span class="tag tag-ochre res-corr" title="${esc(tip)}">Corrigé : ${esc(av)} → ${esc(ap)}</span>`;
  }

  function jambesHtml(p) {
    const legs = p.jambes || [];
    if (!legs.length) return "";
    return `<ul class="res-legs">${legs.map((j) => {
      const st = j.statut ? `<span class="res-leg-st st-${esc(j.statut)}">${esc(STATUT_FR[j.statut] || j.statut)}</span>` : "";
      const sc = j.score ? ` · <strong>${esc(j.score)}</strong>` : "";
      const src = j.source ? ` · ${lienSource(j)}` : "";
      return `<li>${st} ${esc(j.evenement)} — ${esc(j.libelle)}${j.cote ? ` @${fmtCote(j.cote)}` : ""}${sc}${src}</li>`;
    }).join("")}</ul>`;
  }

  function resultatHtml(p) {
    const r = p.resultat;
    const legs = jambesHtml(p);
    if (!r || typeof r !== "object") {
      if (p.statut && p.statut !== "en_cours") {
        return `<div class="res-line small muted">Résultat : en attente de vérification par une source officielle.${legs}</div>`;
      }
      return legs ? `<div class="res-line small">${legs}</div>` : "";
    }
    const score = r.score ? `<strong>${esc(r.score)}</strong>` : "";
    const detail = r.detail && !(p.jambes || []).length ? ` · ${esc(r.detail)}` : "";
    const comp = r.competition ? ` · ${esc(r.competition)}` : "";
    return `
      <div class="res-line small">
        <span class="res-label">Résultat</span> ${score}${detail}${comp}
        <span class="res-src">· Source : ${lienSource(r)}</span>
        ${correctionHtml(p)}
        ${legs}
      </div>`;
  }

  function selectionBookHtml(p) {
    if (!p.libelle || !p.selection || p.libelle === p.selection) return "";
    if (p.type_pari === "pmu_turf" || String(p.type_pari || "").startsWith("grille")) return grilleDetailHtml(p);
    return `<div class="small muted">Libellé bookmaker : ${esc(p.selection)}</div>`;
  }

  function grilleDetailHtml(p) {
    const g = p.grille_detail || [];
    if (!g.length) return "";
    return `
      <details class="small res-grille">
        <summary>Voir les ${g.length} pronostics</summary>
        <ol>${g.map((m) => `<li>${esc(m.match)} : <strong>${esc(m.choix)}</strong> <span class="muted">(${esc(m.sens)})</span></li>`).join("")}</ol>
      </details>`;
  }

  function oppsCountFor(stratId) {
    return OPPS.filter((o) => o.strategie === stratId).length;
  }

  function baseStratId(id) {
    return String(id || "").replace(/_v\d+$/, "");
  }

  function isActiveStrat(id) {
    const s = STRAT_MAP[id];
    if (s && typeof s.active === "boolean") return s.active;
    return true;
  }

  function activeStrats() {
    return STRATS.filter((s) => s.active !== false);
  }

  function archivedStrats() {
    return STRATS.filter((s) => s.active === false);
  }

  function stratVersionLabel(id) {
    const s = STRAT_MAP[id];
    if (s && s.version && s.version !== "v1") return String(s.version).toUpperCase();
    const m = /_(v\d+)$/i.exec(String(id || ""));
    return m ? m[1].toUpperCase() : "";
  }

  function isV2Id(id) {
    return Boolean(stratVersionLabel(id));
  }

  function isZeroLimitStrat(id) {
    const b = baseStratId(id);
    return b === "mutualise_fdj" || b === "mutualise_pmu_turf" || b === "mutualise_pmu_place";
  }

  function isTurfStrat(id) {
    const b = baseStratId(id);
    return b === "mutualise_pmu_turf" || b === "mutualise_pmu_place";
  }

  function isPlaceStrat(id) {
    return baseStratId(id) === "mutualise_pmu_place";
  }

  function isFdjStrat(id) {
    return baseStratId(id) === "mutualise_fdj";
  }

  function partnerStrat(s) {
    if (!s) return null;
    if (s.remplacee_par && STRAT_MAP[s.remplacee_par]) return STRAT_MAP[s.remplacee_par];
    if (s.base_id && STRAT_MAP[s.base_id]) return STRAT_MAP[s.base_id];
    return STRATS.find((x) => x.base_id === s.id) || null;
  }

  function v2BadgeHtml(id) {
    const lbl = stratVersionLabel(id);
    return lbl ? `<span class="tag tag-v2">${esc(lbl)}</span>` : "";
  }

  // ---------- Thème Papier / Encre ----------
  const mastheadEl = document.getElementById("masthead");
  const themeBtn = document.getElementById("theme-toggle");
  const themeLbl = document.getElementById("theme-label");
  const themeIcon = document.getElementById("theme-icon");

  function applyTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    localStorage.setItem("cotes-lab-theme", t);
    if (themeLbl) themeLbl.textContent = t === "ink" ? "Mode Papier" : "Mode Encre";
    if (themeIcon) themeIcon.textContent = t === "ink" ? "☀" : "☾";
    if (typeof document.querySelector === "function") {
      const metaTheme = document.querySelector('meta[name="theme-color"]');
      if (metaTheme) metaTheme.setAttribute("content", t === "ink" ? "#161512" : "#f5f1e8");
    }
  }
  applyTheme(localStorage.getItem("cotes-lab-theme") === "ink" ? "ink" : "paper");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      applyTheme(cur === "ink" ? "paper" : "ink");
    });
  }

  // ---------- Masthead Metadata ----------
  const tickerEl = document.getElementById("cycle-ticker");
  const navOppsCountEl = document.getElementById("nav-opps-count");
  const mobileOppsCountEl = document.getElementById("mobile-opps-count");
  const mobileStratLinkEl = document.getElementById("mobile-strat-link");
  const refreshBtn = document.getElementById("refresh-btn");
  const mobileSearchBtn = document.getElementById("mobile-search-toggle");
  let freshTimer = null;

  function countSourcesOk() {
    return srcs.filter((s) => s.ok).length;
  }

  function updateTicker(justUpdated = false) {
    const nbOk = countSourcesOk();
    if (tickerEl) {
      if (sante.dernier_cycle) {
        const ts = Date.parse(sante.dernier_cycle);
        const ageMin = Number.isNaN(ts) ? 0 : Math.max(0, Math.floor((Date.now() - ts) / 60000));
        const ageTxt = fmtAgeRelatif(sante.dernier_cycle);
        const shortAge = ageMin < 1 ? "direct" : (ageMin < 60 ? `${ageMin}m` : `${Math.floor(ageMin / 60)}h`);
        const fullTxt = `${fmtDateParis(sante.dernier_cycle)}${ageTxt ? ` (${ageTxt})` : ""} · ${nbOk}/${srcs.length || 0} sources · ${sante.duree_s || 0}s`;
        const shortTxt = `${shortAge} · ${nbOk}/${srcs.length || 0}`;
        tickerEl.innerHTML = `<span class="ticker-dot" aria-hidden="true"></span><span class="ticker-full">${esc(fullTxt)}</span><span class="ticker-short">${esc(shortTxt)}</span>`;
        tickerEl.classList.toggle("is-stale", ageMin >= 15);
      } else {
        tickerEl.innerHTML = `<span class="ticker-dot" aria-hidden="true"></span><span class="ticker-full">En attente du 1er cycle</span><span class="ticker-short">En attente</span>`;
        tickerEl.classList.remove("is-stale");
      }
      if (justUpdated) {
        tickerEl.classList.add("is-fresh");
        if (freshTimer) clearTimeout(freshTimer);
        freshTimer = setTimeout(() => tickerEl.classList.remove("is-fresh"), 3500);
      }
    }
    if (navOppsCountEl) navOppsCountEl.textContent = String(OPPS.length);
    if (mobileOppsCountEl) {
      mobileOppsCountEl.textContent = String(OPPS.length);
    }
  }

  const alertsBtn = document.getElementById("alerts-btn");
  const alertsDotEl = document.getElementById("alerts-dot");
  const navAlertsBadgeEl = document.getElementById("nav-alerts-badge");
  const toastStackEl = document.getElementById("toast-stack");

  const ALERTS_PREFS_KEY = "cotes-lab-alerts-prefs";
  const ALERTS_LOG_KEY = "cotes-lab-alerts-log";
  const REPO_URL = "https://github.com/Matttgic/cotes-lab";
  const PUBLIC_SITE_URL = "https://matttgic.github.io/cotes-lab/";

  const SPORT_ALIAS_MAP = {
    basket: "basket",
    basketball: "basket",
    foot: "football",
    football: "football",
    soccer: "football",
    hockey: "hockey",
    tennis: "tennis",
    turf: "hippisme",
    pmu: "hippisme",
    hippisme: "hippisme",
    nba: "nba",
    nhl: "nhl",
  };

  const ALERT_SPORT_OPTIONS = [
    { id: "nba", label: "🏀 NBA" },
    { id: "basket", label: "🏀 Basket (tous)" },
    { id: "nhl", label: "🏒 NHL" },
    { id: "hockey", label: "🏒 Hockey (tous)" },
    { id: "football", label: "⚽ Football" },
    { id: "tennis", label: "🎾 Tennis" },
    { id: "hippisme", label: "🐎 Hippisme" },
  ];

  const ALERT_PRESETS = {
    nba_props: {
      label: "🏀 Props NBA (V1 + V2)",
      strategies: ["props_us_v2", "props_us"],
      sports: ["nba"],
      evMin: 0,
    },
    nba_v2: {
      label: "🔥 Props V2 seul (NBA)",
      strategies: ["props_us_v2"],
      sports: ["nba"],
      evMin: 0,
    },
    all_active: {
      label: "⚡ Toutes actives",
      strategies: ["actives"],
      sports: [],
      evMin: 0,
    },
    zero_limit: {
      label: "🛡 0 limitation (FDJ + PMU V2)",
      strategies: ["mutualise_fdj_v2", "mutualise_pmu_turf_v2", "mutualise_pmu_place_v2"],
      sports: [],
      evMin: 0,
    },
  };

  function generateRandomTopic() {
    const alphabet = "abcdefghjkmnpqrstuvwxyz23456789";
    let suffix = "";
    if (typeof window.crypto !== "undefined" && window.crypto && typeof window.crypto.getRandomValues === "function") {
      const buf = new Uint8Array(10);
      window.crypto.getRandomValues(buf);
      for (let i = 0; i < buf.length; i += 1) suffix += alphabet[buf[i] % alphabet.length];
    } else {
      for (let i = 0; i < 10; i += 1) suffix += alphabet[Math.floor(Math.random() * alphabet.length)];
    }
    return `cotes-lab-${suffix}`;
  }

  function loadAlertPrefs() {
    const defaults = {
      enabled: false,
      sound: true,
      strategies: ["props_us_v2", "props_us"],
      sports: ["nba"],
      evMin: 0,
      ntfyTopic: generateRandomTopic(),
      channelTab: "ntfy",
    };
    try {
      const raw = localStorage.getItem(ALERTS_PREFS_KEY);
      if (!raw) return defaults;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return defaults;
      return {
        enabled: Boolean(parsed.enabled),
        sound: parsed.sound !== false,
        strategies: Array.isArray(parsed.strategies) ? parsed.strategies.map(String) : defaults.strategies,
        sports: Array.isArray(parsed.sports) ? parsed.sports.map(String) : defaults.sports,
        evMin: Math.max(0, Math.min(20, Number(parsed.evMin) || 0)),
        ntfyTopic: typeof parsed.ntfyTopic === "string" ? parsed.ntfyTopic.trim() : defaults.ntfyTopic,
        channelTab: ["ntfy", "telegram", "discord", "pushover"].includes(parsed.channelTab) ? parsed.channelTab : "ntfy",
      };
    } catch (_) {
      return defaults;
    }
  }

  let alertPrefs = loadAlertPrefs();

  function saveAlertPrefs() {
    try {
      localStorage.setItem(ALERTS_PREFS_KEY, JSON.stringify(alertPrefs));
    } catch (_) { /* noop */ }
  }

  function loadAlertsLog() {
    try {
      const raw = localStorage.getItem(ALERTS_LOG_KEY);
      const arr = raw ? JSON.parse(raw) : [];
      return Array.isArray(arr) ? arr.slice(0, 25) : [];
    } catch (_) {
      return [];
    }
  }

  let alertsLog = loadAlertsLog();

  function appendAlertsLog(entries) {
    if (!entries || !entries.length) return;
    alertsLog = [...entries, ...alertsLog].slice(0, 25);
    try {
      localStorage.setItem(ALERTS_LOG_KEY, JSON.stringify(alertsLog));
    } catch (_) { /* noop */ }
  }

  function normalizeSportKey(v) {
    const k = String(v || "").trim().toLowerCase();
    return SPORT_ALIAS_MAP[k] || k;
  }

  function betMatchesAlertPrefs(p, prefs) {
    if (!p || !prefs || !Array.isArray(prefs.strategies) || !prefs.strategies.length) return false;
    const strats = prefs.strategies.map((s) => String(s || "").trim().toLowerCase()).filter(Boolean);
    const strat = String(p.strategie || "").trim().toLowerCase();
    if (!strat) return false;
    if (strats.includes("toutes")) {
      // ok
    } else if (strats.includes("actives")) {
      if (!isActiveStrat(strat)) return false;
    } else if (!strats.includes(strat)) {
      return false;
    }

    const sports = (prefs.sports || []).map(normalizeSportKey).filter(Boolean);
    if (sports.length) {
      const sp = normalizeSportKey(p.sport);
      const ligue = String(p.ligue || "").trim().toLowerCase();
      let okSport = false;
      for (let i = 0; i < sports.length; i += 1) {
        const cible = sports[i];
        if (cible === "nba") {
          if (ligue.includes("nba") || sp === "nba") { okSport = true; break; }
        } else if (cible === "nhl") {
          if (ligue.includes("nhl") || sp === "nhl") { okSport = true; break; }
        } else if (sp === cible || ligue.includes(cible)) {
          okSport = true;
          break;
        }
      }
      if (!okSport) return false;
    }

    const evMin = Number(prefs.evMin || 0);
    const evPct = Number(p.ev || 0) * 100;
    if (evMin > 0 && evPct + 1e-6 < evMin) return false;
    return true;
  }

  const ALERT_SPORT_EMOJI = {
    basket: "🏀",
    football: "⚽",
    hockey: "🏒",
    tennis: "🎾",
    hippisme: "🐎",
  };

  function shortBookmakerName(bk) {
    let nom = String(bk || "FR").replace(/\s*\([^)]*\)/g, "").trim();
    nom = nom.replace(/\s+en\s+ligne$/i, "").replace(/\s+FR$/i, "").trim();
    if (nom.toLowerCase() === "pmu sport") return "PMU";
    return nom || "FR";
  }

  function ceilStakeEur(mise) {
    const n = Number(mise || 0);
    if (!Number.isFinite(n) || n <= 0) return 0;
    return Math.ceil(n - 1e-9);
  }

  function compactAlertLabel(lib) {
    let txt = String(lib || "").trim();
    if (!txt) return "";
    txt = txt.replace(/\s*(?::|—|–|-)\s*plus\s+de\s+/gi, " +");
    txt = txt.replace(/\s*(?::|—|–|-)\s*moins\s+de\s+/gi, " -");
    txt = txt.replace(/\bplus\s+de\s+/gi, "+");
    txt = txt.replace(/\bmoins\s+de\s+/gi, "-");
    txt = txt.replace(/\bpasses\s+décisives\b/gi, "passes");
    txt = txt.replace(/\bpaniers\s+à\s+3\s+points\b/gi, "3 pts");
    txt = txt.replace(/\s+dans\s+le\s+match\b/gi, "");
    return txt.replace(/\s{2,}/g, " ").trim();
  }

  function formatBetAlert(p) {
    const strat = String(p.strategie || "");
    const fiche = FICHES[strat] || {};
    const stratNom = fiche.titre_court || strat || "COTES·LAB";
    const evTxt = fmtPct(p.ev);
    const bkCourt = shortBookmakerName(p.bookmaker);
    const cote = fmtCote(p.cote);
    const miseArr = ceilStakeEur(p.mise);
    const lib = compactAlertLabel(libellePari(p));
    const evt = titrePari(p);
    const depart = p.debut ? ` · Départ ${fmtDateParis(p.debut)}` : "";
    const emoji = ALERT_SPORT_EMOJI[normalizeSportKey(p.sport)] || "🎯";

    let title = "";
    if (miseArr > 0) {
      const fullTitle = `${emoji} @${cote} · Mise ${miseArr} € · ${bkCourt}`;
      title = fullTitle.length <= 30 ? fullTitle : `${emoji} @${cote} · ${miseArr} € · ${bkCourt}`;
    } else {
      title = `${emoji} @${cote} · ${bkCourt} · EV ${evTxt}`;
    }

    const body = `${lib} · EV ${evTxt}\n${stratNom} · ${evt}${depart}`;
    return {
      id: p.id || `alert-${Date.now()}`,
      strat,
      title,
      body,
      url: strat ? `#/strategie/${encodeURIComponent(strat)}` : "#/opportunites",
    };
  }

  function playAlertChime() {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (typeof AudioCtx !== "function") return;
      const ctx = new AudioCtx();
      const now = ctx.currentTime;
      [660, 880].forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(freq, now + idx * 0.11);
        gain.gain.setValueAtTime(0.0001, now + idx * 0.11);
        gain.gain.exponentialRampToValueAtTime(0.08, now + idx * 0.11 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.11 + 0.2);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + idx * 0.11);
        osc.stop(now + idx * 0.11 + 0.22);
      });
    } catch (_) { /* noop */ }
  }

  let activeToasts = [];
  let toastSeq = 0;

  function dismissToast(tid) {
    activeToasts = activeToasts.filter((t) => t.tid !== tid);
    renderToastStack();
  }

  function renderToastStack() {
    if (!toastStackEl) return;
    if (!activeToasts.length) {
      toastStackEl.innerHTML = "";
      return;
    }
    toastStackEl.innerHTML = activeToasts.map((t) => `
      <div class="alert-toast" role="status">
        <div class="alert-toast-head">
          <strong class="small">${esc(t.title)}</strong>
          <button type="button" class="alert-toast-close" data-toast-close="${esc(t.tid)}" aria-label="Fermer">×</button>
        </div>
        <div class="alert-toast-body">${esc(t.body).replace(/\n/g, "<br>")}</div>
        ${t.url ? `<a class="alert-toast-link" href="${esc(t.url)}">Ouvrir la fiche ↗</a>` : ""}
      </div>`).join("");
    if (typeof toastStackEl.querySelectorAll === "function") {
      toastStackEl.querySelectorAll("[data-toast-close]").forEach((btn) => {
        btn.addEventListener("click", () => dismissToast(btn.getAttribute("data-toast-close")));
      });
    }
  }

  function pushToast(msg) {
    toastSeq += 1;
    const tid = `t-${toastSeq}`;
    activeToasts = [{ tid, ...msg }, ...activeToasts].slice(0, 4);
    renderToastStack();
    setTimeout(() => dismissToast(tid), 14000);
  }

  function getVapidPublicKey() {
    return String((DATA && DATA.vapid_public_key) || "").trim();
  }

  function urlBase64ToUint8Array(base64String) {
    const pad = "=".repeat((4 - (base64String.length % 4)) % 4);
    const b64 = (base64String + pad).replace(/-/g, "+").replace(/_/g, "/");
    const raw = window.atob(b64);
    const out = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i);
    return out;
  }

  function isWebPushSupported() {
    return (
      typeof navigator !== "undefined" &&
      Boolean(navigator.serviceWorker) &&
      typeof window.PushManager !== "undefined" &&
      typeof window.Notification === "function"
    );
  }

  function isIosNotStandalone() {
    if (typeof navigator === "undefined") return false;
    const ua = String(navigator.userAgent || "");
    const isIos = /iPhone|iPad|iPod/i.test(ua);
    const standalone = Boolean(
      (typeof window.matchMedia === "function" && window.matchMedia("(display-mode: standalone)").matches) ||
      navigator.standalone
    );
    return isIos && !standalone;
  }

  let swReg = null;
  let webPushSub = null;
  let webPushBusy = false;
  let webPushFeedback = "";
  let webPushOk = null;

  function buildWebPushSecretJson() {
    if (!webPushSub || !webPushSub.endpoint || !webPushSub.keys) return "";
    return JSON.stringify({
      endpoint: webPushSub.endpoint,
      keys: {
        p256dh: webPushSub.keys.p256dh,
        auth: webPushSub.keys.auth,
      },
      strategies: alertPrefs.strategies.slice(),
      sports: alertPrefs.sports.slice(),
      ev_min: Number(alertPrefs.evMin || 0),
    });
  }

  async function ensureServiceWorker() {
    if (!isWebPushSupported()) return null;
    if (window.location.protocol !== "https:" && window.location.hostname !== "localhost" && window.location.hostname !== "127.0.0.1") {
      return null;
    }
    try {
      const reg = await navigator.serviceWorker.register("./sw.js", { scope: "./" });
      swReg = (await navigator.serviceWorker.ready) || reg;
      if (swReg && swReg.pushManager && typeof swReg.pushManager.getSubscription === "function") {
        const existing = await swReg.pushManager.getSubscription();
        webPushSub = existing ? existing.toJSON() : null;
      }
      return swReg;
    } catch (_) {
      return null;
    }
  }

  let deferredInstallPrompt = null;
  if (typeof window.addEventListener === "function") {
    window.addEventListener("beforeinstallprompt", (ev) => {
      try { ev.preventDefault(); } catch (_) { /* noop */ }
      deferredInstallPrompt = ev;
      if (parseRoute().page === "alertes") renderPreservingFocus();
    });
    window.addEventListener("appinstalled", () => {
      deferredInstallPrompt = null;
      if (parseRoute().page === "alertes") renderPreservingFocus();
    });
  }

  async function showSystemNotification(msg) {
    if (typeof window.Notification !== "function" || window.Notification.permission !== "granted") return;
    if (swReg && typeof swReg.showNotification === "function") {
      try {
        await swReg.showNotification(msg.title, {
          body: msg.body,
          icon: "./icon-192.png",
          badge: "./badge-96.png",
          tag: msg.id || "cotes-lab-alert",
          renotify: true,
          data: { url: msg.url || "./#/opportunites" },
        });
        return;
      } catch (_) { /* fallback below */ }
    }
    try {
      const n = new window.Notification(msg.title, { body: msg.body, tag: msg.id, icon: "./icon-192.png", badge: "./badge-96.png" });
      n.onclick = () => {
        try { if (typeof window.focus === "function") window.focus(); } catch (_) { /* noop */ }
        if (msg.url) window.location.hash = msg.url;
        if (typeof n.close === "function") n.close();
      };
    } catch (_) { /* noop */ }
  }

  async function subscribeChromeWebPush() {
    if (webPushBusy) return;
    const vapidKey = getVapidPublicKey();
    if (!isWebPushSupported()) {
      webPushOk = false;
      webPushFeedback = isIosNotStandalone()
        ? "Sur iPhone, touche Partager → « Sur l'écran d'accueil », puis ouvre l'icône COTES·LAB pour activer le Push."
        : "Ce navigateur ne supporte pas l'API Web Push (utilise Chrome sur Android ou Desktop).";
      renderPreservingFocus();
      return;
    }
    if (!vapidKey) {
      webPushOk = false;
      webPushFeedback = "Clé publique VAPID absente du site (vérifie la variable GitHub VAPID_PUBLIC_KEY).";
      renderPreservingFocus();
      return;
    }

    webPushBusy = true;
    webPushOk = null;
    webPushFeedback = "Activation du Service Worker Chrome en cours…";
    renderPreservingFocus();

    try {
      const perm = typeof window.Notification.requestPermission === "function"
        ? await window.Notification.requestPermission()
        : window.Notification.permission;
      if (perm !== "granted") {
        webPushOk = false;
        webPushFeedback = "Permission refusée dans Chrome. Autorise les notifications dans les paramètres du site (icône cadenas).";
        return;
      }
      const reg = await ensureServiceWorker();
      if (!reg || !reg.pushManager) {
        webPushOk = false;
        webPushFeedback = "Impossible d'enregistrer le Service Worker (le site doit être ouvert en HTTPS).";
        return;
      }
      let sub = await reg.pushManager.getSubscription();
      if (!sub) {
        sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: urlBase64ToUint8Array(vapidKey),
        });
      }
      webPushSub = sub ? sub.toJSON() : null;
      alertPrefs.enabled = true;
      saveAlertPrefs();
      updateAlertsIndicator();
      webPushOk = true;
      webPushFeedback = "Chrome est abonné sur cet appareil ! Copie le bloc ci-dessous dans le Secret GitHub WEBPUSH_SUBSCRIPTIONS (1 seule fois) pour recevoir les alertes 24h/24 site fermé.";
      await showSystemNotification({
        id: `setup-${Date.now()}`,
        title: "🔔 COTES·LAB · Notifications Chrome prêtes !",
        body: "Dernière étape (15 s) : colle l'abonnement dans GitHub Secret WEBPUSH_SUBSCRIPTIONS pour recevoir les paris même site fermé.",
        url: "./#/alertes",
      });
    } catch (err) {
      webPushOk = false;
      webPushFeedback = `Échec activation Web Push Chrome : ${err && err.message ? err.message : "erreur inconnue"}.`;
    } finally {
      webPushBusy = false;
      renderPreservingFocus();
    }
  }

  async function unsubscribeChromeWebPush() {
    if (webPushBusy) return;
    webPushBusy = true;
    try {
      const reg = swReg || (await ensureServiceWorker());
      if (reg && reg.pushManager) {
        const sub = await reg.pushManager.getSubscription();
        if (sub) await sub.unsubscribe();
      }
      webPushSub = null;
      webPushOk = null;
      webPushFeedback = "Cet appareil est désabonné du Push Chrome.";
    } catch (_) {
      webPushOk = false;
      webPushFeedback = "Impossible de désabonner cet appareil.";
    } finally {
      webPushBusy = false;
      renderPreservingFocus();
    }
  }

  function browserNotificationPermission() {
    if (typeof window.Notification !== "function") return "unsupported";
    return window.Notification.permission || "default";
  }

  function notifyNewBets(bets, opts = {}) {
    if (!bets || !bets.length) return;
    const forceTest = Boolean(opts.forceTest);
    const items = bets.map(formatBetAlert);
    const toDisplay = items.length <= 4
      ? items
      : [
          ...items.slice(0, 3),
          {
            id: `batch-${Date.now()}`,
            strat: "",
            title: `🔔 +${items.length - 3} autres nouveaux paris détectés`,
            body: "Ouvre le Radar en direct pour tous les voir.",
            url: "#/opportunites",
          },
        ];

    if (alertPrefs.sound) playAlertChime();

    toDisplay.forEach((msg) => {
      pushToast(msg);
      showSystemNotification(msg);
    });

    if (!forceTest) {
      const nowIso = new Date().toISOString();
      appendAlertsLog(items.map((m) => ({ ts: nowIso, title: m.title, body: m.body, url: m.url, strat: m.strat })));
    }
  }

  function updateAlertsIndicator() {
    const serverCanaux = (sante.alertes && Array.isArray(sante.alertes.canaux)) ? sante.alertes.canaux : [];
    const serverReady = serverCanaux.length > 0 && (!sante.alertes.avertissement);
    const browserOn = Boolean(alertPrefs.enabled) || Boolean(webPushSub);
    const isOn = browserOn || serverReady;
    if (alertsBtn) alertsBtn.classList.toggle("is-on", isOn);
    if (alertsDotEl) alertsDotEl.classList.toggle("is-on", isOn);
    if (navAlertsBadgeEl) {
      navAlertsBadgeEl.textContent = isOn ? "ON" : "OFF";
      navAlertsBadgeEl.classList.toggle("nav-badge-muted", !isOn);
    }
  }

  const seenBetIds = new Set(PARIS.map((p) => p && p.id).filter(Boolean));
  let ntfyTestFeedback = "";
  let ntfyTestOk = null;

  updateTicker(false);
  updateAlertsIndicator();
  ensureServiceWorker().then(() => {
    updateAlertsIndicator();
    if (parseRoute().page === "alertes") renderPreservingFocus();
  });

  // ---------- Recherche globale (/) & Recherche Mobile ----------
  const searchForm = document.getElementById("global-search-form");
  const searchInput = document.getElementById("global-search-input");

  if (mobileSearchBtn && mastheadEl) {
    mobileSearchBtn.addEventListener("click", () => {
      const open = !mastheadEl.classList.contains("is-search-open");
      mastheadEl.classList.toggle("is-search-open", open);
      mobileSearchBtn.setAttribute("aria-expanded", open ? "true" : "false");
      if (open && searchInput) searchInput.focus();
    });
  }

  if (searchForm) {
    searchForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const q = searchInput ? searchInput.value.trim() : "";
      state.oppsQ = q;
      if (mastheadEl) mastheadEl.classList.remove("is-search-open");
      if (mobileSearchBtn) mobileSearchBtn.setAttribute("aria-expanded", "false");
      window.location.hash = q ? `#/opportunites?q=${encodeURIComponent(q)}` : "#/opportunites";
    });
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes((document.activeElement || {}).tagName)) {
      e.preventDefault();
      if (mastheadEl) mastheadEl.classList.add("is-search-open");
      if (searchInput) searchInput.focus();
    }
  });

  // ---------- Graphique SVG réutilisable ----------
  function renderCurvesSvg(stratsList) {
    const active = stratsList.filter((s) => Array.isArray(s.courbe) && s.courbe.length > 1);
    if (!active.length) {
      return `
        <div class="empty-state small soft">
          <strong>Aucune courbe tracée pour l'instant :</strong> les premiers paris de cette stratégie sont encore en cours.
          Dès le premier verdict officiel (<em>Gagné</em> ou <em>Perdu</em>), la courbe sur 1 000 € apparaît ici.
        </div>`;
    }
    const W = 900;
    const H = 220;
    const PAD = 44;
    let minB = 990;
    let maxB = 1010;
    active.forEach((s) => {
      s.courbe.forEach((pt) => {
        minB = Math.min(minB, pt.bankroll);
        maxB = Math.max(maxB, pt.bankroll);
      });
    });
    const span = Math.max(20, maxB - minB);
    const xOf = (i, len) => PAD + ((W - 2 * PAD) * i) / Math.max(1, len - 1);
    const yOf = (b) => H - PAD - ((H - 2 * PAD) * (b - minB)) / span;
    const y1000 = yOf(1000);

    const polylines = active.map((s, si) => {
      const col = PALETTE[si % PALETTE.length];
      const pts = s.courbe.map((pt, i) => `${xOf(i, s.courbe.length).toFixed(1)},${yOf(pt.bankroll).toFixed(1)}`).join(" ");
      const last = s.courbe[s.courbe.length - 1];
      const lx = xOf(s.courbe.length - 1, s.courbe.length).toFixed(1);
      const ly = yOf(last.bankroll).toFixed(1);
      return `<polyline fill="none" stroke="${col}" stroke-width="2.4" points="${pts}" />
              <circle cx="${lx}" cy="${ly}" r="3.8" fill="${col}" />`;
    }).join("");

    const legend = active.map((s, si) => `
      <span class="legend-chip">
        <span class="legend-swatch" style="background:${PALETTE[si % PALETTE.length]}"></span>
        <span>${esc(s.nom)} (<strong class="mono">${fmtEur(s.gain_net)}</strong>)</span>
      </span>`).join("");

    return `
      <div class="chart-wrap">
        <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Courbe de bankroll simulée">
          <line x1="${PAD}" y1="${y1000.toFixed(1)}" x2="${W - PAD}" y2="${y1000.toFixed(1)}" stroke="currentColor" stroke-opacity="0.28" stroke-dasharray="4 4" stroke-width="1" />
          <text x="4" y="${y1000.toFixed(1)}" fill="currentColor" fill-opacity="0.65" font-size="11" font-family="JetBrains Mono, monospace">1000€</text>
          <text x="4" y="${PAD}" fill="currentColor" fill-opacity="0.65" font-size="11" font-family="JetBrains Mono, monospace">${Math.round(maxB)}€</text>
          <text x="4" y="${H - PAD + 4}" fill="currentColor" fill-opacity="0.65" font-size="11" font-family="JetBrains Mono, monospace">${Math.round(minB)}€</text>
          ${polylines}
        </svg>
      </div>
      <div class="legend-row">${legend}</div>`;
  }

  // ---------- Carte Pari Historique Mobile réutilisable ----------
  function renderBetCardMobile(p, showStrat = true) {
    const prCls = p.profit > 0 ? "pos" : (p.profit < 0 ? "neg" : "muted");
    const fiche = FICHES[p.strategie] || {};
    const stratNom = fiche.titre_court || p.strategie;
    return `
      <article class="bet-card">
        <div class="bet-card-top">
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
            ${showStrat ? `<a class="tag tag-plan" href="#/strategie/${esc(p.strategie)}">${esc(stratNom)}</a>` : ""}
            ${showStrat ? v2BadgeHtml(p.strategie) : ""}
            <span class="tag">${esc(p.bookmaker || "—")}</span>
          </div>
          ${tagStatutHtml(p.statut)}
        </div>
        <div>
          <div style="font-weight:700;font-size:14.5px;line-height:1.3">${esc(titrePari(p))}</div>
          <div class="small" style="margin-top:2px"><strong>${esc(libellePari(p))}</strong></div>
          ${selectionBookHtml(p)}
          ${resultatHtml(p)}
          ${p.explication_simple || p.note ? `<div class="small soft" style="margin-top:3px">${esc(p.explication_simple || p.note)}</div>` : ""}
          <div class="small muted mono" style="margin-top:3px">Détecté ${fmtDateParis(p.detecte_le)}${p.debut ? ` · Départ ${fmtDateParis(p.debut)}` : ""}</div>
        </div>
        <div class="bet-card-grid">
          <div><div class="mini-stat-label">Cote</div><div class="mini-stat-val">${fmtCote(p.cote)}</div></div>
          <div><div class="mini-stat-label">EV</div><div class="mini-stat-val">${fmtPct(p.ev)}</div></div>
          <div><div class="mini-stat-label">Mise</div><div class="mini-stat-val">${fmtEur(p.mise, false)}</div></div>
          <div><div class="mini-stat-label">Profit</div><div class="mini-stat-val ${prCls}">${p.profit != null ? fmtEur(p.profit) : "—"}</div></div>
        </div>
      </article>`;
  }

  // ---------- Carte opportunité réutilisable ----------
  function renderOppCard(o, compact = false) {
    const fiche = FICHES[o.strategie] || {};
    const stratNom = fiche.titre_court || (STRAT_MAP[o.strategie] && STRAT_MAP[o.strategie].nom) || o.strategie;
    const zeroLimit = isZeroLimitStrat(o.strategie);
    const isEp2 = o.marche === "EARLY_PAYOUT_2BUTS";
    const isTurf = isTurfStrat(o.strategie);
    const isPlace = o.marche === "SIMPLE_PLACE" || isPlaceStrat(o.strategie);

    let visualExtra = "";
    if (isEp2 && o.p_win != null && o.p_ep2 != null) {
      const pw = Number(o.p_win) * 100;
      const bonus = Math.max(0, Number(o.bonus_ep || (o.p_ep2 - o.p_win))) * 100;
      const impl = (100 / Math.max(1.01, Number(o.cote || 2)));
      visualExtra = `
        <div class="ep-meter">
          <div class="small muted" style="display:flex;justify-content:space-between;margin-bottom:4px;gap:8px;flex-wrap:wrap">
            <span>Victoire <strong>${pw.toFixed(1)}%</strong> + EP+2 <strong class="pos">+${bonus.toFixed(1)} pts</strong></span>
            <span class="mono">Seuil : ${impl.toFixed(1)}%</span>
          </div>
          <div class="ep-bar" title="Bleu = victoire finale · Vert = bonus +2 buts d'avance">
            <div class="ep-win-seg" style="width:${Math.min(100, pw).toFixed(1)}%"></div>
            <div class="ep-bonus-seg" style="width:${Math.min(100 - pw, bonus).toFixed(1)}%"></div>
          </div>
        </div>`;
    } else if (isTurf) {
      const hasBf = o.betfair_cote != null && Number(o.betfair_cote) > 0;
      const bfBadge = hasBf
        ? `<span class="turf-bf">Betfair Exchange : ${fmtCote(o.betfair_cote)} vs PMU ${isPlace ? "Placé est. " : ""}${fmtCote(o.cote)}${o.betfair_matched ? ` · liq ${fmtIntEur(o.betfair_matched)}` : ""}</span>`
        : "";
      const chg = o.ratio_chute ? ` (×${Number(o.ratio_chute).toFixed(2)})` : "";
      let pmuBadge = "";
      if (isPlace && o.cote_ref != null && o.cote_win_pmu != null && Number(o.cote_win_pmu) < Number(o.cote_ref)) {
        pmuBadge = `<span class="turf-drop">Chute WIN PMU : ${fmtCote(o.cote_ref)} → ${fmtCote(o.cote_win_pmu)}${esc(chg)}</span>`;
      } else if (!isPlace && o.cote_ref != null && Number(o.cote) < Number(o.cote_ref)) {
        pmuBadge = `<span class="turf-drop">Chute PMU : ${fmtCote(o.cote_ref)} → ${fmtCote(o.cote)}${esc(chg)}</span>`;
      } else if (!isPlace && o.cote_ref != null && Number(o.cote) > Number(o.cote_ref)) {
        pmuBadge = `<span class="tag">PMU en hausse : ${fmtCote(o.cote_ref)} → ${fmtCote(o.cote)}</span>`;
      } else if (!hasBf) {
        pmuBadge = `<span class="tag">PMU : ${fmtCote(o.cote)}</span>`;
      }
      const hp = o.p_place_harville ? `Harville Placé : ${(Number(o.p_place_harville) * 100).toFixed(1)} %` : "";
      const cAtt = o.cote_attendue_slippage != null ? o.cote_attendue_slippage : o.cote_attendue;
      const slipBadge = cAtt != null
        ? `<span class="tag tag-v2">Attendue après gliss. : ${fmtCote(cAtt)}</span>`
        : "";
      visualExtra = `
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
          ${bfBadge}
          ${slipBadge}
          ${pmuBadge}
          ${o.places_payees ? `<span class="tag tag-turf">Top ${esc(o.places_payees)} payés</span>` : ""}
          ${o.grosse_prise ? `<span class="tag tag-terra">Grosse Prise PMU</span>` : ""}
          ${hp ? `<span class="tag tag-turf">${esc(hp)}</span>` : ""}
          ${o.minutes_avant_depart != null ? `<span class="tag">Départ ~${Math.round(o.minutes_avant_depart)} min</span>` : ""}
        </div>`;
    }

    const compList = Array.isArray(o.comparaison_books) ? o.comparaison_books : [];
    const compHtml = compList.length >= 2 ? `
      <div class="book-compare" title="Comparaison en direct entre opérateurs ANJ (la meilleure cote est retenue)">
        <span class="book-compare-label">Comparateur :</span>
        ${compList.slice(0, 5).map((c, idx) => {
          const evSign = Number(c.ev || 0) >= 0 ? "+" : "";
          const evCote = `${fmtCote(c.cote)} (${evSign}${(Number(c.ev || 0) * 100).toFixed(1)}%)`;
          return `<span class="book-pill ${idx === 0 ? "best" : ""}">${idx === 0 ? "★ " : ""}${esc(c.bookmaker)} ${evCote}</span>`;
        }).join("")}
      </div>` : "";

    return `
      <article class="opp-card">
        <div class="opp-head">
          <div style="min-width:0;flex:1">
            <div style="display:flex;gap:5px;flex-wrap:wrap;margin-bottom:5px">
              <a class="tag tag-plan" href="#/strategie/${esc(o.strategie)}">${esc(stratNom)}</a>
              ${v2BadgeHtml(o.strategie)}
              ${zeroLimit ? `<span class="tag tag-turf">0 lim.</span>` : ""}
              <span class="tag">${esc(o.bookmaker)}</span>
            </div>
            <div class="opp-match">${esc(titrePari(o))}</div>
            <div class="small muted">${esc(o.ligue || o.sport || "")} · ${fmtDateParis(o.debut)}</div>
          </div>
          <div class="opp-ev-pill">EV ${fmtPct(o.ev)}</div>
        </div>

        <div class="opp-selection">${esc(libellePari(o))}</div>
        ${selectionBookHtml(o)}

        <div class="opp-numbers">
          <div><div class="mini-stat-label">Cote FR</div><div class="mini-stat-val">${fmtCote(o.cote)}</div></div>
          <div><div class="mini-stat-label">Juste prix</div><div class="mini-stat-val muted">${fmtCote(o.cote_juste)}</div></div>
          <div><div class="mini-stat-label">Mise papier</div><div class="mini-stat-val">${fmtEur(o.mise, false)}</div></div>
        </div>

        ${visualExtra}
        ${compHtml}

        ${o.explication_simple ? `<div class="small soft">${esc(o.explication_simple)}</div>` : ""}

        ${!compact && o.comment_jouer ? `
          <details>
            <summary class="small" style="cursor:pointer;font-weight:700;color:var(--turf)">Comment jouer ce coup →</summary>
            <div class="how-to-box" style="margin-top:6px">
              <div>${esc(o.comment_jouer)}</div>
              <div class="small muted mono" style="margin-top:5px">${esc(o.note)}</div>
            </div>
          </details>` : ""}

        ${compact ? `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;min-width:0;max-width:100%">
          <span class="small muted mono" style="min-width:0;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(o.note)}</span>
          <a class="small" style="font-weight:700;color:var(--terracotta);white-space:nowrap;flex-shrink:0" href="#/strategie/${esc(o.strategie)}">Fiche →</a>
        </div>` : ""}
      </article>`;
  }

  // ---------- Reconstitution bulletin FDJ Loto Foot & Winamax Grilles ----------
  function buildFdjGridGroups(stratId = "mutualise_fdj") {
    const gridOpps = OPPS.filter((o) => o.strategie === stratId);
    const byGrid = new Map();
    gridOpps.forEach((o) => {
      const isWina = o.type_pari === "grille_winamax" || o.operateur === "Winamax" || String(o.bookmaker || "").includes("Winamax");
      const operateur = isWina ? "Winamax" : "FDJ";
      const key = `${operateur}|${o.pool_id || o.grid_number || ""}|${o.produit || ""}`;
      if (!byGrid.has(key)) {
        byGrid.set(key, {
          key,
          operateur,
          pool_id: o.pool_id || null,
          produit: o.produit || (isWina ? "Grille" : "Loto Foot"),
          grid_number: o.grid_number,
          match_nom: o.match_nom,
          debut: o.debut,
          pactole: o.pactole_eur,
          report: Number(o.report_eur || 0),
          mises_nettes: o.mises_nettes_eur != null ? Number(o.mises_nettes_eur) : null,
          source_tendance: o.source_tendance || "",
          nb_grilles_pub: o.nb_grilles_pub || 0,
          nb_matchs: o.nb_matchs || (o.pronos ? o.pronos.length : 0),
          combos: [],
        });
      }
      byGrid.get(key).combos.push(o);
    });
    return Array.from(byGrid.values());
  }

  function resolveComboEvents(combo, gridObj) {
    if (Array.isArray(combo.events_detail) && combo.events_detail.length) {
      return combo.events_detail;
    }
    const rawPoolList = gridObj.operateur === "Winamax" ? GRILLES_WINA : GRILLES_FDJ;
    const rawGrid = rawPoolList.find(
      (g) => (gridObj.pool_id && g.pool_id === gridObj.pool_id) ||
        (String(g.grid_number) === String(gridObj.grid_number) && (!gridObj.produit || g.produit === gridObj.produit))
    );
    const pronos = combo.pronos || String(combo.issue || "").split("");
    if (rawGrid && Array.isArray(rawGrid.events) && rawGrid.events.length) {
      return rawGrid.events.map((ev, idx) => {
        const ch = pronos[idx] || "1";
        const q = ev.repartition_public || { "1": 0.34, N: 0.33, "2": 0.33 };
        return {
          num: idx + 1,
          domicile: ev.domicile,
          exterieur: ev.exterieur,
          debut: ev.debut,
          handicap: ev.handicap,
          pin_trouve: false,
          p_pin: null,
          q_pub: q,
          choix: ch,
          ratio_choix: null,
        };
      });
    }
    return pronos.map((ch, idx) => ({
      num: idx + 1,
      domicile: `Match #${idx + 1}`,
      exterieur: "",
      debut: null,
      pin_trouve: false,
      p_pin: null,
      q_pub: null,
      choix: ch,
      ratio_choix: null,
    }));
  }

  function renderFdjTicketExplorer(stratId = "mutualise_fdj") {
    const allGroups = buildFdjGridGroups(stratId);
    if (!allGroups.length) {
      return `
        <div class="empty-state">
          <strong>Aucune grille FDJ ou Winamax ouverte avec signal contrarien à cet instant précis.</strong>
          <p class="small soft" style="margin:6px 0 0">Dès qu'une grille FDJ Loto Foot ou Winamax (7 / 9 / 12) présente un avantage mathématique face à Pinnacle et aux grilles publiques, le bulletin match par match s'affichera ici.</p>
        </div>`;
    }

    const nbFdj = allGroups.filter((g) => g.operateur === "FDJ").length;
    const nbWina = allGroups.filter((g) => g.operateur === "Winamax").length;
    const groups = allGroups.filter((g) => {
      if (state.fdjOpFilter === "FDJ") return g.operateur === "FDJ";
      if (state.fdjOpFilter === "Winamax") return g.operateur === "Winamax";
      return true;
    });
    const visibleGroups = groups.length ? groups : allGroups;

    if (!state.fdjGridKey || !visibleGroups.some((g) => g.key === state.fdjGridKey)) {
      state.fdjGridKey = visibleGroups[0].key;
      state.fdjComboIdx = 0;
    }
    const curGrid = visibleGroups.find((g) => g.key === state.fdjGridKey) || visibleGroups[0];
    const combos = curGrid.combos;
    if (state.fdjComboIdx >= combos.length) state.fdjComboIdx = 0;
    const curCombo = combos[state.fdjComboIdx];
    const rows = resolveComboEvents(curCombo, curGrid);
    const isWina = curGrid.operateur === "Winamax";

    const opFilters = `
      <div class="fdj-tabs h-rail" style="margin-bottom:4px">
        <button type="button" class="fdj-combo-btn ${state.fdjOpFilter === "all" ? "active" : ""}" data-fdj-op="all">Toutes (${allGroups.length})</button>
        <button type="button" class="fdj-combo-btn ${state.fdjOpFilter === "FDJ" ? "active" : ""}" data-fdj-op="FDJ">FDJ Loto Foot (${nbFdj})</button>
        <button type="button" class="fdj-combo-btn ${state.fdjOpFilter === "Winamax" ? "active" : ""}" data-fdj-op="Winamax">Winamax Grilles (${nbWina})</button>
      </div>`;

    const gridButtons = visibleGroups.map((g) => {
      const opTag = g.operateur === "Winamax"
        ? `<span class="tag tag-terra" style="font-size:10px;padding:1px 5px">WINAMAX</span>`
        : `<span class="tag tag-plan" style="font-size:10px;padding:1px 5px">FDJ</span>`;
      const repTag = g.report > 0
        ? ` <span class="tag tag-turf" style="font-size:10px;padding:1px 5px">+${fmtIntEur(g.report)}</span>`
        : "";
      return `
        <button type="button" class="fdj-tab-btn ${g.key === curGrid.key ? "active" : ""}" data-fdj-grid="${esc(g.key)}" style="flex-shrink:0">
          <div style="display:flex;align-items:center;gap:6px">${opTag}<span>${esc(g.produit)} #${esc(g.grid_number)}</span>${repTag}</div>
          <div class="small" style="opacity:0.8;margin-top:3px">${g.combos.length} grilles · fin ${fmtDateParis(g.debut)}</div>
        </button>`;
    }).join("");

    const comboButtons = combos.map((c, idx) => `
      <button type="button" class="fdj-combo-btn ${idx === state.fdjComboIdx ? "active" : ""}" data-fdj-combo="${idx}" style="flex-shrink:0">
        #${idx + 1} · EV ${fmtPct(c.ev)}${c.ratio_pq ? ` · P/Q ${Number(c.ratio_pq).toFixed(2)}×` : ""}
      </button>`).join("");

    const rowsHtml = rows.map((r) => {
      const ch = String(r.choix || "1").toUpperCase();
      const qSel = r.q_pub && r.q_pub[ch] != null ? Number(r.q_pub[ch]) : null;
      const pSel = r.p_pin && r.p_pin[ch] != null ? Number(r.p_pin[ch]) : null;
      const ratio = r.ratio_choix != null ? Number(r.ratio_choix) : (pSel && qSel ? pSel / qSel : null);
      const isContrarian = ratio != null && ratio >= 1.25;

      const box = (sign) => {
        const isOn = ch === sign;
        const cls = `sign-cell${isOn ? " checked" : ""}${isOn && isContrarian ? " contrarian" : ""}`;
        return `<span class="${cls}">${sign}</span>`;
      };

      const barsHtml = (qSel != null) ? `
        <div class="dual-bar">
          ${pSel != null ? `
            <div class="bar-line">
              <span style="width:46px;color:var(--plan)">Pin.</span>
              <div class="bar-track"><div class="bar-pin" style="width:${Math.min(100, pSel * 100).toFixed(0)}%"></div></div>
              <span style="width:32px;text-align:right">${(pSel * 100).toFixed(0)}%</span>
            </div>` : `<div class="small muted">${isWina ? "Winamax" : "Neutre"}</div>`}
          <div class="bar-line">
            <span style="width:46px">Foule</span>
            <div class="bar-track"><div class="bar-pub" style="width:${Math.min(100, qSel * 100).toFixed(0)}%"></div></div>
            <span style="width:32px;text-align:right">${(qSel * 100).toFixed(0)}%</span>
          </div>
        </div>` : `<span class="small muted">—</span>`;

      const matchTitle = r.exterieur ? `${esc(r.domicile)} — ${esc(r.exterieur)}` : esc(r.domicile);
      return `
        <tr>
          <td class="mono muted">${r.num}</td>
          <td>
            <div><strong>${matchTitle}</strong></div>
            <div class="small muted">${r.debut ? fmtDateParis(r.debut) : ""}${r.handicap ? ` · H ${esc(r.handicap)}` : ""}</div>
          </td>
          <td><div class="sign-boxes">${box("1")}${box("N")}${box("2")}</div></td>
          <td>${barsHtml}</td>
          <td class="mono">
            ${ratio != null
              ? (isContrarian
                ? `<span class="tag tag-terra">×${ratio.toFixed(2)}</span>`
                : `<span class="muted">×${ratio.toFixed(2)}</span>`)
              : `<span class="muted">—</span>`}
          </td>
        </tr>`;
    }).join("");

    const kickerTxt = isWina
      ? `Winamax ${curGrid.produit} n°${curGrid.grid_number} · En ligne${curGrid.source_tendance ? ` · ${curGrid.source_tendance}` : ""}`
      : `${curGrid.produit} #${curGrid.grid_number} · Parions Sport Point de Vente`;

    const winaMetaBar = isWina ? `
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
        <span class="tag">Garanti : ${fmtIntEur(curGrid.pactole)}</span>
        ${curGrid.mises_nettes != null ? `<span class="tag">Mises : ${fmtEur(curGrid.mises_nettes, false)}</span>` : ""}
        ${curGrid.report > 0 ? `<span class="tag tag-turf">Report +${fmtIntEur(curGrid.report)}</span>` : ""}
      </div>` : "";

    return `
      <div class="fdj-controls">
        ${opFilters}
        <div class="small muted"><strong>1. Grille ouverte (${isWina ? "Winamax / FDJ" : "FDJ / Winamax"}) :</strong></div>
        <div class="fdj-tabs h-rail">${gridButtons}</div>
        <div class="small muted" style="margin-top:2px"><strong>2. Combinaison recommandée (1 € la grille) :</strong></div>
        <div class="fdj-tabs h-rail">${comboButtons}</div>
      </div>

      <div class="ticket-shell">
        <div class="ticket-banner">
          <div>
            <div class="section-kicker">${esc(kickerTxt)}</div>
            <div style="font-family:var(--font-serif);font-size:19px;font-weight:700">${esc(curCombo.selection)}</div>
            <div class="small soft">${esc(curCombo.explication_simple || curCombo.note || "")}</div>
            ${winaMetaBar}
          </div>
          <div style="text-align:right">
            <div class="mono pos" style="font-size:19px">EV ${fmtPct(curCombo.ev)}</div>
            <div class="small muted mono">${esc(curCombo.note)}</div>
          </div>
        </div>

        <div style="overflow-x:auto">
          <table class="ticket-row-list">
            <thead>
              <tr>
                <th>#</th>
                <th>Rencontre</th>
                <th>Bulletin</th>
                <th>Pinnacle vs Public</th>
                <th>P/Q</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      </div>

      <div class="how-to-box" style="margin-top:12px">
        <strong>Validation ANJ :</strong> ${esc(curCombo.comment_jouer || "")}
      </div>`;
  }

  // ---------- Helpers Cockpit Bilan & Derniers paris réglés ----------
  function getSettledSeries(stratFilter = "") {
    const filtered = PARIS.filter((p) => {
      const st = String(p.statut || "");
      if (st !== "gagne" && st !== "perdu" && st !== "rembourse") return false;
      if (stratFilter === "actives") return isActiveStrat(p.strategie);
      if (stratFilter === "archives") return !isActiveStrat(p.strategie);
      if (stratFilter === "v1") return !isV2Id(p.strategie);
      if (stratFilter === "v2") return isV2Id(p.strategie);
      if (stratFilter && stratFilter !== "global" && p.strategie !== stratFilter) return false;
      return true;
    });
    filtered.sort((a, b) => {
      const ta = String(a.regle_le || a.debut || a.detecte_le || "");
      const tb = String(b.regle_le || b.debut || b.detecte_le || "");
      if (ta !== tb) return ta < tb ? -1 : 1;
      const ia = String(a.id || "");
      const ib = String(b.id || "");
      return ia < ib ? -1 : (ia > ib ? 1 : 0);
    });
    let cumul = 0;
    return filtered.map((p, i) => {
      const delta = p.statut === "rembourse" ? 0 : Number(p.profit || 0);
      cumul = Math.round((cumul + delta) * 100) / 100;
      const fiche = FICHES[p.strategie] || {};
      const stratNom = fiche.titre_court || (STRAT_MAP[p.strategie] && STRAT_MAP[p.strategie].nom) || p.strategie;
      return {
        idx: i,
        pari: p,
        delta: Math.round(delta * 100) / 100,
        cumul,
        stratNom,
        dateTxt: fmtDateParis(p.regle_le || p.debut || p.detecte_le),
      };
    });
  }

  function renderMiniSparkline(courbe, gainNet) {
    if (!Array.isArray(courbe) || courbe.length < 2) return "";
    const W = 90;
    const H = 24;
    const PAD = 3;
    let minB = 1000;
    let maxB = 1000;
    courbe.forEach((pt) => {
      minB = Math.min(minB, Number(pt.bankroll || 1000));
      maxB = Math.max(maxB, Number(pt.bankroll || 1000));
    });
    const span = Math.max(8, maxB - minB);
    const xOf = (i) => PAD + ((W - 2 * PAD) * i) / Math.max(1, courbe.length - 1);
    const yOf = (b) => H - PAD - ((H - 2 * PAD) * (b - minB)) / span;
    const pts = courbe.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(Number(pt.bankroll || 1000)).toFixed(1)}`).join(" ");
    const yBase = yOf(1000).toFixed(1);
    const col = Number(gainNet || 0) >= 0 ? "var(--turf)" : "var(--terracotta)";
    const last = courbe[courbe.length - 1];
    const lx = xOf(courbe.length - 1).toFixed(1);
    const ly = yOf(Number(last.bankroll || 1000)).toFixed(1);
    return `
      <svg class="mini-sparkline" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-hidden="true">
        <line x1="${PAD}" y1="${yBase}" x2="${W - PAD}" y2="${yBase}" stroke="currentColor" stroke-opacity="0.25" stroke-dasharray="2 2" stroke-width="1" />
        <polyline fill="none" stroke="${col}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" points="${pts}" />
        <circle cx="${lx}" cy="${ly}" r="2.3" fill="${col}" />
      </svg>`;
  }

  function renderCockpitInspectorHtml(item, totalCount) {
    if (!item) {
      return `<span class="small muted">En attente du premier pari réglé pour inspecter la trajectoire point par point.</span>`;
    }
    const p = item.pari;
    const deltaCls = item.delta > 0 ? "pos" : (item.delta < 0 ? "neg" : "muted");
    const cumulCls = item.cumul > 0 ? "pos" : (item.cumul < 0 ? "neg" : "muted");
    const dirIcon = item.delta > 0 ? "▲" : (item.delta < 0 ? "▼" : "●");
    return `
      <div class="insp-left">
        <span class="mono muted">#${item.idx + 1}/${totalCount}</span>
        <span class="mono muted">${esc(item.dateTxt)}</span>
        <span class="tag">${esc(item.stratNom)}</span>
        <strong>${esc(titrePari(p))}</strong>
        <span class="soft small">${esc(libellePari(p))}</span>
        ${p.resultat && p.resultat.score ? `<span class="small">→ <strong>${esc(p.resultat.score)}</strong> (${lienSource(p.resultat)})</span>` : ""}
      </div>
      <div class="insp-right mono">
        <span class="muted small">@${fmtCote(p.cote)} · ${fmtEur(p.mise, false)}</span>
        <span class="insp-pill ${deltaCls}">${dirIcon} ${fmtEur(item.delta)}</span>
        <span class="insp-cumul">Cumul <strong class="${cumulCls}">${fmtEur(item.cumul)}</strong></span>
      </div>`;
  }

  function renderCockpitChart(series, mode) {
    if (mode === "compare") {
      return `<div class="cockpit-chart-box"><div class="cockpit-chart-area">${renderCurvesSvg(activeStrats())}</div></div>`;
    }
    if (!series.length) {
      return `
        <div class="cockpit-chart-box">
          <div class="empty-state small soft">
            Aucun pari réglé sur ce filtre pour le moment. La courbe de P&amp;L et les barres d'avancée / recul apparaîtront dès le premier verdict officiel.
          </div>
        </div>`;
    }

    const W = 920;
    const H = 250;
    const PAD_L = 56;
    const PAD_R = 16;
    const PAD_T = 18;
    const PAD_B = 24;
    const plotW = W - PAD_L - PAD_R;
    const plotH = H - PAD_T - PAD_B;
    const n = series.length;

    let minC = 0;
    let maxC = 0;
    let maxAbsDelta = 1;
    series.forEach((pt) => {
      minC = Math.min(minC, pt.cumul);
      maxC = Math.max(maxC, pt.cumul);
      maxAbsDelta = Math.max(maxAbsDelta, Math.abs(pt.delta));
    });
    const span = Math.max(10, maxC - minC);
    const yMin = minC - span * 0.14;
    const yMax = maxC + span * 0.14;
    const xOf = (i) => PAD_L + ((i + 1) / n) * plotW;
    const yOf = (v) => PAD_T + ((yMax - v) / Math.max(1e-6, yMax - yMin)) * plotH;
    const y0 = yOf(0);
    const maxBarPx = Math.max(16, Math.min(34, plotH * 0.24));
    const barW = Math.max(3, Math.min(11, plotW / Math.max(10, n * 1.65)));

    const activeIdx = state.homeActivePoint != null && state.homeActivePoint >= 0 && state.homeActivePoint < n
      ? state.homeActivePoint
      : n - 1;

    const polyPoints = [`${PAD_L.toFixed(1)},${y0.toFixed(1)}`];
    const barsHtml = [];
    const dotsHtml = [];
    const hitsHtml = [];

    series.forEach((pt, i) => {
      const px = xOf(i);
      const py = yOf(pt.cumul);
      polyPoints.push(`${px.toFixed(1)},${py.toFixed(1)}`);

      const barH = pt.delta === 0 ? 2 : Math.max(3, (Math.abs(pt.delta) / maxAbsDelta) * maxBarPx);
      const barY = pt.delta >= 0 ? y0 - barH : y0;
      const ptCol = pt.delta > 0 ? "var(--turf)" : (pt.delta < 0 ? "var(--terracotta)" : "var(--ochre)");
      barsHtml.push(
        `<rect class="chart-delta-bar" x="${(px - barW / 2).toFixed(1)}" y="${barY.toFixed(1)}" width="${barW.toFixed(1)}" height="${barH.toFixed(1)}" rx="1" fill="${ptCol}" fill-opacity="0.28" />`
      );

      const dotR = n > 45 ? 2.5 : 3.5;
      dotsHtml.push(
        `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="${dotR}" fill="${ptCol}" stroke="var(--surface)" stroke-width="1.2" />`
      );

      const leftEdge = i === 0 ? PAD_L : 0.5 * (xOf(i - 1) + px);
      const rightEdge = i === n - 1 ? W - PAD_R : 0.5 * (px + xOf(i + 1));
      hitsHtml.push(
        `<rect class="chart-hit" data-pt-idx="${i}" data-pt-x="${px.toFixed(1)}" data-pt-y="${py.toFixed(1)}" x="${leftEdge.toFixed(1)}" y="${PAD_T}" width="${Math.max(4, rightEdge - leftEdge).toFixed(1)}" height="${plotH}" fill="transparent" />`
      );
    });

    const lastPt = series[n - 1];
    const lastX = xOf(n - 1);
    const lineCol = lastPt.cumul >= 0 ? "var(--turf)" : "var(--terracotta)";
    const linePath = `M ${polyPoints.join(" L ")}`;
    const areaPath = `${linePath} L ${lastX.toFixed(1)},${y0.toFixed(1)} L ${PAD_L.toFixed(1)},${y0.toFixed(1)} Z`;

    const ax = xOf(activeIdx).toFixed(1);
    const ay = yOf(series[activeIdx].cumul).toFixed(1);
    const showZeroLbl = Math.abs(y0 - PAD_T) > 16 && Math.abs(H - PAD_B - y0) > 16;

    return `
      <div class="cockpit-chart-box">
        <div class="cockpit-chart-area">
          <svg class="cockpit-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Courbe interactive de P&amp;L papier cumulé et impacts par pari">
            <defs>
              <linearGradient id="cg-pos" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="var(--turf)" stop-opacity="0.28" />
                <stop offset="100%" stop-color="var(--turf)" stop-opacity="0.03" />
              </linearGradient>
              <linearGradient id="cg-neg" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="var(--terracotta)" stop-opacity="0.04" />
                <stop offset="100%" stop-color="var(--terracotta)" stop-opacity="0.28" />
              </linearGradient>
              <clipPath id="clip-above">
                <rect x="${PAD_L}" y="0" width="${plotW + 4}" height="${Math.max(0, y0).toFixed(1)}" />
              </clipPath>
              <clipPath id="clip-below">
                <rect x="${PAD_L}" y="${y0.toFixed(1)}" width="${plotW + 4}" height="${Math.max(0, H - y0).toFixed(1)}" />
              </clipPath>
            </defs>

            <line x1="${PAD_L}" y1="${PAD_T}" x2="${W - PAD_R}" y2="${PAD_T}" stroke="currentColor" stroke-opacity="0.08" stroke-width="1" />
            <line x1="${PAD_L}" y1="${H - PAD_B}" x2="${W - PAD_R}" y2="${H - PAD_B}" stroke="currentColor" stroke-opacity="0.08" stroke-width="1" />
            <line x1="${PAD_L}" y1="${y0.toFixed(1)}" x2="${W - PAD_R}" y2="${y0.toFixed(1)}" stroke="currentColor" stroke-opacity="0.34" stroke-dasharray="4 4" stroke-width="1.2" />

            <text x="6" y="${PAD_T + 8}" fill="currentColor" fill-opacity="0.65" font-size="11" font-family="JetBrains Mono, monospace">${fmtEur(yMax)}</text>
            ${showZeroLbl ? `<text x="6" y="${(y0 + 4).toFixed(1)}" fill="currentColor" fill-opacity="0.72" font-size="11" font-family="JetBrains Mono, monospace">0 €</text>` : ""}
            <text x="6" y="${H - PAD_B}" fill="currentColor" fill-opacity="0.65" font-size="11" font-family="JetBrains Mono, monospace">${fmtEur(yMin)}</text>

            <text x="${PAD_L}" y="${H - 6}" fill="currentColor" fill-opacity="0.55" font-size="10.5" font-family="JetBrains Mono, monospace">Départ 0 €</text>
            <text x="${W - PAD_R}" y="${H - 6}" text-anchor="end" fill="currentColor" fill-opacity="0.65" font-size="10.5" font-family="JetBrains Mono, monospace">${n} pari${n > 1 ? "s" : ""} · ${esc(lastPt.dateTxt)}</text>

            <path d="${areaPath}" fill="url(#cg-pos)" clip-path="url(#clip-above)" />
            <path d="${areaPath}" fill="url(#cg-neg)" clip-path="url(#clip-below)" />

            ${barsHtml.join("")}
            <path d="${linePath}" fill="none" stroke="${lineCol}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />
            ${dotsHtml.join("")}

            <line id="cockpit-crosshair" x1="${ax}" y1="${PAD_T}" x2="${ax}" y2="${H - PAD_B}" stroke="var(--ink)" stroke-opacity="0.38" stroke-dasharray="3 3" stroke-width="1.2" />
            <circle id="cockpit-active-ring" cx="${ax}" cy="${ay}" r="6.2" fill="var(--surface)" stroke="${lineCol}" stroke-width="2.4" />
            ${hitsHtml.join("")}
          </svg>
        </div>
        <div class="cockpit-inspector" id="cockpit-inspector">${renderCockpitInspectorHtml(series[activeIdx], n)}</div>
      </div>`;
  }

  function renderMomentumRibbon(series, activeIdx) {
    if (!series.length) return "";
    const debut = Math.max(0, series.length - 20);
    const slice = series.slice(debut);
    const chips = slice.map((it) => {
      const st = it.pari.statut;
      const cls = st === "gagne" ? "is-win" : (st === "perdu" ? "is-loss" : "is-void");
      const lettre = st === "gagne" ? "G" : (st === "perdu" ? "P" : "R");
      const active = it.idx === activeIdx ? " is-active" : "";
      const tip = `#${it.idx + 1} · ${titrePari(it.pari)} · ${libellePari(it.pari)} · ${fmtEur(it.delta)} (cumul ${fmtEur(it.cumul)})`;
      return `<button type="button" class="momentum-chip ${cls}${active}" data-ribbon-idx="${it.idx}" title="${esc(tip)}">${lettre}</button>`;
    }).join("");
    return `
      <div class="momentum-bar">
        <span class="small muted mono" style="white-space:nowrap">${slice.length} derniers :</span>
        <div class="momentum-strip">${chips}</div>
      </div>`;
  }

  function renderSettledFeed(allSeries) {
    const nbAll = allSeries.length;
    const nbG = allSeries.filter((x) => x.pari.statut === "gagne").length;
    const nbP = allSeries.filter((x) => x.pari.statut === "perdu").length;

    const filtered = allSeries.filter((x) => {
      if (state.homeFeedFilter === "gagne") return x.pari.statut === "gagne";
      if (state.homeFeedFilter === "perdu") return x.pari.statut === "perdu";
      return true;
    });
    const rev = [...filtered].reverse();
    const visible = rev.slice(0, state.homeFeedLimit);
    const maxAbsDelta = Math.max(5, ...allSeries.map((pt) => Math.abs(pt.delta)));

    const rowsHtml = visible.length
      ? visible.map((it) => {
          const p = it.pari;
          const st = p.statut;
          const badgeCls = st === "gagne" ? "is-win" : (st === "perdu" ? "is-loss" : "is-void");
          const dirIcon = it.delta > 0 ? "▲" : (it.delta < 0 ? "▼" : "●");
          const barPct = Math.min(100, Math.max(8, Math.round((Math.abs(it.delta) / maxAbsDelta) * 100)));
          const cumCls = it.cumul > 0 ? "pos" : (it.cumul < 0 ? "neg" : "muted");
          return `
            <div class="settled-row">
              <div class="settled-delta-col">
                <span class="settled-badge ${badgeCls} mono">${dirIcon} ${fmtEur(it.delta)}</span>
                <div class="delta-meter"><div class="delta-fill ${badgeCls}" style="width:${barPct}%"></div></div>
              </div>
              <div class="settled-main">
                <div class="settled-title">
                  <strong>${esc(titrePari(p))}</strong>
                  <span class="soft">· ${esc(libellePari(p))}</span>
                  ${correctionHtml(p)}
                </div>
                ${p.resultat && p.resultat.score
                  ? `<div class="small">Résultat <strong>${esc(p.resultat.score)}</strong>${p.resultat.detail && !(p.jambes || []).length ? ` · ${esc(p.resultat.detail)}` : ""} · ${lienSource(p.resultat)}</div>`
                  : ""}
                <div class="settled-meta small muted">
                  <a href="#/strategie/${esc(p.strategie)}" class="settled-strat-link">${esc(it.stratNom)}</a>
                  ${v2BadgeHtml(p.strategie)}
                  <span>· ${esc(p.bookmaker || "—")}</span>
                  <span class="mono">· @${fmtCote(p.cote)} (${fmtEur(p.mise, false)})</span>
                  <span class="mono">· ${esc(it.dateTxt)}</span>
                </div>
              </div>
              <div class="settled-cumul">
                <div class="mini-stat-label">Cumul</div>
                <div class="mono ${cumCls}"><strong>${fmtEur(it.cumul)}</strong></div>
              </div>
            </div>`;
        }).join("")
      : `<div class="empty-state small soft">Aucun pari réglé pour ce filtre pour l'instant.</div>`;

    return `
      <section class="settled-feed paper-box">
        <div class="settled-head">
          <div>
            <div class="section-kicker">Chronologie officielle</div>
            <h2 style="margin:2px 0 0;font-family:var(--font-serif);font-size:19px">Derniers paris réglés · Impact sur le bilan</h2>
          </div>
          <div class="settled-tools">
            <div class="cockpit-controls h-rail">
              <button type="button" class="pill-btn ${state.homeFeedFilter === "all" ? "active" : ""}" data-home-feed="all">Tous (${nbAll})</button>
              <button type="button" class="pill-btn ${state.homeFeedFilter === "gagne" ? "active" : ""}" data-home-feed="gagne">Gagnés (${nbG})</button>
              <button type="button" class="pill-btn ${state.homeFeedFilter === "perdu" ? "active" : ""}" data-home-feed="perdu">Perdus (${nbP})</button>
            </div>
            <a class="small" style="font-weight:700;color:var(--terracotta)" href="#/journal">Journal →</a>
          </div>
        </div>
        <div class="settled-list">${rowsHtml}</div>
        ${rev.length > visible.length
          ? `<div style="margin-top:12px;text-align:center"><button type="button" id="home-feed-more" class="btn-outline" style="width:100%">Afficher +10 précédents (${rev.length - visible.length} restants)</button></div>`
          : ""}
      </section>`;
  }

  function renderDuelV1V2Block() {
    const duels = (DATA.bilan && DATA.bilan.comparatif_v1_v2) || [];
    if (!duels.length) return "";
    const glAct = (DATA.bilan && DATA.bilan.global_actives) || (DATA.bilan && DATA.bilan.global) || {};
    const glV2 = (DATA.bilan && DATA.bilan.global_v2) || {};

    const rowsHtml = duels.map((d) => {
      const f1 = FICHES[d.base_id] || {};
      const c1 = d.v1_gain > 0 ? "pos" : (d.v1_gain < 0 ? "neg" : "muted");
      const c2 = d.v2_gain > 0 ? "pos" : (d.v2_gain < 0 ? "neg" : "muted");
      const hasBoth = d.v1_decides > 0 && d.v2_decides > 0;
      const diffRoi = hasBoth ? (Number(d.v2_roi || 0) - Number(d.v1_roi || 0)) : null;
      const diffCls = diffRoi != null ? (diffRoi > 0 ? "pos" : (diffRoi < 0 ? "neg" : "muted")) : "muted";
      const modeTag = d.v1_active === false
        ? `<span class="tag tag-archive">V1 coupée → V2</span>`
        : `<span class="tag tag-turf">Duel actif</span>`;
      return `
        <tr>
          <td>
            <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
              <strong style="font-weight:700">${esc(f1.titre_court || d.nom_v1)}</strong>
              ${modeTag}
            </div>
            <div class="small muted">
              <a href="#/strategie/${esc(d.base_id)}" style="text-decoration:underline">${d.v1_active === false ? "Archive V1" : "Fiche V1"}</a> ·
              <a href="#/strategie/${esc(d.v2_id)}" style="text-decoration:underline;color:var(--v2);font-weight:600">Fiche V2</a>
            </div>
          </td>
          <td class="num">${d.v1_decides}</td>
          <td class="num ${c1}">${fmtEur(d.v1_gain)}</td>
          <td class="num ${c1}">
            <div>${d.v1_decides > 0 ? fmtPct(d.v1_roi) : "—"}</div>
            ${d.v1_roi_fixe != null ? `<div class="small muted">fixe ${fmtPct(d.v1_roi_fixe)}</div>` : ""}
          </td>
          <td class="num">${d.v2_decides}</td>
          <td class="num ${c2}">${fmtEur(d.v2_gain)}</td>
          <td class="num ${c2}">
            <div>${d.v2_decides > 0 ? fmtPct(d.v2_roi) : "—"}</div>
            ${d.v2_roi_fixe != null ? `<div class="small muted">fixe ${fmtPct(d.v2_roi_fixe)}</div>` : ""}
          </td>
          <td class="num ${diffCls}">
            ${diffRoi != null ? `<strong>${fmtPct(diffRoi)}</strong>` : `<span class="tag tag-ochre">En collecte</span>`}
          </td>
        </tr>`;
    }).join("");

    return `
      <section class="paper-box duel-box" id="comparatif-v1-v2">
        <div class="duel-head">
          <div>
            <div class="section-kicker">Évolution des versions · Historique conservé</div>
            <h3 style="margin:2px 0 0;font-family:var(--font-serif);font-size:19px">Comparatif V1 de base vs Challengers V2</h3>
            <p class="small soft" style="margin:4px 0 0">Les V1 déficitaires ont été coupées (archivées sans perdre leurs stats) au profit de leur V2. Seule <strong>Props US V1</strong> (+9,4 % ROI) continue en duel actif face à sa V2.</p>
          </div>
          <div class="duel-summary-pills">
            <span class="tag">Actives : <strong class="${(glAct.gain_net || 0) >= 0 ? "pos" : "neg"}">${fmtEur(glAct.gain_net || 0)}</strong> (${glAct.mises_totales > 0 ? fmtPct(glAct.roi || 0) : "—"})</span>
            <span class="tag tag-v2">V2 : <strong class="${(glV2.gain_net || 0) >= 0 ? "pos" : "neg"}">${fmtEur(glV2.gain_net || 0)}</strong> (${glV2.mises_totales > 0 ? fmtPct(glV2.roi || 0) : "—"})</span>
          </div>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>Évolution V1 → V2</th>
                <th class="num">V1 N</th><th class="num">V1 P&amp;L</th><th class="num">V1 ROI</th>
                <th class="num">V2 N</th><th class="num">V2 P&amp;L</th><th class="num">V2 ROI</th>
                <th class="num">Écart V2−V1</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      </section>`;
  }

  function renderStratCard(s) {
    const f = FICHES[s.id] || {};
    const nbOpps = oppsCountFor(s.id);
    const gainCls = s.gain_net > 0 ? "pos" : (s.gain_net < 0 ? "neg" : "muted");
    const limClass = (f.risque_limitation_niveau || 2) === 1 ? "tag-turf" : ((f.risque_limitation_niveau || 2) === 2 ? "tag-plan" : "tag-ochre");
    const spark = renderMiniSparkline(s.courbe, s.gain_net);
    const extraCls = `${isV2Id(s.id) ? " is-v2" : ""}${s.active === false ? " is-archived" : ""}`;
    return `
      <a class="strat-card${extraCls}" href="#/strategie/${esc(s.id)}">
        <div>
          <div class="strat-card-top">
            <h4>${esc(s.nom)}</h4>
            <div style="display:flex;gap:4px;align-items:center;flex-shrink:0">
              ${v2BadgeHtml(s.id)}
              ${s.active === false
                ? `<span class="tag tag-archive">Coupée</span>`
                : (nbOpps > 0 ? `<span class="tag tag-turf">${nbOpps} en direct</span>` : `<span class="tag">0 en direct</span>`)}
            </div>
          </div>
          <p class="strat-tagline">${esc(s.active === false && s.motif_arret ? s.motif_arret : (f.tagline || s.description))}</p>
        </div>
        <div class="strat-card-meta">
          <span class="tag ${limClass}">Lim. : ${esc(f.risque_limitation_label || s.limitation_anj)}</span>
          ${tagStatutHtml(s.statut)}
        </div>
        <div class="strat-card-stats">
          <div><div class="mini-stat-label">Réglés / 30</div><div class="mini-stat-val">${s.nb_decides} <span class="muted small">(${s.nb_en_cours})</span></div></div>
          <div><div class="mini-stat-label">P&amp;L papier</div><div class="mini-stat-val ${gainCls}">${fmtEur(s.gain_net)}</div></div>
          <div><div class="mini-stat-label">ROI réel</div><div class="mini-stat-val ${gainCls}">${s.mises_totales > 0 ? fmtPct(s.roi) : "—"}</div></div>
        </div>
        <div class="strat-card-foot">
          <span class="small muted">Bankroll : <strong class="mono">${fmtEur(s.bankroll_actuelle, false)}</strong></span>
          ${spark || `<span class="strat-open-link">Ouvrir la fiche ›</span>`}
        </div>
      </a>`;
  }

  function renderHomeStrategiesTab() {
    const actives = activeStrats();
    const archives = archivedStrats();
    const nbV2 = actives.filter((s) => isV2Id(s.id)).length;
    const isCohortFilter = state.homeStratGroup === "v2";
    const groupsToShow = (state.homeStratGroup === "all" || isCohortFilter)
      ? GROUP_ORDER
      : GROUP_ORDER.filter((g) => g.id === state.homeStratGroup);

    const groupFilterBar = `
      <div class="h-rail" style="margin-bottom:12px">
        <button type="button" class="pill-btn ${state.homeStratGroup === "all" ? "active" : ""}" data-home-strat-grp="all">Actives (${actives.length})</button>
        ${nbV2 > 0 ? `<button type="button" class="pill-btn ${state.homeStratGroup === "v2" ? "active" : ""}" data-home-strat-grp="v2">Versions V2+ (${nbV2})</button>` : ""}
        ${GROUP_ORDER.map((g) => `<button type="button" class="pill-btn ${state.homeStratGroup === g.id ? "active" : ""}" data-home-strat-grp="${esc(g.id)}">${esc(g.short)}</button>`).join("")}
      </div>`;

    const shelvesHtml = groupsToShow.map((grp) => {
      const grpStrats = actives.filter((s) => {
        const f = FICHES[s.id] || {};
        if ((f.groupe || "modeles") !== grp.id) return false;
        if (state.homeStratGroup === "v2") return isV2Id(s.id);
        return true;
      });
      if (!grpStrats.length) return "";
      const cards = grpStrats.map(renderStratCard).join("");

      return `
        <div class="shelf-block">
          <div class="shelf-title">
            <h3>${esc(grp.titre)}</h3>
            <span class="small muted">${esc(grp.desc)}</span>
          </div>
          <div class="strat-grid">${cards}</div>
        </div>`;
    }).join("");

    const makeScoreRow = (s) => {
      const gainCls = s.gain_net > 0 ? "pos" : (s.gain_net < 0 ? "neg" : "muted");
      const rfCls = s.roi_fixe != null ? (s.roi_fixe > 0 ? "pos" : (s.roi_fixe < 0 ? "neg" : "muted")) : "muted";
      let clvOrSlip = "—";
      if (isTurfStrat(s.id)) {
        clvOrSlip = s.glissement_pmu != null ? `Gliss. ${fmtPct(s.glissement_pmu)} (${s.nb_glissement || 0})` : "—";
      } else if (s.clv_moyenne != null) {
        clvOrSlip = `${fmtPct(s.clv_moyenne)} (${s.nb_clv || 0})`;
      }
      return `
        <tr${s.active === false ? ` style="opacity:0.72"` : ""}>
          <td>
            <a href="#/strategie/${esc(s.id)}" style="font-weight:700;text-decoration:underline">${esc(s.nom)}</a>
            ${v2BadgeHtml(s.id)}
          </td>
          <td>${esc(s.limitation_anj)}</td>
          <td class="num">${s.nb_decides} <span class="muted">(${s.nb_en_cours})</span></td>
          <td class="num">${fmtEur(s.mises_totales, false)}</td>
          <td class="num ${gainCls}">${fmtEur(s.gain_net)}</td>
          <td class="num ${gainCls}">${s.mises_totales > 0 ? fmtPct(s.roi) : "—"}</td>
          <td class="num ${rfCls}">${s.roi_fixe != null ? fmtPct(s.roi_fixe) : "—"}</td>
          <td class="num">${s.nb_paris > 0 ? fmtPct(s.ev_moyenne) : "—"}</td>
          <td class="num">${s.gagnes_reels} / ${Number(s.gagnes_attendus || 0).toFixed(1)}</td>
          <td class="num">${s.nb_decides > 0 ? `${s.z_score.toFixed(2)} (${s.p_value.toFixed(2)})` : "—"}</td>
          <td class="num">${clvOrSlip}</td>
          <td>${tagStatutHtml(s.statut)}</td>
        </tr>`;
    };
    const scoreboardRows = actives.concat(archives).map(makeScoreRow).join("");

    const archivesBlock = archives.length ? `
      <details class="paper-box" id="archives-strategies" style="margin-top:12px">
        <summary style="cursor:pointer;font-weight:700">Anciennes versions coupées &amp; archivées (${archives.length}) — historique conservé</summary>
        <p class="small soft" style="margin:8px 0 12px">Ces stratégies ne posent plus aucun nouveau pari. Leurs tickets déjà ouverts se règlent automatiquement et leurs statistiques historiques restent consultables.</p>
        <div class="strat-grid">${archives.map(renderStratCard).join("")}</div>
      </details>` : "";

    return `
      ${renderDuelV1V2Block()}
      ${groupFilterBar}
      ${shelvesHtml}
      ${archivesBlock}
      <details class="paper-box" style="margin-top:12px">
        <summary style="cursor:pointer;font-weight:700">Tableau statistique complet (${actives.length} actives${archives.length ? ` + ${archives.length} archivées` : ""} · ROI fixe 10 €, Z-score, CLV / Glissement PMU)</summary>
        <div class="table-scroll" style="margin-top:12px">
          <table class="data-table">
            <thead>
              <tr>
                <th>Stratégie</th><th>Limitation</th><th class="num">Décidés</th><th class="num">Mises</th>
                <th class="num">P&amp;L</th><th class="num">ROI</th><th class="num">ROI fixe</th><th class="num">EV moy.</th>
                <th class="num">Gagnés / Att.</th><th class="num">Z (p)</th><th class="num">CLV / Gliss.</th><th>Statut</th>
              </tr>
            </thead>
            <tbody>${scoreboardRows}</tbody>
          </table>
        </div>
      </details>`;
  }

  function renderHomeRadarTab() {
    const topOpps = [...OPPS].sort((a, b) => Number(b.ev || 0) - Number(a.ev || 0)).slice(0, 6);
    if (!topOpps.length) {
      return `
        <div class="empty-state small soft">
          Aucune opportunité détectée lors du dernier scan. Consultez <a href="#/sante" style="text-decoration:underline;font-weight:600">l'état des collecteurs</a>.
        </div>`;
    }
    return `
      <div class="opps-list">${topOpps.map((o) => renderOppCard(o, true)).join("")}</div>
      <div style="margin-top:14px">
        <a class="btn-outline" style="width:100%" href="#/opportunites">Tout explorer dans le Radar (${OPPS.length}) →</a>
      </div>`;
  }

  // ---------- Vue 1 : Cockpit Bilan en direct & Vue d'ensemble ----------
  function renderHome() {
    const glAll = (DATA.bilan && DATA.bilan.global) || {};
    const glAct = (DATA.bilan && DATA.bilan.global_actives) || glAll;
    const glArch = (DATA.bilan && DATA.bilan.global_archives) || { nb_paris: 0, nb_regles: 0, nb_en_cours: 0, mises_totales: 0, gain_net: 0, roi: 0 };
    const glV2 = (DATA.bilan && DATA.bilan.global_v2) || { nb_paris: 0, nb_regles: 0, nb_en_cours: 0, mises_totales: 0, gain_net: 0, roi: 0 };
    const actives = activeStrats();
    const archives = archivedStrats();
    const nbV2 = actives.filter((s) => isV2Id(s.id)).length;
    const nbOk = countSourcesOk();
    const allSeries = getSettledSeries("");
    const activeChartFilter = state.homeChartMode === "compare" ? "actives" : state.homeChartMode;
    const chartSeries = activeChartFilter ? getSettledSeries(activeChartFilter) : allSeries;
    currentCockpitSeries = state.homeChartMode === "compare" ? [] : chartSeries;

    const activeIdx = chartSeries.length
      ? (state.homeActivePoint != null && state.homeActivePoint >= 0 && state.homeActivePoint < chartSeries.length
        ? state.homeActivePoint
        : chartSeries.length - 1)
      : 0;

    const cohortModes = new Set(["actives", "archives", "v1", "v2", "global", "compare"]);
    const stratObj = !cohortModes.has(state.homeChartMode) ? STRAT_MAP[state.homeChartMode] : null;
    const glScope = state.homeChartMode === "v2"
      ? glV2
      : (state.homeChartMode === "global"
        ? glAll
        : (state.homeChartMode === "archives" ? glArch : glAct));
    const displayedGain = stratObj ? Number(stratObj.gain_net || 0) : Number(glScope.gain_net || 0);
    const displayedMises = stratObj ? Number(stratObj.mises_totales || 0) : Number(glScope.mises_totales || 0);
    const displayedRoi = stratObj ? Number(stratObj.roi || 0) : Number(glScope.roi || 0);
    const displayedDec = stratObj ? Number(stratObj.nb_decides || 0) : chartSeries.length;
    const displayedWins = chartSeries.filter((x) => x.pari.statut === "gagne").length;
    const pnlCls = displayedGain > 0 ? "pos" : (displayedGain < 0 ? "neg" : "muted");

    const scopeLabel = stratObj
      ? stratObj.nom
      : (state.homeChartMode === "v2"
        ? `Versions V2+ (${nbV2} stratégies)`
        : (state.homeChartMode === "global"
          ? `Historique complet (${actives.length} actives + ${archives.length} archivées)`
          : (state.homeChartMode === "archives"
            ? `Archives V1 coupées (${archives.length})`
            : `Portefeuille actif (${actives.length} stratégies)`)));

    const lastMove = allSeries.length ? allSeries[allSeries.length - 1] : null;
    const lastMoveHtml = lastMove
      ? `<span class="cockpit-last-move mono ${lastMove.delta >= 0 ? "pos" : "neg"}">Dernier : ${lastMove.delta >= 0 ? "▲" : "▼"} ${fmtEur(lastMove.delta)} · ${esc((libellePari(lastMove.pari) || titrePari(lastMove.pari)).slice(0, 40))}</span>`
      : `<span class="cockpit-last-move muted mono">En attente du 1er règlement</span>`;

    const activesAvecVerdicts = actives.filter((s) => (s.nb_decides || 0) > 0);
    const bestStrat = activesAvecVerdicts.length
      ? [...activesAvecVerdicts].sort((a, b) => Number(b.gain_net || 0) - Number(a.gain_net || 0))[0]
      : null;

    const modeButtons = [
      `<button type="button" class="pill-btn ${state.homeChartMode === "actives" ? "active" : ""}" data-home-chart="actives">Actives (${actives.length} · ${fmtEur(glAct.gain_net || 0)})</button>`,
      ...(nbV2 > 0 ? [
        `<button type="button" class="pill-btn ${state.homeChartMode === "v2" ? "active" : ""}" data-home-chart="v2">V2+ (${fmtEur(glV2.gain_net || 0)})</button>`,
      ] : []),
      ...(archives.length > 0 ? [
        `<button type="button" class="pill-btn ${state.homeChartMode === "global" ? "active" : ""}" data-home-chart="global">Tout + Archives (${fmtEur(glAll.gain_net || 0)})</button>`,
      ] : []),
      ...activesAvecVerdicts.map((s) => {
        const fiche = FICHES[s.id] || {};
        const nomCourt = fiche.titre_court || s.nom;
        return `<button type="button" class="pill-btn ${state.homeChartMode === s.id ? "active" : ""}" data-home-chart="${esc(s.id)}">${esc(nomCourt)} (${fmtEur(s.gain_net)})</button>`;
      }),
      `<button type="button" class="pill-btn ${state.homeChartMode === "compare" ? "active" : ""}" data-home-chart="compare">Comparer (${actives.length})</button>`,
    ].join("");

    const ribbonSeries = state.homeChartMode === "compare" ? getSettledSeries("actives") : chartSeries;
    const ribbonActiveIdx = state.homeChartMode === "compare" ? Math.max(0, ribbonSeries.length - 1) : activeIdx;

    let homeTabHtml = "";
    if (state.homeTab === "strategies") {
      homeTabHtml = renderHomeStrategiesTab();
    } else if (state.homeTab === "radar") {
      homeTabHtml = renderHomeRadarTab();
    } else {
      homeTabHtml = renderSettledFeed(allSeries);
    }

    const kpiScopeTag = state.homeChartMode === "v2"
      ? "V2+"
      : (state.homeChartMode === "global" ? "Tout" : (state.homeChartMode === "archives" ? "Archives" : "Actives"));

    return `
      <section class="bilan-cockpit">
        <div class="cockpit-head">
          <div>
            <div class="section-kicker">Tableau de bord en direct · P&amp;L papier · ${esc(scopeLabel)}</div>
            <div class="cockpit-pnl-row">
              <div class="cockpit-pnl-big ${pnlCls}">${fmtEur(displayedGain)}</div>
              <span class="tag ${displayedGain >= 0 ? "tag-turf" : "tag-terra"}">ROI ${displayedMises > 0 ? fmtPct(displayedRoi) : "—"}</span>
              <span class="tag">${displayedWins} G / ${displayedDec} réglés</span>
            </div>
          </div>
          <div class="cockpit-meta-right">
            ${lastMoveHtml}
            ${sante.dernier_cycle ? `<span class="small muted mono">MàJ ${esc(fmtDateParis(sante.dernier_cycle))} (${esc(fmtAgeRelatif(sante.dernier_cycle) || "en direct")})</span>` : ""}
          </div>
        </div>

        ${renderMomentumRibbon(ribbonSeries, ribbonActiveIdx)}
        <div class="cockpit-controls h-rail">${modeButtons}</div>
        ${renderCockpitChart(chartSeries, state.homeChartMode)}

        <div class="cockpit-kpis">
          <div class="kpi-cell">
            <div class="kpi-cell-label">Paris réglés (${kpiScopeTag})</div>
            <div class="kpi-cell-value">${glScope.nb_regles || 0} <span class="muted small">/ ${glScope.nb_paris || 0}</span></div>
            <div class="kpi-cell-sub">${glScope.nb_en_cours || 0} en cours${archives.length > 0 && state.homeChartMode === "actives" ? ` · ${archives.length} V1 archivées` : ""}</div>
          </div>
          <div class="kpi-cell">
            <div class="kpi-cell-label">Mises &amp; ROI</div>
            <div class="kpi-cell-value">${fmtEur(glScope.mises_totales || 0, false)}</div>
            <div class="kpi-cell-sub">ROI : <strong class="${(glScope.roi || 0) >= 0 ? "pos" : "neg"}">${(glScope.mises_totales || 0) > 0 ? fmtPct(glScope.roi || 0) : "—"}</strong></div>
          </div>
          <div class="kpi-cell">
            <div class="kpi-cell-label">Top stratégie active</div>
            <div class="kpi-cell-value" style="font-size:18px">${bestStrat ? `<a href="#/strategie/${esc(bestStrat.id)}" style="text-decoration:underline">${esc((FICHES[bestStrat.id] && FICHES[bestStrat.id].titre_court) || bestStrat.nom)}</a>` : "—"}</div>
            <div class="kpi-cell-sub">${bestStrat ? `<strong class="${bestStrat.gain_net >= 0 ? "pos" : "neg"}">${fmtEur(bestStrat.gain_net)}</strong> · ${bestStrat.nb_decides} réglés` : "Aucun verdict"}</div>
          </div>
          <div class="kpi-cell">
            <div class="kpi-cell-label">Direct &amp; Sources</div>
            <div class="kpi-cell-value"><a href="#/opportunites" style="text-decoration:underline">${OPPS.length}</a> <span class="muted small">signaux</span></div>
            <div class="kpi-cell-sub"><a href="#/sante" style="text-decoration:underline">${nbOk} / ${srcs.length} sources OK</a></div>
          </div>
        </div>
      </section>

      <div class="seg-tabs" role="tablist" aria-label="Vues principales du bilan">
        <button type="button" class="seg-tab ${state.homeTab === "regles" ? "active" : ""}" data-home-tab="regles">
          <span>Derniers réglés</span><span class="seg-count">${allSeries.length}</span>
        </button>
        <button type="button" class="seg-tab ${state.homeTab === "strategies" ? "active" : ""}" data-home-tab="strategies">
          <span>Stratégies actives</span><span class="seg-count">${actives.length}</span>
        </button>
        <button type="button" class="seg-tab ${state.homeTab === "radar" ? "active" : ""}" data-home-tab="radar">
          <span>En direct</span><span class="seg-count">${OPPS.length}</span>
        </button>
      </div>

      ${homeTabHtml}

      <details class="paper-box" style="margin-top:16px">
        <summary style="cursor:pointer;font-weight:700">Mode d'emploi COTES·LAB en 30 secondes (zéro argent réel)</summary>
        <div style="margin-top:10px">
          <p class="soft" style="margin-top:0">
            Ce laboratoire fait tourner <strong>${actives.length} stratégies actives</strong> compatibles ANJ
            (${archives.length} anciennes versions V1 coupées et archivées sans perte d'historique) :
            grilles FDJ &amp; Winamax V2, turf PMU Betfair V2 (Gagnant + Placé), Dixon-Coles &amp; Markov,
            Props US (duel V1 vs V2), Early Payout +2, Live aux pauses V2, Steam tardif et Combo/Outrights.
          </p>
          <ol class="lead-steps">
            <li><strong>Cycle automatique 5 min :</strong> les collecteurs scannent les cotes et grilles, détectent les meilleurs prix FR face à Pinnacle / Betfair / US et posent des paris papier uniquement sur les stratégies actives.</li>
            <li><strong>Sélection naturelle par versions (V1 → V2 → …) :</strong> les versions déficitaires sont coupées et archivées ; seules les versions performantes ou en test A/B restent actives.</li>
            <li><strong>Validation objective :</strong> dès qu'une stratégie atteint <strong>30 paris réglés</strong> avec Z-score positif (et ROI fixe 10 € cohérent), on mesure si l'avantage est statistiquement réel.</li>
          </ol>
        </div>
      </details>`;
  }

  // ---------- Vue 2 : Page dédiée par stratégie ----------
  function renderStrategie(stratId) {
    const actives = activeStrats();
    const s = STRAT_MAP[stratId] || actives[0] || STRATS[0];
    const sid = s ? s.id : "mutualise_fdj_v2";
    state.lastStratId = sid;
    if (mobileStratLinkEl) {
      mobileStratLinkEl.setAttribute("href", `#/strategie/${encodeURIComponent(sid)}`);
    }

    const fiche = FICHES[sid] || {};
    const stratOpps = OPPS.filter((o) => o.strategie === sid);
    const stratParis = PARIS.filter((p) => p.strategie === sid);

    const pillsList = (s && s.active === false) ? actives.concat([s]) : actives;
    const pillsHtml = pillsList.map((st) => {
      const f = FICHES[st.id] || {};
      const cnt = oppsCountFor(st.id);
      const dotCls = st.gain_net > 0 ? "pos" : (st.gain_net < 0 ? "neg" : "");
      return `<a class="strat-pill ${st.id === sid ? "active" : ""}" href="#/strategie/${esc(st.id)}">
        <span class="pnl-dot ${dotCls}" aria-hidden="true"></span>
        <span>${esc(f.titre_court || st.nom)}</span>
        ${st.active === false ? `<span class="small muted">(archive)</span>` : (cnt > 0 ? `<span class="mono" style="opacity:0.8">(${cnt})</span>` : "")}
      </a>`;
    }).join("");

    const pctN30 = Math.min(100, Math.round(((s ? s.nb_decides : 0) / 30) * 100));
    const gainCls = s && s.gain_net > 0 ? "pos" : (s && s.gain_net < 0 ? "neg" : "muted");

    const stepsHtml = (fiche.comment_ca_marche || []).map((st) => `<li>${esc(st)}</li>`).join("");
    const ex = fiche.exemple_concret || {};
    const exLines = (ex.lignes || []).map((l) => `<div style="margin-top:4px">• ${esc(l)}</div>`).join("");
    const metricsHtml = (fiche.lecture_metriques || []).map((m) => `
      <div class="book-row"><strong>${esc(m.terme)} :</strong> <span class="soft">${esc(m.sens)}</span></div>`).join("");

    const booksHtml = (fiche.ou_jouer_france || []).map((b) => `
      <div class="book-row">
        <div style="display:flex;justify-content:space-between;gap:8px;align-items:center">
          <strong>${esc(b.bookmaker)}</strong>
          <span class="tag ${String(b.statut).includes("Arrêté") ? "tag-terra" : "tag-turf"}">${esc(b.statut)}</span>
        </div>
        <div class="small soft" style="margin-top:3px">${esc(b.detail)}</div>
      </div>`).join("");

    const piegesHtml = (fiche.pieges || []).map((p) => `<li>${esc(p)}</li>`).join("");

    let archivedBannerHtml = "";
    if (s && s.active === false) {
      const remp = s.remplacee_par ? STRAT_MAP[s.remplacee_par] : null;
      archivedBannerHtml = `
        <div class="archived-banner">
          <div style="flex:1;min-width:220px">
            <div class="section-kicker">Version coupée &amp; archivée · Aucun nouveau pari posé</div>
            <div class="small" style="margin-top:3px">${esc(s.motif_arret || "Cette version a été remplacée par une version plus récente. Ses statistiques historiques restent conservées.")}</div>
          </div>
          ${remp ? `<a class="btn-outline" href="#/strategie/${esc(remp.id)}">Ouvrir la version active →</a>` : ""}
        </div>`;
    }

    let duelBannerHtml = "";
    const partner = partnerStrat(s);
    if (s && partner) {
      const pCls = partner.gain_net > 0 ? "pos" : (partner.gain_net < 0 ? "neg" : "muted");
      const curRole = stratVersionLabel(sid) || "V1";
      const partnerRole = stratVersionLabel(partner.id) || "V1";
      const kickerTxt = (s.active === false || partner.active === false)
        ? `Référence historique · ${curRole}${s.active === false ? " (archivée)" : ""} vs ${partnerRole}${partner.active === false ? " (archivée)" : ""}`
        : `Duel A/B actif · ${curRole} vs ${partnerRole}`;
      duelBannerHtml = `
        <div class="duel-banner">
          <div>
            <div class="section-kicker">${esc(kickerTxt)}</div>
            <div class="duel-banner-metrics small" style="margin-top:3px">
              <span><strong>${esc(partner.nom)}</strong> : ${partner.nb_decides} réglés</span>
              <span class="mono ${pCls}"><strong>${fmtEur(partner.gain_net)}</strong> (${partner.mises_totales > 0 ? fmtPct(partner.roi) : "—"})</span>
              ${partner.roi_fixe != null ? `<span class="muted mono">ROI fixe 10€ : ${fmtPct(partner.roi_fixe)}</span>` : ""}
            </div>
          </div>
          <a class="btn-outline" href="#/strategie/${esc(partner.id)}">Voir ${esc(partnerRole)} →</a>
        </div>`;
    }

    let turfSplitHtml = "";
    if (isTurfStrat(sid)) {
      const calcSous = (liste) => {
        const decides = liste.filter((p) => p.statut === "gagne" || p.statut === "perdu");
        const mises = decides.reduce((acc, p) => acc + Number(p.mise || 0), 0);
        const profit = decides.reduce((acc, p) => acc + Number(p.profit || 0), 0);
        const roi = mises > 0 ? profit / mises : 0;
        return { nb: liste.length, decides: decides.length, mises, profit, roi };
      };
      const isBf = (p) => p.sous_signal === "betfair_exchange" || p.betfair_cote != null;
      const bfSt = calcSous(stratParis.filter(isBf));
      const chSt = calcSous(stratParis.filter((p) => !isBf(p)));
      const totNb = Math.max(1, bfSt.nb + chSt.nb);
      const pctBf = Math.round((bfSt.nb / totNb) * 100);
      turfSplitHtml = `
        <div class="paper-box" style="margin-bottom:14px">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
            <strong>Répartition par sous-signal : Betfair Exchange vs Chute PMU</strong>
            <span class="small muted">${stratParis.length} tickets suivis au total</span>
          </div>
          <div class="ep-bar" style="margin-bottom:10px" title="Bleu = Betfair Exchange · Vert = Chute PMU">
            <div class="ep-win-seg" style="width:${pctBf}%"></div>
            <div class="ep-bonus-seg" style="width:${100 - pctBf}%"></div>
          </div>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px">
            <div class="book-row">
              <strong>Betfair Exchange</strong> <span class="small muted mono">(${bfSt.nb} · ${bfSt.decides} réglés)</span>
              <div class="small ${bfSt.profit > 0 ? "pos" : (bfSt.profit < 0 ? "neg" : "muted")}">P&amp;L ${fmtEur(bfSt.profit)} · ROI ${bfSt.mises > 0 ? fmtPct(bfSt.roi) : "—"}</div>
            </div>
            <div class="book-row">
              <strong>Chute PMU (R1–R5)</strong> <span class="small muted mono">(${chSt.nb} · ${chSt.decides} réglés)</span>
              <div class="small ${chSt.profit > 0 ? "pos" : (chSt.profit < 0 ? "neg" : "muted")}">P&amp;L ${fmtEur(chSt.profit)} · ROI ${chSt.mises > 0 ? fmtPct(chSt.roi) : "—"}</div>
            </div>
          </div>
        </div>`;
    }

    let liveSectionHtml = "";
    if (isFdjStrat(sid)) {
      liveSectionHtml = renderFdjTicketExplorer(sid);
    } else if (stratOpps.length) {
      liveSectionHtml = `<div class="opps-list">${stratOpps.map((o) => renderOppCard(o, false)).join("")}</div>`;
    } else {
      liveSectionHtml = `
        <div class="empty-state">
          <strong>Aucun coup détecté sur cette stratégie lors du dernier cycle.</strong>
          <p class="small soft" style="margin:6px 0 0"><strong>Déclencheur :</strong> ${esc(fiche.quand_ca_sonne || "")}</p>
        </div>`;
    }

    const histRows = stratParis.slice(0, 80).map((p) => {
      const prCls = p.profit > 0 ? "pos" : (p.profit < 0 ? "neg" : "muted");
      return `
        <tr>
          <td class="mono small muted">${fmtDateParis(p.detecte_le)}</td>
          <td><strong>${esc(titrePari(p))}</strong><div class="small muted">${fmtDateParis(p.debut)}</div></td>
          <td>${esc(libellePari(p))}${resultatHtml(p)}<div class="small soft">${esc(p.explication_simple || "")}</div></td>
          <td class="num">${fmtCote(p.cote)}</td>
          <td class="num">${fmtPct(p.ev)}</td>
          <td class="num">${fmtEur(p.mise, false)}</td>
          <td>${tagStatutHtml(p.statut)}</td>
          <td class="num ${prCls}">${p.profit != null ? fmtEur(p.profit) : "—"}</td>
        </tr>`;
    }).join("");

    let stratBodyHtml = "";
    if (state.stratTab === "historique") {
      stratBodyHtml = `
        <div class="desktop-table table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>Détecté</th><th>Match / Événement</th><th>Sélection &amp; Pourquoi</th>
                <th class="num">Cote</th><th class="num">EV</th><th class="num">Mise</th><th>Statut</th><th class="num">Profit</th>
              </tr>
            </thead>
            <tbody>
              ${histRows || `<tr><td colspan="8" class="muted">Aucun pari enregistré pour cette stratégie pour le moment.</td></tr>`}
            </tbody>
          </table>
        </div>
        <div class="mobile-cards">
          ${stratParis.length
            ? stratParis.slice(0, 50).map((p) => renderBetCardMobile(p, false)).join("")
            : `<div class="empty-state small soft">Aucun pari enregistré pour cette stratégie pour le moment.</div>`}
        </div>`;
    } else if (state.stratTab === "guide") {
      stratBodyHtml = `
        <div class="pedago-grid">
          <article class="pedago-card">
            <h3>Comment l'algo procède</h3>
            <ol class="steps-list">${stepsHtml}</ol>
            ${fiche.quand_ca_sonne ? `<div class="small soft" style="margin-top:10px"><strong>Déclencheur :</strong> ${esc(fiche.quand_ca_sonne)}</div>` : ""}
          </article>

          <article class="pedago-card">
            <h3>Exemple concret &amp; chiffres</h3>
            ${ex.titre ? `<div class="example-box">
              <strong>${esc(ex.titre)}</strong>
              ${exLines}
              <div style="margin-top:6px;font-weight:600">${esc(ex.conclusion || "")}</div>
            </div>` : ""}
            <div style="margin-top:10px">${metricsHtml}</div>
          </article>

          <article class="pedago-card">
            <h3>Où jouer en France (ANJ)</h3>
            ${booksHtml}
            ${piegesHtml ? `<h4 style="margin:12px 0 6px;font-size:13px;text-transform:uppercase;color:var(--terracotta)">Pièges à éviter</h4><ul class="steps-list">${piegesHtml}</ul>` : ""}
          </article>
        </div>`;
    } else {
      stratBodyHtml = `
        ${turfSplitHtml}
        <div class="paper-box" style="margin-bottom:14px">
          ${renderCurvesSvg(s ? [s] : [])}
        </div>
        <div class="section-header" style="margin-top:14px">
          <h2>Coups détectés en direct (${stratOpps.length})</h2>
          <span class="section-kicker">Dernier scan</span>
        </div>
        ${liveSectionHtml}`;
    }

    const roiSubHtml = s && s.roi_fixe != null
      ? `<div class="kpi-cell-sub">Fixe 10€ : <strong class="${s.roi_fixe >= 0 ? "pos" : "neg"}">${fmtPct(s.roi_fixe)}</strong></div>`
      : "";
    let zSubTxt = `G/Att ${s ? `${s.gagnes_reels}/${Number(s.gagnes_attendus || 0).toFixed(1)}` : "0/0"}`;
    if (s && s.nb_decides > 0) {
      zSubTxt = `p=${s.p_value.toFixed(3)}`;
      if (isTurfStrat(sid) && s.glissement_pmu != null) {
        zSubTxt += ` · Gliss. ${fmtPct(s.glissement_pmu)}`;
      } else if (!isTurfStrat(sid) && s.clv_moyenne != null) {
        zSubTxt += ` · CLV ${fmtPct(s.clv_moyenne)}`;
      }
    }

    return `
      <div class="strat-switcher">${pillsHtml}</div>

      ${archivedBannerHtml}

      <section class="hero-strat">
        <div class="hero-strat-head">
          <div style="flex:1;min-width:240px">
            <div class="section-kicker">${esc(fiche.groupe_label || s.categorie)} · Lim. : ${esc(fiche.risque_limitation_label || s.limitation_anj)} ${v2BadgeHtml(sid)}</div>
            <h2>${esc(fiche.nom || s.nom)}</h2>
            <p style="margin:0;color:var(--ink-soft);font-size:14.5px">${esc(fiche.principe_simple || s.description)}</p>
          </div>

          <div class="progress-n30">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <span class="small"><strong>Validation (N≥30)</strong></span>
              ${tagStatutHtml(s ? s.statut : "En collecte")}
            </div>
            <div class="progress-track"><div class="progress-fill" style="width:${pctN30}%"></div></div>
            <div class="small muted mono">${s ? s.nb_decides : 0} / 30 réglés (${s ? s.nb_en_cours : 0} en cours)</div>
          </div>
        </div>

        <div class="kpi-ledger hero-strat-kpis">
          <div class="kpi-cell"><div class="kpi-cell-label">Bankroll</div><div class="kpi-cell-value">${s ? fmtEur(s.bankroll_actuelle, false) : "1000,00 €"}</div></div>
          <div class="kpi-cell"><div class="kpi-cell-label">P&amp;L net</div><div class="kpi-cell-value ${gainCls}">${s ? fmtEur(s.gain_net) : "0,00 €"}</div></div>
          <div class="kpi-cell"><div class="kpi-cell-label">ROI réel</div><div class="kpi-cell-value ${gainCls}">${s && s.mises_totales > 0 ? fmtPct(s.roi) : "—"}</div>${roiSubHtml}</div>
          <div class="kpi-cell"><div class="kpi-cell-label">Z-score (p)</div><div class="kpi-cell-value">${s && s.nb_decides > 0 ? `${s.z_score.toFixed(2)}` : "—"}</div><div class="kpi-cell-sub">${esc(zSubTxt)}</div></div>
        </div>
      </section>

      ${duelBannerHtml}

      <div class="seg-tabs" role="tablist" aria-label="Sections de la stratégie">
        <button type="button" class="seg-tab ${state.stratTab === "live" ? "active" : ""}" data-strat-tab="live">
          <span>En direct &amp; Bilan</span><span class="seg-count">${stratOpps.length}</span>
        </button>
        <button type="button" class="seg-tab ${state.stratTab === "historique" ? "active" : ""}" data-strat-tab="historique">
          <span>Historique</span><span class="seg-count">${stratParis.length}</span>
        </button>
        <button type="button" class="seg-tab ${state.stratTab === "guide" ? "active" : ""}" data-strat-tab="guide">
          <span>Comprendre</span>
        </button>
      </div>

      ${stratBodyHtml}`;
  }

  // ---------- Vue 3 : Radar en direct & Recherche ----------
  function getFilteredOpps() {
    const q = state.oppsQ.trim().toLowerCase();
    return OPPS.filter((o) => {
      if (state.oppsStrat && o.strategie !== state.oppsStrat) return false;
      if (state.oppsSport && o.sport !== state.oppsSport) return false;
      if (state.oppsBook && !String(o.bookmaker || "").toLowerCase().includes(state.oppsBook.toLowerCase())) return false;
      if (Number(o.ev || 0) * 100 < state.oppsMinEv) return false;
      if (state.oppsZeroLimit && !isZeroLimitStrat(o.strategie)) return false;
      if (state.oppsOnlyV2 && !isV2Id(o.strategie)) return false;
      if (q) {
        const hay = `${o.match_nom} ${o.evenement || ""} ${o.libelle || ""} ${o.selection} ${o.bookmaker} ${o.ligue} ${o.sport} ${o.note} ${o.explication_simple || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    }).sort((a, b) => {
      if (state.oppsSort === "mise") return Number(b.mise || 0) - Number(a.mise || 0);
      if (state.oppsSort === "debut") return String(a.debut || "").localeCompare(String(b.debut || ""));
      return Number(b.ev || 0) - Number(a.ev || 0);
    });
  }

  function renderOpportunites() {
    const sports = Array.from(new Set(OPPS.map((o) => o.sport).filter(Boolean))).sort();
    const books = Array.from(new Set(OPPS.map((o) => o.bookmaker).filter(Boolean))).sort();
    const filtered = getFilteredOpps();

    const activeAdvCount = (state.oppsStrat ? 1 : 0) + (state.oppsSport ? 1 : 0) + (state.oppsBook ? 1 : 0) + (state.oppsMinEv > 0 ? 1 : 0);
    const stratOpts = activeStrats().map((s) => `<option value="${esc(s.id)}" ${state.oppsStrat === s.id ? "selected" : ""}>${esc(s.nom)} (${oppsCountFor(s.id)})</option>`).join("");
    const sportOpts = sports.map((sp) => `<option value="${esc(sp)}" ${state.oppsSport === sp ? "selected" : ""}>${esc(sp)}</option>`).join("");
    const bookOpts = books.map((bk) => `<option value="${esc(bk)}" ${state.oppsBook === bk ? "selected" : ""}>${esc(bk)}</option>`).join("");

    return `
      <div class="section-header" style="margin-top:0">
        <h2>Radar en direct · ${filtered.length} opportunité${filtered.length > 1 ? "s" : ""}</h2>
        <span class="section-kicker">Appuie sur « Comment jouer ce coup »</span>
      </div>

      <div class="toolbar">
        <div class="toolbar-top">
          <input id="radar-q" type="search" value="${esc(state.oppsQ)}" placeholder="Filtrer match, joueur, Winamax, FDJ…" style="min-width:190px;flex:1" />
          <select id="radar-sort">
            <option value="ev" ${state.oppsSort === "ev" ? "selected" : ""}>Tri : EV ↓</option>
            <option value="debut" ${state.oppsSort === "debut" ? "selected" : ""}>Tri : Départ</option>
            <option value="mise" ${state.oppsSort === "mise" ? "selected" : ""}>Tri : Mise</option>
          </select>
        </div>

        <div class="radar-quick-bar h-rail">
          <button type="button" class="pill-btn ${state.oppsZeroLimit ? "active" : ""}" id="radar-quick-zero">0 limitation</button>
          <button type="button" class="pill-btn ${state.oppsMinEv >= 5 ? "active" : ""}" id="radar-quick-ev5">EV ≥ 5 %</button>
          <button type="button" class="pill-btn ${state.oppsOnlyV2 ? "active" : ""}" id="radar-quick-v2">Challengers V2</button>
          <button type="button" class="btn-outline mobile-only ${state.radarFiltersOpen || activeAdvCount > 0 ? "active" : ""}" id="radar-filters-toggle">
            Filtres${activeAdvCount > 0 ? ` (${activeAdvCount})` : ""}
          </button>
        </div>

        <div class="radar-advanced-filters${state.radarFiltersOpen || activeAdvCount > 0 ? " is-open" : ""}" id="radar-advanced-box">
          <select id="radar-strat"><option value="">Toutes stratégies</option>${stratOpts}</select>
          <select id="radar-sport"><option value="">Tous sports</option>${sportOpts}</select>
          <select id="radar-book"><option value="">Tous bookmakers</option>${bookOpts}</select>
          <label class="range-wrap">
            <span>EV min : <strong id="radar-ev-val" class="mono">${state.oppsMinEv}%</strong></span>
            <input id="radar-ev" type="range" min="0" max="25" step="1" value="${state.oppsMinEv}" />
          </label>
          <label class="checkbox-wrap">
            <input id="radar-zero" type="checkbox" ${state.oppsZeroLimit ? "checked" : ""} />
            <span>Zéro limitation uniquement</span>
          </label>
        </div>
      </div>

      <div id="radar-results">
        ${filtered.length
          ? `<div class="opps-list">${filtered.slice(0, 150).map((o) => renderOppCard(o, false)).join("")}</div>`
          : `<div class="empty-state small soft">Aucune opportunité ne correspond aux filtres sélectionnés. Essaie d'abaisser le curseur EV ou d'effacer la recherche.</div>`}
      </div>`;
  }

  // ---------- Vue 4 : Guide France ANJ (Décembre 2026) ----------
  function renderGuideFrance() {
    const fdjUni = GUIDE.fdj_vs_unibet || {};
    const grilles = GUIDE.grilles_france || [];
    const books = (GUIDE.matrice_bookmakers || []).filter((b) => {
      if (state.guideFilter === "grilles") return b.grilles;
      if (state.guideFilter === "ep_defaut") return String(b.ep_mode).includes("par défaut");
      if (state.guideFilter === "super_sub") return b.super_sub;
      return true;
    });
    const lexique = GUIDE.lexique || [];

    let bodyHtml = "";
    if (state.guideTab === "comparatif") {
      bodyHtml = `
        <div class="h-rail" style="margin-bottom:12px">
          <button type="button" class="fdj-tab-btn ${state.guideFilter === "all" ? "active" : ""}" data-gf="all" style="flex-shrink:0">Tous (9)</button>
          <button type="button" class="fdj-tab-btn ${state.guideFilter === "grilles" ? "active" : ""}" data-gf="grilles" style="flex-shrink:0">Grilles mutualisées</button>
          <button type="button" class="fdj-tab-btn ${state.guideFilter === "ep_defaut" ? "active" : ""}" data-gf="ep_defaut" style="flex-shrink:0">EP +2 inclus</button>
          <button type="button" class="fdj-tab-btn ${state.guideFilter === "super_sub" ? "active" : ""}" data-gf="super_sub" style="flex-shrink:0">Garantie Super Sub</button>
        </div>

        <div class="desktop-table table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th class="sticky-col">Bookmaker ANJ</th>
                <th>Grilles</th>
                <th>Early Payout +2 buts</th>
                <th>Super Sub / Buteur</th>
                <th>Combo Booster</th>
                <th>Bet Builder</th>
                <th>Limitation &amp; nuance</th>
              </tr>
            </thead>
            <tbody>
              ${books.map((b) => `
                <tr>
                  <td class="sticky-col"><strong>${esc(b.bookmaker)}</strong></td>
                  <td>${b.grilles ? `<span class="tag tag-turf">${esc(b.grilles_txt)}</span>` : `<span class="small muted">${esc(b.grilles_txt)}</span>`}</td>
                  <td>
                    <div>${String(b.ep_mode).includes("par défaut")
                      ? `<span class="tag tag-turf">${esc(b.ep_mode)}</span>`
                      : (b.ep_2buts ? `<span class="tag tag-ochre">${esc(b.ep_mode)}</span>` : `<span class="muted small">Non</span>`)}</div>
                    <div class="small soft" style="margin-top:4px">${esc(b.ep_note)}</div>
                  </td>
                  <td>${b.super_sub ? `<span class="tag tag-plan">${esc(b.super_sub_txt)}</span>` : `<span class="small muted">${esc(b.super_sub_txt)}</span>`}</td>
                  <td class="small">${esc(b.combo)}</td>
                  <td class="small">${esc(b.builder)}</td>
                  <td class="small soft">${esc(b.limitation)}</td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>

        <div class="mobile-cards">
          ${books.map((b) => `
            <article class="bet-card">
              <div class="bet-card-top">
                <strong style="font-size:16px">${esc(b.bookmaker)}</strong>
                ${b.grilles ? `<span class="tag tag-turf">${esc(b.grilles_txt)}</span>` : `<span class="tag">${esc(b.grilles_txt)}</span>`}
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap">
                ${String(b.ep_mode).includes("par défaut")
                  ? `<span class="tag tag-turf">EP+2 : ${esc(b.ep_mode)}</span>`
                  : (b.ep_2buts ? `<span class="tag tag-ochre">EP+2 : ${esc(b.ep_mode)}</span>` : `<span class="tag">EP+2 : Non</span>`)}
                ${b.super_sub ? `<span class="tag tag-plan">${esc(b.super_sub_txt)}</span>` : ""}
              </div>
              ${b.ep_note ? `<div class="small soft">${esc(b.ep_note)}</div>` : ""}
              <div class="small"><strong>Combo :</strong> <span class="soft">${esc(b.combo)}</span> · <strong>Builder :</strong> <span class="soft">${esc(b.builder)}</span></div>
              <div class="small muted">${esc(b.limitation)}</div>
            </article>`).join("")}
        </div>`;
    } else if (state.guideTab === "lexique") {
      bodyHtml = `
        <div class="lexique-grid">
          ${lexique.map((lx) => `
            <div class="paper-box" style="padding:14px 16px">
              <div style="font-family:var(--font-serif);font-size:17px;font-weight:700;margin-bottom:5px">${esc(lx.terme)}</div>
              <div class="small soft">${esc(lx.simple)}</div>
            </div>`).join("")}
        </div>`;
    } else {
      bodyHtml = `
        <section class="paper-box" style="border-top:3px solid var(--terracotta);margin-bottom:16px">
          <h3 style="margin:0 0 8px;font-family:var(--font-serif);font-size:20px">${esc(fdjUni.titre || "")}</h3>
          <p style="margin:0 0 12px" class="soft">${esc(fdjUni.resume || "")}</p>
          <div class="two-col">
            ${(fdjUni.points || []).map((pt) => `
              <div style="background:var(--bg);border:1px solid var(--rule);padding:12px 14px;border-radius:var(--radius-sm)">
                <div style="display:flex;justify-content:space-between;gap:8px;align-items:center;margin-bottom:4px;flex-wrap:wrap">
                  <strong>${esc(pt.entite)}</strong>
                  <span class="tag tag-plan">${esc(pt.statut)}</span>
                </div>
                <div class="small soft">${esc(pt.detail)}</div>
              </div>`).join("")}
          </div>
        </section>

        <div class="section-header" style="margin-top:8px">
          <h2>Où jouer aux Grilles en France ?</h2>
          <span class="section-kicker">Statut vérifié opérateur par opérateur</span>
        </div>

        <div class="desktop-table table-scroll">
          <table class="data-table">
            <thead>
              <tr><th>Opérateur</th><th>Statut</th><th>Format</th><th>Produits actifs</th><th>Ce qu'il faut retenir</th></tr>
            </thead>
            <tbody>
              ${grilles.map((g) => `
                <tr>
                  <td><strong>${esc(g.operateur)}</strong></td>
                  <td>${tagStatutHtml(g.statut)}</td>
                  <td class="small">${esc(g.type)}</td>
                  <td class="small mono">${esc(g.produits)}</td>
                  <td class="small soft">${esc(g.detail)}</td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>

        <div class="mobile-cards">
          ${grilles.map((g) => `
            <article class="bet-card">
              <div class="bet-card-top">
                <strong>${esc(g.operateur)}</strong>
                ${tagStatutHtml(g.statut)}
              </div>
              <div class="small mono">${esc(g.produits)} · ${esc(g.type)}</div>
              <div class="small soft">${esc(g.detail)}</div>
            </article>`).join("")}
        </div>`;
    }

    return `
      <div class="section-header" style="margin-top:0">
        <h2>Guide marché français ANJ (${esc(GUIDE.maj || "Décembre 2026")})</h2>
        <a class="tag tag-plan" href="#/sante">Collecteurs (${countSourcesOk()}/${srcs.length}) →</a>
      </div>

      <div class="seg-tabs" role="tablist" aria-label="Sections du guide ANJ">
        <button type="button" class="seg-tab ${state.guideTab === "anj" ? "active" : ""}" data-guide-tab="anj">FDJ &amp; Grilles</button>
        <button type="button" class="seg-tab ${state.guideTab === "comparatif" ? "active" : ""}" data-guide-tab="comparatif">9 Books ANJ</button>
        <button type="button" class="seg-tab ${state.guideTab === "lexique" ? "active" : ""}" data-guide-tab="lexique">Lexique (${lexique.length})</button>
      </div>

      ${bodyHtml}`;
  }

  // ---------- Vue 5 : Journal & Preuves ----------
  function getFilteredParis() {
    const q = state.journalQ.trim().toLowerCase();
    return PARIS.filter((p) => {
      if (state.journalStrat && p.strategie !== state.journalStrat) return false;
      if (state.journalStatus && p.statut !== state.journalStatus) return false;
      if (q) {
        const hay = `${p.match_nom} ${p.evenement || ""} ${p.libelle || ""} ${p.resultat_txt || ""} ${p.selection} ${p.bookmaker} ${p.note} ${p.explication_simple || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function exportJournalCsv() {
    const rows = getFilteredParis();
    const cols = ["detecte_le", "strategie", "evenement", "libelle", "selection", "bookmaker", "cote", "ev", "mise", "statut", "profit",
      "resultat_txt", "source_resultat", "url_resultat", "correction", "explication_simple"];
    const escCsv = (val) => `"${String(val == null ? "" : val).replace(/"/g, '""')}"`;
    const valeur = (r, c) => {
      const res = r.resultat || {};
      if (c === "evenement") return titrePari(r);
      if (c === "libelle") return libellePari(r);
      if (c === "source_resultat") return res.source || "";
      if (c === "url_resultat") return res.url || "";
      if (c === "correction") {
        const k = r.correction;
        return k ? `${k.ancien_statut} (${k.ancien_profit}) -> ${k.nouveau_statut} (${k.nouveau_profit})` : "";
      }
      return r[c];
    };
    const lines = [cols.join(";")].concat(
      rows.map((r) => cols.map((c) => escCsv(valeur(r, c))).join(";"))
    );
    const blob = new Blob(["\ufeff" + lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "cotes-lab-journal.csv";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function renderJournal() {
    const rows = getFilteredParis();
    const visibleRows = rows.slice(0, state.journalLimit);
    const nbEnCours = PARIS.filter((p) => p.statut === "en_cours").length;
    const nbG = PARIS.filter((p) => p.statut === "gagne").length;
    const nbP = PARIS.filter((p) => p.statut === "perdu").length;
    const nbR = PARIS.filter((p) => p.statut === "rembourse").length;
    const optOf = (s) => `<option value="${esc(s.id)}" ${state.journalStrat === s.id ? "selected" : ""}>${esc(s.nom)}</option>`;
    const actOpts = activeStrats().map(optOf).join("");
    const archOpts = archivedStrats().map(optOf).join("");
    const stratOpts = archOpts
      ? `<optgroup label="Stratégies actives">${actOpts}</optgroup><optgroup label="Archives (versions coupées)">${archOpts}</optgroup>`
      : actOpts;

    return `
      <div class="section-header" style="margin-top:0">
        <h2>Journal des paris papier (${rows.length})</h2>
        <button id="export-csv-btn" class="btn-outline" type="button">CSV (${rows.length})</button>
      </div>

      <div class="kpi-ledger" style="margin-bottom:14px">
        <button type="button" class="kpi-cell kpi-cell-btn ${state.journalStatus === "en_cours" ? "active" : ""}" data-journal-status="en_cours">
          <div class="kpi-cell-label">En cours</div>
          <div class="kpi-cell-value">${nbEnCours}</div>
          <div class="kpi-cell-sub">Cliquer pour filtrer</div>
        </button>
        <button type="button" class="kpi-cell kpi-cell-btn ${state.journalStatus === "gagne" ? "active" : ""}" data-journal-status="gagne">
          <div class="kpi-cell-label">Gagnés</div>
          <div class="kpi-cell-value pos">${nbG}</div>
          <div class="kpi-cell-sub">Cliquer pour filtrer</div>
        </button>
        <button type="button" class="kpi-cell kpi-cell-btn ${state.journalStatus === "perdu" ? "active" : ""}" data-journal-status="perdu">
          <div class="kpi-cell-label">Perdus</div>
          <div class="kpi-cell-value neg">${nbP}</div>
          <div class="kpi-cell-sub">Cliquer pour filtrer</div>
        </button>
        <button type="button" class="kpi-cell kpi-cell-btn ${state.journalStatus === "rembourse" ? "active" : ""}" data-journal-status="rembourse">
          <div class="kpi-cell-label">Remboursés</div>
          <div class="kpi-cell-value">${nbR}</div>
          <div class="kpi-cell-sub">Cliquer pour filtrer</div>
        </button>
      </div>

      <div class="toolbar">
        <div class="toolbar-top">
          <input id="journal-q" type="search" value="${esc(state.journalQ)}" placeholder="Rechercher équipe, pari, résultat, bookmaker…" style="min-width:190px;flex:1" />
          <select id="journal-strat"><option value="">Toutes stratégies</option>${stratOpts}</select>
          <select id="journal-status">
            <option value="" ${state.journalStatus === "" ? "selected" : ""}>Tous statuts</option>
            <option value="en_cours" ${state.journalStatus === "en_cours" ? "selected" : ""}>En cours</option>
            <option value="gagne" ${state.journalStatus === "gagne" ? "selected" : ""}>Gagné</option>
            <option value="perdu" ${state.journalStatus === "perdu" ? "selected" : ""}>Perdu</option>
            <option value="rembourse" ${state.journalStatus === "rembourse" ? "selected" : ""}>Remboursé</option>
          </select>
        </div>
      </div>

      <div class="desktop-table table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Détecté</th><th>Stratégie</th><th>Événement</th><th>Pari, résultat &amp; source</th>
              <th>Bookmaker</th><th class="num">Cote</th><th class="num">EV</th><th class="num">Mise</th><th>Statut</th><th class="num">Profit</th>
            </tr>
          </thead>
          <tbody>
            ${visibleRows.map((p) => {
              const prCls = p.profit > 0 ? "pos" : (p.profit < 0 ? "neg" : "muted");
              const fiche = FICHES[p.strategie] || {};
              return `
                <tr>
                  <td class="mono small muted">${fmtDateParis(p.detecte_le)}</td>
                  <td><a class="tag tag-plan" href="#/strategie/${esc(p.strategie)}">${esc(fiche.titre_court || p.strategie)}</a> ${v2BadgeHtml(p.strategie)}</td>
                  <td><strong>${esc(titrePari(p))}</strong><div class="small muted">${fmtDateParis(p.debut)}</div></td>
                  <td>
                    <div><strong>${esc(libellePari(p))}</strong></div>
                    ${selectionBookHtml(p)}
                    ${resultatHtml(p)}
                    <div class="small soft">${esc(p.explication_simple || p.note || "")}</div>
                  </td>
                  <td class="small">${esc(p.bookmaker)}</td>
                  <td class="num">${fmtCote(p.cote)}</td>
                  <td class="num">${fmtPct(p.ev)}</td>
                  <td class="num">${fmtEur(p.mise, false)}</td>
                  <td>${tagStatutHtml(p.statut)}</td>
                  <td class="num ${prCls}">${p.profit != null ? fmtEur(p.profit) : "—"}</td>
                </tr>`;
            }).join("") || `<tr><td colspan="10" class="muted">Aucun pari enregistré pour ce filtre.</td></tr>`}
          </tbody>
        </table>
      </div>

      <div class="mobile-cards">
        ${visibleRows.length
          ? visibleRows.map((p) => renderBetCardMobile(p, true)).join("")
          : `<div class="empty-state small soft">Aucun pari enregistré pour ce filtre.</div>`}
      </div>

      ${rows.length > visibleRows.length
        ? `<div style="margin-top:12px;text-align:center"><button type="button" id="journal-load-more" class="btn-outline" style="width:100%">Afficher +30 paris (${rows.length - visibleRows.length} restants)</button></div>`
        : ""}`;
  }

  // ---------- Vue 6 : Salle des machines ----------
  function renderSante() {
    const nbOk = countSourcesOk();
    const cards = srcs.map((src) => {
      const errs = (src.erreurs || []).length
        ? `<div class="small neg" style="margin-top:6px">${esc(src.erreurs.join(" ; "))}</div>`
        : "";
      return `
        <div class="paper-box" style="padding:14px 16px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
            <strong>${esc(src.source)}</strong>
            <span class="tag ${src.ok ? "tag-turf" : "tag-terra"}">${src.ok ? "OK" : "ERREUR"}</span>
          </div>
          <div class="small soft">${esc(src.details || "")}</div>
          <div class="small muted mono" style="margin-top:6px">${src.nb_items || 0} éléments · ${src.duree_s || 0}s</div>
          ${errs}
        </div>`;
    }).join("");

    return `
      <div class="section-header" style="margin-top:0">
        <h2>Santé des collecteurs (${nbOk}/${srcs.length})</h2>
        <span class="section-kicker">${sante.dernier_cycle ? `Cycle du ${fmtDateParis(sante.dernier_cycle)} · ${sante.duree_s || 0}s` : "En attente"}</span>
      </div>

      <div class="sources-grid">${cards || `<div class="empty-state small">Aucun diagnostic de source disponible.</div>`}</div>

      ${renderControleResultats()}

      <details class="paper-box" style="margin-top:18px">
        <summary style="cursor:pointer;font-weight:700">Configuration GitHub Actions, Betfair Exchange &amp; Alertes</summary>
        <div style="margin-top:10px">
          <ol class="lead-steps">
            <li><strong>Collecte automatique fiable (5 min) &amp; actualisation auto :</strong> lorsque la variable <code>COLLECTE_AUTO=oui</code> est définie, le workflow <code>cycle.yml</code> s'auto-relance toutes les 5 minutes avec backoff progressif (~50 min en cas d'incident GitHub) et garde-fou indépendant <code>surveillance.yml</code> en double chaîne (toutes les 15 min + veilles cron). La page interroge <code>version.json</code> / <code>data.json</code> toutes les 30 s sans cache.</li>
            <li><strong>Alertes nouveaux paris (navigateur &amp; push téléphone 24h/24) :</strong> configurables sur <a href="#/alertes" style="color:var(--terracotta);font-weight:600">la page Alertes</a> (<code>ntfy</code> gratuit, Telegram, Discord ou Pushover, filtrables par stratégie, sport/NBA et EV min).</li>
            <li><strong>Betfair Exchange Hippique (Actif — Irlande <code>eu-west-1</code>) :</strong> relais dédié <code>cotes-lab-betfair-relais</code> croisant PMU Simple Gagnant et Simple Placé avec <code>WIN</code> + <code>PLACE</code>.</li>
          </ol>
        </div>
      </details>`;
  }

  // ---------- Vue 7 : Centre d'Alertes & Notifications ----------
  function renderCopyRow(label, value, kind, emptyHint) {
    const hasVal = Boolean(value);
    const valHtml = hasVal
      ? `<code class="env-copy-val">${esc(value)}</code>`
      : `<span class="small muted">${esc(emptyHint || "Optionnel — laisser vide")}</span>`;
    const btnHtml = hasVal
      ? `<button type="button" class="btn-outline btn-xs" data-copy-val="${esc(value)}">Copier</button>`
      : "";
    return `
      <div class="env-copy-row">
        <div class="env-copy-meta">
          <span class="tag ${kind === "secret" ? "tag-terra" : "tag-plan"}">${kind === "secret" ? "Secret" : "Variable"}</span>
          <code class="mono"><strong>${esc(label)}</strong></code>
          ${valHtml}
        </div>
        ${btnHtml}
      </div>`;
  }

  function renderAlertes() {
    const perm = browserNotificationPermission();
    const actives = activeStrats().slice().sort((a, b) => (Number(b.roi) || -99) - (Number(a.roi) || -99));
    const isAllActives = alertPrefs.strategies.includes("actives") || alertPrefs.strategies.includes("toutes");

    const matchingParis = PARIS
      .filter((p) => betMatchesAlertPrefs(p, alertPrefs))
      .sort((a, b) => String(b.detecte_le || "").localeCompare(String(a.detecte_le || "")));
    const matchingEnCours = matchingParis.filter((p) => p.statut === "en_cours").length;
    const matchingDecides = matchingParis.filter((p) => p.statut === "gagne" || p.statut === "perdu");
    const matchingMise = matchingDecides.reduce((acc, p) => acc + (Number(p.mise) || 0), 0);
    const matchingProfit = matchingDecides.reduce((acc, p) => acc + (Number(p.profit) || 0), 0);
    const matchingRoi = matchingMise > 0 ? matchingProfit / matchingMise : null;

    const sevenDaysAgo = Date.now() - 7 * 86400000;
    const recent7d = matchingParis.filter((p) => {
      const ts = Date.parse(p.detecte_le || "");
      return !Number.isNaN(ts) && ts >= sevenDaysAgo;
    }).length;
    const avgPerDay = recent7d / 7;

    // État navigateur
    let browserBadgeCls = "tag-archive";
    let browserBadgeTxt = "Désactivées";
    if (perm === "unsupported") {
      browserBadgeCls = "tag-ochre";
      browserBadgeTxt = "API non supportée (toasts seuls)";
    } else if (perm === "denied") {
      browserBadgeCls = "tag-terra";
      browserBadgeTxt = "Bloquées dans le navigateur";
    } else if (alertPrefs.enabled) {
      browserBadgeCls = "tag-turf";
      browserBadgeTxt = perm === "granted" ? "Actives (OS + toasts)" : "Actives (toasts)";
    }

    const srv = (sante && sante.alertes && typeof sante.alertes === "object") ? sante.alertes : null;
    const srvCanaux = (srv && Array.isArray(srv.canaux)) ? srv.canaux : [];
    const wpServerActive = srvCanaux.includes("webpush");
    const wpCount = Number((srv && srv.webpush_appareils) || 0);
    const vapidReady = Boolean(getVapidPublicKey());
    const wpSubJson = buildWebPushSecretJson();
    const wpSupported = isWebPushSupported();
    const iosTip = isIosNotStandalone();

    let wpBadgeCls = "tag-ochre";
    let wpBadgeTxt = "À activer";
    if (wpServerActive) {
      wpBadgeCls = "tag-turf";
      wpBadgeTxt = `Actif 24h/24 (${wpCount || 1} appareil${wpCount > 1 ? "s" : ""})`;
    } else if (webPushSub) {
      wpBadgeCls = "tag-plan";
      wpBadgeTxt = "Abonné · 1 étape restante";
    } else if (perm === "denied") {
      wpBadgeCls = "tag-terra";
      wpBadgeTxt = "Bloquées dans Chrome";
    }

    let wpServerBannerHtml = "";
    if (wpServerActive && srv) {
      const srvStrats = (srv.strategies || []).join(", ") || "—";
      const srvSports = (srv.sports || []).length ? srv.sports.join(", ") : "tous sports";
      wpServerBannerHtml = `
        <div class="alert-status-banner is-ok">
          <strong>✅ Push Chrome 24h/24 actif !</strong> ${wpCount || 1} appareil(s) enregistré(s) sur GitHub Actions.
          <div class="small soft" style="margin-top:4px">
            Filtres actifs : <code>${esc(srvStrats)}</code> · ${esc(srvSports)}
            · Dernier cycle : ${srv.envoyes || 0} envoyée(s), ${srv.erreurs || 0} erreur(s).
          </div>
        </div>`;
    } else if (!vapidReady) {
      wpServerBannerHtml = `
        <div class="alert-status-banner is-warn">
          Clé publique <code>VAPID_PUBLIC_KEY</code> non encore injectée dans ce build.
        </div>`;
    }

    // État autres canaux serveur
    const autresCanaux = srvCanaux.filter((c) => c !== "webpush");
    let serverBannerHtml = `
      <div class="alert-status-banner">
        Optionnel si tu préfères recevoir les alertes dans une messagerie (<strong>ntfy</strong>, <strong>Telegram</strong>, <strong>Discord</strong> ou <strong>Pushover</strong>) en plus ou à la place de Chrome.
      </div>`;
    if (autresCanaux.length && srv && srv.avertissement) {
      serverBannerHtml = `
        <div class="alert-status-banner is-warn">
          <strong>Canaux détectés (${esc(autresCanaux.join(", "))}) mais filtre vide :</strong> ${esc(srv.avertissement)}
          Ajoute la variable <code>ALERTES_STRATEGIES</code> ci-dessous dans GitHub Variables.
        </div>`;
    } else if (autresCanaux.length && srv) {
      const srvStrats = (srv.strategies || []).join(", ") || "—";
      const srvSports = (srv.sports || []).length ? srv.sports.join(", ") : "tous sports";
      const srvEv = srv.ev_min ? ` · EV ≥ ${(srv.ev_min * 100).toFixed(0)} %` : "";
      serverBannerHtml = `
        <div class="alert-status-banner is-ok">
          <strong>Push 24h/24 actif :</strong> ${esc(autresCanaux.join(" + "))}
          <div class="small soft" style="margin-top:4px">
            Filtres serveur : <code>${esc(srvStrats)}</code> · ${esc(srvSports)}${esc(srvEv)}
            · Dernier cycle : ${srv.envoyes || 0} envoyée(s), ${srv.erreurs || 0} erreur(s).
          </div>
        </div>`;
    }

    const stratValue = alertPrefs.strategies.join(",");
    const sportValue = alertPrefs.sports.join(",");
    const evValue = alertPrefs.evMin > 0 ? String(alertPrefs.evMin) : "";

    const tab = alertPrefs.channelTab || "ntfy";
    let channelGuideHtml = "";
    if (tab === "ntfy") {
      channelGuideHtml = `
        <ol class="lead-steps">
          <li>Installe l'app gratuite <strong>ntfy</strong> (<a href="https://apps.apple.com/app/ntfy/id1625396347" target="_blank" rel="noopener" style="color:var(--terracotta);font-weight:600">iOS ↗</a> · <a href="https://play.google.com/store/apps/details?id=io.heckel.ntfy" target="_blank" rel="noopener" style="color:var(--terracotta);font-weight:600">Android ↗</a>) — zéro compte requis.</li>
          <li>Dans l'app, touche <strong>+</strong> et abonne-toi à ce topic privé (choisis-en un aléatoire) :
            <div class="ntfy-topic-row">
              <input id="alert-ntfy-topic" type="text" value="${esc(alertPrefs.ntfyTopic)}" placeholder="cotes-lab-mon-topic-prive" aria-label="Topic ntfy privé" />
              <button type="button" id="alert-ntfy-gen" class="btn-outline btn-xs">Générer</button>
              <button type="button" id="alert-ntfy-test" class="btn-primary btn-xs">Tester sur mon téléphone</button>
            </div>
            ${ntfyTestFeedback ? `<div class="small ${ntfyTestOk ? "pos" : "neg"}" style="margin-top:5px">${esc(ntfyTestFeedback)}</div>` : ""}
          </li>
          <li>Ajoute le <strong>Secret</strong> <code>NTFY_TOPIC</code> dans GitHub Actions Secrets, puis les <strong>Variables</strong> de filtres ci-dessous.</li>
        </ol>
        <div class="env-copy-list">
          ${renderCopyRow("NTFY_TOPIC", alertPrefs.ntfyTopic, "secret", "Choisis un topic privé")}
        </div>`;
    } else if (tab === "telegram") {
      channelGuideHtml = `
        <ol class="lead-steps">
          <li>Dans Telegram, parle à <strong>@BotFather</strong> → <code>/newbot</code> pour obtenir ton <code>TELEGRAM_BOT_TOKEN</code>.</li>
          <li>Envoie un premier message à ton bot puis récupère ton <code>TELEGRAM_CHAT_ID</code> (via <strong>@userinfobot</strong>).</li>
          <li>Ajoute ces 2 <strong>Secrets</strong> dans GitHub Actions Secrets, puis les <strong>Variables</strong> de filtres ci-dessous.</li>
        </ol>
        <div class="env-copy-list">
          ${renderCopyRow("TELEGRAM_BOT_TOKEN", "", "secret", "Token donné par @BotFather")}
          ${renderCopyRow("TELEGRAM_CHAT_ID", "", "secret", "Ton identifiant numérique Telegram")}
        </div>`;
    } else if (tab === "discord") {
      channelGuideHtml = `
        <ol class="lead-steps">
          <li>Sur ton serveur Discord : <em>Paramètres du salon → Intégrations → Webhooks → Nouveau webhook → Copier l'URL</em>.</li>
          <li>Colle l'URL dans le <strong>Secret</strong> GitHub <code>DISCORD_WEBHOOK_URL</code>, puis renseigne les <strong>Variables</strong> ci-dessous.</li>
        </ol>
        <div class="env-copy-list">
          ${renderCopyRow("DISCORD_WEBHOOK_URL", "", "secret", "https://discord.com/api/webhooks/...")}
        </div>`;
    } else {
      channelGuideHtml = `
        <ol class="lead-steps">
          <li>Sur <a href="https://pushover.net" target="_blank" rel="noopener" style="color:var(--terracotta);font-weight:600">pushover.net ↗</a>, crée une application et récupère ta clé utilisateur et ton jeton API.</li>
          <li>Renseigne les 2 <strong>Secrets</strong> <code>PUSHOVER_USER</code> et <code>PUSHOVER_TOKEN</code> dans GitHub Actions Secrets, puis les <strong>Variables</strong> ci-dessous.</li>
        </ol>
        <div class="env-copy-list">
          ${renderCopyRow("PUSHOVER_USER", "", "secret", "Clé utilisateur Pushover")}
          ${renderCopyRow("PUSHOVER_TOKEN", "", "secret", "Jeton API de l'application Pushover")}
        </div>`;
    }

    const previewRows = matchingParis.slice(0, 10);

    return `
      <div class="section-header" style="margin-top:0">
        <h2>Alertes nouveaux paris</h2>
        <span class="section-kicker">Chrome Push : ${wpServerActive ? "Actif 24h/24" : (webPushSub ? "Abonné local" : "À activer")} · Canaux serveur : ${srvCanaux.length ? esc(srvCanaux.join(" + ")) : "Aucun"}</span>
      </div>

      <section class="paper-box" style="margin-bottom:16px">
        <div class="section-kicker">Étape 1 · Quels paris doivent déclencher une alerte ?</div>
        <h3 style="margin:2px 0 6px;font-family:var(--font-serif)">Filtres partagés (Chrome téléphone + serveur 24h/24)</h3>
        <div class="small soft">Sélectionne un préréglage en 1 clic — par exemple <strong>Props NBA (V1 + V2)</strong> — ou coche précisément les stratégies, sports et EV minimale souhaités.</div>

        <div class="preset-bar">
          ${Object.entries(ALERT_PRESETS).map(([key, pr]) => `
            <button type="button" class="pill-btn" data-alert-preset="${esc(key)}">${esc(pr.label)}</button>`).join("")}
        </div>

        <div style="margin-top:14px">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
            <strong class="small">Stratégies surveillées (${isAllActives ? "toutes actives" : `${alertPrefs.strategies.length} sélectionnée(s)`})</strong>
            <button type="button" class="btn-outline btn-xs" data-alert-strat="actives">${isAllActives ? "✓ Toutes actives" : "Tout cocher (actives)"}</button>
          </div>
          <div class="alert-check-grid">
            ${actives.map((s) => {
              const fiche = FICHES[s.id] || {};
              const checked = isAllActives || alertPrefs.strategies.includes(s.id);
              const roiTxt = s.nb_decides > 0 ? fmtPct(s.roi) : "En collecte";
              const roiCls = s.nb_decides > 0 ? (s.roi >= 0 ? "pos" : "neg") : "muted";
              return `
                <label class="alert-check-item ${checked ? "is-checked" : ""}">
                  <input type="checkbox" data-alert-strat-cb="${esc(s.id)}" ${checked ? "checked" : ""} />
                  <div style="min-width:0;flex:1">
                    <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap">
                      <strong class="small">${esc(fiche.titre_court || s.nom || s.id)}</strong>
                      ${v2BadgeHtml(s.id)}
                    </div>
                    <div class="small muted mono">
                      <span class="${roiCls}">${roiTxt}</span> · N=${s.nb_decides || 0} · ${s.nb_en_cours || 0} en cours
                    </div>
                  </div>
                </label>`;
            }).join("")}
          </div>
        </div>

        <div style="margin-top:14px">
          <strong class="small">Sports / ligues ciblés <span class="muted">(optionnel — aucun coché = tous les sports)</span></strong>
          <div class="alert-sport-rail">
            ${ALERT_SPORT_OPTIONS.map((sp) => {
              const on = alertPrefs.sports.includes(sp.id);
              return `
                <button type="button" class="alert-sport-chip ${on ? "is-checked" : ""}" data-alert-sport="${esc(sp.id)}">
                  ${esc(sp.label)}
                </button>`;
            }).join("")}
            ${alertPrefs.sports.length ? `<button type="button" class="btn-outline btn-xs" data-alert-sport="__clear__">Tous les sports</button>` : ""}
          </div>
        </div>

        <div style="margin-top:14px">
          <strong class="small">EV minimale : <span id="alert-ev-label" class="mono">${alertPrefs.evMin > 0 ? `≥ +${alertPrefs.evMin} %` : "Toutes EV détectées (0 %)"}</span></strong>
          <div class="alert-ev-row">
            <input id="alert-ev-min" type="range" min="0" max="20" step="1" value="${esc(alertPrefs.evMin)}" aria-label="EV minimale pour les alertes" />
            <span class="small muted">Recommandé : 0 % (les filtres qualité de chaque stratégie sont déjà appliqués) ou 8–10 % pour ne recevoir que les très gros écarts.</span>
          </div>
        </div>
      </section>

      <div class="alerts-two-col">
        <section class="paper-box alerts-card alerts-card-primary">
          <div class="alerts-card-head">
            <div>
              <div class="section-kicker">Mode A · Recommandé (0 appli · même site fermé)</div>
              <h3>Notifications Push Chrome (téléphone)</h3>
            </div>
            <span class="tag ${wpBadgeCls}">${esc(wpBadgeTxt)}</span>
          </div>

          <div class="small soft">
            Reçois une <strong>vraie notification Chrome</strong> sur ton téléphone <strong>même onglet fermé et écran verrouillé</strong>, toutes les 5 minutes dès qu'un nouveau pari correspond à tes filtres. Zéro appli tierce à installer.
          </div>

          ${wpServerBannerHtml}

          ${iosTip
            ? `<div class="alert-status-banner is-warn"><strong>iPhone / iPad détecté :</strong> touche <strong>Partager</strong> → <strong>Sur l'écran d'accueil</strong>, puis ouvre l'icône <strong>COTES·LAB</strong> pour activer les notifications Push natives.</div>`
            : ""}

          <div class="alerts-actions-row">
            ${!webPushSub
              ? `<button type="button" id="alert-webpush-sub" class="btn-primary" ${webPushBusy ? "disabled" : ""}>📱 Activer les notifications Chrome sur cet appareil</button>`
              : `<button type="button" id="alert-webpush-unsub" class="btn-outline" ${webPushBusy ? "disabled" : ""}>Désabonner cet appareil</button>`}
            <button type="button" id="alert-browser-test" class="btn-subtle">Tester une notification</button>
            ${deferredInstallPrompt
              ? `<button type="button" id="alert-pwa-install" class="btn-outline">📲 Installer l'appli COTES·LAB</button>`
              : ""}
          </div>

          ${webPushFeedback ? `<div class="small ${webPushOk === true ? "pos" : (webPushOk === false ? "neg" : "soft")}">${esc(webPushFeedback)}</div>` : ""}

          ${webPushSub && wpSubJson ? `
            <div class="webpush-sub-box">
              <div class="small">
                <strong>Dernière étape (1 seule fois, 15 s) :</strong> copie cet abonnement Chrome (tes filtres <code>${esc(stratValue || "aucun")}</code>${sportValue ? ` · <code>${esc(sportValue)}</code>` : ""} sont inclus dedans) et enregistre-le dans le Secret GitHub <code>WEBPUSH_SUBSCRIPTIONS</code> :
              </div>
              <textarea id="webpush-sub-text" class="webpush-sub-code" readonly aria-label="Abonnement Web Push Chrome">${esc(wpSubJson)}</textarea>
              <div class="alerts-actions-row">
                <button type="button" class="btn-primary btn-xs" data-copy-val="${esc(wpSubJson)}">📋 Copier l'abonnement Chrome</button>
                <a class="btn-outline btn-xs" href="${REPO_URL}/settings/secrets/actions/new" target="_blank" rel="noopener">Ajouter Secret WEBPUSH_SUBSCRIPTIONS ↗</a>
                <a class="btn-outline btn-xs" href="${REPO_URL}/actions/workflows/tester_alerte.yml" target="_blank" rel="noopener">Tester push site fermé ↗</a>
              </div>
            </div>` : `
            <ol class="lead-steps">
              <li>Clique sur <strong>Activer les notifications Chrome</strong> ci-dessus puis <strong>Autoriser</strong> dans la fenêtre Chrome.</li>
              <li>Copie en 1 clic l'abonnement affiché (il contient déjà tes filtres <strong>Props NBA</strong>) et colle-le une seule fois dans le Secret GitHub <code>WEBPUSH_SUBSCRIPTIONS</code>.</li>
              <li>Ferme Chrome : tu recevras désormais chaque nouveau pari directement dans la barre de notifications de ton téléphone !</li>
            </ol>`}

          ${perm === "denied"
            ? `<div class="alert-status-banner is-warn">Les notifications Chrome sont bloquées pour ce site. Clique sur l'icône cadenas/réglages dans la barre d'adresse Chrome → <strong>Autorisations → Notifications → Autoriser</strong>.</div>`
            : ""}

          <div class="alerts-subdivider">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
              <span class="small soft"><strong>Bonus onglet ouvert (30 s) :</strong> ${alertPrefs.enabled ? "Actif" : "Inactif"}</span>
              <button type="button" id="alert-browser-toggle" class="btn-outline btn-xs">
                ${alertPrefs.enabled ? "Couper alertes onglet ouvert" : "Activer alertes onglet ouvert"}
              </button>
            </div>
            <label class="small" style="display:inline-flex;align-items:center;gap:8px;cursor:pointer">
              <input id="alert-sound-toggle" type="checkbox" ${alertPrefs.sound ? "checked" : ""} />
              <span>Jouer un son discret quand l'onglet est ouvert</span>
            </label>
          </div>
        </section>

        <section class="paper-box alerts-card">
          <div class="alerts-card-head">
            <div>
              <div class="section-kicker">Mode B · Alternatives 24h/24 (optionnel)</div>
              <h3>Autres canaux (ntfy, Telegram, Discord, Pushover)</h3>
            </div>
            <span class="tag ${autresCanaux.length ? "tag-turf" : "tag-archive"}">${autresCanaux.length ? esc(autresCanaux.join(" + ")) : "Optionnel"}</span>
          </div>

          ${serverBannerHtml}

          <div class="alert-channel-tabs">
            <button type="button" class="pill-btn ${tab === "ntfy" ? "active" : ""}" data-alert-channel="ntfy">ntfy · Gratuit</button>
            <button type="button" class="pill-btn ${tab === "telegram" ? "active" : ""}" data-alert-channel="telegram">Telegram</button>
            <button type="button" class="pill-btn ${tab === "discord" ? "active" : ""}" data-alert-channel="discord">Discord</button>
            <button type="button" class="pill-btn ${tab === "pushover" ? "active" : ""}" data-alert-channel="pushover">Pushover</button>
          </div>

          ${channelGuideHtml}

          <div style="border-top:1px solid var(--rule);padding-top:10px">
            <strong class="small">Variables GitHub globales (utilisées par Mode B, ou par Chrome si non incluses) :</strong>
            <div class="env-copy-list">
              ${renderCopyRow("ALERTES_STRATEGIES", stratValue, "var", "Coche au moins une stratégie ci-dessus")}
              ${renderCopyRow("ALERTES_SPORTS", sportValue, "var", "Optionnel — laisser vide pour tous les sports")}
              ${renderCopyRow("ALERTES_EV_MIN", evValue, "var", "Optionnel — 0 % (toutes EV détectées)")}
            </div>
            <div class="alerts-actions-row" style="margin-top:10px">
              <a class="btn-outline btn-xs" href="${REPO_URL}/settings/secrets/actions" target="_blank" rel="noopener">Ouvrir GitHub Secrets ↗</a>
              <a class="btn-outline btn-xs" href="${REPO_URL}/settings/variables/actions" target="_blank" rel="noopener">Ouvrir GitHub Variables ↗</a>
              <a class="btn-outline btn-xs" href="${REPO_URL}/actions/workflows/tester_alerte.yml" target="_blank" rel="noopener">Tester côté GitHub Actions ↗</a>
            </div>
          </div>
        </section>
      </div>

      <section class="paper-box">
        <div class="section-kicker">Aperçu en direct de tes filtres</div>
        <h3 style="margin:2px 0 10px;font-family:var(--font-serif)">Derniers paris qui t'auraient notifié (${matchingParis.length})</h3>

        <div class="kpi-ledger" style="margin-bottom:14px">
          <div class="kpi-cell">
            <div class="kpi-cell-label">Paris correspondants</div>
            <div class="kpi-cell-value">${matchingParis.length}</div>
            <div class="kpi-cell-sub">${matchingEnCours} en cours maintenant</div>
          </div>
          <div class="kpi-cell">
            <div class="kpi-cell-label">Fréquence (7 jours)</div>
            <div class="kpi-cell-value">${avgPerDay.toFixed(1).replace(".", ",")} / j</div>
            <div class="kpi-cell-sub">${recent7d} pari(s) sur les 7 derniers jours</div>
          </div>
          <div class="kpi-cell">
            <div class="kpi-cell-label">ROI de cette sélection</div>
            <div class="kpi-cell-value ${matchingRoi == null ? "muted" : (matchingRoi >= 0 ? "pos" : "neg")}">${matchingRoi == null ? "—" : fmtPct(matchingRoi)}</div>
            <div class="kpi-cell-sub">Sur ${matchingDecides.length} pari(s) réglé(s)</div>
          </div>
          <div class="kpi-cell">
            <div class="kpi-cell-label">Gain papier cumulé</div>
            <div class="kpi-cell-value ${matchingProfit >= 0 ? "pos" : "neg"}">${matchingDecides.length ? fmtEur(matchingProfit) : "—"}</div>
            <div class="kpi-cell-sub">Mise cumulée : ${fmtEur(matchingMise, false)}</div>
          </div>
        </div>

        <div class="desktop-table table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>Détecté</th><th>Stratégie</th><th>Événement</th><th>Pari</th>
                <th>Bookmaker</th><th class="num">Cote</th><th class="num">EV</th><th>Statut</th><th class="num">Profit</th>
              </tr>
            </thead>
            <tbody>
              ${previewRows.map((p) => {
                const fiche = FICHES[p.strategie] || {};
                const prCls = p.profit > 0 ? "pos" : (p.profit < 0 ? "neg" : "muted");
                return `
                  <tr>
                    <td class="mono small muted">${fmtDateParis(p.detecte_le)}</td>
                    <td><a class="tag tag-plan" href="#/strategie/${esc(p.strategie)}">${esc(fiche.titre_court || p.strategie)}</a> ${v2BadgeHtml(p.strategie)}</td>
                    <td><strong>${esc(titrePari(p))}</strong><div class="small muted">${esc(p.ligue || p.sport || "")}</div></td>
                    <td><strong>${esc(libellePari(p))}</strong></td>
                    <td class="small">${esc(p.bookmaker)}</td>
                    <td class="num">${fmtCote(p.cote)}</td>
                    <td class="num">${fmtPct(p.ev)}</td>
                    <td>${tagStatutHtml(p.statut)}</td>
                    <td class="num ${prCls}">${p.profit != null ? fmtEur(p.profit) : "—"}</td>
                  </tr>`;
              }).join("") || `<tr><td colspan="9" class="muted">Aucun pari enregistré ne correspond à ces filtres pour l'instant.</td></tr>`}
            </tbody>
          </table>
        </div>

        <div class="mobile-cards">
          ${previewRows.length
            ? previewRows.map((p) => renderBetCardMobile(p, true)).join("")
            : `<div class="empty-state small soft">Aucun pari enregistré ne correspond à ces filtres pour l'instant.</div>`}
        </div>

        ${alertsLog.length ? `
          <details style="margin-top:14px">
            <summary class="small" style="cursor:pointer;font-weight:600">Historique des alertes navigateur reçues (${alertsLog.length})</summary>
            <ul class="lead-steps" style="margin-top:8px">
              ${alertsLog.slice(0, 10).map((it) => `
                <li><span class="mono muted">${fmtDateParis(it.ts)}</span> — <strong>${esc(it.title)}</strong> · ${esc(String(it.body || "").replace(/\n/g, " — "))}</li>`).join("")}
            </ul>
          </details>` : ""}
      </section>`;
  }

  // ---------- Contrôle des résultats (sources officielles + corrections) ----------
  function renderControleResultats() {
    const regles = PARIS.filter((p) => p.statut && p.statut !== "en_cours");
    const prouves = regles.filter((p) => p.resultat && p.resultat.source);
    const parSource = {};
    prouves.forEach((p) => {
      const k = String(p.resultat.source).split(" (")[0];
      parSource[k] = (parSource[k] || 0) + 1;
    });
    const rev = sante.reverification || {};
    const corrs = (DATA.corrections || []).slice(0, 30);
    const sourcesTxt = Object.entries(parSource).sort((a, b) => b[1] - a[1])
      .map(([k, v]) => `<span class="tag">${esc(k)} · ${v}</span>`).join(" ");
    const lignes = corrs.map((c) => `
      <tr>
        <td class="mono small muted">${fmtDateParis(c.corrige_le)}</td>
        <td><strong>${esc(c.evenement || "")}</strong><div class="small muted">${esc(c.libelle || c.selection || "")}</div></td>
        <td class="mono">${esc(c.score || "")}</td>
        <td>${esc(STATUT_FR[c.ancien_statut] || c.ancien_statut || "")} <span class="mono muted">(${fmtEur(c.ancien_profit)})</span> → <strong>${esc(STATUT_FR[c.nouveau_statut] || c.nouveau_statut || "")}</strong> <span class="mono">(${fmtEur(c.nouveau_profit)})</span></td>
        <td class="small">${c.url && safeUrl(c.url) ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.source || "Source")} ↗</a>` : esc(c.source || "")}</td>
      </tr>`).join("");
    return `
      <section class="paper-box" style="margin-top:18px">
        <div class="section-kicker">Contrôle des résultats</div>
        <h3 style="margin:2px 0 8px;font-family:var(--font-serif)">${prouves.length}/${regles.length} paris réglés avec preuve officielle</h3>
        <div class="small" style="display:flex;gap:6px;flex-wrap:wrap">${sourcesTxt || `<span class="muted">Aucune preuve enregistrée pour l'instant.</span>`}</div>
        ${rev.verifies != null ? `<div class="small soft" style="margin-top:8px">Dernière re-vérification : ${rev.verifies} paris relus, ${rev.confirmes || 0} confirmés, <strong>${rev.corriges || 0} corrigés</strong>, ${rev.introuvables || 0} sans source exploitable.</div>` : ""}
        ${lignes ? `
          <div class="table-scroll" style="margin-top:10px">
            <table class="data-table">
              <thead><tr><th>Corrigé le</th><th>Pari</th><th>Score</th><th>Statut</th><th>Source</th></tr></thead>
              <tbody>${lignes}</tbody>
            </table>
          </div>` : ""}
      </section>`;
  }

  // ---------- Routeur Principal ----------
  const appEl = document.getElementById("app");

  function parseRoute() {
    const raw = (window.location.hash || "#/").slice(1);
    const [pathPart, queryPart] = raw.split("?");
    if (queryPart) {
      const sp = new URLSearchParams(queryPart);
      if (sp.has("q")) {
        state.oppsQ = sp.get("q") || "";
        if (searchInput) searchInput.value = state.oppsQ;
      }
    }
    const clean = pathPart || "/";
    if (clean.startsWith("/strategie/")) {
      return { page: "strategie", param: decodeURIComponent(clean.slice("/strategie/".length)) };
    }
    if (clean === "/opportunites") return { page: "opportunites" };
    if (clean === "/guide-france") return { page: "guide-france" };
    if (clean === "/journal") return { page: "journal" };
    if (clean === "/alertes") return { page: "alertes" };
    if (clean === "/sante") return { page: "sante" };
    return { page: "home" };
  }

  function bindDynamicEvents(route) {
    if (route.page === "home") {
      appEl.querySelectorAll("[data-home-tab]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.homeTab = btn.getAttribute("data-home-tab") || "regles";
          renderPreservingFocus();
        });
      });

      appEl.querySelectorAll("[data-home-strat-grp]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.homeStratGroup = btn.getAttribute("data-home-strat-grp") || "all";
          renderPreservingFocus();
        });
      });

      appEl.querySelectorAll("[data-home-chart]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.homeChartMode = btn.getAttribute("data-home-chart") || "global";
          state.homeActivePoint = null;
          renderPreservingFocus();
        });
      });

      appEl.querySelectorAll("[data-home-feed]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.homeFeedFilter = btn.getAttribute("data-home-feed") || "all";
          state.homeFeedLimit = 6;
          renderPreservingFocus();
        });
      });

      const moreBtn = document.getElementById("home-feed-more");
      if (moreBtn) {
        moreBtn.addEventListener("click", () => {
          state.homeFeedLimit += 10;
          renderPreservingFocus();
        });
      }

      const selectCockpitPoint = (idx) => {
        if (!currentCockpitSeries.length || idx < 0 || idx >= currentCockpitSeries.length) return;
        state.homeActivePoint = idx;
        const item = currentCockpitSeries[idx];
        const insp = document.getElementById("cockpit-inspector");
        if (insp) insp.innerHTML = renderCockpitInspectorHtml(item, currentCockpitSeries.length);

        const hits = appEl.querySelectorAll(".chart-hit");
        let hit = null;
        hits.forEach((hEl) => {
          if (Number(hEl.getAttribute("data-pt-idx")) === idx) hit = hEl;
        });
        if (hit) {
          const px = hit.getAttribute("data-pt-x");
          const py = hit.getAttribute("data-pt-y");
          const crosshair = document.getElementById("cockpit-crosshair");
          const ring = document.getElementById("cockpit-active-ring");
          if (crosshair && px) {
            crosshair.setAttribute("x1", px);
            crosshair.setAttribute("x2", px);
          }
          if (ring && px && py) {
            ring.setAttribute("cx", px);
            ring.setAttribute("cy", py);
            const ptCol = item.delta > 0 ? "var(--turf)" : (item.delta < 0 ? "var(--terracotta)" : "var(--ochre)");
            ring.setAttribute("stroke", ptCol);
          }
        }

        appEl.querySelectorAll("[data-ribbon-idx]").forEach((chip) => {
          chip.classList.toggle("is-active", Number(chip.getAttribute("data-ribbon-idx")) === idx);
        });
      };

      appEl.querySelectorAll(".chart-hit").forEach((el) => {
        const idx = Number(el.getAttribute("data-pt-idx"));
        el.addEventListener("mouseenter", () => selectCockpitPoint(idx));
        el.addEventListener("click", () => selectCockpitPoint(idx));
      });

      const cockpitSvg = typeof appEl.querySelector === "function" ? appEl.querySelector(".cockpit-svg") : null;
      if (cockpitSvg && typeof cockpitSvg.getBoundingClientRect === "function") {
        const handleTouch = (ev) => {
          if (!currentCockpitSeries.length || !ev.touches || !ev.touches[0]) return;
          const rect = cockpitSvg.getBoundingClientRect();
          if (!rect || rect.width <= 0) return;
          const relX = ((ev.touches[0].clientX - rect.left) / rect.width) * 920;
          const ratio = Math.max(0, Math.min(1, (relX - 56) / (920 - 56 - 16)));
          const idx = Math.max(0, Math.min(currentCockpitSeries.length - 1, Math.round(ratio * currentCockpitSeries.length - 0.5)));
          selectCockpitPoint(idx);
        };
        cockpitSvg.addEventListener("touchstart", handleTouch, { passive: true });
        cockpitSvg.addEventListener("touchmove", handleTouch, { passive: true });
      }

      appEl.querySelectorAll("[data-ribbon-idx]").forEach((chip) => {
        const idx = Number(chip.getAttribute("data-ribbon-idx"));
        chip.addEventListener("mouseenter", () => {
          if (state.homeChartMode !== "compare") selectCockpitPoint(idx);
        });
        chip.addEventListener("click", () => {
          if (state.homeChartMode === "compare") {
            state.homeChartMode = "global";
            state.homeActivePoint = idx;
            renderPreservingFocus();
          } else {
            selectCockpitPoint(idx);
          }
        });
      });
    }

    if (route.page === "strategie") {
      appEl.querySelectorAll("[data-strat-tab]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.stratTab = btn.getAttribute("data-strat-tab") || "live";
          renderPreservingFocus();
        });
      });

      if (isFdjStrat(route.param || (STRATS[0] && STRATS[0].id))) {
        appEl.querySelectorAll("[data-fdj-op]").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.fdjOpFilter = btn.getAttribute("data-fdj-op") || "all";
            state.fdjGridKey = null;
            state.fdjComboIdx = 0;
            renderPreservingFocus();
          });
        });
        appEl.querySelectorAll("[data-fdj-grid]").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.fdjGridKey = btn.getAttribute("data-fdj-grid");
            state.fdjComboIdx = 0;
            renderPreservingFocus();
          });
        });
        appEl.querySelectorAll("[data-fdj-combo]").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.fdjComboIdx = Number(btn.getAttribute("data-fdj-combo") || 0);
            renderPreservingFocus();
          });
        });
      }
    }

    if (route.page === "opportunites") {
      const rerenderResults = () => {
        const filtered = getFilteredOpps();
        const box = document.getElementById("radar-results");
        if (box) {
          box.innerHTML = filtered.length
            ? `<div class="opps-list">${filtered.slice(0, 150).map((o) => renderOppCard(o, false)).join("")}</div>`
            : `<div class="empty-state small soft">Aucune opportunité ne correspond aux filtres sélectionnés.</div>`;
        }
        const h2 = typeof appEl.querySelector === "function" ? appEl.querySelector(".section-header h2") : null;
        if (h2) h2.textContent = `Radar en direct · ${filtered.length} opportunité${filtered.length > 1 ? "s" : ""}`;
      };

      const rq = document.getElementById("radar-q");
      if (rq) rq.addEventListener("input", () => { state.oppsQ = rq.value; if (searchInput) searchInput.value = rq.value; rerenderResults(); });
      const rs = document.getElementById("radar-strat");
      if (rs) rs.addEventListener("change", () => { state.oppsStrat = rs.value; rerenderResults(); });
      const rsp = document.getElementById("radar-sport");
      if (rsp) rsp.addEventListener("change", () => { state.oppsSport = rsp.value; rerenderResults(); });
      const rbk = document.getElementById("radar-book");
      if (rbk) rbk.addEventListener("change", () => { state.oppsBook = rbk.value; rerenderResults(); });
      const rev = document.getElementById("radar-ev");
      if (rev) rev.addEventListener("input", () => {
        state.oppsMinEv = Number(rev.value || 0);
        const lbl = document.getElementById("radar-ev-val");
        if (lbl) lbl.textContent = `${state.oppsMinEv}%`;
        rerenderResults();
      });
      const rzl = document.getElementById("radar-zero");
      if (rzl) rzl.addEventListener("change", () => {
        state.oppsZeroLimit = rzl.checked;
        const qz = document.getElementById("radar-quick-zero");
        if (qz) qz.classList.toggle("active", state.oppsZeroLimit);
        rerenderResults();
      });
      const rso = document.getElementById("radar-sort");
      if (rso) rso.addEventListener("change", () => { state.oppsSort = rso.value; rerenderResults(); });

      const qZero = document.getElementById("radar-quick-zero");
      if (qZero) qZero.addEventListener("click", () => {
        state.oppsZeroLimit = !state.oppsZeroLimit;
        renderPreservingFocus();
      });
      const qEv5 = document.getElementById("radar-quick-ev5");
      if (qEv5) qEv5.addEventListener("click", () => {
        state.oppsMinEv = state.oppsMinEv >= 5 ? 0 : 5;
        renderPreservingFocus();
      });
      const qV2 = document.getElementById("radar-quick-v2");
      if (qV2) qV2.addEventListener("click", () => {
        state.oppsOnlyV2 = !state.oppsOnlyV2;
        renderPreservingFocus();
      });
      const fTog = document.getElementById("radar-filters-toggle");
      if (fTog) fTog.addEventListener("click", () => {
        state.radarFiltersOpen = !state.radarFiltersOpen;
        const box = document.getElementById("radar-advanced-box");
        if (box) box.classList.toggle("is-open", state.radarFiltersOpen);
        fTog.classList.toggle("active", state.radarFiltersOpen);
      });
    }

    if (route.page === "guide-france") {
      appEl.querySelectorAll("[data-guide-tab]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.guideTab = btn.getAttribute("data-guide-tab") || "anj";
          renderPreservingFocus();
        });
      });
      appEl.querySelectorAll("[data-gf]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.guideFilter = btn.getAttribute("data-gf") || "all";
          renderPreservingFocus();
        });
      });
    }

    if (route.page === "journal") {
      const exp = document.getElementById("export-csv-btn");
      if (exp) exp.addEventListener("click", exportJournalCsv);

      appEl.querySelectorAll("[data-journal-status]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const stVal = btn.getAttribute("data-journal-status") || "";
          state.journalStatus = state.journalStatus === stVal ? "" : stVal;
          state.journalLimit = 30;
          renderPreservingFocus();
        });
      });

      const jMore = document.getElementById("journal-load-more");
      if (jMore) {
        jMore.addEventListener("click", () => {
          state.journalLimit += 30;
          renderPreservingFocus();
        });
      }

      const jq = document.getElementById("journal-q");
      const js = document.getElementById("journal-strat");
      const jst = document.getElementById("journal-status");
      if (jq) jq.addEventListener("input", () => {
        state.journalQ = jq.value;
        state.journalLimit = 30;
        renderPreservingFocus();
      });
      if (js) js.addEventListener("change", () => { state.journalStrat = js.value; state.journalLimit = 30; renderPreservingFocus(); });
      if (jst) jst.addEventListener("change", () => { state.journalStatus = jst.value; state.journalLimit = 30; renderPreservingFocus(); });
    }

    if (route.page === "alertes") {
      appEl.querySelectorAll("[data-alert-preset]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const key = btn.getAttribute("data-alert-preset");
          const pr = ALERT_PRESETS[key];
          if (!pr) return;
          alertPrefs.strategies = pr.strategies.slice();
          alertPrefs.sports = pr.sports.slice();
          alertPrefs.evMin = pr.evMin;
          saveAlertPrefs();
          renderPreservingFocus();
        });
      });

      appEl.querySelectorAll("[data-alert-strat]").forEach((btn) => {
        btn.addEventListener("click", () => {
          if (alertPrefs.strategies.includes("actives")) {
            alertPrefs.strategies = ["props_us_v2", "props_us"];
          } else {
            alertPrefs.strategies = ["actives"];
          }
          saveAlertPrefs();
          renderPreservingFocus();
        });
      });

      appEl.querySelectorAll("[data-alert-strat-cb]").forEach((cb) => {
        cb.addEventListener("change", () => {
          const sid = cb.getAttribute("data-alert-strat-cb");
          if (!sid) return;
          let list = alertPrefs.strategies.slice();
          if (list.includes("actives") || list.includes("toutes")) {
            list = activeStrats().map((s) => s.id);
          }
          if (cb.checked) {
            if (!list.includes(sid)) list.push(sid);
          } else {
            list = list.filter((x) => x !== sid);
          }
          alertPrefs.strategies = list;
          saveAlertPrefs();
          renderPreservingFocus();
        });
      });

      appEl.querySelectorAll("[data-alert-sport]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const sp = btn.getAttribute("data-alert-sport");
          if (!sp) return;
          if (sp === "__clear__") {
            alertPrefs.sports = [];
          } else if (alertPrefs.sports.includes(sp)) {
            alertPrefs.sports = alertPrefs.sports.filter((x) => x !== sp);
          } else {
            alertPrefs.sports = [...alertPrefs.sports, sp];
          }
          saveAlertPrefs();
          renderPreservingFocus();
        });
      });

      const evInput = document.getElementById("alert-ev-min");
      if (evInput) {
        evInput.addEventListener("input", () => {
          alertPrefs.evMin = Math.max(0, Math.min(20, Number(evInput.value) || 0));
          saveAlertPrefs();
          renderPreservingFocus();
        });
      }

      const wpSubBtn = document.getElementById("alert-webpush-sub");
      if (wpSubBtn) {
        wpSubBtn.addEventListener("click", () => { subscribeChromeWebPush(); });
      }
      const wpUnsubBtn = document.getElementById("alert-webpush-unsub");
      if (wpUnsubBtn) {
        wpUnsubBtn.addEventListener("click", () => { unsubscribeChromeWebPush(); });
      }

      const soundCb = document.getElementById("alert-sound-toggle");
      if (soundCb) {
        soundCb.addEventListener("change", () => {
          alertPrefs.sound = Boolean(soundCb.checked);
          saveAlertPrefs();
        });
      }

      const toggleBtn = document.getElementById("alert-browser-toggle");
      if (toggleBtn) {
        toggleBtn.addEventListener("click", async () => {
          if (alertPrefs.enabled) {
            alertPrefs.enabled = false;
            saveAlertPrefs();
            updateAlertsIndicator();
            renderPreservingFocus();
            return;
          }
          if (typeof window.Notification === "function" && window.Notification.permission === "default" && typeof window.Notification.requestPermission === "function") {
            try { await window.Notification.requestPermission(); } catch (_) { /* noop */ }
          }
          alertPrefs.enabled = true;
          saveAlertPrefs();
          updateAlertsIndicator();
          renderPreservingFocus();
        });
      }

      const pwaInstallBtn = document.getElementById("alert-pwa-install");
      if (pwaInstallBtn) {
        pwaInstallBtn.addEventListener("click", async () => {
          if (!deferredInstallPrompt) return;
          try {
            await deferredInstallPrompt.prompt();
            await deferredInstallPrompt.userChoice;
          } catch (_) { /* noop */ }
          deferredInstallPrompt = null;
          renderPreservingFocus();
        });
      }

      const testBrowserBtn = document.getElementById("alert-browser-test");
      if (testBrowserBtn) {
        testBrowserBtn.addEventListener("click", async () => {
          if (typeof window.Notification === "function" && window.Notification.permission === "default" && typeof window.Notification.requestPermission === "function") {
            try { await window.Notification.requestPermission(); } catch (_) { /* noop */ }
          }
          if (!swReg && isWebPushSupported()) {
            await ensureServiceWorker();
          }
          notifyNewBets([{
            id: `test-browser-${Date.now()}`,
            strategie: "props_us_v2",
            sport: "basket",
            ligue: "NBA",
            evenement: "Boston Celtics - Denver Nuggets",
            libelle: "Nikola Jokic — Plus de 11,5 rebonds",
            bookmaker: "Unibet FR",
            cote: 2.15,
            mise: 11.5,
            ev: 0.1438,
            debut: new Date().toISOString(),
          }], { forceTest: true });
          renderPreservingFocus();
        });
      }

      appEl.querySelectorAll("[data-alert-channel]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const ch = btn.getAttribute("data-alert-channel") || "ntfy";
          alertPrefs.channelTab = ch;
          saveAlertPrefs();
          renderPreservingFocus();
        });
      });

      const topicInput = document.getElementById("alert-ntfy-topic");
      if (topicInput) {
        topicInput.addEventListener("input", () => {
          alertPrefs.ntfyTopic = topicInput.value.trim();
          ntfyTestFeedback = "";
          saveAlertPrefs();
          renderPreservingFocus();
        });
      }

      const genBtn = document.getElementById("alert-ntfy-gen");
      if (genBtn) {
        genBtn.addEventListener("click", () => {
          alertPrefs.ntfyTopic = generateRandomTopic();
          ntfyTestFeedback = "";
          saveAlertPrefs();
          renderPreservingFocus();
        });
      }

      const ntfyTestBtn = document.getElementById("alert-ntfy-test");
      if (ntfyTestBtn) {
        ntfyTestBtn.addEventListener("click", async () => {
          const topic = String((topicInput && topicInput.value) || alertPrefs.ntfyTopic || "").trim();
          if (!/^[A-Za-z0-9_-]{4,64}$/.test(topic)) {
            ntfyTestOk = false;
            ntfyTestFeedback = "Topic invalide (4 à 64 caractères : lettres, chiffres, - ou _).";
            renderPreservingFocus();
            return;
          }
          alertPrefs.ntfyTopic = topic;
          saveAlertPrefs();
          if (typeof window.fetch !== "function") {
            ntfyTestOk = false;
            ntfyTestFeedback = "Test réseau indisponible hors navigateur.";
            renderPreservingFocus();
            return;
          }
          ntfyTestOk = null;
          ntfyTestFeedback = "Envoi du test sur ntfy.sh…";
          renderPreservingFocus();
          try {
            const resp = await window.fetch("https://ntfy.sh", {
              method: "POST",
              body: JSON.stringify({
                topic,
                title: "🏀 @2.15 · Mise 12 € · Unibet",
                message: "Nikola Jokic +11,5 rebonds · EV +14,4 %\nProps US V2 · Boston Celtics - Denver Nuggets · NBA\nTest COTES·LAB : tes notifications téléphone fonctionnent !",
                click: `${PUBLIC_SITE_URL}#/strategie/props_us_v2`,
                tags: ["basketball", "chart_with_upwards_trend"],
                priority: 4,
              }),
            });
            if (resp.ok) {
              ntfyTestOk = true;
              ntfyTestFeedback = `Notification envoyée sur le topic « ${topic} » ! Vérifie ton téléphone.`;
            } else {
              ntfyTestOk = false;
              ntfyTestFeedback = `Échec ntfy (HTTP ${resp.status}). Vérifie le nom du topic.`;
            }
          } catch (_) {
            ntfyTestOk = false;
            ntfyTestFeedback = "Impossible de joindre ntfy.sh depuis ce navigateur.";
          }
          renderPreservingFocus();
        });
      }

      appEl.querySelectorAll("[data-copy-val]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const val = btn.getAttribute("data-copy-val") || "";
          if (!val) return;
          let copied = false;
          try {
            if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
              await navigator.clipboard.writeText(val);
              copied = true;
            }
          } catch (_) { /* fallback below */ }
          if (!copied) {
            const ta = document.getElementById("webpush-sub-text");
            if (ta && typeof ta.select === "function") {
              try {
                ta.select();
                if (typeof document.execCommand === "function") copied = document.execCommand("copy");
              } catch (_) { /* noop */ }
            }
          }
          if (copied) {
            const old = btn.textContent;
            btn.textContent = "Copié ✓";
            setTimeout(() => { btn.textContent = old; }, 1600);
          }
        });
      });
    }
  }

  function render() {
    const route = parseRoute();
    const routeKey = `${route.page}:${route.param || ""}`;
    const routeChanged = routeKey !== prevRouteKey;
    if (routeChanged) {
      if (route.page === "strategie") state.stratTab = "live";
      prevRouteKey = routeKey;
      if (mastheadEl) mastheadEl.classList.remove("is-search-open");
      if (mobileSearchBtn) mobileSearchBtn.setAttribute("aria-expanded", "false");
    }

    document.querySelectorAll("#main-nav .nav-link").forEach((lnk) => {
      lnk.classList.toggle("active", lnk.getAttribute("data-route") === route.page);
    });
    document.querySelectorAll("#mobile-tabbar .mobile-tab").forEach((lnk) => {
      lnk.classList.toggle("active", lnk.getAttribute("data-route") === route.page);
    });

    if (route.page === "strategie") {
      appEl.innerHTML = renderStrategie(route.param);
    } else if (route.page === "opportunites") {
      appEl.innerHTML = renderOpportunites();
    } else if (route.page === "guide-france") {
      appEl.innerHTML = renderGuideFrance();
    } else if (route.page === "journal") {
      appEl.innerHTML = renderJournal();
    } else if (route.page === "alertes") {
      appEl.innerHTML = renderAlertes();
    } else if (route.page === "sante") {
      appEl.innerHTML = renderSante();
    } else {
      appEl.innerHTML = renderHome();
    }

    bindDynamicEvents(route);
  }

  function renderPreservingFocus() {
    const sx = window.scrollX || 0;
    const sy = window.scrollY || 0;
    const active = document.activeElement;
    const focusId = active && active.id ? active.id : null;
    const selStart = active && typeof active.selectionStart === "number" ? active.selectionStart : null;
    const selEnd = active && typeof active.selectionEnd === "number" ? active.selectionEnd : null;

    render();

    if (focusId) {
      const el = document.getElementById(focusId);
      if (el && typeof el.focus === "function") {
        el.focus({ preventScroll: true });
        if (selStart != null && selEnd != null && typeof el.setSelectionRange === "function") {
          try {
            el.setSelectionRange(selStart, selEnd);
          } catch (_) { /* noop */ }
        }
      }
    }
    window.scrollTo(sx, sy);
  }

  let isChecking = false;

  async function checkForUpdates(force = false) {
    if (window.location.protocol !== "http:" && window.location.protocol !== "https:") return;
    if (isChecking || typeof window.fetch !== "function") return;
    isChecking = true;
    if (refreshBtn) {
      refreshBtn.classList.add("is-loading");
      refreshBtn.disabled = true;
    }
    try {
      const respVer = await window.fetch(`./version.json?t=${Date.now()}`, { cache: "no-store" });
      if (!respVer.ok) return;
      const ver = await respVer.json();
      const cycleDiffere = Boolean(ver && ver.dernier_cycle && ver.dernier_cycle !== sante.dernier_cycle);
      if (force || cycleDiffere) {
        const respData = await window.fetch(`./data.json?t=${Date.now()}`, { cache: "no-store" });
        if (respData.ok) {
          const fresh = await respData.json();
          if (fresh && typeof fresh === "object") {
            const freshParis = Array.isArray(fresh.paris) ? fresh.paris : [];
            const newlyDetected = freshParis.filter((p) => p && p.id && !seenBetIds.has(p.id) && p.statut === "en_cours");
            freshParis.forEach((p) => { if (p && p.id) seenBetIds.add(p.id); });

            hydrateData(fresh);
            updateTicker(true);
            updateAlertsIndicator();
            if (alertPrefs.enabled && newlyDetected.length) {
              const matched = newlyDetected.filter((p) => betMatchesAlertPrefs(p, alertPrefs));
              if (matched.length) notifyNewBets(matched);
            }
            renderPreservingFocus();
            return;
          }
        }
      }
      updateTicker(force);
    } catch (_) {
      // Silencieux hors ligne ou fichier absent en local
    } finally {
      isChecking = false;
      if (refreshBtn) {
        refreshBtn.classList.remove("is-loading");
        refreshBtn.disabled = false;
      }
    }
  }

  if (refreshBtn) {
    refreshBtn.addEventListener("click", () => checkForUpdates(true));
  }

  window.addEventListener("hashchange", () => {
    render();
    window.scrollTo(0, 0);
  });
  render();

  checkForUpdates(false);
  window.setInterval(() => updateTicker(false), 30000);
  window.setInterval(() => checkForUpdates(false), 30000);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      updateTicker(false);
      checkForUpdates(false);
    }
  });
}());
