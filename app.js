/* ISAW Papers Browser: the search page. Full-text search over the passages, with "cf."
   links to similar passages in other articles, and trails through them. Data comes from
   window.IPB (shared.js, over data.js and related.js).
   Plain script, no modules or build step, so index.html also works from file://.
   Sections: config · helpers · text folding · corpus · type-ahead ·
   query parsing · URL state · rendering: passages · rendering: search · rendering: trail ·
   suggestions · events · start-up. See CLAUDE.md for data formats and conventions. */
"use strict";
(() => {

const IPB = window.IPB;
if (!IPB) return; // data.js did not load; index.html shows a fallback message
const {D, ARTS, BY_ID, BY_UID, REL, cfOf, entitiesOf, workOf, fullHref, where, htmlEsc} = IPB;

// ---------- config
const KINDS = ["title", "author", "abstract", "body", "note", "bibliography", "caption", "table"];
const MODES = ["start", "word", "any"];       // match modes; the first is the default
const SORTS = ["hits", "doc"];                // "hits" (most hits first) is the default; "doc": article order
const PAGE = 250;                             // results rendered per "Show more"
const SNIPPET = 420;                          // characters of a result shown before "[more]"
const CF_SNIPPET = 300;                       // characters of a cf. passage shown
const CONTEXT = 220;                          // characters of the passages around a trail's focus
const DEBOUNCE_MS = 180;
// Example searches on the start page: [query, optional note on the syntax it shows].
const EXAMPLES = [["amphora"], ['"Late Antiquity"', "exact phrase search"], ["oracle"], ["solidus"],
  ["gold -silver", "negation"], ["θεός"]];

// ---------- helpers
const $ = id => document.getElementById(id);
const plural = (n, w) => `${n.toLocaleString()} ${w}${n === 1 ? "" : "s"}`;

// ---------- text folding: lowercase, strip diacritics (NFD), final sigma -> σ.
// fold() is used for matching; foldMap() also maps folded offsets back to the original
// string for highlighting. Both fold character by character, so they agree.
// build_related.py folds the same way.
const foldCache = new Map();
const ASCII = /^[\x00-\x7f]*$/;
function foldChar(ch) {
  let f = foldCache.get(ch);
  if (f === undefined) {
    f = ch.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/ς/g, "σ");
    foldCache.set(ch, f);
  }
  return f;
}
function fold(s) {
  if (ASCII.test(s)) return s.toLowerCase();
  let out = "";
  for (const ch of s) out += foldChar(ch);
  return out;
}
function foldMap(s) { // -> [folded, map: folded index -> [origStart, origEnd]]
  let out = "", i = 0;
  const map = [];
  for (const ch of s) {
    const f = ASCII.test(ch) ? ch.toLowerCase() : foldChar(ch);
    for (let k = 0; k < f.length; k++) map.push([i, i + ch.length]);
    out += f; i += ch.length;
  }
  return [out, map];
}

// ---------- corpus: one flat list of searchable units, in document order: each article's
// title and authors (added here: flagged meta, no uid, linked to the article itself, not
// counted as passages), then its passages (from shared.js) with their folded text.
const U = [];                // {a: article index, kind, anchor, section, text, f, uid?, meta?}
ARTS.forEach((a, ai) => {
  if (a.title) U.push({a: ai, kind: "title", anchor: "", section: "", text: a.title, f: fold(a.title), meta: true});
  for (const au of a.authors) U.push({a: ai, kind: "author", anchor: "", section: "", text: au, f: fold(au), meta: true});
  for (const u of a.passages) { u.f = fold(u.text); U.push(u); }
});
const PASSAGES = U.reduce((n, u) => n + (u.meta ? 0 : 1), 0);

// ---------- type-ahead vocabulary: sorted [foldedKey, count, displayForm]
let VOCAB = null;
function buildVocab() {
  const m = new Map();
  const re = /[\p{L}\p{N}][\p{L}\p{N}'’-]*[\p{L}\p{N}]|[\p{L}\p{N}]/gu;
  for (const u of U) {
    for (const w of u.text.match(re) || []) {
      if (w.length < 3 || /^\d+$/.test(w)) continue;
      const k = fold(w);
      const e = m.get(k);
      if (e) e[1]++; else m.set(k, [k, 1, w]);
    }
  }
  VOCAB = [...m.values()].sort((x, y) => x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : 0);
}
function completions(prefix, n = 10) {
  if (!VOCAB || prefix.length < 2) return [];
  let lo = 0, hi = VOCAB.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (VOCAB[mid][0] < prefix) lo = mid + 1; else hi = mid; }
  const hits = [];
  for (let i = lo; i < VOCAB.length && VOCAB[i][0].startsWith(prefix); i++) hits.push(VOCAB[i]);
  return hits.sort((x, y) => y[1] - x[1]).slice(0, n);
}

// ---------- query parsing: terms are ANDed; "phrase"; -exclude.
const reEsc = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const B = "(?<![\\p{L}\\p{N}])", A = "(?![\\p{L}\\p{N}])"; // word boundaries (Unicode-aware)
function parse(q, mode) {
  const pos = [], neg = [];
  const re = /(-?)"([^"]*)"?|(-?)(\S+)/g;
  let m;
  while ((m = re.exec(q))) {
    const isNeg = (m[1] || m[3]) === "-";
    const phrase = m[2] !== undefined;
    const t = fold((phrase ? m[2] : m[4]).trim());
    if (!t) continue;
    const words = t.split(/\s+/).map(reEsc).join("\\s+");
    const src = (phrase || mode === "word") ? B + words + A : mode === "start" ? B + words : words;
    (isNeg ? neg : pos).push(new RegExp(src, "u"));
  }
  return {pos, neg};
}
// Regexes marking a cf.'s shared terms as whole words.
const termRegs = terms => parse(terms.map(t => `"${t.replace(/"/g, "")}"`).join(" "), "word").pos;

