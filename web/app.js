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
    { id: "mutualise", titre: "I · Jeux mutualisés — Zéro limitation de compte", desc: "Tu joues contre les autres parieurs, jamais contre la limite d'un trader bookmaker." },
    { id: "modeles", titre: "II · Modèles mathématiques & marchés dérivés", desc: "Recalcul du juste prix à partir de Pinnacle et des livres américains (FanDuel / DraftKings)." },
    { id: "regles_info", titre: "III · Règles françaises, Live aux pauses & Information", desc: "Avantages structurels (Winamax +2 buts, Super Sub), pauses chrono bloqué et forfaits récents." },
  ];

  const PALETTE = ["#146346", "#c8431a", "#1d4b7a", "#8f5804", "#7b2cbf", "#0f766e", "#b45309", "#334155", "#be123c"];

  const state = {
    fdjOpFilter: "all",
    fdjGridKey: null,
    fdjComboIdx: 0,
    oppsQ: "",
    oppsStrat: "",
    oppsSport: "",
    oppsBook: "",
    oppsMinEv: 0,
    oppsZeroLimit: false,
    oppsSort: "ev",
    guideFilter: "all",
    journalStrat: "",
    journalStatus: "",
    journalQ: "",
  };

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
    if (st === "En collecte" || st === "en_cours") {
      return `<span class="tag tag-ochre">${esc(st === "en_cours" ? "En cours" : st)}</span>`;
    }
    return `<span class="tag">${esc(st || "—")}</span>`;
  }

  function oppsCountFor(stratId) {
    return OPPS.filter((o) => o.strategie === stratId).length;
  }

  // ---------- Thème Papier / Encre ----------
  const themeBtn = document.getElementById("theme-toggle");
  const themeLbl = document.getElementById("theme-label");
  function applyTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    localStorage.setItem("cotes-lab-theme", t);
    themeLbl.textContent = t === "ink" ? "Mode Papier" : "Mode Encre";
  }
  applyTheme(localStorage.getItem("cotes-lab-theme") === "ink" ? "ink" : "paper");
  themeBtn.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    applyTheme(cur === "ink" ? "paper" : "ink");
  });

  // ---------- Masthead Metadata ----------
  const tickerEl = document.getElementById("cycle-ticker");
  const navOppsCountEl = document.getElementById("nav-opps-count");
  const refreshBtn = document.getElementById("refresh-btn");
  let freshTimer = null;

  function updateTicker(justUpdated = false) {
    const nbOk = srcs.filter((s) => s.ok).length;
    if (tickerEl) {
      if (sante.dernier_cycle) {
        const ts = Date.parse(sante.dernier_cycle);
        const ageMin = Number.isNaN(ts) ? 0 : Math.max(0, Math.floor((Date.now() - ts) / 60000));
        const ageTxt = fmtAgeRelatif(sante.dernier_cycle);
        tickerEl.textContent = `${fmtDateParis(sante.dernier_cycle)}${ageTxt ? ` (${ageTxt})` : ""} · ${nbOk}/${srcs.length || 0} sources · ${sante.duree_s || 0}s`;
        tickerEl.classList.toggle("is-stale", ageMin >= 25);
      } else {
        tickerEl.textContent = "En attente du 1er cycle";
        tickerEl.classList.remove("is-stale");
      }
      if (justUpdated) {
        tickerEl.classList.add("is-fresh");
        if (freshTimer) clearTimeout(freshTimer);
        freshTimer = setTimeout(() => tickerEl.classList.remove("is-fresh"), 3500);
      }
    }
    if (navOppsCountEl) {
      navOppsCountEl.textContent = String(OPPS.length);
    }
  }

  updateTicker(false);

  // ---------- Recherche globale (/) ----------
  const searchForm = document.getElementById("global-search-form");
  const searchInput = document.getElementById("global-search-input");
  searchForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = searchInput.value.trim();
    state.oppsQ = q;
    window.location.hash = q ? `#/opportunites?q=${encodeURIComponent(q)}` : "#/opportunites";
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes((document.activeElement || {}).tagName)) {
      e.preventDefault();
      searchInput.focus();
    }
  });

  // ---------- Graphique SVG réutilisable ----------
  function renderCurvesSvg(stratsList) {
    const active = stratsList.filter((s) => Array.isArray(s.courbe) && s.courbe.length > 1);
    if (!active.length) {
      return `
        <div class="empty-state small soft">
          <strong>Aucune courbe tracée pour l'instant :</strong> les premiers matchs / grilles ou courses PMU ne sont pas encore terminés et réglés.
          Dès qu'un pari passe de <em>En cours</em> à <em>Gagné</em> ou <em>Perdu</em>, la courbe d'évolution sur 1 000 € apparaît automatiquement ici.
        </div>`;
    }
    const W = 900;
    const H = 230;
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

  // ---------- Carte opportunité réutilisable ----------
  function renderOppCard(o, compact = false) {
    const fiche = FICHES[o.strategie] || {};
    const stratNom = fiche.titre_court || (STRAT_MAP[o.strategie] && STRAT_MAP[o.strategie].nom) || o.strategie;
    const zeroLimit = o.strategie === "mutualise_fdj" || o.strategie === "mutualise_pmu_turf";
    const isEp2 = o.marche === "EARLY_PAYOUT_2BUTS";
    const isTurf = o.strategie === "mutualise_pmu_turf";

    let visualExtra = "";
    if (isEp2 && o.p_win != null && o.p_ep2 != null) {
      const pw = Number(o.p_win) * 100;
      const bonus = Math.max(0, Number(o.bonus_ep || (o.p_ep2 - o.p_win))) * 100;
      const impl = (100 / Math.max(1.01, Number(o.cote || 2)));
      visualExtra = `
        <div class="ep-meter">
          <div class="small muted" style="display:flex;justify-content:space-between;margin-bottom:4px">
            <span>Proba victoire <strong>${pw.toFixed(1)}%</strong> + Bonus EP+2 <strong class="pos">+${bonus.toFixed(1)} pts</strong></span>
            <span class="mono">Seuil cote : ${impl.toFixed(1)}%</span>
          </div>
          <div class="ep-bar" title="Bleu = victoire finale · Vert = bonus +2 buts d'avance">
            <div class="ep-win-seg" style="width:${Math.min(100, pw).toFixed(1)}%"></div>
            <div class="ep-bonus-seg" style="width:${Math.min(100 - pw, bonus).toFixed(1)}%"></div>
          </div>
        </div>`;
    } else if (isTurf) {
      const cref = o.cote_ref ? `${fmtCote(o.cote_ref)} → ` : "";
      const chg = o.ratio_chute ? ` (×${Number(o.ratio_chute).toFixed(2)})` : "";
      const hp = o.p_place_harville ? `Harville Placé : ${(Number(o.p_place_harville) * 100).toFixed(1)} %` : "";
      visualExtra = `
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <span class="turf-drop">Chute : ${esc(cref)}${fmtCote(o.cote)}${esc(chg)}</span>
          ${o.grosse_prise ? `<span class="tag tag-terra">Grosse Prise PMU</span>` : ""}
          ${hp ? `<span class="tag tag-turf">${esc(hp)}</span>` : ""}
          ${o.minutes_avant_depart != null ? `<span class="tag">Départ ~${Math.round(o.minutes_avant_depart)} min</span>` : ""}
        </div>`;
    }

    const compList = Array.isArray(o.comparaison_books) ? o.comparaison_books : [];
    const compHtml = compList.length >= 2 ? `
      <div class="book-compare" title="Comparaison en direct entre opérateurs ANJ (la meilleure cote est retenue)">
        <span class="book-compare-label">Comparateur FR :</span>
        ${compList.slice(0, 5).map((c, idx) => {
          const evSign = Number(c.ev || 0) >= 0 ? "+" : "";
          const evCote = `${fmtCote(c.cote)} (${evSign}${(Number(c.ev || 0) * 100).toFixed(1)}%)`;
          return `<span class="book-pill ${idx === 0 ? "best" : ""}">${idx === 0 ? "★ " : ""}${esc(c.bookmaker)} ${evCote}</span>`;
        }).join("")}
      </div>` : "";

    return `
      <article class="opp-card">
        <div class="opp-head">
          <div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:5px">
              <a class="tag tag-plan" href="#/strategie/${esc(o.strategie)}">${esc(stratNom)}</a>
              ${zeroLimit ? `<span class="tag tag-turf">Zéro limitation</span>` : ""}
              <span class="tag">${esc(o.bookmaker)}</span>
            </div>
            <div class="opp-match">${esc(o.match_nom)}</div>
            <div class="small muted">${esc(o.ligue || o.sport || "")} · Départ : ${fmtDateParis(o.debut)}</div>
          </div>
          <div style="text-align:right">
            <div class="mono pos" style="font-size:17px">${fmtPct(o.ev)}</div>
            <div class="small muted">EV estimée</div>
          </div>
        </div>

        <div class="opp-numbers">
          <div><div class="mini-stat-label">Pari</div><div class="small"><strong>${esc(o.selection)}</strong></div></div>
          <div><div class="mini-stat-label">Meilleure cote (${esc(o.bookmaker)})</div><div class="mini-stat-val">${fmtCote(o.cote)}</div></div>
          <div><div class="mini-stat-label">Cote juste</div><div class="mini-stat-val muted">${fmtCote(o.cote_juste)}</div></div>
          <div><div class="mini-stat-label">Mise papier</div><div class="mini-stat-val">${fmtEur(o.mise, false)}</div></div>
        </div>

        ${compHtml}

        ${visualExtra}

        ${o.explication_simple ? `<div class="small soft">${esc(o.explication_simple)}</div>` : ""}

        ${!compact && o.comment_jouer ? `
          <details>
            <summary class="small" style="cursor:pointer;font-weight:700;color:var(--turf)">Comment jouer ce coup en France →</summary>
            <div class="how-to-box" style="margin-top:6px">
              <div>${esc(o.comment_jouer)}</div>
              <div class="small muted mono" style="margin-top:5px">${esc(o.note)}</div>
            </div>
          </details>` : ""}

        ${compact ? `<div style="display:flex;justify-content:space-between;align-items:center">
          <span class="small muted mono">${esc(o.note)}</span>
          <a class="small" style="font-weight:700;color:var(--terracotta)" href="#/strategie/${esc(o.strategie)}">Voir fiche →</a>
        </div>` : ""}
      </article>`;
  }

  // ---------- Reconstitution bulletin FDJ Loto Foot & Winamax Grilles ----------
  function buildFdjGridGroups() {
    const gridOpps = OPPS.filter((o) => o.strategie === "mutualise_fdj");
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

  function renderFdjTicketExplorer() {
    const allGroups = buildFdjGridGroups();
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
      <div class="fdj-tabs" style="margin-bottom:4px">
        <button type="button" class="fdj-combo-btn ${state.fdjOpFilter === "all" ? "active" : ""}" data-fdj-op="all">Toutes (${allGroups.length})</button>
        <button type="button" class="fdj-combo-btn ${state.fdjOpFilter === "FDJ" ? "active" : ""}" data-fdj-op="FDJ">FDJ Loto Foot (${nbFdj})</button>
        <button type="button" class="fdj-combo-btn ${state.fdjOpFilter === "Winamax" ? "active" : ""}" data-fdj-op="Winamax">Winamax Grilles (${nbWina})</button>
      </div>`;

    const gridButtons = visibleGroups.map((g) => {
      const opTag = g.operateur === "Winamax"
        ? `<span class="tag tag-terra" style="font-size:10px;padding:1px 5px">WINAMAX</span>`
        : `<span class="tag tag-plan" style="font-size:10px;padding:1px 5px">FDJ</span>`;
      const repTag = g.report > 0
        ? ` <span class="tag tag-turf" style="font-size:10px;padding:1px 5px">Report +${fmtIntEur(g.report)}</span>`
        : "";
      return `
        <button type="button" class="fdj-tab-btn ${g.key === curGrid.key ? "active" : ""}" data-fdj-grid="${esc(g.key)}">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">${opTag}<span>${esc(g.produit)} #${esc(g.grid_number)}</span>${repTag}</div>
          <div class="small" style="opacity:0.8;margin-top:3px">${g.combos.length} grilles · fin ${fmtDateParis(g.debut)}</div>
        </button>`;
    }).join("");

    const comboButtons = combos.map((c, idx) => `
      <button type="button" class="fdj-combo-btn ${idx === state.fdjComboIdx ? "active" : ""}" data-fdj-combo="${idx}">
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
              <span style="width:52px;color:var(--plan)">Pinnacle</span>
              <div class="bar-track"><div class="bar-pin" style="width:${Math.min(100, pSel * 100).toFixed(0)}%"></div></div>
              <span style="width:36px;text-align:right">${(pSel * 100).toFixed(0)}%</span>
            </div>` : `<div class="small muted">${isWina ? "Cote Winamax sans marge" : "Hors Pinnacle (neutre)"}</div>`}
          <div class="bar-line">
            <span style="width:52px">Public</span>
            <div class="bar-track"><div class="bar-pub" style="width:${Math.min(100, qSel * 100).toFixed(0)}%"></div></div>
            <span style="width:36px;text-align:right">${(qSel * 100).toFixed(0)}%</span>
          </div>
        </div>` : `<span class="small muted">—</span>`;

      const matchTitle = r.exterieur ? `${esc(r.domicile)} — ${esc(r.exterieur)}` : esc(r.domicile);
      return `
        <tr>
          <td class="mono muted">${r.num}</td>
          <td>
            <div><strong>${matchTitle}</strong></div>
            <div class="small muted">${r.debut ? fmtDateParis(r.debut) : ""}${r.handicap ? ` · Handicap ${esc(r.handicap)}` : ""}</div>
          </td>
          <td><div class="sign-boxes">${box("1")}${box("N")}${box("2")}</div></td>
          <td>${barsHtml}</td>
          <td class="mono">
            ${ratio != null
              ? (isContrarian
                ? `<span class="tag tag-terra">Contrarien ×${ratio.toFixed(2)}</span>`
                : `<span class="muted">×${ratio.toFixed(2)}</span>`)
              : `<span class="muted">—</span>`}
          </td>
        </tr>`;
    }).join("");

    const kickerTxt = isWina
      ? `Winamax ${curGrid.produit} n°${curGrid.grid_number} · En ligne${curGrid.source_tendance ? ` · ${curGrid.source_tendance}` : ""}`
      : `${curGrid.produit} #${curGrid.grid_number} · Parions Sport Point de Vente`;

    const winaMetaBar = isWina ? `
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:6px">
        <span class="tag">Garanti : ${fmtIntEur(curGrid.pactole)}</span>
        ${curGrid.mises_nettes != null ? `<span class="tag">Mises actuelles : ${fmtEur(curGrid.mises_nettes, false)}</span>` : ""}
        ${curGrid.report > 0 ? `<span class="tag tag-turf">Report ajouté : +${fmtIntEur(curGrid.report)}</span>` : ""}
      </div>` : "";

    return `
      <div class="fdj-controls">
        ${opFilters}
        <div class="small muted"><strong>1. Choisir une grille ouverte (${isWina ? "Winamax / FDJ" : "FDJ / Winamax"}) :</strong></div>
        <div class="fdj-tabs">${gridButtons}</div>
        <div class="small muted" style="margin-top:4px"><strong>2. Choisir l'une des combinaisons mathématiques recommandées (1 € la grille simple) :</strong></div>
        <div class="fdj-tabs">${comboButtons}</div>
      </div>

      <div class="ticket-shell">
        <div class="ticket-banner">
          <div>
            <div class="section-kicker">${esc(kickerTxt)}</div>
            <div style="font-family:var(--font-serif);font-size:20px;font-weight:700">${esc(curCombo.selection)}</div>
            <div class="small soft">${esc(curCombo.explication_simple || curCombo.note || "")}</div>
            ${winaMetaBar}
          </div>
          <div style="text-align:right">
            <div class="mono pos" style="font-size:20px">EV ${fmtPct(curCombo.ev)}</div>
            <div class="small muted mono">${esc(curCombo.note)}</div>
          </div>
        </div>

        <div style="overflow-x:auto">
          <table class="ticket-row-list">
            <thead>
              <tr>
                <th>#</th>
                <th>Rencontre</th>
                <th>Bulletin (orange = choix contrarien)</th>
                <th>Probabilité réelle (Pinnacle) vs Public ${isWina ? "Winamax" : "FDJ"}</th>
                <th>Ratio P/Q du signe</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      </div>

      <div class="how-to-box" style="margin-top:12px">
        <strong>Comment valider en France :</strong> ${esc(curCombo.comment_jouer || "")}
        <span class="soft"> (Les cases en <strong style="color:var(--terracotta)">terracotta</strong> montrent exactement les résultats où la foule sous-estime fortement un nul ou un outsider par rapport à Pinnacle.)</span>
      </div>`;
  }

  // ---------- Vue 1 : Accueil « Comprendre en 30 secondes » ----------
  function renderHome() {
    const gl = (DATA.bilan && DATA.bilan.global) || {};
    const topOpps = [...OPPS].sort((a, b) => Number(b.ev || 0) - Number(a.ev || 0)).slice(0, 6);

    const shelvesHtml = GROUP_ORDER.map((grp) => {
      const cards = STRATS.filter((s) => {
        const f = FICHES[s.id] || {};
        return (f.groupe || "modeles") === grp.id;
      }).map((s) => {
        const f = FICHES[s.id] || {};
        const nbOpps = oppsCountFor(s.id);
        const gainCls = s.gain_net > 0 ? "pos" : (s.gain_net < 0 ? "neg" : "muted");
        const limClass = (f.risque_limitation_niveau || 2) === 1 ? "tag-turf" : ((f.risque_limitation_niveau || 2) === 2 ? "tag-plan" : "tag-ochre");
        return `
          <a class="strat-card" href="#/strategie/${esc(s.id)}">
            <div>
              <div class="strat-card-top">
                <h4>${esc(s.nom)}</h4>
                ${nbOpps > 0 ? `<span class="tag tag-turf">${nbOpps} en direct</span>` : `<span class="tag">0 en direct</span>`}
              </div>
              <p class="strat-tagline">${esc(f.tagline || s.description)}</p>
            </div>
            <div class="strat-card-meta">
              <span class="tag ${limClass}">Limitation : ${esc(f.risque_limitation_label || s.limitation_anj)}</span>
              ${tagStatutHtml(s.statut)}
            </div>
            <div class="strat-card-stats">
              <div><div class="mini-stat-label">Réglés / 30</div><div class="mini-stat-val">${s.nb_decides} <span class="muted small">(${s.nb_en_cours})</span></div></div>
              <div><div class="mini-stat-label">P&amp;L papier</div><div class="mini-stat-val ${gainCls}">${fmtEur(s.gain_net)}</div></div>
              <div><div class="mini-stat-label">EV moy.</div><div class="mini-stat-val">${s.nb_paris > 0 ? fmtPct(s.ev_moyenne) : "—"}</div></div>
            </div>
            <div class="strat-card-foot">
              <span class="small muted">Bankroll : <strong class="mono">${fmtEur(s.bankroll_actuelle, false)}</strong></span>
              <span class="strat-open-link">Comprendre &amp; voir les coups →</span>
            </div>
          </a>`;
      }).join("");

      return `
        <div class="shelf-block">
          <div class="shelf-title">
            <h3>${esc(grp.titre)}</h3>
            <span class="small muted">${esc(grp.desc)}</span>
          </div>
          <div class="strat-grid">${cards}</div>
        </div>`;
    }).join("");

    const scoreboardRows = STRATS.map((s) => {
      const gainCls = s.gain_net > 0 ? "pos" : (s.gain_net < 0 ? "neg" : "muted");
      const clvTxt = s.clv_moyenne != null ? `${fmtPct(s.clv_moyenne)} (${s.nb_clv})` : "—";
      return `
        <tr>
          <td><a href="#/strategie/${esc(s.id)}" style="font-weight:700;text-decoration:underline">${esc(s.nom)}</a></td>
          <td>${esc(s.limitation_anj)}</td>
          <td class="num">${s.nb_decides} <span class="muted">(${s.nb_en_cours})</span></td>
          <td class="num">${fmtEur(s.mises_totales, false)}</td>
          <td class="num ${gainCls}">${fmtEur(s.gain_net)}</td>
          <td class="num ${gainCls}">${s.mises_totales > 0 ? fmtPct(s.roi) : "—"}</td>
          <td class="num">${s.nb_paris > 0 ? fmtPct(s.ev_moyenne) : "—"}</td>
          <td class="num">${s.gagnes_reels} / ${Number(s.gagnes_attendus || 0).toFixed(1)}</td>
          <td class="num">${s.nb_decides > 0 ? `${s.z_score.toFixed(2)} (${s.p_value.toFixed(2)})` : "—"}</td>
          <td class="num">${clvTxt}</td>
          <td>${tagStatutHtml(s.statut)}</td>
        </tr>`;
    }).join("");

    return `
      <section class="editorial-lead">
        <div>
          <div class="section-kicker">Mode d'emploi en 30 secondes · Zéro argent réel engagé</div>
          <h2>Tester 9 idées légales en France avant de miser 1 € réel.</h2>
          <p>
            Contrairement à <code>cotes-value</code> (value bets pré-match classiques), ce laboratoire explore
            <strong>9 stratégies différentes compatibles ANJ</strong> — grilles FDJ &amp; Winamax, turf PMU, modèles mathématiques,
            règles cachées (+2 buts, Super Sub) et pauses live — en <strong>comparant 5 bookmakers français en direct</strong>
            (PMU, Winamax, Betclic, OlyBet, Vbet) pour ne garder que la meilleure cote.
          </p>
          <ol class="lead-steps">
            <li><strong>Simulation automatique :</strong> toutes les 15 minutes, 11 collecteurs scannent les cotes et les grilles, comparent les 5 books FR face à Pinnacle/US et posent un seul pari papier optimal sur la meilleure cote.</li>
            <li><strong>Verdict objectif :</strong> dès qu'une méthode atteint <strong>30 paris réglés</strong> avec un Z-score positif, on sait si l'avantage est réel ou purement dû au hasard.</li>
            <li><strong>Nouveautés France (Déc. 2026) :</strong> cliquez sur <a href="#/guide-france" style="text-decoration:underline;font-weight:600">Guide France ANJ</a> pour comprendre la fusion FDJ/Unibet, les grilles Winamax et le +2 buts Winamax.</li>
          </ol>
        </div>

        <div class="kpi-ledger">
          <div class="kpi-cell">
            <div class="kpi-cell-label">Paris simulés</div>
            <div class="kpi-cell-value">${gl.nb_paris || 0}</div>
            <div class="kpi-cell-sub">${gl.nb_regles || 0} réglés · ${gl.nb_en_cours || 0} en cours</div>
          </div>
          <div class="kpi-cell">
            <div class="kpi-cell-label">P&amp;L papier global</div>
            <div class="kpi-cell-value ${(gl.gain_net || 0) >= 0 ? "pos" : "neg"}">${fmtEur(gl.gain_net || 0)}</div>
            <div class="kpi-cell-sub">Mises décidées : ${fmtEur(gl.mises_totales || 0, false)}</div>
          </div>
          <div class="kpi-cell">
            <div class="kpi-cell-label">Signaux en direct</div>
            <div class="kpi-cell-value"><a href="#/opportunites" style="text-decoration:underline">${OPPS.length}</a></div>
            <div class="kpi-cell-sub">Sur le dernier scan</div>
          </div>
          <div class="kpi-cell">
            <div class="kpi-cell-label">Collecteurs actifs</div>
            <div class="kpi-cell-value">${nbOk} / ${srcs.length}</div>
            <div class="kpi-cell-sub"><a href="#/sante" style="text-decoration:underline">Inclut Winamax Direct</a></div>
          </div>
        </div>
      </section>

      <div class="section-header">
        <h2>Atlas des 9 stratégies · Choisis une fiche pour comprendre comment ça marche</h2>
        <span class="section-kicker">Clique sur n'importe quelle carte</span>
      </div>
      ${shelvesHtml}

      <div class="section-header">
        <h2>À la une du dernier cycle (${topOpps.length} meilleurs écarts)</h2>
        <a class="small" style="font-weight:700;color:var(--terracotta)" href="#/opportunites">Tout explorer dans le Radar (${OPPS.length}) →</a>
      </div>
      ${topOpps.length
        ? `<div class="opps-list">${topOpps.map((o) => renderOppCard(o, true)).join("")}</div>`
        : `<div class="empty-state small soft">Aucune opportunité détectée lors du tout dernier cycle. Consultez <a href="#/sante" style="text-decoration:underline">l'état des collecteurs</a>.</div>`}

      <div class="section-header">
        <h2>Courbes de bankroll &amp; tableau statistique détaillé</h2>
        <span class="section-kicker">Base 1 000 € / stratégie</span>
      </div>
      <div class="paper-box" style="margin-bottom:14px">
        ${renderCurvesSvg(STRATS)}
      </div>

      <details class="paper-box">
        <summary style="cursor:pointer;font-weight:700">Afficher le tableau statistique complet des 9 stratégies (Z-score, Brier, CLV)</summary>
        <div class="table-scroll" style="margin-top:12px">
          <table class="data-table">
            <thead>
              <tr>
                <th>Stratégie</th><th>Limitation</th><th class="num">Décidés</th><th class="num">Mises</th>
                <th class="num">P&amp;L</th><th class="num">ROI</th><th class="num">EV moy.</th>
                <th class="num">Gagnés / Att.</th><th class="num">Z (p)</th><th class="num">CLV</th><th>Statut</th>
              </tr>
            </thead>
            <tbody>${scoreboardRows}</tbody>
          </table>
        </div>
      </details>`;
  }

  // ---------- Vue 2 : Page dédiée par stratégie ----------
  function renderStrategie(stratId) {
    const s = STRAT_MAP[stratId] || STRATS[0];
    const sid = s ? s.id : "mutualise_fdj";
    const fiche = FICHES[sid] || {};
    const stratOpps = OPPS.filter((o) => o.strategie === sid);
    const stratParis = PARIS.filter((p) => p.strategie === sid);

    const pillsHtml = STRATS.map((st) => {
      const f = FICHES[st.id] || {};
      const cnt = oppsCountFor(st.id);
      return `<a class="strat-pill ${st.id === sid ? "active" : ""}" href="#/strategie/${esc(st.id)}">
        <span>${esc(f.titre_court || st.nom)}</span>
        ${cnt > 0 ? `<span class="mono" style="opacity:0.8">(${cnt})</span>` : ""}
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

    let liveSectionHtml = "";
    if (sid === "mutualise_fdj") {
      liveSectionHtml = renderFdjTicketExplorer();
    } else if (stratOpps.length) {
      liveSectionHtml = `<div class="opps-list">${stratOpps.map((o) => renderOppCard(o, false)).join("")}</div>`;
    } else {
      liveSectionHtml = `
        <div class="empty-state">
          <strong>Aucun coup détecté sur cette stratégie lors du dernier cycle.</strong>
          <p class="small soft" style="margin:6px 0 0"><strong>Quand est-ce que ça sonne ?</strong> ${esc(fiche.quand_ca_sonne || "")}</p>
        </div>`;
    }

    const histRows = stratParis.slice(0, 80).map((p) => {
      const prCls = p.profit > 0 ? "pos" : (p.profit < 0 ? "neg" : "muted");
      return `
        <tr>
          <td class="mono small muted">${fmtDateParis(p.detecte_le)}</td>
          <td><strong>${esc(p.match_nom)}</strong><div class="small muted">${fmtDateParis(p.debut)}</div></td>
          <td>${esc(p.selection)}<div class="small soft">${esc(p.explication_simple || "")}</div></td>
          <td class="num">${fmtCote(p.cote)}</td>
          <td class="num">${fmtPct(p.ev)}</td>
          <td class="num">${fmtEur(p.mise, false)}</td>
          <td>${tagStatutHtml(p.statut)}</td>
          <td class="num ${prCls}">${p.profit != null ? fmtEur(p.profit) : "—"}</td>
        </tr>`;
    }).join("");

    return `
      <div class="strat-switcher">${pillsHtml}</div>

      <section class="hero-strat">
        <div class="hero-strat-head">
          <div style="flex:1;min-width:260px">
            <div class="section-kicker">${esc(fiche.groupe_label || s.categorie)} · Risque de limitation : ${esc(fiche.risque_limitation_label || s.limitation_anj)}</div>
            <h2>${esc(fiche.nom || s.nom)}</h2>
            <p style="margin:0;color:var(--ink-soft);font-size:15.5px">${esc(fiche.principe_simple || s.description)}</p>
          </div>

          <div class="progress-n30">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <span class="small"><strong>Validation statistique</strong></span>
              ${tagStatutHtml(s ? s.statut : "En collecte")}
            </div>
            <div class="progress-track"><div class="progress-fill" style="width:${pctN30}%"></div></div>
            <div class="small muted mono">${s ? s.nb_decides : 0} / 30 paris réglés (${s ? s.nb_en_cours : 0} en cours)</div>
          </div>
        </div>
      </section>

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
      </div>

      <div class="section-header">
        <h2>Coups détectés en direct (${stratOpps.length})</h2>
        <span class="section-kicker">Données réelles du dernier scan</span>
      </div>
      ${liveSectionHtml}

      <div class="section-header">
        <h2>Bilan statistique &amp; historique de cette stratégie</h2>
        <span class="section-kicker">Bankroll virtuelle 1 000 €</span>
      </div>
      <div class="kpi-ledger" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr));margin-bottom:14px">
        <div class="kpi-cell"><div class="kpi-cell-label">Bankroll</div><div class="kpi-cell-value">${s ? fmtEur(s.bankroll_actuelle, false) : "1000,00 €"}</div></div>
        <div class="kpi-cell"><div class="kpi-cell-label">P&amp;L net</div><div class="kpi-cell-value ${gainCls}">${s ? fmtEur(s.gain_net) : "0,00 €"}</div></div>
        <div class="kpi-cell"><div class="kpi-cell-label">ROI réel</div><div class="kpi-cell-value ${gainCls}">${s && s.mises_totales > 0 ? fmtPct(s.roi) : "—"}</div></div>
        <div class="kpi-cell"><div class="kpi-cell-label">Gagnés / Attendus</div><div class="kpi-cell-value">${s ? `${s.gagnes_reels} / ${Number(s.gagnes_attendus || 0).toFixed(1)}` : "0 / 0.0"}</div></div>
        <div class="kpi-cell"><div class="kpi-cell-label">Z-score (p-value)</div><div class="kpi-cell-value">${s && s.nb_decides > 0 ? `${s.z_score.toFixed(2)}` : "—"}</div><div class="kpi-cell-sub">${s && s.nb_decides > 0 ? `p=${s.p_value.toFixed(3)}` : "Seuil ≥ +1,50"}</div></div>
      </div>

      <div class="paper-box" style="margin-bottom:16px">
        ${renderCurvesSvg(s ? [s] : [])}
      </div>

      <div class="table-scroll">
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
      </div>`;
  }

  // ---------- Vue 3 : Radar en direct & Recherche ----------
  function getFilteredOpps() {
    const q = state.oppsQ.trim().toLowerCase();
    return OPPS.filter((o) => {
      if (state.oppsStrat && o.strategie !== state.oppsStrat) return false;
      if (state.oppsSport && o.sport !== state.oppsSport) return false;
      if (state.oppsBook && !String(o.bookmaker || "").toLowerCase().includes(state.oppsBook.toLowerCase())) return false;
      if (Number(o.ev || 0) * 100 < state.oppsMinEv) return false;
      if (state.oppsZeroLimit && o.strategie !== "mutualise_fdj" && o.strategie !== "mutualise_pmu_turf") return false;
      if (q) {
        const hay = `${o.match_nom} ${o.selection} ${o.bookmaker} ${o.ligue} ${o.sport} ${o.note} ${o.explication_simple || ""}`.toLowerCase();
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

    const stratOpts = STRATS.map((s) => `<option value="${esc(s.id)}" ${state.oppsStrat === s.id ? "selected" : ""}>${esc(s.nom)} (${oppsCountFor(s.id)})</option>`).join("");
    const sportOpts = sports.map((sp) => `<option value="${esc(sp)}" ${state.oppsSport === sp ? "selected" : ""}>${esc(sp)}</option>`).join("");
    const bookOpts = books.map((bk) => `<option value="${esc(bk)}" ${state.oppsBook === bk ? "selected" : ""}>${esc(bk)}</option>`).join("");

    return `
      <div class="section-header" style="margin-top:0">
        <h2>Radar en direct · ${filtered.length} opportunité${filtered.length > 1 ? "s" : ""}</h2>
        <span class="section-kicker">Clique sur « Comment jouer ce coup » dans n'importe quelle carte</span>
      </div>

      <div class="toolbar">
        <input id="radar-q" type="search" value="${esc(state.oppsQ)}" placeholder="Filtrer match, joueur, Winamax, FDJ…" style="min-width:220px;flex:1" />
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
        <select id="radar-sort">
          <option value="ev" ${state.oppsSort === "ev" ? "selected" : ""}>Trier par EV</option>
          <option value="debut" ${state.oppsSort === "debut" ? "selected" : ""}>Départ le plus proche</option>
          <option value="mise" ${state.oppsSort === "mise" ? "selected" : ""}>Mise papier décroissante</option>
        </select>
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

    return `
      <div class="section-header" style="margin-top:0">
        <h2>Enquête marché français ANJ (${esc(GUIDE.maj || "Décembre 2026")})</h2>
        <span class="section-kicker">Réponses vérifiées sur FDJ / Unibet / Winamax / Bet365.fr / NetBet / Betclic</span>
      </div>

      <section class="paper-box" style="border-top:3px solid var(--terracotta)">
        <h3 style="margin:0 0 8px;font-family:var(--font-serif);font-size:22px">${esc(fdjUni.titre || "")}</h3>
        <p style="margin:0 0 14px" class="soft">${esc(fdjUni.resume || "")}</p>
        <div class="two-col">
          ${(fdjUni.points || []).map((pt) => `
            <div style="background:var(--bg);border:1px solid var(--rule);padding:12px 14px;border-radius:2px">
              <div style="display:flex;justify-content:space-between;gap:8px;align-items:center;margin-bottom:4px">
                <strong>${esc(pt.entite)}</strong>
                <span class="tag tag-plan">${esc(pt.statut)}</span>
              </div>
              <div class="small soft">${esc(pt.detail)}</div>
            </div>`).join("")}
        </div>
      </section>

      <div class="section-header">
        <h2>Où jouer aux Grilles (Loto Foot) en France en décembre 2026 ?</h2>
        <span class="section-kicker">Statut vérifié opérateur par opérateur</span>
      </div>
      <div class="table-scroll">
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

      <div class="section-header">
        <h2>Comparatif des bookmakers ANJ : Grilles, Early Payout +2, Super Sub &amp; Combo</h2>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          <button type="button" class="fdj-tab-btn ${state.guideFilter === "all" ? "active" : ""}" data-gf="all">Tous (9 groupes)</button>
          <button type="button" class="fdj-tab-btn ${state.guideFilter === "grilles" ? "active" : ""}" data-gf="grilles">Grilles mutualisées</button>
          <button type="button" class="fdj-tab-btn ${state.guideFilter === "ep_defaut" ? "active" : ""}" data-gf="ep_defaut">EP +2 inclus par défaut</button>
          <button type="button" class="fdj-tab-btn ${state.guideFilter === "super_sub" ? "active" : ""}" data-gf="super_sub">Garantie Super Sub</button>
        </div>
      </div>

      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th class="sticky-col">Bookmaker ANJ</th>
              <th>Grilles</th>
              <th>Early Payout +2 buts</th>
              <th>Super Sub / Buteur</th>
              <th>Combo Booster</th>
              <th>Bet Builder</th>
              <th>Limitation &amp; nuance importante</th>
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

      <div class="section-header">
        <h2>Lexique sans jargon · Comprendre chaque terme en 10 secondes</h2>
        <span class="section-kicker">Les bases mathématiques du labo</span>
      </div>
      <div class="lexique-grid">
        ${lexique.map((lx) => `
          <div class="paper-box" style="padding:14px 16px">
            <div style="font-family:var(--font-serif);font-size:17px;font-weight:700;margin-bottom:5px">${esc(lx.terme)}</div>
            <div class="small soft">${esc(lx.simple)}</div>
          </div>`).join("")}
      </div>`;
  }

  // ---------- Vue 5 : Journal & Preuves ----------
  function getFilteredParis() {
    const q = state.journalQ.trim().toLowerCase();
    return PARIS.filter((p) => {
      if (state.journalStrat && p.strategie !== state.journalStrat) return false;
      if (state.journalStatus && p.statut !== state.journalStatus) return false;
      if (q) {
        const hay = `${p.match_nom} ${p.selection} ${p.bookmaker} ${p.note} ${p.explication_simple || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function exportJournalCsv() {
    const rows = getFilteredParis();
    const cols = ["detecte_le", "strategie", "match_nom", "selection", "bookmaker", "cote", "ev", "mise", "statut", "profit", "explication_simple"];
    const escCsv = (val) => `"${String(val == null ? "" : val).replace(/"/g, '""')}"`;
    const lines = [cols.join(";")].concat(
      rows.map((r) => cols.map((c) => escCsv(r[c])).join(";"))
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
    const nbEnCours = PARIS.filter((p) => p.statut === "en_cours").length;
    const nbG = PARIS.filter((p) => p.statut === "gagne").length;
    const nbP = PARIS.filter((p) => p.statut === "perdu").length;
    const nbR = PARIS.filter((p) => p.statut === "rembourse").length;
    const stratOpts = STRATS.map((s) => `<option value="${esc(s.id)}" ${state.journalStrat === s.id ? "selected" : ""}>${esc(s.nom)}</option>`).join("");

    return `
      <div class="section-header" style="margin-top:0">
        <h2>Journal des paris papier &amp; preuves statistiques</h2>
        <button id="export-csv-btn" class="btn-outline" type="button">Exporter CSV (${rows.length})</button>
      </div>

      <div class="kpi-ledger" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr));margin-bottom:14px">
        <div class="kpi-cell"><div class="kpi-cell-label">En cours</div><div class="kpi-cell-value">${nbEnCours}</div><div class="kpi-cell-sub">Attente résultat officiel</div></div>
        <div class="kpi-cell"><div class="kpi-cell-label">Gagnés</div><div class="kpi-cell-value pos">${nbG}</div></div>
        <div class="kpi-cell"><div class="kpi-cell-label">Perdus</div><div class="kpi-cell-value neg">${nbP}</div></div>
        <div class="kpi-cell"><div class="kpi-cell-label">Remboursés</div><div class="kpi-cell-value">${nbR}</div></div>
      </div>

      <div class="toolbar">
        <input id="journal-q" type="search" value="${esc(state.journalQ)}" placeholder="Rechercher match, sélection, bookmaker…" style="min-width:220px;flex:1" />
        <select id="journal-strat"><option value="">Toutes stratégies</option>${stratOpts}</select>
        <select id="journal-status">
          <option value="" ${state.journalStatus === "" ? "selected" : ""}>Tous statuts</option>
          <option value="en_cours" ${state.journalStatus === "en_cours" ? "selected" : ""}>En cours</option>
          <option value="gagne" ${state.journalStatus === "gagne" ? "selected" : ""}>Gagné</option>
          <option value="perdu" ${state.journalStatus === "perdu" ? "selected" : ""}>Perdu</option>
          <option value="rembourse" ${state.journalStatus === "rembourse" ? "selected" : ""}>Remboursé</option>
        </select>
      </div>

      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Détecté</th><th>Stratégie</th><th>Match / Événement</th><th>Sélection &amp; Raison</th>
              <th>Bookmaker</th><th class="num">Cote</th><th class="num">EV</th><th class="num">Mise</th><th>Statut</th><th class="num">Profit</th>
            </tr>
          </thead>
          <tbody>
            ${rows.slice(0, 300).map((p) => {
              const prCls = p.profit > 0 ? "pos" : (p.profit < 0 ? "neg" : "muted");
              const fiche = FICHES[p.strategie] || {};
              return `
                <tr>
                  <td class="mono small muted">${fmtDateParis(p.detecte_le)}</td>
                  <td><a class="tag tag-plan" href="#/strategie/${esc(p.strategie)}">${esc(fiche.titre_court || p.strategie)}</a></td>
                  <td><strong>${esc(p.match_nom)}</strong><div class="small muted">${fmtDateParis(p.debut)}</div></td>
                  <td>
                    <div><strong>${esc(p.selection)}</strong></div>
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
      </div>`;
  }

  // ---------- Vue 6 : Salle des machines ----------
  function renderSante() {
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
        <h2>Santé des collecteurs en direct</h2>
        <span class="section-kicker">${sante.dernier_cycle ? `Cycle du ${fmtDateParis(sante.dernier_cycle)} · ${sante.duree_s || 0}s` : "En attente"}</span>
      </div>
      <div class="sources-grid">${cards || `<div class="empty-state small">Aucun diagnostic de source disponible.</div>`}</div>

      <div class="section-header">
        <h2>Configuration GitHub Actions &amp; Alertes Pushover</h2>
        <span class="section-kicker">Matttgic/cotes-lab</span>
      </div>
      <div class="paper-box">
        <ol class="lead-steps">
          <li><strong>Collecte automatique fiable (15 min) &amp; actualisation auto :</strong> lorsque la variable <code>COLLECTE_AUTO=oui</code> est définie dans <em>Settings → Secrets and variables → Actions → Variables</em>, le workflow <code>cycle.yml</code> s'auto-relance toutes les 15 minutes (avec garde-fou <code>surveillance.yml</code> toutes les 30 min et veille horaire <code>7 * * * *</code>). La page interroge <code>version.json</code> / <code>data.json</code> toutes les 60 s sans cache pour s'actualiser en direct.</li>
          <li><strong>Alertes Pushover sélectives :</strong> une fois qu'une stratégie dépasse 30 paris décidés avec succès, renseigner les secrets <code>PUSHOVER_USER</code>, <code>PUSHOVER_TOKEN</code> et la variable <code>PUSHOVER_STRATEGIES</code> (ex. <code>mutualise_fdj,regles_speciales</code>).</li>
          <li><strong>Betfair Exchange Hippique (Actif — Irlande <code>eu-west-1</code>) :</strong> relais dédié <code>cotes-lab-betfair-relais</code> branché via <code>BETFAIR_RELAIS_URL</code> et <code>BETFAIR_RELAIS_SECRET</code> pour croiser les cotes PMU avec le carnet anglais (<code>scan-inbf</code> + <code>bymarket</code>).</li>
        </ol>
      </div>`;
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
        searchInput.value = state.oppsQ;
      }
    }
    const clean = pathPart || "/";
    if (clean.startsWith("/strategie/")) {
      return { page: "strategie", param: decodeURIComponent(clean.slice("/strategie/".length)) };
    }
    if (clean === "/opportunites") return { page: "opportunites" };
    if (clean === "/guide-france") return { page: "guide-france" };
    if (clean === "/journal") return { page: "journal" };
    if (clean === "/sante") return { page: "sante" };
    return { page: "home" };
  }

  function bindDynamicEvents(route) {
    if (route.page === "strategie" && (route.param === "mutualise_fdj" || (!route.param && STRATS[0]?.id === "mutualise_fdj"))) {
      appEl.querySelectorAll("[data-fdj-op]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.fdjOpFilter = btn.getAttribute("data-fdj-op") || "all";
          state.fdjGridKey = null;
          state.fdjComboIdx = 0;
          render();
        });
      });
      appEl.querySelectorAll("[data-fdj-grid]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.fdjGridKey = btn.getAttribute("data-fdj-grid");
          state.fdjComboIdx = 0;
          render();
        });
      });
      appEl.querySelectorAll("[data-fdj-combo]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.fdjComboIdx = Number(btn.getAttribute("data-fdj-combo") || 0);
          render();
        });
      });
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
        const h2 = appEl.querySelector(".section-header h2");
        if (h2) h2.textContent = `Radar en direct · ${filtered.length} opportunité${filtered.length > 1 ? "s" : ""}`;
      };
      const rq = document.getElementById("radar-q");
      if (rq) rq.addEventListener("input", () => { state.oppsQ = rq.value; searchInput.value = rq.value; rerenderResults(); });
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
      if (rzl) rzl.addEventListener("change", () => { state.oppsZeroLimit = rzl.checked; rerenderResults(); });
      const rso = document.getElementById("radar-sort");
      if (rso) rso.addEventListener("change", () => { state.oppsSort = rso.value; rerenderResults(); });
    }

    if (route.page === "guide-france") {
      appEl.querySelectorAll("[data-gf]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.guideFilter = btn.getAttribute("data-gf") || "all";
          render();
        });
      });
    }

    if (route.page === "journal") {
      const exp = document.getElementById("export-csv-btn");
      if (exp) exp.addEventListener("click", exportJournalCsv);
      const jq = document.getElementById("journal-q");
      const js = document.getElementById("journal-strat");
      const jst = document.getElementById("journal-status");
      const rerenderJournal = () => {
        const focusId = document.activeElement ? document.activeElement.id : null;
        render();
        if (focusId) {
          const el = document.getElementById(focusId);
          if (el && typeof el.focus === "function") {
            el.focus();
            if (typeof el.setSelectionRange === "function" && el.value) {
              el.setSelectionRange(el.value.length, el.value.length);
            }
          }
        }
      };
      if (jq) jq.addEventListener("input", () => { state.journalQ = jq.value; rerenderJournal(); });
      if (js) js.addEventListener("change", () => { state.journalStrat = js.value; render(); });
      if (jst) jst.addEventListener("change", () => { state.journalStatus = jst.value; render(); });
    }
  }

  function render() {
    const route = parseRoute();
    document.querySelectorAll("#main-nav .nav-link").forEach((lnk) => {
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
            hydrateData(fresh);
            updateTicker(true);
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

  window.addEventListener("hashchange", render);
  render();

  checkForUpdates(false);
  window.setInterval(() => updateTicker(false), 30000);
  window.setInterval(() => checkForUpdates(false), 60000);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      updateTicker(false);
      checkForUpdates(false);
    }
  });
}());
