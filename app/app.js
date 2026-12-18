"use strict";
const $ = (s) => document.querySelector(s);
const view = $("#view"), titleEl = $("#title"), backBtn = $("#back"), sbox = $("#sbox"), q = $("#q");
let NAV = null, INDEX = null;
const enc = encodeURIComponent, dec = decodeURIComponent;
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fold = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

async function loadNav() {
  if (!NAV) NAV = await (await fetch("data/nav.json")).json();
  return NAV;
}
async function loadIndex() {
  if (!INDEX) {
    INDEX = await (await fetch("data/search.json")).json();
    INDEX.forEach((r) => { r.f = fold(r.t + " " + r.x); r.ft = fold(r.t); });
  }
  return INDEX;
}
// Un domaine a soit des chapitres, soit des groupes (ex. Adulte / Pédiatrie) qui ont chacun leurs chapitres.
const groupsOf = (d) => d.groups || [{ name: null, chapters: d.chapters }];
const countOf = (d) => groupsOf(d).reduce((n, g) => n + g.chapters.length, 0);
const single = (d) => !d.groups && d.chapters.length === 1; // domaine d'une seule fiche : on y va directement
function domainHref(b, d) {
  return single(d) ? `#/c/${d.chapters[0].id}` : `#/${enc(b.name)}/${enc(d.name)}`;
}
function findChapter(id) {
  for (const b of NAV) for (const d of b.domains) for (const g of groupsOf(d)) {
    const i = g.chapters.findIndex((c) => c.id === id);
    if (i >= 0) return { b, d, g: g.name, c: g.chapters[i], prev: g.chapters[i - 1], next: g.chapters[i + 1] };
  }
}
function chapterList(chs) {
  return `<ul class="list">${chs.map((c) => `<li><a href="#/c/${c.id}">${esc(c.title)}</a>${c.sections.length > 1
    ? `<div class="subs">${c.sections.map((s) => `<a href="#/c/${c.id}/${s.id}">${esc(s.title)}</a>`).join("")}</div>` : ""}</li>`).join("")}</ul>`;
}
function setHeader(title, back) {
  titleEl.textContent = title;
  document.title = title === "Fiches" ? "Fiches anesth" : title;
  backBtn.hidden = !back;
  backBtn.dataset.to = back || "";
}

async function render() {
  const h = location.hash.slice(2); // après "#/"
  const parts = h.split("/").map(dec);
  await loadNav();
  window.scrollTo(0, 0);
  if (parts[0] === "s") return renderSearch(parts.slice(1).join("/"));
  if (parts[0] === "c" && parts[1]) return renderChapter(parts[1], parts[2]);
  const tile = (b) => `tile${b.name === "Urgence" ? " urg" : ""}`;
  sbox.hidden = false;
  if (!parts[0]) {
    setHeader("Fiches", null);
    view.innerHTML = `<div class="big">${NAV.map((b) => `<a class="${tile(b)}" href="#/${enc(b.name)}">${esc(b.name)}<small>${b.domains.map((d) => esc(d.name)).join(" · ")}</small></a>`).join("")}</div>`;
    return;
  }
  const b = NAV.find((x) => x.name === parts[0]);
  if (!b) return (location.hash = "#/");
  if (!parts[1]) {
    setHeader(b.name, "#/");
    view.innerHTML = `<div class="big">${b.domains.map((d) => `<a class="${tile(b)}" href="${domainHref(b, d)}">${esc(d.name)}<small>${d.groups
      ? esc(d.groups.map((g) => g.name).join(" · ")) : single(d) ? "Fiche" : `${countOf(d)} chapitres`}</small></a>`).join("")}</div>`;
    return;
  }
  const d = b.domains.find((x) => x.name === parts[1]);
  if (!d) return (location.hash = "#/" + enc(b.name));
  const dHref = "#/" + enc(b.name) + "/" + enc(d.name);
  if (d.groups) {
    const g = d.groups.find((x) => x.name === parts[2]);
    if (!g) {
      if (parts[2]) return (location.hash = dHref);
      setHeader(d.name, "#/" + enc(b.name));
      view.innerHTML = `<div class="big">${d.groups.map((g) => `<a class="${tile(b)}" href="${dHref}/${enc(g.name)}">${esc(g.name)}<small>${g.chapters.length} fiche${g.chapters.length > 1 ? "s" : ""}</small></a>`).join("")}</div>`;
      return;
    }
    setHeader(`${d.name} · ${g.name}`, dHref);
    view.innerHTML = chapterList(g.chapters);
    return;
  }
  setHeader(`${d.name} · ${b.name}`, "#/" + enc(b.name));
  view.innerHTML = chapterList(d.chapters);
}