// ---------- URL state. Lives in the fragment:
// #q=…&mode=…&sort=…&art=…&kinds=…&unpub=0&trail=14.37_3.88 (defaults omitted).
// A ?q=… query string is accepted on arrival and folded in. Invalid values fall back
// to defaults. With a trail, the page shows the trail instead of search results.
const qEl = $("q"), sugEl = $("sugg"), modeEl = $("mode"), unpubEl = $("unpub"), sortEl = $("sort");
$("kinds").innerHTML = KINDS.map(k => `<label><input type="checkbox" data-kind="${k}" checked> ${k}</label>`).join(" ");
const kindBoxes = [...document.querySelectorAll("[data-kind]")];
let selArt = null;   // article id the results are restricted to, or null
let trail = [];      // passage uids followed through cf. links; the last is the focus

function readState() {
  const p = new URLSearchParams(location.hash.slice(1));
  for (const [k, v] of new URLSearchParams(location.search)) if (!p.has(k)) p.set(k, v);
  qEl.value = p.get("q") || "";
  modeEl.value = MODES.includes(p.get("mode")) ? p.get("mode") : MODES[0];
  sortEl.value = SORTS.includes(p.get("sort")) ? p.get("sort") : SORTS[0];
  selArt = BY_ID.has(p.get("art")) ? p.get("art") : null;
  const ks = p.get("kinds");
  kindBoxes.forEach(b => b.checked = !ks || ks.split(",").includes(b.dataset.kind));
  unpubEl.checked = p.get("unpub") !== "0";
  trail = REL ? (p.get("trail") || "").split("_").filter(uid => BY_UID.has(uid)) : [];
}
function stateParams(withTrail = trail) {
  const p = new URLSearchParams();
  if (qEl.value.trim()) p.set("q", qEl.value.trim());
  if (modeEl.value !== MODES[0]) p.set("mode", modeEl.value);
  if (sortEl.value !== SORTS[0]) p.set("sort", sortEl.value);
  if (selArt) p.set("art", selArt);
  const ks = kindBoxes.filter(b => b.checked).map(b => b.dataset.kind);
  if (ks.length !== KINDS.length) p.set("kinds", ks.join(","));
  if (!unpubEl.checked) p.set("unpub", "0");
  if (withTrail.length) p.set("trail", withTrail.join("_"));
  return p;
}
const hrefFor = withTrail => "#" + stateParams(withTrail).toString();
function writeState() {
  const h = stateParams().toString();
  if (location.search || location.hash.slice(1) !== h) history.replaceState(null, "", location.pathname + (h ? "#" + h : ""));
}

