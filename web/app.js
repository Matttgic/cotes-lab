(function () {
  "use strict";

  const DATA = window.LAB_DATA || { bilan: { global: {}, strategies: [] }, sante: { sources: [] }, opportunites: [], paris: [] };
  const PALETTE = ["#3b82f6", "#22c55e", "#f59e0b", "#ec4899", "#a855f7", "#14b8a6", "#f97316", "#06b6d4", "#eab308"];

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtEur(v) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    const n = Number(v);
    const sign = n > 0 ? "+" : "";
    return `${sign}${n.toFixed(2)} €`;
  }

  function fmtPct(v) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    const n = Number(v) * 100;
    const sign = n > 0 ? "+" : "";
    return `${sign}${n.toFixed(1)} %`;
  }

  function fmtDateParis(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      return d.toLocaleString("fr-FR", { timeZone: "Europe/Paris", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
    } catch (_) {
      return String(iso).slice(0, 16);
    }
  }

  // Thème
  const savedTheme = localStorage.getItem("cotes-lab-theme") || "dark";
  document.documentElement.setAttribute("data-theme", savedTheme);
  document.getElementById("theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("cotes-lab-theme", next);
  });

  // Onglets
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });

  // Badge dernier cycle
  const sante = DATA.sante || {};
  document.getElementById("last-cycle-badge").textContent = sante.dernier_cycle
    ? `Dernier cycle : ${fmtDateParis(sante.dernier_cycle)} (${sante.duree_s || 0}s)`
    : "En attente du 1er cycle";

  // KPIs
  const gl = (DATA.bilan && DATA.bilan.global) || {};
  const kpiEl = document.getElementById("kpis");
  const gainCls = (gl.gain_net || 0) >= 0 ? "pos" : "neg";
  kpiEl.innerHTML = [
    { label: "Paris papier enregistrés", val: gl.nb_paris || 0, sub: `${gl.nb_regles || 0} réglés · ${gl.nb_en_cours || 0} en cours` },
    { label: "Volume simulé (décidés)", val: `${Number(gl.mises_totales || 0).toFixed(2)} €`, sub: "9 stratégies indépendantes" },
    { label: "P&L papier cumulé", val: `<span class="${gainCls}">${fmtEur(gl.gain_net || 0)}</span>`, sub: `ROI global : ${fmtPct(gl.roi || 0)}` },
    { label: "Opportunités du cycle", val: (DATA.opportunites || []).length, sub: `Pushover : ${(sante.alertes && sante.alertes.envoyes) || 0} envoyées` },
  ]
    .map((k) => `<div class="kpi-card"><div class="kpi-label">${k.label}</div><div class="kpi-val">${k.val}</div><div class="kpi-sub">${k.sub}</div></div>`)
    .join("");

  // Tableau des 9 stratégies
  const strats = (DATA.bilan && DATA.bilan.strategies) || [];
  const stratNameMap = {};
  strats.forEach((s) => { stratNameMap[s.id] = s.nom; });

  const tbodyStrats = document.querySelector("#strategies-table tbody");
  tbodyStrats.innerHTML = strats.map((s) => {
    const gainClass = s.gain_net > 0 ? "pos" : (s.gain_net < 0 ? "neg" : "muted");
    const stPill = s.statut === "Prometteur" ? "ok" : (s.statut === "Sous-performant" ? "bad" : (s.statut === "En collecte" ? "warn" : ""));
    const clvTxt = s.clv_moyenne != null ? `${fmtPct(s.clv_moyenne)} (${s.nb_clv})` : "—";
    return `
      <tr>
        <td><strong>${esc(s.nom)}</strong><div class="muted small">${esc(s.description)}</div></td>
        <td><span class="pill">${esc(s.categorie)}</span></td>
        <td class="small">${esc(s.limitation_anj)}</td>
        <td class="num">${s.nb_decides} <span class="muted">(${s.nb_en_cours})</span></td>
        <td class="num">${Number(s.mises_totales || 0).toFixed(2)} €</td>
        <td class="num ${gainClass}">${fmtEur(s.gain_net)}</td>
        <td class="num ${gainClass}">${s.mises_totales > 0 ? fmtPct(s.roi) : "—"}</td>
        <td class="num">${s.nb_paris > 0 ? fmtPct(s.ev_moyenne) : "—"}</td>
        <td class="num">${s.gagnes_reels} / ${Number(s.gagnes_attendus || 0).toFixed(1)}</td>
        <td class="num">${s.nb_decides > 0 ? `${s.z_score.toFixed(2)} <span class="muted">(${s.p_value.toFixed(2)})</span>` : "—"}</td>
        <td class="num">${clvTxt}</td>
        <td><span class="pill ${stPill}">${esc(s.statut)}</span></td>
      </tr>
    `;
  }).join("");

  // Graphique SVG des bankrolls
  const chartBox = document.getElementById("chart-container");
  const legendBox = document.getElementById("chart-legend");
  const activeCurves = strats.filter((s) => Array.isArray(s.courbe) && s.courbe.length > 1);
  if (activeCurves.length === 0) {
    chartBox.innerHTML = `<p class="muted small">Aucune courbe disponible pour le moment : les courbes s'afficheront dès les premiers paris réglés.</p>`;
  } else {
    const W = 900, H = 250, PAD = 42;
    let maxPts = 2, minB = 980, maxB = 1020;
    activeCurves.forEach((s) => {
      maxPts = Math.max(maxPts, s.courbe.length);
      s.courbe.forEach((pt) => {
        minB = Math.min(minB, pt.bankroll);
        maxB = Math.max(maxB, pt.bankroll);
      });
    });
    const spanB = Math.max(20, maxB - minB);
    const xOf = (idx, len) => PAD + ((W - 2 * PAD) * idx) / Math.max(1, len - 1);
    const yOf = (b) => H - PAD - ((H - 2 * PAD) * (b - minB)) / spanB;
    const y1000 = yOf(1000);
    const linesSvg = activeCurves.map((s, si) => {
      const col = PALETTE[si % PALETTE.length];
      const pts = s.courbe.map((pt, i) => `${xOf(i, s.courbe.length).toFixed(1)},${yOf(pt.bankroll).toFixed(1)}`).join(" ");
      return `<polyline fill="none" stroke="${col}" stroke-width="2.2" points="${pts}" />`;
    }).join("");
    chartBox.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
        <line x1="${PAD}" y1="${y1000.toFixed(1)}" x2="${W - PAD}" y2="${y1000.toFixed(1)}" stroke="#64748b" stroke-dasharray="4 4" stroke-width="1" />
        <text x="6" y="${y1000.toFixed(1)}" fill="#8b9bb4" font-size="11">1000€</text>
        <text x="6" y="${PAD}" fill="#8b9bb4" font-size="11">${Math.round(maxB)}€</text>
        <text x="6" y="${H - PAD + 4}" fill="#8b9bb4" font-size="11">${Math.round(minB)}€</text>
        ${linesSvg}
      </svg>
    `;
    legendBox.innerHTML = activeCurves.map((s, si) => `
      <span class="legend-item">
        <span class="legend-swatch" style="background:${PALETTE[si % PALETTE.length]}"></span>
        <span>${esc(s.nom)} (${fmtEur(s.gain_net)})</span>
      </span>
    `).join("");
  }

  // Filtres pour Opportunités & Journal
  function fillStratSelect(selId) {
    const sel = document.getElementById(selId);
    sel.innerHTML = `<option value="">Toutes stratégies</option>` +
      strats.map((s) => `<option value="${esc(s.id)}">${esc(s.nom)}</option>`).join("");
  }
  fillStratSelect("opps-strat-filter");
  fillStratSelect("journal-strat-filter");

  function renderOpps() {
    const sf = document.getElementById("opps-strat-filter").value;
    const q = document.getElementById("opps-search").value.trim().toLowerCase();
    const rows = (DATA.opportunites || []).filter((o) => {
      if (sf && o.strategie !== sf) return false;
      if (q && !`${o.match_nom} ${o.selection} ${o.note}`.toLowerCase().includes(q)) return false;
      return true;
    });
    const tb = document.querySelector("#opps-table tbody");
    if (!rows.length) {
      tb.innerHTML = `<tr><td colspan="9" class="muted">Aucune opportunité correspondante sur ce cycle.</td></tr>`;
      return;
    }
    tb.innerHTML = rows.slice(0, 200).map((o) => `
      <tr>
        <td><span class="pill">${esc(stratNameMap[o.strategie] || o.strategie)}</span></td>
        <td><strong>${esc(o.match_nom)}</strong><div class="muted small">${esc(o.ligue || o.sport)}</div></td>
        <td>${esc(o.selection)}</td>
        <td>${esc(o.bookmaker)}</td>
        <td class="num"><strong>${Number(o.cote || 0).toFixed(2)}</strong></td>
        <td class="num muted">${o.cote_juste != null ? Number(o.cote_juste).toFixed(2) : "—"}</td>
        <td class="num pos">${fmtPct(o.ev)}</td>
        <td class="num">${Number(o.mise || 0).toFixed(2)} €</td>
        <td class="small muted">${esc(o.note)}</td>
      </tr>
    `).join("");
  }
  document.getElementById("opps-strat-filter").addEventListener("change", renderOpps);
  document.getElementById("opps-search").addEventListener("input", renderOpps);
  renderOpps();

  function renderJournal() {
    const sf = document.getElementById("journal-strat-filter").value;
    const stf = document.getElementById("journal-status-filter").value;
    const q = document.getElementById("journal-search").value.trim().toLowerCase();
    const rows = (DATA.paris || []).filter((p) => {
      if (sf && p.strategie !== sf) return false;
      if (stf && p.statut !== stf) return false;
      if (q && !`${p.match_nom} ${p.selection} ${p.note}`.toLowerCase().includes(q)) return false;
      return true;
    });
    const tb = document.querySelector("#journal-table tbody");
    if (!rows.length) {
      tb.innerHTML = `<tr><td colspan="10" class="muted">Aucun pari enregistré pour ce filtre.</td></tr>`;
      return;
    }
    tb.innerHTML = rows.slice(0, 300).map((p) => {
      const stCls = p.statut === "gagne" ? "ok" : (p.statut === "perdu" ? "bad" : (p.statut === "en_cours" ? "warn" : ""));
      const prCls = p.profit > 0 ? "pos" : (p.profit < 0 ? "neg" : "muted");
      return `
        <tr>
          <td class="small muted">${fmtDateParis(p.detecte_le)}</td>
          <td><span class="pill">${esc(stratNameMap[p.strategie] || p.strategie)}</span></td>
          <td><strong>${esc(p.match_nom)}</strong><div class="muted small">${fmtDateParis(p.debut)}</div></td>
          <td>${esc(p.selection)}</td>
          <td class="num">${Number(p.cote || 0).toFixed(2)}</td>
          <td class="num">${fmtPct(p.ev)}</td>
          <td class="num">${Number(p.mise || 0).toFixed(2)} €</td>
          <td><span class="pill ${stCls}">${esc(p.statut)}</span></td>
          <td class="num ${prCls}">${p.profit != null ? fmtEur(p.profit) : "—"}</td>
          <td class="small muted">${esc(p.note)}</td>
        </tr>
      `;
    }).join("");
  }
  document.getElementById("journal-strat-filter").addEventListener("change", renderJournal);
  document.getElementById("journal-status-filter").addEventListener("change", renderJournal);
  document.getElementById("journal-search").addEventListener("input", renderJournal);
  renderJournal();

  // Santé des sources
  document.getElementById("cycle-duration").textContent = sante.dernier_cycle
    ? `Cycle du ${fmtDateParis(sante.dernier_cycle)} · Durée totale : ${sante.duree_s || 0}s`
    : "";
  const srcs = sante.sources || [];
  document.getElementById("sources-grid").innerHTML = srcs.map((src) => {
    const errs = (src.erreurs || []).length
      ? `<div class="neg small" style="margin-top:0.35rem">${esc(src.erreurs.join(" ; "))}</div>`
      : "";
    return `
      <div class="source-card">
        <div class="source-top">
          <strong>${esc(src.source)}</strong>
          <span class="pill ${src.ok ? "ok" : "bad"}">${src.ok ? "OK" : "ERREUR"}</span>
        </div>
        <div class="small">${esc(src.details || "")}</div>
        <div class="muted small" style="margin-top:0.25rem">${src.nb_items || 0} éléments · ${src.duree_s || 0}s</div>
        ${errs}
      </div>
    `;
  }).join("");
}());