async function renderChapter(id, sec) {
  const f = findChapter(id);
  if (!f) return (location.hash = "#/");
  sbox.hidden = true;
  const up = single(f.d) ? `#/${enc(f.b.name)}` : `#/${enc(f.b.name)}/${enc(f.d.name)}${f.g ? "/" + enc(f.g) : ""}`;
  setHeader(f.c.title, up);
  view.innerHTML = `<p class="muted">Chargement…</p>`;
  let body, sections = f.c.sections;
  if (f.c.enc) {
    const r = await openPrivate(id);
    if (!r) return askPassword(id, sec);
    body = r.html; sections = r.sections || [];
  } else {
    try { body = await (await fetch(`c/${id}.html`)).text(); } catch (e) { body = "<p>Hors ligne : chapitre pas encore en cache.</p>"; }
  }
  const toc = sections.length > 1
    ? `<details class="toc"><summary>Sommaire du chapitre (${sections.length})</summary>${sections.map((s) => `<a href="#/c/${id}/${s.id}">${esc(s.title)}</a>`).join("")}</details>` : "";
  const pn = `<nav class="pn">${f.prev ? `<a href="#/c/${f.prev.id}">‹ ${esc(f.prev.title)}</a>` : "<span></span>"}${f.next ? `<a href="#/c/${f.next.id}">${esc(f.next.title)} ›</a>` : ""}</nav>`;
  const pages = f.c.pages || [];
  let mode = "fiche";
  try { mode = localStorage.getItem("mode") || "fiche"; } catch (e) {}
  if (!pages.length || sec || sessionStorage.getItem("hl")) mode = "fiche";
  const seg = pages.length ? `<div class="seg"><button data-m="fiche">Fiche</button><button data-m="word">Page Word</button></div>` : "";
  const word = `<div class="word">${pages.map((p) => `<img loading="lazy" src="pages/${p}" alt="Page du Word">`).join("")}<p class="muted">Touchez une page pour l'agrandir.</p></div>`;
  view.innerHTML = `<p class="crumb">${esc(f.b.name)} › ${esc(f.d.name)}${f.g ? " › " + esc(f.g) : ""}</p><h1 class="ct">${esc(f.c.title)}</h1>${seg}${f.c.pdf ? `<p class="pdfopen"><a href="${f.c.pdf}" target="_blank" rel="noopener">Ouvrir le PDF</a> <span class="muted">· touchez une page pour l'agrandir</span></p>` : ""}<div class="modefiche">${toc}<article class="fiche">${body}</article></div>${pages.length ? word : ""}${pn}`;
  const setMode = (m) => {
    view.dataset.mode = m;
    view.querySelectorAll(".seg button").forEach((b) => b.classList.toggle("on", b.dataset.m === m));
  };
  setMode(mode);
  view.querySelectorAll(".seg button").forEach((b) => b.addEventListener("click", () => {
    setMode(b.dataset.m);
    try { localStorage.setItem("mode", b.dataset.m); } catch (e) {}
  }));
  view.querySelectorAll(".word img").forEach((im) => im.addEventListener("click", () => zoom(im.src)));
  view.querySelectorAll(".fiche img").forEach((im) => im.addEventListener("click", () => zoom(im.src)));
  view.querySelectorAll('.fiche a[href^="data:application/pdf"]').forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault(); openDataPdf(a.href, a.getAttribute("download") || "fiche.pdf");
  }));
  const hl = sessionStorage.getItem("hl"); sessionStorage.removeItem("hl");
  if (hl) highlight(view.querySelector(".fiche"), hl);
  if (sec) { const el = document.getElementById(sec); if (el) el.scrollIntoView(); }
  else if (hl) { const m = view.querySelector("mark"); if (m) m.scrollIntoView({ block: "center" }); }
}

// Fiches protégées (planning, numéros) : chiffrées AES-GCM, clé PBKDF2 du mot de passe (voir build/prive.py)
const b64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
async function decryptWith(pw, e) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({ name: "PBKDF2", salt: b64(e.salt), iterations: e.iter, hash: "SHA-256" },
    base, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  const pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64(e.iv) }, key, b64(e.ct));
  return JSON.parse(new TextDecoder().decode(pt));
}
async function openPrivate(id, pw) {
  try { pw = pw || localStorage.getItem("mdp"); } catch (e) {}
  if (!pw) return null;
  try { return await decryptWith(pw, await (await fetch(`c/${id}.enc`)).json()); } catch (e) { return null; }
}
function askPassword(id, sec, wrong) {
  view.innerHTML = `<form class="mdp"><p>Fiche protégée. Mot de passe (demandé une seule fois sur cet appareil) :</p>
    <input type="password" autocomplete="current-password" autocapitalize="off" autocorrect="off" spellcheck="false">
    ${wrong ? `<p class="err">Mot de passe incorrect.</p>` : ""}<button>Ouvrir</button></form>`;
  const form = view.querySelector("form"), inp = form.querySelector("input");
  inp.focus();
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pw = inp.value.trim();
    if (!(await openPrivate(id, pw))) return askPassword(id, sec, true);
    try { localStorage.setItem("mdp", pw); } catch (err) {}
    renderChapter(id, sec);
  });
}
async function openDataPdf(href, name) {
  const blob = await (await fetch(href)).blob();
  const file = new File([blob], name, { type: "application/pdf" });
  try { if (navigator.canShare && navigator.canShare({ files: [file] })) return await navigator.share({ files: [file] }); }
  catch (e) { if (e.name === "AbortError") return; }
  window.open(URL.createObjectURL(blob), "_blank");
}