// ---------- rendering: passages (shared by search results and trails)
// Highlight every match of regs in text; with maxLen, cut a window around the first match.
// cls: class of the <mark>s: "" for search terms (yellow), "shared" for a cf.'s shared terms.
function highlight(text, regs, maxLen, cls = "") {
  const [f, map] = foldMap(text);
  const ranges = [];
  for (const r of regs) {
    // extend prefix matches to the end of the word so whole words are marked
    const g = new RegExp(r.source.endsWith(A) ? r.source : r.source + "[\\p{L}\\p{N}]*", "gu");
    let m;
    while ((m = g.exec(f))) {
      if (!m[0].length) { g.lastIndex++; continue; }
      ranges.push([map[m.index][0], map[m.index + m[0].length - 1][1]]);
    }
  }
  ranges.sort((x, y) => x[0] - y[0]);
  let start = 0, end = text.length;
  if (maxLen && text.length > maxLen) {
    const first = ranges.length ? ranges[0][0] : 0;
    start = Math.max(0, first - Math.floor(maxLen / 3));
    if (start > 0) { const sp = text.lastIndexOf(" ", start); start = sp > 0 ? sp + 1 : start; }
    end = Math.min(text.length, start + maxLen);
    if (end < text.length) { const sp = text.indexOf(" ", end); end = sp > 0 ? sp : end; }
  }
  let out = start > 0 ? "… " : "", p = start;
  for (const [s, e] of ranges) {
    if (e <= p || s >= end) continue;
    const s2 = Math.max(s, p), e2 = Math.min(e, end);
    out += htmlEsc(text.slice(p, s2)) + (cls ? `<mark class="${cls}">` : "<mark>") + htmlEsc(text.slice(s2, e2)) + "</mark>";
    p = e2;
  }
  out += htmlEsc(text.slice(p, end)) + (end < text.length ? " …" : "");
  return {html: out, cut: start > 0 || end < text.length};
}

function artHead(a, n) {
  const who = a.authors.length ? htmlEsc(a.authors.join("; ")) : "";
  const links = [];
  if (a.full) links.push(`<a class="fulltext" href="${htmlEsc(a.full)}" target="_blank">Read full text</a>`);
  const label = `ISAW Papers ${htmlEsc(a.id)}${a.year ? ` (${htmlEsc(a.year)})` : ""}${a.published ? "" : " · unpublished"}` +
    (n ? ` · ${n} match${n === 1 ? "" : "es"}` : "");
  return `<div class="art"><span class="num">${label}</span>
    <div class="ttl">${htmlEsc(a.title)}</div><div class="meta">${who}${who ? " · " : ""}${links.join(" · ")}</div></div>`;
}


// One passage card. opts: regs and mark (highlighting, see highlight()), max (snippet
// length, 0 = full), from (uid of the passage this card is shown next to, so "follow"
// links can start a trail from it).
function passageCard(u, opts) {
  const a = ARTS[u.a];
  const hl = highlight(u.text, opts.regs || [], opts.max, opts.mark);
  const href = a.full ? htmlEsc(fullHref(u)) : "";
  const loc = href ? `<a href="${href}" target="_blank" title="Read the full text at this passage">${where(u)}</a>` : `<span>${where(u)}</span>`;
  const go = href ? ` <a class="go" href="${href}" target="_blank">Read full text&nbsp;→</a>` : "";
  const cf = cfOf(u);
  const cfBtn = cf.length
    ? `<button type="button" class="cfbtn" aria-expanded="false" title="Similar passages in other articles" aria-label="${cf.length} similar passages in other articles">cf. ${cf.length}</button>` : "";
  return `<div class="u" data-uid="${htmlEsc(u.uid || "")}" data-from="${htmlEsc(opts.from || "")}">` +
    `<div class="h"><span class="k ${u.kind}">${u.kind}</span>${loc}${u.section ? `<span>${htmlEsc(u.section)}</span>` : ""}</div>` +
    `<div class="x">${hl.html}${hl.cut ? `<button type="button" class="more" aria-expanded="false">[more]</button>` : ""}${go}</div>` +
    (cfBtn ? `<div class="cfbar">${cfBtn}${netLink(u)}</div>` : "") + entitiesLine(u) + `</div>`;
}

