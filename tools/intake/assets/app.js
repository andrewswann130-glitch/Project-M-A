/* Tieout data room: shell navigation, the document register and the viewer.
   Plain JavaScript, no dependencies. Every feature degrades to working links/forms without it. */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const typing = el => !!(el && el.closest && (el.closest("input, textarea, select, [contenteditable]") || el.isContentEditable));

  /* ------------------------------------------------------------------ drawer navigation */
  const nav = $("#nav"), openBtn = $("#nav-open"), closeBtn = $("#nav-close"), scrim = $("#nav-scrim");
  const drawerMode = () => openBtn && getComputedStyle(openBtn).display !== "none";
  function openNav() {
    if (!nav) return;
    document.body.classList.add("nav-open");
    openBtn.setAttribute("aria-expanded", "true");
    nav.setAttribute("role", "dialog"); nav.setAttribute("aria-modal", "true");
    const current = $('a[aria-current="page"]', nav) || $("a, button", nav);
    (closeBtn || current).focus();
  }
  function closeNav(returnFocus = true) {
    if (!document.body.classList.contains("nav-open")) return;
    document.body.classList.remove("nav-open");
    openBtn.setAttribute("aria-expanded", "false");
    nav.removeAttribute("role"); nav.removeAttribute("aria-modal");
    if (returnFocus) openBtn.focus();
  }
  if (openBtn) openBtn.addEventListener("click", openNav);
  if (closeBtn) closeBtn.addEventListener("click", () => closeNav());
  if (scrim) scrim.addEventListener("click", () => closeNav());
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") {
      if (document.body.classList.contains("nav-open")) { e.preventDefault(); closeNav(); return; }
      if (document.body.classList.contains("search-open")) { closeSearch(); return; }
      $$("details.menu-pop[open]").forEach(d => { d.removeAttribute("open"); $("summary", d).focus(); });
    }
    // keep Tab inside the open drawer
    if (e.key === "Tab" && document.body.classList.contains("nav-open") && nav) {
      const f = $$("a[href], button:not([disabled]), summary, input, select", nav).filter(x => x.offsetParent !== null);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  });
  // leaving drawer mode (window widened) closes it without stealing focus
  addEventListener("resize", () => { if (!drawerMode()) closeNav(false); });

  /* ------------------------------------------------------------------ header search on phones */
  const sToggle = $("#search-toggle"), sForm = $("#app-search");
  function closeSearch() {
    document.body.classList.remove("search-open");
    if (sToggle) { sToggle.setAttribute("aria-expanded", "false"); sToggle.focus(); }
  }
  if (sToggle && sForm) sToggle.addEventListener("click", () => {
    const open = !document.body.classList.contains("search-open");
    document.body.classList.toggle("search-open", open);
    sToggle.setAttribute("aria-expanded", String(open));
    if (open) $("input", sForm).focus();
  });

  /* dropdown menus close when clicking elsewhere */
  document.addEventListener("click", e => $$("details.menu-pop[open]").forEach(d => { if (!d.contains(e.target)) d.removeAttribute("open"); }));

  /* ------------------------------------------------------------------ document register */
  const table = $("#docs");
  if (table) {
    const tools = $("#register-tools"), q = $("#dq"), count = $("#dcount"), nomatch = $("#nomatch");
    const reset = $("#reset"), toggleAll = $("#toggle-all");
    const rows = $$("tr.doc", table), groups = $$("tbody.grp", table), heads = $$("th[data-key]", table);
    const total = rows.length;
    // Remembered per room AND signed-in user, for this browser tab only.
    const KEY = `tieout:register:${table.dataset.room}:${table.dataset.user}`;
    const saved = (() => { try { return JSON.parse(sessionStorage.getItem(KEY) || "{}"); } catch (e) { return {}; } })();
    const state = { q: q ? q.value : "", status: (($$('.seg [aria-pressed="true"]', tools)[0] || {}).dataset || {}).status || "",
                    collapsed: new Set(saved.collapsed || []), sort: saved.sort || null, dir: saved.dir || 1 };
    const save = () => { try { sessionStorage.setItem(KEY, JSON.stringify({ collapsed: [...state.collapsed], sort: state.sort,
      dir: state.dir, scroll: scrollY })); } catch (e) { /* storage unavailable: nothing remembered */ } };

    const matches = r => (!state.q || r.dataset.name.includes(state.q.trim().toLowerCase())) && (!state.status || r.dataset.status === state.status);
    const filtering = () => !!(state.q.trim() || state.status);

    function apply() {
      const sorted = !!state.sort;
      let shown = 0;
      groups.forEach(g => {
        const head = $(".folder-row", g), btn = $(".folder-toggle", g), f = g.dataset.folder;
        const groupRows = $$("tr.doc", g);
        const hits = groupRows.filter(matches);
        // A filter always shows its matches: a collapsed folder opens while a filter is active,
        // so the count and the visible rows never disagree.
        const collapsed = state.collapsed.has(f) && !filtering();
        groupRows.forEach(r => { r.hidden = !matches(r) || (collapsed && !sorted); });
        $$("tr.none", g).forEach(r => { r.hidden = filtering() || collapsed; });
        if (btn) btn.setAttribute("aria-expanded", String(!collapsed));
        if (head) head.hidden = sorted;
        g.hidden = filtering() && !hits.length && !sorted;
      });
      rows.forEach(r => { if (!r.hidden) shown++; });
      const matching = rows.filter(matches).length;
      if (count) count.textContent = filtering() ? `${matching} of ${total} documents match` : `${total} document${total === 1 ? "" : "s"}`;
      if (nomatch) nomatch.hidden = !(filtering() && matching === 0);
      if (reset) reset.hidden = !filtering();
      if (toggleAll) {
        toggleAll.hidden = sorted || filtering();
        toggleAll.textContent = groups.every(g => state.collapsed.has(g.dataset.folder)) ? "Expand all folders" : "Collapse all folders";
      }
      heads.forEach(th => th.setAttribute("aria-sort", th.dataset.key === state.sort ? (state.dir === 1 ? "ascending" : "descending") : "none"));
      // keep the address bar in step, so Back / reload / sharing keep the same filtered view
      const url = new URL(location.href);
      state.q.trim() ? url.searchParams.set("q", state.q.trim()) : url.searchParams.delete("q");
      state.status ? url.searchParams.set("status", state.status) : url.searchParams.delete("status");
      history.replaceState(null, "", url);
      // A document can return to this exact filtered index, including without browser history.
      $$("a.docname", table).forEach(a => {
        const target = new URL(a.href);
        state.q.trim() ? target.searchParams.set("q", state.q.trim()) : target.searchParams.delete("q");
        state.status ? target.searchParams.set("status", state.status) : target.searchParams.delete("status");
        a.href = target.href;
      });
      save();
    }

    function order() {
      if (state.sort) {
        const k = state.sort, flat = groups[0];
        [...rows].sort((a, b) => (a.dataset[k] || "").localeCompare(b.dataset[k] || "", undefined, { numeric: true }) * state.dir)
          .forEach(r => flat.appendChild(r));
      } else {
        rows.forEach(r => { const g = groups.find(x => r.dataset.ix.startsWith(x.dataset.folder + ".")); if (g) g.appendChild(r); });
        groups.forEach(g => [...$$("tr.doc", g)].sort((a, b) => a.dataset.ix.localeCompare(b.dataset.ix, undefined, { numeric: true }))
          .forEach(r => g.appendChild(r)));
      }
    }

    if (q) q.addEventListener("input", () => { state.q = q.value; apply(); });
    if (tools) tools.addEventListener("submit", e => e.preventDefault());           // live, no reload
    $$(".seg button", tools || document).forEach(b => b.addEventListener("click", e => {
      e.preventDefault();
      $$(".seg button", tools).forEach(x => x.setAttribute("aria-pressed", String(x === b)));
      state.status = b.dataset.status; apply();
    }));
    [reset, ...$$("[data-reset]")].filter(Boolean).forEach(a => a.addEventListener("click", e => {
      e.preventDefault(); state.q = ""; state.status = ""; if (q) q.value = "";
      $$(".seg button", tools).forEach(x => x.setAttribute("aria-pressed", String(x.dataset.status === ""))); apply(); if (q) q.focus();
    }));
    $$(".folder-toggle", table).forEach(b => b.addEventListener("click", () => {
      const f = b.dataset.folder;
      state.collapsed.has(f) ? state.collapsed.delete(f) : state.collapsed.add(f); apply();
    }));
    if (toggleAll) toggleAll.addEventListener("click", () => {
      const all = groups.every(g => state.collapsed.has(g.dataset.folder));
      state.collapsed = all ? new Set() : new Set(groups.map(g => g.dataset.folder)); apply();
    });
    // Sort: first click ascending, second descending, third back to folder order.
    heads.forEach(th => { const b = $(".sort", th); if (b) b.addEventListener("click", () => {
      const k = th.dataset.key;
      if (state.sort !== k) { state.sort = k; state.dir = 1; } else if (state.dir === 1) { state.dir = -1; } else { state.sort = null; state.dir = 1; }
      order(); apply();
    }); });
    // Remember where we were when opening a document; restore it on return.
    $$("a.docname", table).forEach(a => a.addEventListener("click", save));
    order(); apply();
    if (saved.scroll && document.referrer.includes("/doc/")) requestAnimationFrame(() => scrollTo(0, saved.scroll));
    if (toggleAll) toggleAll.hidden = !!state.sort || filtering();
  }

  /* ------------------------------------------------------------------ viewer */
  const page = $("#page");
  if (page) {
    let z = 2;
    const sizes = { 1: "11.5 px", 2: "13 px", 3: "15 px", 4: "17 px" };
    $$("[data-zoom]").forEach(b => b.addEventListener("click", () => {
      z = Math.min(4, Math.max(1, z + Number(b.dataset.zoom))); page.className = "page z" + z;
      if ($("#text-size")) $("#text-size").textContent = sizes[z];
      $$("[data-zoom]").forEach(control => { control.disabled = (z === 1 && Number(control.dataset.zoom) < 0) || (z === 4 && Number(control.dataset.zoom) > 0); });
    }));
    // ← / → move through the folder, but never while typing or with modifier keys held.
    document.addEventListener("keydown", e => {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || typing(e.target)) return;
      if (document.body.classList.contains("nav-open")) return;
      const link = e.key === "ArrowLeft" ? $('a[data-nav="prev"]') : e.key === "ArrowRight" ? $('a[data-nav="next"]') : null;
      if (link) { e.preventDefault(); location.href = link.href; }
    });
  }

  /* ------------------------------------------------------------------ slow, paid actions */
  // A form marked data-busy (the AI analysis run) says it is working and can't be sent twice:
  // a second click would start a second set of paid model calls.
  const busyButton = form => $("button:not([type]), button[type=submit]", form);
  $$("form[data-busy]").forEach(form => form.addEventListener("submit", e => {
    if (form.getAttribute("aria-busy") === "true") { e.preventDefault(); return; }
    form.setAttribute("aria-busy", "true");
    const button = busyButton(form);
    if (button) setTimeout(() => { button.dataset.label = button.textContent; button.disabled = true; button.textContent = form.dataset.busy; });
  }));
  // Back to this page from the browser's cache: it was left mid-send, so make it usable again.
  window.addEventListener("pageshow", e => {
    if (!e.persisted) return;
    $$("form[data-busy]").forEach(form => {
      form.removeAttribute("aria-busy");
      const button = busyButton(form);
      if (button && button.dataset.label) { button.disabled = false; button.textContent = button.dataset.label; }
    });
  });
})();