function highlight(root, terms) {
  const ts = terms.split(" ").filter((t) => t.length > 1);
  if (!ts.length) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = []; let n;
  while ((n = walker.nextNode())) nodes.push(n);
  nodes.forEach((node) => {
    const f = fold(node.nodeValue);
    let ranges = [];
    ts.forEach((t) => { let i = f.indexOf(t); while (i >= 0) { ranges.push([i, i + t.length]); i = f.indexOf(t, i + t.length); } });
    if (!ranges.length) return;
    ranges.sort((a, b) => a[0] - b[0]);
    const frag = document.createDocumentFragment(); let pos = 0; const v = node.nodeValue;
    ranges.forEach(([a, b]) => { if (a < pos) return; frag.append(v.slice(pos, a)); const m = document.createElement("mark"); m.textContent = v.slice(a, b); frag.append(m); pos = b; });
    frag.append(v.slice(pos)); node.replaceWith(frag);
  });
}

function zoom(src) {
  const o = document.createElement("div");
  o.className = "zoom"; o.innerHTML = `<img src="${src}" alt=""><button aria-label="Fermer">×</button>`;
  o.querySelector("button").onclick = () => o.remove();
  o.querySelector("img").onclick = (e) => e.target.classList.toggle("x2");
  document.body.append(o);
}

function snippet(x, terms) {
  const f = fold(x); let i = -1;
  for (const t of terms) { i = f.indexOf(t); if (i >= 0) break; }
  const a = Math.max(0, i - 60), s = x.slice(a, a + 180);
  let out = esc((a > 0 ? "…" : "") + s + (a + 180 < x.length ? "…" : ""));
  terms.forEach((t) => { if (t.length > 1) out = out.replace(new RegExp(`(${[...t].map((c) => "[" + c + c.toUpperCase() + "\\u00C0-\\u017F]").join("")})`, "g"), (m) => fold(m) === t ? `<mark>${m}</mark>` : m); });
  return out;
}

async function renderSearch(raw) {
  sbox.hidden = false;
  if (q.value !== raw) q.value = raw;
  setHeader("Recherche", "#/");
  const terms = fold(raw).split(/\s+/).filter(Boolean);
  if (!terms.length) { view.innerHTML = `<p class="muted">Tape un mot-clé.</p>`; return; }
  const idx = await loadIndex();
  const res = idx.filter((r) => terms.every((t) => r.f.includes(t)))
    .map((r) => ({ r, score: terms.reduce((s, t) => s + (r.ft.includes(t) ? 10 : 0) + Math.min(5, r.f.split(t).length - 1), 0) }))
    .sort((a, b) => b.score - a.score).slice(0, 80);
  if (!res.length) { view.innerHTML = `<p class="muted">Aucun résultat pour « ${esc(raw)} ».</p>`; return; }
  view.innerHTML = `<p class="muted">${res.length}${res.length === 80 ? "+" : ""} résultat(s)</p><ul class="list res">${res.map(({ r }) => {
    const f = findChapter(r.c);
    const label = r.s ? `${f.c.title} › ${r.t}` : f.c.title;
    return `<li><a href="#/c/${r.c}${r.s ? "/" + r.s : ""}" data-hl="${esc(terms.join(" "))}"><span>${esc(label)}</span><small class="where">${esc(f.b.name)} › ${esc(f.d.name)}${f.g ? " › " + esc(f.g) : ""}</small><small>${snippet(r.x, terms)}</small></a></li>`;
  }).join("")}</ul>`;
  view.querySelectorAll("a[data-hl]").forEach((a) => a.addEventListener("click", () => sessionStorage.setItem("hl", a.dataset.hl)));
}

let t;
q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => { const v = q.value.trim(); history.replaceState(null, "", v ? "#/s/" + enc(v) : "#/"); render(); }, 200); });
q.addEventListener("focus", () => loadIndex());
$("#sbtn").addEventListener("click", () => { sbox.hidden = false; q.focus(); });
backBtn.addEventListener("click", () => { location.hash = backBtn.dataset.to || "#/"; });
window.addEventListener("hashchange", () => { document.querySelectorAll(".zoom").forEach((z) => z.remove()); render(); });
if (!location.hash) history.replaceState(null, "", "#/");
render();

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").then((reg) => {
    const show = (w) => { $("#update").hidden = false; $("#reload").onclick = () => w.postMessage("skip"); };
    if (reg.waiting && navigator.serviceWorker.controller) show(reg.waiting);
    reg.addEventListener("updatefound", () => {
      const w = reg.installing;
      w.addEventListener("statechange", () => { if (w.state === "installed" && navigator.serviceWorker.controller) show(w); });
    });
    document.addEventListener("visibilitychange", () => { if (!document.hidden) reg.update(); });
  });
  let reloaded = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => { if (!reloaded) { reloaded = true; location.reload(); } });
}