// Places, people and events recognised automatically in passage u (entities.js), linked to the entities page;
// for a bibliography entry, also the work it cites (bibliography.js), linked to the bibliography page.
const ENT_KINDS = [["places", "Places"], ["people", "People"], ["events", "Events and periods"]];
function entitiesLine(u) {
  if (!u.uid) return "";
  const parts = ENT_KINDS.map(([k, name]) => {
    const xs = entitiesOf(u.uid, k);
    return xs.length ? `${name}: ${xs.map(x => `<a href="entities.html#k=${k}&amp;p=${encodeURIComponent(x.id)}">${htmlEsc(x.label)}</a>`).join(" · ")}` : "";
  }).filter(Boolean);
  const w = u.kind === "bibliography" ? workOf(u.uid) : null;    // a bibliography entry: the work it cites
  if (w) parts.unshift(`<a href="bibliography.html#t=works&amp;w=${encodeURIComponent(w.id)}" title="${htmlEsc(w.title)}">` +
    `This work in the bibliography</a>${w.n > 1 ? ` (cited in ${w.n} articles)` : ""}`);
  return parts.length ? `<div class="plc" title="Identified automatically">${parts.join(" <span class=\"sep\">|</span> ")}</div>` : "";
}

// Link to the network view, centred on passage u.
const netLink = u => ` <a class="netlink" href="network.html#p=${encodeURIComponent(u.uid)}" title="See this passage and its links as a network">network</a>`;

// The cf. list of passage u, as shown under a card or in a trail. base: the trail so far
// (a "follow" link goes to base + that passage).
function cfList(u, base) {
  const items = cfOf(u).map(([uid, , terms]) => {
    const v = BY_UID.get(uid);
    if (!v) return "";
    const a = ARTS[v.a];
    const onTrail = base.includes(uid);
    const why = terms.length ? `shared: ${terms.map(htmlEsc).join(", ")}` : "similar idea, different words";
    return `<li class="cf" data-uid="${htmlEsc(uid)}"><div class="cfhead"><b>${htmlEsc(a.id)}</b> ${htmlEsc(a.title)} · ${where(v)}</div>` +
      `<div class="cftext">${highlight(v.text, termRegs(terms), CF_SNIPPET, "shared").html}</div>` +
      `<div class="cfmeta"><span>${why}</span>` +
      (onTrail ? `<span>on this trail</span>` : `<a class="follow" href="${htmlEsc(hrefFor([...base, uid]))}">follow trail →</a>`) +
      (a.full ? `<a href="${htmlEsc(fullHref(v))}" target="_blank">Read full text</a>` : "") + `</div></li>`;
  });
  const marked = cfOf(u).some(c => c[2].length);
  return `<div class="cfwrap"><p class="cfkey">Similar passages in other articles.` +
    (marked ? ` <mark class="shared">Marked</mark>: specific terms shared with this passage, which helped link them.` : "") +
    `</p><ul class="cflist">${items.join("")}</ul></div>`;
}

// Delegated clicks inside #results: "[more]"/"[less]" and cf. toggles.
$("results").addEventListener("click", e => {
  const more = e.target.closest("button.more");
  if (more) { // toggle between the snippet and the whole passage, keeping the "Read full text" link
    const card = more.closest(".u"), x = card.querySelector(".x"), go = x.querySelector("a.go");
    const full = more.getAttribute("aria-expanded") !== "true";
    x.innerHTML = highlight(card._unit.text, card._regs || [], full ? 0 : SNIPPET, card._mark).html +
      `<button type="button" class="more" aria-expanded="${full}">${full ? "[less]" : "[more]"}</button>`;
    if (go) x.append(" ", go);
    x.querySelector("button.more").focus({preventScroll: true}); // keep keyboard focus on the toggle
    return;
  }
  const btn = e.target.closest("button.cfbtn");
  if (btn) {
    const card = btn.closest(".u"), open = btn.getAttribute("aria-expanded") === "true";
    btn.setAttribute("aria-expanded", String(!open));
    const list = card.querySelector(".cfwrap");
    if (open) { list?.remove(); return; }
    card.insertAdjacentHTML("beforeend", cfList(card._unit, card.dataset.from ? [card.dataset.from] : [card._unit.uid]));
  }
});
// Cards keep a reference to their unit and highlighting (for "[more]"/"[less]").
function attach(box, units, regs, mark = "") {
  const cards = box.querySelectorAll(".u:not([data-bound])");
  cards.forEach((c, k) => { c._unit = units[k]; c._regs = regs; c._mark = mark; c.dataset.bound = "1"; });
}

