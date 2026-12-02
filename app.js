"use strict";
/* Niezbędnik wdrożeniowca – wersja w przeglądarce.
   Interfejs (ten plik) + silnik programu w Pythonie (worker.js). Dane nie opuszczają przeglądarki. */

// ------------------------------------------------------------------ pomocnicze
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");

const store = {
  get(key, def) {
    try { const v = localStorage.getItem("niezbednik." + key); return v === null ? def : JSON.parse(v); } catch (e) { return def; }
  },
  set(key, value) { try { localStorage.setItem("niezbednik." + key, JSON.stringify(value)); } catch (e) { /* tryb prywatny */ } },
  clear() {
    try { Object.keys(localStorage).filter((k) => k.startsWith("niezbednik.")).forEach((k) => localStorage.removeItem(k)); } catch (e) { /* brak */ }
  },
};

let toastTimer = null;
function toast(text) {
  const el = $("#toast");
  el.textContent = text;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 2000);
}

async function copyText(text, message) {
  try {
    await navigator.clipboard.writeText(text);
  } catch (e) {
    const ta = document.createElement("textarea");
    ta.value = text; document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); } catch (e2) { /* brak */ }
    ta.remove();
  }
  toast(message || `Skopiowano do schowka: ${text}`);
}

function download(name, content, { bom = false, crlf = false } = {}) {
  let text = crlf ? content.replace(/\r?\n/g, "\r\n") : content;
  const parts = bom ? ["﻿", text] : [text];
  const blob = new Blob(parts, { type: name.endsWith(".txt") ? "text/plain;charset=utf-8" : "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

async function downloadAll(files) {
  for (const f of files) {
    download(f.name, f.content, { bom: !!f.bom });
    await new Promise((r) => setTimeout(r, 350));
  }
}

// ------------------------------------------------------------------ okna
function modal(html, { onOpen, wide } = {}) {
  const back = $("#modal");
  const box = $(".modal", back);
  box.innerHTML = html;
  box.style.width = wide ? "min(980px, 100%)" : "";
  back.classList.remove("hidden");
  const close = () => { back.classList.add("hidden"); box.innerHTML = ""; document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  $$("[data-close]", box).forEach((b) => b.addEventListener("click", close));
  if (onOpen) onOpen(box, close);
  return close;
}

function alertBox(title, text, { warn = false } = {}) {
  return new Promise((resolve) => {
    modal(`<h2>${esc(title)}</h2><div class="${warn ? "warnline" : ""} pre">${esc(text)}</div>
      <div class="buttons"><button class="btn accent" data-close>OK</button></div>`, {
      onOpen: (box) => { const b = $("[data-close]", box); b.focus(); b.addEventListener("click", () => resolve()); },
    });
  });
}

function confirmBox(title, text, okLabel = "Kontynuuj") {
  return new Promise((resolve) => {
    modal(`<h2>${esc(title)}</h2><div class="pre">${esc(text)}</div>
      <div class="buttons"><button class="btn" data-close data-no>Anuluj</button><button class="btn accent" data-ok>${esc(okLabel)}</button></div>`, {
      onOpen: (box, close) => {
        $("[data-no]", box).addEventListener("click", () => resolve(false));
        $("[data-ok]", box).addEventListener("click", () => { close(); resolve(true); });
        $("[data-ok]", box).focus();
      },
    });
  });
}

// ------------------------------------------------------------------ dymki
let refreshTip = () => {};
function setupTooltips() {
  const tip = $("#tooltip");
  let current = null;
  const show = (el) => {
    const id = el.getAttribute("data-tip-id");
    if (id) tip.innerHTML = document.getElementById(id).innerHTML;
    else tip.textContent = el.getAttribute("data-tip");
    tip.classList.remove("hidden");
    const r = el.getBoundingClientRect();
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let x = Math.min(Math.max(8, r.left), window.innerWidth - w - 8);
    let y = r.bottom + 6;
    if (y + h > window.innerHeight - 8) y = r.top - h - 6;
    tip.style.left = x + "px"; tip.style.top = Math.max(8, y) + "px";
    current = el;
  };
  const hide = () => { tip.classList.add("hidden"); current = null; };
  refreshTip = (el) => { if (current === el) show(el); };
  document.addEventListener("mouseover", (e) => {
    const el = e.target.closest("[data-tip],[data-tip-id]");
    if (el && el !== current) show(el); else if (!el && current) hide();
  });
  document.addEventListener("focusin", (e) => { const el = e.target.closest("[data-tip],[data-tip-id]"); if (el) show(el); });
  document.addEventListener("focusout", hide);
  document.addEventListener("scroll", hide, true);
}

// ------------------------------------------------------------------ silnik (worker)
const engine = (() => {
  // Wątek tworzony z adresu blob: dziedziczy zabezpieczenia (CSP) tej strony.
  const workerUrl = new URL("worker.js", location.href).href;
  const boot = URL.createObjectURL(new Blob([`import ${JSON.stringify(workerUrl)};`], { type: "text/javascript" }));
  const worker = new Worker(boot, { type: "module" });
  let seq = 0;
  const pending = new Map();
  worker.onmessage = (e) => {
    const { id, result, error } = e.data;
    const p = pending.get(id);
    if (!p) return;
    pending.delete(id);
    if (error) p.reject(new Error(error)); else p.resolve(result);
  };
  worker.onerror = (e) => {
    $("#loader-text").textContent = "Nie udało się uruchomić silnika w tej przeglądarce. Użyj aktualnej wersji Chrome, Edge lub Firefox.";
    console.error(e);
  };
  async function call(fn, args = [], file = null) {
    const id = ++seq;
    const msg = { id, fn, args };
    const transfer = [];
    if (file) {
      const buffer = await file.arrayBuffer();
      msg.file = { name: file.name, buffer };
      transfer.push(buffer);
    }
    const raw = await new Promise((resolve, reject) => { pending.set(id, { resolve, reject }); worker.postMessage(msg, transfer); });
    const data = JSON.parse(raw);
    if (data && data.error) throw new Error(data.error);
    return data;
  }
  return { call };
})();

// ------------------------------------------------------------------ motyw i nawigacja
function applyTheme(mode) {
  document.documentElement.setAttribute("data-theme", mode);
  $("#btn-theme").textContent = mode === "dark" ? "☀" : "☾";
  $$("input[name=s-theme]").forEach((r) => { r.checked = r.value === mode; });
  store.set("theme", mode);
}

let currentView = "dedup";
function showView(view) {
  currentView = view;
  $$(".view").forEach((v) => v.classList.toggle("hidden", v.id !== "view-" + view));
  $$("#app .nav-item[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  $("#btn-reset").classList.toggle("hidden", view === "settings");
}

// =================================================================== DEDUPLIKACJA
const CHECK_FIELDS = ["SKU", "EAN", "Nazwa", "Cena", "Zdjęcie", "RSS"];
const BADGE_LABELS = { SKU: "SKU", EAN: "EAN", Nazwa: "Nazwa", Cena: "Cena", "Zdjęcie": "Foto", RSS: "RSS" };
const MARK = { ok: "✓", diff: "✕", na: "–" };
const DD_COLUMNS = [
  ["badges", "Zgodność", true],
  ["name", "Nazwa", false],
  ["role", "Rola", true],
  ["id", "ID", false],
  ["sku", "SKU", true],
  ["ean", "EAN", true],
  ["price", "Cena", true],
  ["sold", "Sprzed.", true],
  ["buyable", "Kupow.", true],
  ["status", "Status", true],
  ["source", "Źródło", true],
  ["photo", "Zdjęcia", true],
  ["check", "Wybierz", false],
];

const dd = {
  fileName: "",
  total: 0,
  loaded: false,
  groups: [],        // wszystkie grupy z ostatniego wyszukiwania
  byNumber: new Map(),
  base: [],          // po filtrze wyników
  shown: [],         // aktualnie w tabeli (po wyszukiwarce)
  open: new Set(),
  found: new Set(),
  findActive: false,
  selectedRow: null, // {n, id}
  hidden: new Set(store.get("hidden_columns", [])),
  sources: ["Bez wartości", "rss", "ręcznie"],
  chosenSources: new Set(["rss"]),
  exported: false,
  busy: false,
};

function badgesHtml(states) {
  return `<span class="badges">${CHECK_FIELDS.map((f) => `<span class="badge">${BADGE_LABELS[f]}<i class="${states[f]}">${MARK[states[f]]}</i></span>`).join("")}</span>`;
}

function ddVisibleColumns() { return DD_COLUMNS.filter(([key, , hideable]) => !hideable || !dd.hidden.has(key)); }

function ddBuildHead() {
  $("#dd-table thead").innerHTML = "<tr>" + ddVisibleColumns().map(([key, title]) =>
    `<th class="${["price", "sold"].includes(key) ? "num" : ["buyable", "status", "check"].includes(key) ? "ctr" : ""}">${title}</th>`).join("") + "</tr>";
}

function ddBuildColumnsMenu() {
  const menu = $("#dd-columns .dropdown-menu");
  menu.innerHTML = DD_COLUMNS.filter((c) => c[2]).map(([key, title]) =>
    `<label class="chk"><input type="checkbox" data-col="${key}" ${dd.hidden.has(key) ? "" : "checked"}> ${key === "badges" ? "Zgodność (znaczki)" : title}</label>`).join("");
  menu.addEventListener("change", (e) => {
    const key = e.target.dataset.col;
    if (!key) return;
    if (e.target.checked) dd.hidden.delete(key); else dd.hidden.add(key);
    store.set("hidden_columns", [...dd.hidden]);
    ddRender();
  });
}

function ddSourcesLabel() {
  const chosen = dd.sources.filter((s) => dd.chosenSources.has(s));
  let text;
  if (!chosen.length) text = "(nic nie wybrano)";
  else if (chosen.length === dd.sources.length) text = "wszystkie źródła";
  else if (chosen.length <= 2) text = chosen.join(", ");
  else text = `${chosen[0]} + ${chosen.length - 1} inne`;
  $("#f-sources .dd-toggle span").textContent = text;
}

function ddBuildSourcesMenu() {
  const menu = $("#f-sources .dropdown-menu");
  menu.innerHTML = dd.sources.map((s) =>
    `<label class="chk"><input type="checkbox" data-src="${esc(s)}" ${dd.chosenSources.has(s) ? "checked" : ""}> ${esc(s)}</label>`).join("") +
    `<div class="sep"></div><button class="menu-btn" data-src-all>Zaznacz wszystkie</button><button class="menu-btn" data-src-rss>Tylko rss</button>`;
  ddSourcesLabel();
}

function ddFilterState() {
  return {
    sku: $("#f-sku").checked, ean: $("#f-ean").checked, name: $("#f-name").checked,
    mode: $("input[name=f-mode]:checked").value, price: Number($("input[name=f-price]:checked").value),
    skip_archived: $("#f-skip-arch").checked, skip_inactive: $("#f-skip-inact").checked,
    limit: $("#f-limit").value, sources: [...dd.chosenSources],
    ratings: $("#x-ratings").checked, soldCounters: $("#x-sold").checked, redirect: $("#x-redirect").checked,
  };
}

function ddApplySavedFilters() {
  const s = store.get("dedup_filters", null);
  if (!s) return;
  const set = (sel, v) => { if (v !== undefined) $(sel).checked = !!v; };
  set("#f-sku", s.sku); set("#f-ean", s.ean); set("#f-name", s.name);
  set("#f-skip-arch", s.skip_archived); set("#f-skip-inact", s.skip_inactive);
  set("#x-ratings", s.ratings); set("#x-sold", s.soldCounters); set("#x-redirect", s.redirect);
  if (s.mode) $$("input[name=f-mode]").forEach((r) => { r.checked = r.value === s.mode; });
  if (s.price !== undefined) $$("input[name=f-price]").forEach((r) => { r.checked = Number(r.value) === Number(s.price); });
  if (s.limit) $("#f-limit").value = s.limit;
  if (Array.isArray(s.sources)) {
    dd.chosenSources = new Set(s.sources);
    s.sources.forEach((x) => { if (!dd.sources.includes(x)) dd.sources.push(x); });
  }
}

function ddSetBusy(on, text) {
  dd.busy = on;
  $("#dd-progress").classList.toggle("busy", on);
  $("#dd-search").disabled = on || !dd.loaded;
  $(".file-btn input#dd-file").disabled = on;
  if (text) $("#dd-status").textContent = text;
}

async function ddLoadFile(file) {
  if (!file) return;
  dd.fileName = file.name;
  $("#dd-file-info").textContent = file.name;
  ddSetBusy(true, "Wczytywanie pliku…");
  const t0 = performance.now();
  try {
    const r = await engine.call("dedup_load", [], file);
    dd.loaded = true;
    dd.total = r.count;
    r.sources.forEach((s) => { if (!dd.sources.includes(s)) dd.sources.push(s); });
    ddBuildSourcesMenu();
    const name = file.name.length > 28 ? file.name.slice(0, 26) + "…" : file.name;
    $("#dd-file-info").textContent = `${name}\n${num(r.count)} ofert`;
    $("#dd-file-info").classList.add("pre");
    ddClearResults();
    $("#dd-find").disabled = false; $("#dd-find-btn").disabled = false;
    ddSetBusy(false, `Wczytano ${num(r.count)} ofert w ${((performance.now() - t0) / 1000).toFixed(1)} s (zarchiwizowane: ${num(r.archived)}, nieaktywne: ${num(r.inactive)}). Ustaw filtry i kliknij „Wyszukaj duble”.`);
  } catch (err) {
    dd.loaded = false;
    $("#dd-find").disabled = true; $("#dd-find-btn").disabled = true;
    ddClearResults();
    ddSetBusy(false, "Błąd wczytywania pliku.");
    alertBox("Błąd pliku", err.message, { warn: true });
  }
}

function ddClearResults() {
  dd.groups = []; dd.byNumber = new Map(); dd.base = []; dd.shown = [];
  dd.open.clear(); dd.found.clear(); dd.findActive = false; dd.selectedRow = null; dd.exported = false;
  $("#dd-find-clear").disabled = true;
  ddRender();
}

function ddPrepareGroup(g, previous) {
  g.selected = previous ? previous : new Set();
  dd.byNumber.set(g.n, g);
  return g;
}

async function ddSearch() {
  const f = ddFilterState();
  const keys = [["sku", f.sku], ["ean", f.ean], ["name", f.name]].filter((x) => x[1]).map((x) => x[0]);
  if (!keys.length) { alertBox("Filtry", "Zaznacz co najmniej jedno pole: SKU, EAN lub Nazwa."); return; }
  if (!dd.chosenSources.size) { alertBox("Filtry", "Wybierz co najmniej jedno dopuszczalne źródło pochodzenia oferty docelowej."); return; }
  if (f.price === 3 && !(await confirmBox("Ostrożnie", "Tolerancja 15% może połączyć różne produkty (np. inne warianty lub rozmiary).\nPrzejrzyj wyniki uważnie przed eksportem. Kontynuować?"))) return;
  ddSetBusy(true, "Szukam dubli…");
  const t0 = performance.now();
  try {
    const r = await engine.call("dedup_search", [JSON.stringify({ keys, mode: f.mode, price: f.price, skip_archived: f.skip_archived, skip_inactive: f.skip_inactive, limit: f.limit, sources: [...dd.chosenSources] })]);
    dd.byNumber = new Map();
    dd.groups = r.groups.map((g) => ddPrepareGroup(g));
    dd.total = r.total;
    dd.open.clear(); dd.found.clear(); dd.findActive = false; dd.selectedRow = null; dd.exported = false;
    ddApplyResultFilter();
    ddSetBusy(false, `${r.status} Czas: ${((performance.now() - t0) / 1000).toFixed(1)} s.${r.extra}`);
    if (!dd.groups.length) alertBox("Wynik", "Nie znaleziono dubli dla wybranych filtrów.");
  } catch (err) {
    ddSetBusy(false, "Błąd wyszukiwania.");
    alertBox("Błąd", err.message, { warn: true });
  }
}

function ddGroupVisible(g) {
  const want = (key) => { const el = $(`input[data-rf="${key}"]`); return el && el.checked; };
  const priceWant = ["identical", "within"].filter((s) => want("Cena:" + s));
  if (priceWant.length && !priceWant.includes(g.price)) return false;
  for (const field of ["Zdjęcie", "Nazwa", "RSS"]) {
    const ok = want(field + ":ok"), diff = want(field + ":diff");
    if (ok === diff) continue;
    if (g.compliance[field] !== (ok ? "ok" : "diff")) return false;
  }
  return true;
}

function ddApplyResultFilter() {
  dd.base = dd.groups.filter(ddGroupVisible);
  dd.shown = dd.base;
  dd.findActive = false; dd.found.clear();
  $("#dd-find-clear").disabled = true;
  ddRender();
}

function ddOfferCells(g, o) {
  const isTarget = o.id === g.target;
  const cells = {
    badges: `<td>${badgesHtml(o.states)}</td>`,
    name: `<td title="${esc(o.name)}"><span class="caret"></span>${esc(o.name)}</td>`,
    role: `<td>${isTarget ? "★ docelowa" : "przenieś"}</td>`,
    id: `<td class="copy" data-copy="${esc(o.id)}" title="Kliknij, aby skopiować ID">${esc(o.id)}</td>`,
    sku: `<td title="${esc(o.sku)}">${esc(o.sku)}</td>`,
    ean: `<td>${esc(o.ean)}</td>`,
    price: `<td class="num">${esc(o.price)}</td>`,
    sold: `<td class="num">${o.sold}</td>`,
    buyable: `<td class="ctr">${o.buyable ? "tak" : "nie"}</td>`,
    status: `<td class="ctr">${o.active ? "aktywna" : "nieaktywna"}</td>`,
    source: `<td>${esc(o.source)}</td>`,
    photo: "<td></td>",
    check: `<td class="pick" data-pick="1">${isTarget ? "" : g.selected.has(o.id) ? "☑" : "☐"}</td>`,
  };
  return ddVisibleColumns().map(([k]) => cells[k]).join("");
}

function ddGroupCells(g) {
  const target = g.offers[0];
  const others = g.offers.length - 1;
  const mark = g.selected.size === others ? "☑" : g.selected.size === 0 ? "☐" : "◩";
  const cells = {
    badges: `<td>${badgesHtml(g.compliance)}</td>`,
    name: `<td title="${esc(target.name)}"><span class="caret">${dd.open.has(g.n) ? "▾" : "▸"}</span>${esc(target.name)}</td>`,
    role: `<td>${g.offers.length} oferty · ${esc(g.matched)}</td>`,
    photo: `<td class="cmp" data-cmp="1" title="Porównaj zdjęcia ofert z grupy">Porównaj</td>`,
    check: `<td class="pick" data-pick="1">${mark}</td>`,
  };
  return ddVisibleColumns().map(([k]) => cells[k] || "<td></td>").join("");
}

function ddGroupRows(g) {
  let html = `<tr class="group" data-n="${g.n}">${ddGroupCells(g)}</tr>`;
  if (dd.open.has(g.n)) {
    for (const o of g.offers) {
      const cls = ["offer"];
      if (o.id === g.target) cls.push("target");
      if (dd.found.has(o.id)) cls.push("found");
      if (dd.selectedRow && dd.selectedRow.n === g.n && dd.selectedRow.id === o.id) cls.push("sel");
      html += `<tr class="${cls.join(" ")}" data-n="${g.n}" data-id="${esc(o.id)}">${ddOfferCells(g, o)}</tr>`;
    }
  }
  return html;
}

function ddRender() {
  ddBuildHead();
  const body = $("#dd-table tbody");
  const LIMIT = 3000;
  const groups = dd.shown.slice(0, LIMIT);
  body.innerHTML = groups.map(ddGroupRows).join("") +
    (dd.shown.length > LIMIT ? `<tr><td colspan="12" class="muted">Pokazano ${num(LIMIT)} z ${num(dd.shown.length)} grup. Zawęź wyniki filtrami, aby zobaczyć resztę (eksport obejmuje wszystkie grupy).</td></tr>` : "");
  $("#dd-empty").classList.toggle("hidden", dd.shown.length > 0);
  if (!dd.shown.length) {
    $("#dd-empty").textContent = dd.groups.length ? "Żadna grupa nie spełnia warunków „Pokaż tylko grupy, w których”." :
      dd.loaded ? "Ustaw filtry i kliknij „Wyszukaj duble”." : "Wgraj plik z ofertami, ustaw filtry i kliknij „Wyszukaj duble”.";
  }
  ddUpdateSummary();
}

function ddRenderGroup(g) {
  const rows = $$(`#dd-table tbody tr[data-n="${g.n}"]`);
  if (!rows.length) return;
  const tmp = document.createElement("tbody");
  tmp.innerHTML = ddGroupRows(g);
  const first = rows[0];
  for (const tr of Array.from(tmp.children)) first.parentNode.insertBefore(tr, first);
  rows.forEach((r) => r.remove());
}

function ddUpdateSummary() {
  const base = dd.base;
  const selected = base.reduce((a, g) => a + g.selected.size, 0);
  const movable = base.reduce((a, g) => a + g.offers.length - 1, 0);
  const covered = base.reduce((a, g) => a + g.offers.length, 0);
  const shown = num(base.length) + (base.length !== dd.groups.length ? ` (z ${num(dd.groups.length)})` : "");
  $("#dd-summary").textContent = dd.groups.length || dd.loaded ?
    `Grup: ${shown}   ·   obejmują ${num(covered)} ofert   ·   zaznaczono ${num(selected)} z ${num(movable)} ofert do przeniesienia` : "";
  const enabled = base.length > 0 && !dd.busy;
  $("#dd-export").disabled = !enabled;
  $("#dd-approval").disabled = !enabled;
  $("#dd-report").disabled = !dd.exported;
  if (!base.length) { $("#dd-effect").textContent = ""; return; }
  let prefix = "", n, scope;
  if (selected) { n = selected; scope = base.reduce((a, g) => a + g.selected.size + (g.selected.size ? 1 : 0), 0); }
  else { prefix = "Po zaznaczeniu wszystkich: "; n = movable; scope = covered; }
  $("#dd-effect").textContent = `${prefix}z ${num(scope)} ofert w grupach zostanie ${num(scope - n)}\ncały plik: ${num(dd.total)} → ${num(dd.total - n)} ofert (mniej o ${num(n)})`;
}

function ddToggle(g, offerId) {
  const others = g.offers.filter((o) => o.id !== g.target).map((o) => o.id);
  if (offerId === undefined) {
    if (g.selected.size === others.length) g.selected.clear(); else g.selected = new Set(others);
  } else if (offerId !== g.target) {
    if (g.selected.has(offerId)) g.selected.delete(offerId); else g.selected.add(offerId);
  }
  ddRenderGroup(g);
  ddUpdateSummary();
}

async function ddMakeTarget() {
  const sel = dd.selectedRow;
  if (!sel) { alertBox("Oferta docelowa", "Zaznacz w tabeli ofertę (nie wiersz grupy), która ma zostać docelową."); return; }
  const g = dd.byNumber.get(sel.n);
  if (!g || sel.id === g.target) return;
  const others = g.offers.filter((o) => o.id !== g.target).map((o) => o.id);
  const wasAll = others.length > 0 && g.selected.size === others.length && others.every((id) => g.selected.has(id));
  const updated = await engine.call("dedup_set_target", [g.n, sel.id]);
  g.target = updated.target; g.offers = updated.offers; g.compliance = updated.compliance; g.price = updated.price;
  if (wasAll) g.selected = new Set(g.offers.filter((o) => o.id !== g.target).map((o) => o.id));
  else g.selected.delete(sel.id);
  dd.exported = false;
  ddRenderGroup(g);
  ddUpdateSummary();
}

function ddSelectAll(value) {
  for (const g of dd.shown) g.selected = value ? new Set(g.offers.filter((o) => o.id !== g.target).map((o) => o.id)) : new Set();
  ddRender();
}

function ddSelectionPayload() {
  const selection = {};
  for (const g of dd.base) if (g.selected.size) selection[g.n] = [...g.selected];
  return { selection, visible: dd.base.map((g) => g.n), ratings: $("#x-ratings").checked, sold: $("#x-sold").checked, redirect: $("#x-redirect").checked };
}

async function ddExport() {
  const payload = ddSelectionPayload();
  if (!Object.keys(payload.selection).length) {
    alertBox("Eksport", "Nie zaznaczono żadnej pozycji. Zaznacz duble checkboxem lub kliknij „Zaznacz wszystkie”."); return;
  }
  payload.backup = store.get("backup", true);
  try {
    const r = await engine.call("dedup_export", [JSON.stringify(payload)]);
    await downloadAll(r.files);
    dd.exported = true;
    ddUpdateSummary();
    $("#dd-status").textContent = `Pobrano plik ${r.files[0].name} (${num(r.count)} wierszy).`;
    let info = `Zapisano ${num(r.count)} par ofert do pliku:\n${r.files[0].name}`;
    if (r.files[1]) info += `\n\nKopia (backup) z opisem zmian:\n${r.files[1].name}`;
    info += "\n\nPliki znajdziesz w folderze pobranych plików przeglądarki.";
    alertBox("Eksport", info);
  } catch (err) { alertBox("Eksport", err.message, { warn: true }); }
}

const MAX_MAILTO = 1900;
function buildMailto(to, subject, body) {
  const recipients = to.split(/[;,]/).map((x) => x.trim()).filter(Boolean);
  const bad = recipients.filter((x) => !/^[^@\s;,]+@[^@\s;,]+\.[^@\s;,]+$/.test(x));
  if (!recipients.length) throw new Error("Wpisz adres e-mail sprzedawcy.");
  if (bad.length) throw new Error("Nieprawidłowy adres e-mail: " + bad.join(", "));
  const text = body.replace(/\r\n/g, "\n").replace(/\n/g, "\r\n");
  const make = (t) => `mailto:${recipients.map(encodeURIComponent).join(",").replace(/%40/g, "@")}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(t)}`;
  let url = make(text);
  if (url.length <= MAX_MAILTO) return { url, truncated: false };
  const note = "\r\n\r\n[Treść skrócona - pełną treść wklej ze schowka (Ctrl+V)]";
  let lo = 0, hi = text.length;
  while (lo < hi) { const mid = Math.floor((lo + hi + 1) / 2); if (make(text.slice(0, mid) + note).length <= MAX_MAILTO) lo = mid; else hi = mid - 1; }
  let cut = text.slice(0, lo);
  if (cut.includes("\r\n")) cut = cut.slice(0, cut.lastIndexOf("\r\n"));
  return { url: make(cut + note), truncated: true };
}

async function ddOpenReport(approval) {
  const payload = Object.assign(ddSelectionPayload(), { approval, signature: store.get("signature", "Pozdrawiam") });
  let r;
  try { r = await engine.call("dedup_report", [JSON.stringify(payload)]); } catch (err) {
    alertBox(approval ? "Raport do akceptacji" : "Raport", err.message); return;
  }
  const title = r.approval ? "Propozycja deduplikacji do akceptacji sprzedawcy" : "Raport z deduplikacji dla sprzedawcy";
  const subject = r.approval ? "Deduplikacja ofert - prośba o akceptację" : "Deduplikacja ofert - podsumowanie";
  modal(`<h2>${title}</h2>
    <div class="form">
      <label for="r-to">E-mail sprzedawcy:</label><input type="text" id="r-to" value="${esc(store.get("last_seller_email", ""))}">
      <label for="r-subject">Temat:</label><input type="text" id="r-subject" value="${esc(subject)}">
    </div>
    <div class="bar"><span>Raport:</span>
      <label class="chk"><input type="radio" name="r-kind" value="default" checked> domyślny (podsumowanie i 10 przykładów)</label>
      <label class="chk"><input type="radio" name="r-kind" value="full"> pełny (cała lista w pliku tekstowym)</label></div>
    <div class="muted small">${esc(r.summary)}</div>
    ${r.approval ? '<div class="warnline small">Propozycja przed deduplikacją: sprzedawca odpowiada mailem, czy akceptuje zmiany. Plik CSV nie jest jeszcze generowany.</div>' : ""}
    <div>Podgląd treści (możesz ją edytować przed skopiowaniem lub otwarciem szkicu):</div>
    <textarea id="r-text"></textarea>
    <div class="muted small" id="r-full-info"></div>
    <div class="buttons">
      <button class="btn left" id="r-full">Pobierz pełny raport (.txt)</button>
      <button class="btn" id="r-copy">Kopiuj treść</button>
      <button class="btn accent" id="r-draft">Otwórz szkic maila</button>
      <button class="btn" data-close>Zamknij</button>
    </div>`, {
    wide: true,
    onOpen: (box) => {
      const ta = $("#r-text", box);
      ta.value = r.default;
      const fullDownload = () => download(r.full_name, r.full, { bom: true, crlf: true });
      $$("input[name=r-kind]", box).forEach((x) => x.addEventListener("change", () => {
        $("#r-full-info", box).textContent = $("input[name=r-kind]:checked", box).value === "full" ?
          "Pełna lista zostanie pobrana jako plik tekstowy. Dołącz go do wiadomości lub wklej jego treść samodzielnie." : "";
      }));
      $("#r-full", box).addEventListener("click", fullDownload);
      $("#r-copy", box).addEventListener("click", () => copyText(ta.value.trimEnd() + "\n", "Treść raportu skopiowano do schowka. Wklej ją do zadania lub maila (Ctrl+V)."));
      $("#r-draft", box).addEventListener("click", async () => {
        const body = ta.value.trimEnd() + "\n";
        let mail;
        try { mail = buildMailto($("#r-to", box).value, $("#r-subject", box).value, body); } catch (err) { toast(err.message); $("#r-to", box).focus(); return; }
        if ($("input[name=r-kind]:checked", box).value === "full") fullDownload();
        try { await navigator.clipboard.writeText(body); } catch (e) { /* brak dostępu do schowka */ }
        store.set("last_seller_email", $("#r-to", box).value.trim());
        window.location.href = mail.url;
        $("#r-full-info", box).textContent = "Otworzono szkic wiadomości w programie pocztowym. Sprawdź treść i wyślij." +
          (mail.truncated ? " Treść była za długa dla szkicu i została skrócona. Pełna treść jest w schowku: zaznacz treść szkicu i wklej ją (Ctrl+V)." : " Treść jest też w schowku.");
      });
    },
  });
}

async function ddFind() {
  const query = $("#dd-find").value.trim();
  if (!query) { $("#dd-find").focus(); return; }
  let r;
  try { r = await engine.call("dedup_find", [JSON.stringify({ query, field: $("#dd-find-field").value, visible: dd.base.map((g) => g.n) })]); } catch (err) {
    alertBox("Znajdź ofertę", err.message); return;
  }
  if (!r.matches) { alertBox("Znajdź ofertę", `Nie znaleziono oferty dla: ${query}\nSprawdź numer albo wybierz inne pole wyszukiwania.`); return; }
  if (r.groups.length) {
    dd.findActive = true;
    dd.found = new Set(r.found);
    dd.shown = r.groups.map((n) => dd.byNumber.get(n)).filter(Boolean);
    dd.shown.forEach((g) => dd.open.add(g.n));
    ddRender();
    $("#dd-find-clear").disabled = false;
    const first = $("#dd-table tr.found");
    if (first) first.scrollIntoView({ block: "center" });
  }
  $("#dd-status").textContent = r.status;
  if (r.outside) {
    modal(`<h2>${r.outside_count === 1 ? "Oferta poza grupami dubli" : "Oferty poza grupami dubli"}</h2>
      <div class="text" id="o-text"></div>
      <div class="buttons"><button class="btn" id="o-copy">Kopiuj treść</button><button class="btn accent" data-close>Zamknij</button></div>`, {
      wide: true,
      onOpen: (box) => {
        const el = $("#o-text", box);
        el.innerHTML = esc(r.outside).replace(/^(WYNIK: oferta NIE.*)$/gm, '<span class="bad">$1</span>').replace(/^(WYNIK: oferta należy.*)$/gm, '<span class="good">$1</span>');
        $("#o-copy", box).addEventListener("click", () => copyText(r.outside, "Skopiowano treść do schowka."));
      },
    });
  }
}

function ddClearFind() {
  $("#dd-find").value = "";
  ddApplyResultFilter();
  $("#dd-status").textContent = "Pokazano wszystkie grupy.";
}

function ddReset() {
  engine.call("dedup_reset").catch(() => {});
  dd.loaded = false; dd.fileName = ""; dd.total = 0;
  $("#dd-file").value = "";
  $("#dd-file-info").textContent = "Nie wybrano pliku. Możesz też przeciągnąć plik na stronę.";
  $("#dd-file-info").classList.remove("pre");
  $("#dd-find").value = ""; $("#dd-find").disabled = true; $("#dd-find-btn").disabled = true;
  $$("input[data-rf]").forEach((x) => { x.checked = false; });
  ddClearResults();
  ddSetBusy(false, "Wgraj plik z ofertami, aby rozpocząć.");
}

// ------------------------------------------------------------------ tryb bezpieczny i zdjęcia
let safeMode = true; // po każdym wejściu na stronę tryb jest włączony

function applySafeMode(on, announce) {
  safeMode = on;
  $("#btn-safe").classList.toggle("off", !on);
  $("#safe-label").textContent = on ? "Tryb bezpieczny: włączony" : "Tryb bezpieczny: wyłączony";
  const head = $("#tip-safe").content.querySelector("#tip-safe-head");
  head.textContent = on ? "Tryb bezpieczny jest włączony: strona nie łączy się z żadnym innym serwerem."
    : "Tryb bezpieczny jest wyłączony: przycisk „Porównaj” pobiera zdjęcia ofert z adresów zapisanych w pliku.";
  refreshTip($("#btn-safe"));
  if (announce) toast(on ? "Tryb bezpieczny włączony: strona odcięta od innych serwerów"
    : "Tryb bezpieczny wyłączony: porównywanie zdjęć jest dostępne");
}

function ddCompare(g) {
  if (safeMode) {
    alertBox("Tryb bezpieczny", "Tryb bezpieczny jest włączony, więc strona nie pobiera zdjęć z internetu.\n\n" +
      "Aby porównać zdjęcia, wyłącz tryb bezpieczny ikoną tarczy w prawym górnym rogu. Kolumna „Zgodność” nadal porównuje zdjęcia po skrótach zapisanych w pliku, bez pobierania.");
    return;
  }
  const cards = g.offers.map((o) => {
    const isTarget = o.id === g.target;
    const urls = o.img || [];
    return `<div class="photo${isTarget ? " target" : ""}">
      <div class="img" data-urls="${esc(JSON.stringify(urls))}">${urls.length ? "Ładowanie…" : "Brak zdjęcia w pliku"}</div>
      <div class="role">${isTarget ? "★ docelowa" : "przenieś"} · ID ${esc(o.id)}</div>
      <div class="nm" title="${esc(o.name)}">${esc(o.name)}</div>
      <div class="muted">SKU ${esc(o.sku || "–")} · ${o.price ? esc(o.price) : "brak ceny"}</div></div>`;
  }).join("");
  modal(`<h2>Zdjęcia główne ofert z grupy</h2><div class="muted small">Zielona ramka = oferta docelowa. Zdjęcia są pobierane prosto z adresów zapisanych w pliku.</div>
    <div class="photos">${cards}</div>
    <div class="buttons"><button class="btn accent" data-close>Zamknij</button></div>`, {
    wide: true,
    onOpen: (box) => {
      $$(".img[data-urls]", box).forEach((slot) => {
        const urls = JSON.parse(slot.dataset.urls);
        if (!urls.length) return;
        const img = new Image();
        img.referrerPolicy = "no-referrer";
        img.alt = "";
        let i = 0;
        img.onload = () => { slot.textContent = ""; slot.appendChild(img); };
        img.onerror = () => { i += 1; if (i < urls.length) img.src = urls[i]; else slot.textContent = "Nie udało się pobrać zdjęcia"; };
        img.src = urls[0];
      });
    },
  });
}

function ddInit() {
  ddApplySavedFilters();
  ddBuildSourcesMenu();
  ddBuildColumnsMenu();
  ddRender();
  $("#dd-file").addEventListener("change", (e) => ddLoadFile(e.target.files[0]));
  $("#dd-search").addEventListener("click", ddSearch);
  $("#f-save").addEventListener("click", () => { store.set("dedup_filters", ddFilterState()); toast("Zapisano bieżące filtry jako domyślne"); });
  $("#f-sources .dropdown-menu").addEventListener("change", (e) => {
    const s = e.target.dataset.src; if (s === undefined) return;
    if (e.target.checked) dd.chosenSources.add(s); else dd.chosenSources.delete(s);
    ddSourcesLabel();
  });
  $("#f-sources .dropdown-menu").addEventListener("click", (e) => {
    if (e.target.matches("[data-src-all]")) { dd.chosenSources = new Set(dd.sources); ddBuildSourcesMenu(); }
    if (e.target.matches("[data-src-rss]")) { dd.chosenSources = new Set(["rss"]); ddBuildSourcesMenu(); }
  });
  $$("input[data-rf]").forEach((x) => x.addEventListener("change", ddApplyResultFilter));
  $("#dd-rf-clear").addEventListener("click", () => { $$("input[data-rf]").forEach((x) => { x.checked = false; }); ddApplyResultFilter(); });
  $("#dd-select-all").addEventListener("click", () => ddSelectAll(true));
  $("#dd-select-none").addEventListener("click", () => ddSelectAll(false));
  $("#dd-expand").addEventListener("click", () => {
    if (!dd.shown.length) return;
    const expand = !dd.open.has(dd.shown[0].n);
    dd.shown.forEach((g) => { if (expand) dd.open.add(g.n); else dd.open.delete(g.n); });
    ddRender();
  });
  $("#dd-make-target").addEventListener("click", ddMakeTarget);
  $("#dd-export").addEventListener("click", ddExport);
  $("#dd-approval").addEventListener("click", () => ddOpenReport(true));
  $("#dd-report").addEventListener("click", () => ddOpenReport(false));
  $("#dd-find-btn").addEventListener("click", ddFind);
  $("#dd-find").addEventListener("keydown", (e) => { if (e.key === "Enter") ddFind(); });
  $("#dd-find-clear").addEventListener("click", ddClearFind);

  const tbody = $("#dd-table tbody");
  tbody.addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-n]");
    if (!tr) return;
    const g = dd.byNumber.get(Number(tr.dataset.n));
    if (!g) return;
    const td = e.target.closest("td");
    const offerId = tr.dataset.id;
    if (td && td.dataset.pick) { ddToggle(g, offerId); return; }
    if (td && td.dataset.cmp) { ddCompare(g); return; }
    if (td && td.dataset.copy) { copyText(td.dataset.copy); }
    if (offerId === undefined) {
      if (dd.open.has(g.n)) dd.open.delete(g.n); else dd.open.add(g.n);
      ddRenderGroup(g);
    } else {
      const prev = dd.selectedRow;
      dd.selectedRow = { n: g.n, id: offerId };
      if (prev && prev.n !== g.n) { const pg = dd.byNumber.get(prev.n); if (pg) ddRenderGroup(pg); }
      ddRenderGroup(g);
    }
  });
  tbody.addEventListener("dblclick", (e) => {
    const tr = e.target.closest("tr[data-id]");
    const td = e.target.closest("td");
    if (!tr || (td && (td.dataset.pick || td.dataset.copy))) return;
    dd.selectedRow = { n: Number(tr.dataset.n), id: tr.dataset.id };
    ddMakeTarget();
  });
  tbody.addEventListener("keydown", (e) => {
    if (e.key === " " && dd.selectedRow) { e.preventDefault(); const g = dd.byNumber.get(dd.selectedRow.n); if (g) ddToggle(g, dd.selectedRow.id); }
  });
}

// =================================================================== PORZĄDEK Z OFERTAMI
const STEPS = {
  simple: "Potrzebny tylko plik od sprzedawcy (plik A). Program tworzy CSV: externalId;archived, gdzie każda oferta z pliku A ma archived = false.\nDalej, poza programem: 1) zarchiwizuj wszystkie oferty w sklepie, 2) wgraj plik CSV przez import CSV i uruchom utworzoną akcję, 3) opcjonalnie dezaktywuj oferty, odmroź je i wgraj plik źródłowy.",
  standard: "Potrzebny plik od sprzedawcy (plik A) i plik ze sklepu (plik E). Program łączy „ID oferty” z pliku A z „ID w sklepie” z pliku E i tworzy CSV: externalId;archived;status.\n• Produkty nieznajdujące się w pliku od sprzedawcy (plik A) będą miały ustawione: archived = true, status = inactive.\n• Produkty, które są w pliku od sprzedawcy (plik A) i w sklepie (plik E), będą miały ustawione: archived = false, status ustawiony zgodnie z plikiem od sprzedawcy (plik A).\nDalej, poza programem: 1) wgraj plik CSV przez import CSV i uruchom akcję (ręczne archiwizowanie nie jest potrzebne), 2) na koniec odmroź oferty i wgraj plik źródłowy.",
  advanced: "Jak tryb standardowy, a dodatkowo wybrane kolumny (cena, ilość, nazwa…) z pliku sprzedawcy (plik A). Dane do dodatkowych kolumn pochodzą wyłącznie z pliku od sprzedawcy (plik A), nigdy z pliku ze sklepu (plik E). Produkty archiwizowane mają te kolumny puste (puste pole = bez zmiany).\nDalej, poza programem: 1) wgraj plik CSV przez import CSV i uruchom akcję, 2) na koniec odmroź oferty i wgraj plik źródłowy.",
};
const MODE_NAMES = { simple: "uproszczony", standard: "standardowy", advanced: "zaawansowany" };
const TESTING_TIP = "W trakcie testów: format tego pola w sklepie nie jest jeszcze potwierdzony. Dane z pliku A mogą nie zostać przyjęte przy imporcie albo nie zmienić tego pola. Sprawdź wynik na kilku ofertach, zanim użyjesz tej kolumny dla całego sklepu.";
const EXTRA_COLUMNS = [
  ["price", "Cena", true, "Cena z pliku od sprzedawcy (plik A), zawsze z kropką (np. 13.50), żeby nie została odczytana jako grosze."],
  ["stock", "Ilość (stan)", true, "Liczba sztuk z pliku od sprzedawcy (plik A)."],
  ["name", "Nazwa", false, "Tytuł oferty z pliku od sprzedawcy (plik A)."],
  ["sku", "SKU", false, "Sygnatura / SKU sprzedającego z pliku od sprzedawcy (plik A)."],
  ["ean", "EAN", false, "Tylko gdy w pliku od sprzedawcy (plik A) jest prawdziwy kod EAN (8-14 cyfr). Inne identyfikatory produktu są pomijane."],
  ["dispatchTime", "Czas wysyłki", false, "Zamieniony na pełną liczbę dni (natychmiast = 0, 24 godziny = 1, 3 dni = 3)."],
  ["images", "Zdjęcia", false, "Adresy zdjęć zamienione na format JSON: [{\"url\": \"…\", \"isVariantImage\": false}]."],
  ["description", "Opis", false, "Opis skopiowany 1:1 z pliku od sprzedawcy (plik A, JSON). Sprawdź przed importem, czy format opisu jest akceptowany przez sklep."],
  ["invoiceType", "Rodzaj faktury", false, "faktura VAT = vatInvoice, faktura VAT-marża = vatInvoiceWithMarginScheme, faktura bez VAT = invoiceWithoutVat."],
  ["deliveryPriceList", "Cennik dostawy", false, "Nazwa cennika z pliku od sprzedawcy (plik A, bez „(id: …)”). Gdy sklep nie ma cennika o tej nazwie, użyje cennika domyślnego."],
];
const TESTING_KEYS = new Set(["dispatchTime", "images", "description", "invoiceType", "deliveryPriceList"]);
const OUTCOME_LABELS = { archived: "Archiw.", status: "Status", price: "Cena", stock: "Ilość", name: "Nazwa", sku: "SKU", ean: "EAN", dispatchTime: "Czas wys.", images: "Zdjęcia", description: "Opis", invoiceType: "Faktura", deliveryPriceList: "Cennik" };
const MAX_ROWS = 20000;

const od = { sources: [], selectedSource: null, shop: null, plan: false, sourceOnly: 0, busy: 0, findTimer: null };

function odMode() { return $("input[name=o-mode]:checked").value; }
function odExtra() { return odMode() === "advanced" ? $$("#o-extra input:checked").map((x) => x.dataset.extra) : []; }
function odFilters() { return $$("input[data-of]:checked").map((x) => x.dataset.of); }

function odSetBusy(delta, text) {
  od.busy += delta;
  if (text) $("#o-status").textContent = text;
  odButtons();
}

function odButtons() {
  const idle = od.busy === 0;
  $("#o-src-remove").disabled = !idle || !od.sources.length;
  $("#o-src-clear").disabled = !idle || !od.sources.length;
  $("#o-generate").disabled = !idle || !od.plan || !od.rows;
  $("#o-source-only").disabled = !idle || !od.plan || !od.sourceOnly;
}

function odRenderSources() {
  $("#o-src-table tbody").innerHTML = od.sources.map((s) =>
    `<tr data-name="${esc(s.name)}" class="${od.selectedSource === s.name ? "sel" : ""}"><td>${esc(s.name)}</td><td class="num">${num(s.count)}</td></tr>`).join("") ||
    '<tr><td colspan="2" class="muted">Brak plików</td></tr>';
}

function odUpdateFilters() {
  const mode = odMode();
  const hasStatus = mode !== "simple";
  ["active", "inactive"].forEach((k) => { const el = $(`input[data-of="${k}"]`); el.disabled = !hasStatus; if (!hasStatus) el.checked = false; });
  $("#o-filter-line2").classList.toggle("hidden", mode !== "advanced");
  const extra = new Set(odExtra());
  $$("#o-filter-line2 input").forEach((el) => {
    const enabled = extra.has(el.dataset.of.slice(4));
    el.disabled = !enabled;
    if (!enabled) el.checked = false;
  });
}

function odModeChanged() {
  const mode = odMode();
  $("#o-steps").textContent = STEPS[mode];
  const needsShop = mode !== "simple";
  $("#o-shop-file").disabled = !needsShop;
  $("#o-shop-btn").classList.toggle("disabled", !needsShop);
  $("#o-shop-btn").toggleAttribute("aria-disabled", !needsShop);
  $("#o-protect").disabled = !needsShop;
  $("#o-shop-head").classList.toggle("muted", !needsShop);
  $("#o-extra-card").classList.toggle("hidden", mode !== "advanced");
  odUpdateFilters();
  odRecompute();
}

function odOutcomeHtml(outcome, fields) {
  return `<span class="badges">${fields.map((f) => `<span class="badge">${OUTCOME_LABELS[f]}<i class="${outcome[f]}">${MARK[outcome[f]]}</i></span>`).join("")}</span>`;
}

function odRenderPreview(r) {
  const head = $("#o-table thead"), body = $("#o-table tbody");
  if (!r.plan) {
    head.innerHTML = ""; body.innerHTML = "";
    $("#o-empty").classList.remove("hidden");
    $("#o-empty").textContent = od.sources.length ? "Dodaj plik ze sklepu (plik E), aby zobaczyć podgląd." : "Dodaj plik od sprzedawcy (plik A), aby zobaczyć podgląd.";
    $("#o-prev-title").textContent = "Podgląd pliku CSV";
    $("#o-find-info").textContent = "";
    return;
  }
  $("#o-empty").classList.add("hidden");
  const shown = r.preview.length;
  $("#o-prev-title").textContent = r.total > shown ? `Podgląd pliku CSV (${num(shown)} z ${num(r.total)} wierszy)` : `Podgląd pliku CSV (${num(r.total)} wierszy)`;
  head.innerHTML = "<tr><th>Status po wgraniu pliku i operacji</th>" + r.cols.map((c) => `<th>${esc(c)}</th>`).join("") + "<th>Skąd</th><th>Nazwa (podgląd)</th></tr>";
  body.innerHTML = r.preview.map((row) => `<tr><td>${odOutcomeHtml(row.outcome, r.outcome_fields)}</td>` +
    row.values.map((v, i) => r.cols[i] === "externalId" ? `<td class="copy" data-copy="${esc(v)}" title="Kliknij, aby skopiować">${esc(v)}</td>` : `<td title="${esc(v)}">${esc(v)}</td>`).join("") +
    `<td>${esc(row.kind)}</td><td title="${esc(row.name)}">${esc(row.name)}</td></tr>`).join("");
  $("#o-find-info").textContent = r.find_info || "";
}

let odSeq = 0;
async function odRecompute() {
  const seq = ++odSeq;
  const payload = { mode: odMode(), protect: $("#o-protect").checked, extra: odExtra(), filters: odFilters(), find: $("#o-find").value };
  let r;
  try { r = await engine.call("order_compute", [JSON.stringify(payload)]); } catch (err) { alertBox("Porządek z ofertami", err.message, { warn: true }); return; }
  if (seq !== odSeq) return;
  od.plan = r.plan; od.rows = r.rows; od.sourceOnly = r.source_only;
  $("#o-summary").textContent = r.summary;
  $("#o-note").textContent = r.note;
  odRenderPreview(r);
  odButtons();
}

async function odRefreshPreview() {
  if (!od.plan) return odRecompute();
  const seq = ++odSeq;
  const r = await engine.call("order_preview", [JSON.stringify({ filters: odFilters(), find: $("#o-find").value })]);
  if (seq !== odSeq) return;
  odRenderPreview(r);
}

async function odAddSources(files) {
  for (const file of files) {
    if (od.sources.some((s) => s.name === file.name)) { $("#o-status").textContent = `Plik ${file.name} jest już na liście.`; continue; }
    odSetBusy(1, `Wczytywanie pliku ${file.name}…`);
    try {
      const r = await engine.call("order_add_source", [], file);
      od.sources.push({ name: file.name, count: r.count });
      odRenderSources();
      $("#o-status").textContent = `Wczytano ${num(r.count)} ofert z pliku ${file.name}.`;
    } catch (err) {
      $("#o-status").textContent = "Nie udało się wczytać pliku od sprzedawcy (plik A).";
      await alertBox("Plik od sprzedawcy (plik A)", `${file.name}\n\n${err.message}`, { warn: true });
    } finally { odSetBusy(-1); }
  }
  $("#o-src-file").value = "";
  odRecompute();
}

async function odLoadShop(file) {
  if (!file) return;
  odSetBusy(1, `Wczytywanie pliku ${file.name}…`);
  try {
    const r = await engine.call("order_load_shop", [], file);
    od.shop = file.name;
    $("#o-shop-info").textContent = `${file.name} (${num(r.count)} produktów)`;
    $("#o-status").textContent = `Wczytano ${num(r.count)} produktów z pliku ze sklepu (plik E).`;
  } catch (err) {
    $("#o-status").textContent = "Nie udało się wczytać pliku ze sklepu (plik E).";
    alertBox("Plik ze sklepu (plik E)", `${file.name}\n\n${err.message}`, { warn: true });
  } finally { odSetBusy(-1); $("#o-shop-file").value = ""; }
  odRecompute();
}

function namesDialog(names, counts) {
  return new Promise((resolve) => {
    const many = names.length > 1;
    const info = many ? `Wynik zostanie podzielony na ${names.length} pliki (maks. ${num(MAX_ROWS)} ofert w pliku). Wpisz nazwę dla każdego z nich.` : "Wpisz nazwę pliku.";
    modal(`<h2>${many ? "Własne nazwy plików" : "Własna nazwa pliku"}</h2><div>${info}</div>
      <div class="names-form">${names.map((n, i) => `<label for="nm-${i}">${many ? `Plik ${i + 1} (${num(counts[i])} wierszy):` : `Plik (${num(counts[i])} wierszy):`}</label>
        <input type="text" id="nm-${i}" value="${esc(n.replace(/\.csv$/i, ""))}"><span class="muted">.csv</span>`).join("")}</div>
      <div class="warnline small" id="nm-err"></div>
      <div class="buttons"><button class="btn" data-close data-no>Anuluj</button><button class="btn accent" id="nm-ok">Zapisz</button></div>`, {
      onOpen: (box, close) => {
        $("[data-no]", box).addEventListener("click", () => resolve(null));
        const first = $("#nm-0", box); first.focus(); first.select();
        const ok = () => {
          const out = [];
          for (let i = 0; i < names.length; i++) {
            let n = $(`#nm-${i}`, box).value.trim().replace(/\.csv$/i, "").trim();
            if (!n) { $("#nm-err", box).textContent = `Wpisz nazwę pliku ${i + 1}.`; return; }
            if (/[\\/:*?"<>|]/.test(n)) { $("#nm-err", box).textContent = `Nazwa pliku ${i + 1} zawiera niedozwolony znak (\\ / : * ? " < > |).`; return; }
            out.push(n + ".csv");
          }
          if (new Set(out.map((x) => x.toLowerCase())).size !== out.length) { $("#nm-err", box).textContent = "Każdy plik musi mieć inną nazwę."; return; }
          close(); resolve(out);
        };
        $("#nm-ok", box).addEventListener("click", ok);
        box.addEventListener("keydown", (e) => { if (e.key === "Enter") ok(); });
      },
    });
  });
}

async function odGenerate() {
  if (!od.plan || !od.rows) { alertBox("Generuj plik CSV", "Brak danych do zapisania. Wczytaj potrzebne pliki."); return; }
  if (odMode() === "advanced" && !odExtra().length &&
      !(await confirmBox("Generuj plik CSV", "Nie wybrano żadnej dodatkowej kolumny. Plik będzie taki sam jak w trybie standardowym. Kontynuować?"))) return;
  const d = await engine.call("order_default_names");
  let names = d.names;
  if ($("input[name=o-names]:checked").value === "custom") {
    names = await namesDialog(d.names, d.counts);
    if (!names) return;
  }
  let r;
  try { r = await engine.call("order_generate", [JSON.stringify(names)]); } catch (err) { alertBox("Generuj plik CSV", err.message, { warn: true }); return; }
  await downloadAll(r.files);
  const modeName = MODE_NAMES[odMode()];
  let info;
  if (r.files.length === 1) {
    info = `Zapisano ${num(r.files[0].rows)} wierszy (tryb ${modeName}) do pliku:\n${r.files[0].name}`;
    $("#o-status").textContent = `Pobrano plik ${r.files[0].name} (${num(r.files[0].rows)} wierszy).`;
  } else {
    info = `Wynik ma ${num(r.total)} wierszy (tryb ${modeName}), więc został podzielony na ${r.files.length} pliki po maks. ${num(MAX_ROWS)} wierszy.\n\n` +
      r.files.map((f, i) => `${i + 1}. ${f.name} (${num(f.rows)} wierszy)`).join("\n") +
      "\n\nWgraj wszystkie pliki po kolei przez import CSV, a dopiero potem po kolei uruchom akcje z tych plików (w tej samej kolejności).";
    $("#o-status").textContent = `Pobrano ${r.files.length} pliki (${num(r.total)} wierszy).`;
  }
  if (r.source_only) {
    info += `\n\n${num(r.source_only)} nowych ofert z pliku A (jeszcze ich nie ma w sklepie) nie trafiło do pliku CSV. Dojdą po końcowym wgraniu pliku od sprzedawcy (plik A). Ich listę pobierzesz przyciskiem „Zapisz listę nowych ofert”.`;
  }
  info += "\n\nPliki znajdziesz w folderze pobranych plików przeglądarki.";
  alertBox("Generuj plik CSV", info);
}

async function odSourceOnly() {
  try {
    const r = await engine.call("order_source_only");
    await downloadAll(r.files);
    $("#o-status").textContent = `Pobrano listę ${num(r.count)} ofert: ${r.files[0].name}`;
  } catch (err) { alertBox("Zapisz listę", err.message); }
}

function odReset() {
  engine.call("order_reset").then(() => odRecompute()).catch(() => {});
  od.sources = []; od.selectedSource = null; od.shop = null; od.plan = false;
  $("#o-shop-info").textContent = "Nie wybrano pliku";
  $("#o-find").value = "";
  $$("input[data-of]").forEach((x) => { x.checked = false; });
  odRenderSources();
  $("#o-status").textContent = "Dodaj plik od sprzedawcy (plik A), aby rozpocząć.";
}

function odInit() {
  $("#o-extra").innerHTML = EXTRA_COLUMNS.map(([key, label, def, tip]) =>
    `<div><label class="chk" data-tip="${esc(tip)}"><input type="checkbox" data-extra="${key}" ${def ? "checked" : ""}> ${esc(label)} (${key})` +
    (TESTING_KEYS.has(key) ? `<span class="testing" data-tip="${esc(TESTING_TIP)}">(w trakcie testów)</span>` : "") + "</label></div>").join("");
  $("#o-filter-line2").insertAdjacentHTML("beforeend", EXTRA_COLUMNS.map(([key]) =>
    `<label class="chk"><input type="checkbox" data-of="chg:${key}"> ${OUTCOME_LABELS[key]}</label>`).join(""));
  odRenderSources();
  $$("input[name=o-mode]").forEach((x) => x.addEventListener("change", odModeChanged));
  $("#o-src-file").addEventListener("change", (e) => odAddSources(Array.from(e.target.files)));
  $("#o-shop-file").addEventListener("change", (e) => odLoadShop(e.target.files[0]));
  $("#o-protect").addEventListener("change", odRecompute);
  $("#o-extra").addEventListener("change", () => { odUpdateFilters(); odRecompute(); });
  $("#o-src-table tbody").addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-name]"); if (!tr) return;
    od.selectedSource = tr.dataset.name; odRenderSources();
  });
  $("#o-src-remove").addEventListener("click", async () => {
    if (!od.selectedSource) { alertBox("Plik od sprzedawcy (plik A)", "Zaznacz plik na liście, który chcesz usunąć."); return; }
    await engine.call("order_remove_source", [od.selectedSource]);
    od.sources = od.sources.filter((s) => s.name !== od.selectedSource);
    od.selectedSource = null; odRenderSources(); odRecompute();
  });
  $("#o-src-clear").addEventListener("click", async () => {
    for (const s of od.sources) await engine.call("order_remove_source", [s.name]);
    od.sources = []; od.selectedSource = null; odRenderSources(); odRecompute();
  });
  $$("input[data-of]").forEach((x) => x.addEventListener("change", odRefreshPreview));
  $("#o-filter-line2").addEventListener("change", odRefreshPreview);
  $("#o-filters-clear").addEventListener("click", () => { $$("input[data-of]").forEach((x) => { x.checked = false; }); odRefreshPreview(); });
  $("#o-find").addEventListener("input", () => { clearTimeout(od.findTimer); od.findTimer = setTimeout(odRefreshPreview, 300); });
  $("#o-find").addEventListener("keydown", (e) => { if (e.key === "Enter") odRefreshPreview(); });
  $("#o-find-clear").addEventListener("click", () => { $("#o-find").value = ""; odRefreshPreview(); });
  $("#o-table tbody").addEventListener("click", (e) => {
    const td = e.target.closest("td[data-copy]");
    if (td) { copyText(td.dataset.copy, `Skopiowano do schowka ID zewnętrzne: ${td.dataset.copy}`); $("#o-status").textContent = `Skopiowano do schowka ID zewnętrzne: ${td.dataset.copy}`; }
  });
  $("#o-generate").addEventListener("click", odGenerate);
  $("#o-source-only").addEventListener("click", odSourceOnly);
  $("#o-steps").textContent = STEPS[odMode()];
  odUpdateFilters();
  odButtons();
}

// =================================================================== USTAWIENIA i start
function settingsInit() {
  $$("input[name=s-theme]").forEach((r) => r.addEventListener("change", () => applyTheme(r.value)));
  $("#s-backup").checked = store.get("backup", true);
  $("#s-backup").addEventListener("change", (e) => store.set("backup", e.target.checked));
  $("#s-signature").value = store.get("signature", "Pozdrawiam");
  $("#s-signature").addEventListener("input", (e) => store.set("signature", e.target.value));
  $("#s-clear").addEventListener("click", async () => {
    if (!(await confirmBox("Ustawienia", "Usunąć zapamiętane ustawienia, filtry i adres e-mail z tej przeglądarki?", "Usuń"))) return;
    store.clear();
    $("#s-backup").checked = true; $("#s-signature").value = "Pozdrawiam";
    dd.hidden = new Set(); ddBuildColumnsMenu(); ddRender();
    applyTheme("light");
    toast("Usunięto zapamiętane ustawienia");
  });
}

function setupDropdowns() {
  document.addEventListener("click", (e) => {
    const toggle = e.target.closest(".dd-toggle");
    const inside = e.target.closest(".dropdown");
    $$(".dropdown.open").forEach((d) => { if (d !== inside) d.classList.remove("open"); });
    if (toggle) toggle.parentElement.classList.toggle("open");
  });
}

function setupDragDrop() {
  const hint = $("#drop-hint");
  let depth = 0;
  window.addEventListener("dragenter", (e) => { if (e.dataTransfer && Array.from(e.dataTransfer.types).includes("Files")) { depth++; hint.classList.remove("hidden"); } });
  window.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) hint.classList.add("hidden"); });
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => {
    e.preventDefault(); depth = 0; hint.classList.add("hidden");
    const files = Array.from(e.dataTransfer.files || []);
    if (!files.length) return;
    if (currentView === "dedup") ddLoadFile(files[0]);
    else if (currentView === "order") {
      const shopZone = e.target.closest && e.target.closest("#o-shop-btn, #o-shop-info");
      if (shopZone && odMode() !== "simple") odLoadShop(files[0]); else odAddSources(files);
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  applyTheme(store.get("theme", "light"));
  applySafeMode(true, false);
  $("#btn-safe").addEventListener("click", () => applySafeMode(!safeMode, true));
  $("#btn-theme").addEventListener("click", () => applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark"));
  $$("#app .nav-item[data-view]").forEach((b) => b.addEventListener("click", () => showView(b.dataset.view)));
  $("#btn-reset").addEventListener("click", () => { if (currentView === "dedup") ddReset(); else if (currentView === "order") odReset(); toast("Wyczyszczono wczytane pliki i wyniki"); });
  setupTooltips();
  setupDropdowns();
  setupDragDrop();
  ddInit();
  odInit();
  settingsInit();
  try {
    const info = await engine.call("__ready__");
    $("#version").textContent = `wersja ${info.version} (w przeglądarce)`;
    $("#loader").classList.add("hidden");
  } catch (err) {
    $("#loader-text").textContent = "Nie udało się uruchomić silnika: " + err.message;
  }
});