// ---------- rendering: search
function renderSearch() {
  const kinds = new Set(kindBoxes.filter(b => b.checked).map(b => b.dataset.kind));
  const incUnpub = unpubEl.checked;
  const {pos, neg} = parse(qEl.value.trim(), modeEl.value);
  if (!pos.length) { renderFacets(null); renderIntro(); return; }
  const t0 = performance.now();
  const hits = [];
  for (const u of U) {
    if (!incUnpub && !ARTS[u.a].published) continue;
    if (!kinds.has(u.kind)) continue;
    if (pos.every(r => r.test(u.f)) && !neg.some(r => r.test(u.f))) hits.push(u);
  }
  const counts = new Map();
  for (const h of hits) counts.set(h.a, (counts.get(h.a) || 0) + 1);
  if (sortEl.value === "hits") hits.sort((x, y) => (counts.get(y.a) - counts.get(x.a)) || (x.a - y.a));
  renderFacets(counts);
  const shown = selArt ? hits.filter(h => ARTS[h.a].id === selArt) : hits;
  const ms = Math.round(performance.now() - t0);
  $("status").innerHTML = `<b>${shown.length.toLocaleString()}</b> ${shown.length === 1 ? "passage" : "passages"}` +
    (selArt
      ? ` in ISAW Papers ${htmlEsc(selArt)} <a href="#" id="clr">(show all ${hits.length.toLocaleString()} in ${plural(counts.size, "article")})</a>`
      : ` in <b>${counts.size}</b> ${counts.size === 1 ? "article" : "articles"}`) + `<span aria-hidden="true"> · ${ms} ms</span>`;
  const clr = $("clr");
  if (clr) clr.onclick = e => { e.preventDefault(); selArt = null; render(); };
  const box = $("results");
  box.innerHTML = "";
  if (!shown.length) { box.innerHTML = `<div class="empty">No matches.</div>`; return; }
  renderResults(shown, pos);
}

// Render list in pages of PAGE, grouped under article headings.
function renderResults(list, regs) {
  const box = $("results");
  const counts = new Map();
  for (const h of list) counts.set(h.a, (counts.get(h.a) || 0) + 1);
  let shown = 0;
  // Each article's heading and cards form one .group, so the (sticky) heading scrolls
  // away with the article's last card. A page that continues the previous page's article
  // adds its first cards to that article's group.
  const more = () => {
    box.querySelector("button.load")?.remove();
    const stop = Math.min(list.length, shown + PAGE);
    let i = shown;
    const last = box.querySelector(".group:last-of-type");
    if (last && shown && list[shown - 1].a === list[i].a) {
      let cont = "";
      for (; i < stop && list[i].a === list[shown - 1].a; i++) cont += passageCard(list[i], {regs, max: SNIPPET});
      last.insertAdjacentHTML("beforeend", cont);
    }
    let html = "";
    for (; i < stop; i++) {
      const u = list[i];
      if (i === shown || u.a !== list[i - 1].a) html += (html ? "</div>" : "") + `<div class="group">` + artHead(ARTS[u.a], counts.get(u.a));
      html += passageCard(u, {regs, max: SNIPPET});
    }
    box.insertAdjacentHTML("beforeend", html + (html ? "</div>" : ""));
    attach(box, list.slice(shown, stop), regs);
    shown = stop;
    if (shown < list.length) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "load";
      b.textContent = `Show more (${(list.length - shown).toLocaleString()} remaining)`;
      b.onclick = more;
      box.appendChild(b);
    }
  };
  more();
}

// Sidebar: all articles (no counts), articles with hits (search), or a trail's articles.
function renderFacets(counts, heading) {
  const incUnpub = unpubEl.checked;
  let html = heading
    ? `<div class="facethead">${htmlEsc(heading)}</div>`
    : `<button type="button" class="a ${selArt ? "" : "sel"}" data-art=""><span class="n"></span><span class="t">All articles</span></button>`;
  for (const a of ARTS) {
    if (!incUnpub && !a.published) continue;
    const c = counts ? counts.get(a.idx) : null;
    if (counts && !c) continue;
    html += `<button type="button" class="a ${a.published ? "" : "unpub"} ${selArt === a.id ? "sel" : ""}" data-art="${htmlEsc(a.id)}" title="${htmlEsc(a.title)}">` +
      `<span class="n">${htmlEsc(a.id)}</span><span class="t">${htmlEsc(a.title)}</span>${c ? `<span class="c">${c}</span>` : ""}</button>`;
  }
  $("facets").innerHTML = html;
}

function renderIntro() {
  $("status").textContent = "";
  const a = selArt ? BY_ID.get(selArt) : null;
  const cfNote = REL ? ` Where a passage has a <span class="cfbtn static">cf.</span> button, it opens similar passages in other articles; follow them to make a trail through the journal.` : "";
  $("results").innerHTML = a
    ? artHead(a) + `<p class="intro">Type a term to search within this article.</p>`
    : `<div class="intro"><p>Type a word or phrase to find every passage in ISAW Papers that contains it: titles, authors, body text, notes, bibliography entries, figure captions and table rows. Each result links to that spot in the published article.${cfNote}</p>
       <p>Examples: ${EXAMPLES.map(([q, note]) => `<span class="ex"><a href="#q=${encodeURIComponent(q)}">${htmlEsc(q)}</a>` +
         (note ? ` <span class="exnote">(${htmlEsc(note)})</span>` : "") + `</span>`).join(" · ")}</p></div>`;
}

// ---------- rendering: trail (a path through cf. links; the last passage is the focus)
function renderTrail() {
  const focus = BY_UID.get(trail[trail.length - 1]);
  const a = ARTS[focus.a];
  const prev = trail.length > 1 ? BY_UID.get(trail[trail.length - 2]) : null;
  const via = prev ? (cfOf(prev).find(c => c[0] === focus.uid) || [, , []])[2] : [];
  $("status").innerHTML = `Trail · ${plural(trail.length, "passage")} · <a href="${htmlEsc(hrefFor([]))}" id="endtrail">back to search</a>`;
  const crumbs = trail.map((uid, k) => {
    const v = BY_UID.get(uid), label = `${htmlEsc(ARTS[v.a].id)} ${where(v)}`;
    return k === trail.length - 1
      ? `<span class="crumb now" aria-current="step" title="${htmlEsc(ARTS[v.a].title)}">${label}</span>`
      : `<a class="crumb" href="${htmlEsc(hrefFor(trail.slice(0, k + 1)))}" title="${htmlEsc(ARTS[v.a].title)}">${label}</a>`;
  }).join(`<span class="sep" aria-hidden="true">→</span>`);
  const near = k => {
    const v = a.passages[focus.pos + k];
    return v ? `<div class="ctx">${htmlEsc(v.text.length > CONTEXT ? v.text.slice(0, CONTEXT) + " …" : v.text)}</div>` : "";
  };
  const viaNote = prev ? `<p class="via">Reached from ${htmlEsc(ARTS[prev.a].id)} ${where(prev)}${via.length ? ` · shared: ${via.map(htmlEsc).join(", ")}` : " · similar idea, different words"}</p>` : "";
  const cf = cfOf(focus);
  const ahead = cf.filter(c => !trail.includes(c[0])).length;
  const note = !cf.length ? "No close passages in other articles. Go back a step."
    : !ahead ? "Nowhere new from here: every cf. is already on this trail. Go back a step." : "";
  const box = $("results");
  box.innerHTML = `<nav class="crumbs" aria-label="Trail">${crumbs}</nav>` + artHead(a) + viaNote + near(-1) +
    passageCard(focus, {regs: termRegs(via), max: 0, mark: "shared"}) + near(1) +
    `<h2 class="cfh">cf. in other articles${cf.length ? netLink(focus) : ""}</h2>` + (cf.length ? cfList(focus, trail) : "") +
    (note ? `<p class="empty">${note}</p>` : "");
  attach(box, [focus], termRegs(via), "shared");
  box.querySelector(".u .cfbar")?.remove(); // the focus's cf. list is shown in full below
  const onTrail = new Map();                // sidebar: the trail's articles
  for (const uid of trail) { const i = BY_UID.get(uid).a; onTrail.set(i, (onTrail.get(i) || 0) + 1); }
  renderFacets(onTrail, "Articles on this trail");
}

// ---------- render the current state
function render() {
  writeState();
  if (trail.length) renderTrail(); else renderSearch();
}

// ---------- suggestions (ARIA combobox: #q controls listbox #sugg)
let sugIdx = -1, sugList = [];
function currentToken() { // the word being typed at the caret, or null inside a "phrase"
  const v = qEl.value, pos = qEl.selectionStart ?? v.length;
  const before = v.slice(0, pos);
  if ((before.match(/"/g) || []).length % 2) return null;
  const m = before.match(/-?([^\s"]*)$/);
  return {start: pos - m[1].length, end: pos, text: m[1]};
}
function closeSugg() {
  sugEl.hidden = true;
  sugIdx = -1;
  qEl.setAttribute("aria-expanded", "false");
  qEl.removeAttribute("aria-activedescendant");
}
function showSugg() {
  const t = currentToken();
  const key = t ? fold(t.text) : "";
  sugList = t ? completions(key) : [];
  if (sugList.length === 1 && sugList[0][0] === key) sugList = [];
  if (!sugList.length) { closeSugg(); return; }
  sugIdx = -1;
  sugEl.innerHTML = sugList.map((w, i) =>
    `<li role="option" id="sugg-${i}" data-i="${i}">${htmlEsc(w[2])}<span>${w[1].toLocaleString()}</span></li>`).join("");
  sugEl.hidden = false;
  qEl.setAttribute("aria-expanded", "true");
  qEl.removeAttribute("aria-activedescendant");
}
function markSugg() {
  [...sugEl.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === sugIdx)));
  if (sugIdx >= 0) qEl.setAttribute("aria-activedescendant", "sugg-" + sugIdx);
}
function acceptSugg(i) {
  const t = currentToken();
  if (!t || !sugList[i]) return;
  const v = qEl.value, w = sugList[i][2] + " ";
  qEl.value = v.slice(0, t.start) + w + v.slice(t.end).replace(/^\s+/, "");
  const p = t.start + w.length;
  qEl.setSelectionRange(p, p);
  closeSugg();
  trail = [];
  render();
}

// ---------- events
let timer;
const searchNow = () => { clearTimeout(timer); trail = []; render(); };
qEl.addEventListener("input", () => { showSugg(); clearTimeout(timer); timer = setTimeout(searchNow, DEBOUNCE_MS); });
qEl.addEventListener("keydown", e => {
  const open = !sugEl.hidden;
  if (e.key === "ArrowDown" && open) { e.preventDefault(); sugIdx = (sugIdx + 1) % sugList.length; markSugg(); }
  else if (e.key === "ArrowUp" && open) { e.preventDefault(); sugIdx = (sugIdx - 1 + sugList.length) % sugList.length; markSugg(); }
  else if (e.key === "Tab" && open) { e.preventDefault(); acceptSugg(Math.max(sugIdx, 0)); }
  else if (e.key === "Enter") {
    if (open && sugIdx >= 0) { e.preventDefault(); acceptSugg(sugIdx); }
    else { closeSugg(); searchNow(); }
  }
  else if (e.key === "Escape") closeSugg();
});
qEl.addEventListener("blur", () => setTimeout(closeSugg, 150));
sugEl.addEventListener("mousedown", e => {
  const li = e.target.closest("li");
  if (li) { e.preventDefault(); acceptSugg(+li.dataset.i); }
});
$("facets").addEventListener("click", e => {
  const b = e.target.closest("button.a");
  if (!b) return;
  selArt = b.dataset.art || null;
  searchNow();
  window.scrollTo(0, 0);
});
[modeEl, unpubEl, sortEl, ...kindBoxes].forEach(el => el.addEventListener("change", searchNow));
// Links within the page (examples, cf. "follow", trail breadcrumbs) change the fragment.
window.addEventListener("hashchange", () => { readState(); render(); window.scrollTo(0, 0); });
// sticky sidebar sits below the sticky header, whose height varies
const setHeaderHeight = () => document.documentElement.style.setProperty("--hh", document.querySelector("header.top").offsetHeight + "px");
window.addEventListener("resize", setHeaderHeight);

// ---------- start-up
$("built").textContent = `${ARTS.length} articles · ${PASSAGES.toLocaleString()} passages`;
$("built2").textContent = "index built " + D.built;
if (ARTS.every(a => a.published)) $("unpubl").hidden = true;
setHeaderHeight();
readState();
render();
setTimeout(buildVocab, 0); // after first paint

})();
