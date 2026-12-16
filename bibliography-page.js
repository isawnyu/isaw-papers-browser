/* ISAW Papers Browser: the bibliography page (bibliography.html). The works cited in the articles' bibliographies
   (bibliography.js, from build_bibliography.py), grouped across articles, and the authors and editors of those works:
   for each tab a filterable list, and a view of each work (with every entry as its article wrote it) or person.
   Plain script, no modules, so it also works from file://.
   Sections: config · data · helpers · list · work view · person view · state and events · start-up.
   See CLAUDE.md, "bibliography.js" and "Bibliography page". */
"use strict";
(() => {

// ---------- config
const TABS = [                                  // tab order; the first is the default
  {key: "works", one: "work", many: "works", tab: "Works",
   sorts: [["cited", "Most cited"], ["author", "Author"], ["year", "Year"], ["title", "Title"]]},
  {key: "people", one: "author or editor", many: "authors and editors", tab: "Authors",
   sorts: [["works", "Most works"], ["az", "A–Z"]]},
];
const KINDS = {m: "Modern scholarship", e: "Edition or translation of an ancient text",
               r: "Reference work or corpus", d: "Digital resource"};
const KIND_SHORT = {m: "Modern scholarship", e: "Editions and translations", r: "Reference works and corpora", d: "Digital resources"};
const LIST_MAX = 1500;                          // rows drawn in the list at once (the rest after "Show more")

// ---------- data
const $ = id => document.getElementById(id);
const IPB = window.IPB, B = window.ISAW_BIBLIOGRAPHY;
if (!IPB) { $("entstatus").textContent = "The search index (data.js) could not be loaded."; return; }
if (!B || B.data_version !== IPB.D.version || !Array.isArray(B.works)) {
  $("entstatus").textContent = "The bibliography index (bibliography.js) is missing or was built from another version of the search index; rebuild it with build_bibliography.py.";
  return;
}
const {ARTS, BY_ID, BY_UID, fullHref, htmlEsc} = IPB;
const WORKS = B.works, BY_WID = new Map(WORKS.map(w => [w.id, w]));
const PEOPLE = B.people, BY_PKEY = new Map(PEOPLE.map(p => [p.key, p]));
const fold = s => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
for (const w of WORKS) {
  Object.assign(w, w.entries[0].fields);       // a work's fields: those of its first entry
  w.names = w.authors || (w.editors ? w.editors + (w.editors.includes(";") ? ", eds." : ", ed.") : "");
  w.hay = fold([w.title, w.authors, w.editors, w.container, w.series, w.year,
                ...w.entries.map(e => [e.fields.title, e.fields.authors, e.fields.editors].join(" "))].join(" "));
  w.people = [];
}
for (const p of PEOPLE) {
  p.hay = fold([p.name, ...p.variants].join(" "));
  p.list = p.works.map(([wid, roles]) => ({w: BY_WID.get(wid), roles})).filter(x => x.w);
  p.arts = new Set(p.list.flatMap(x => x.w.articles));
  for (const {w, roles} of p.list) w.people.push({p, roles});
}

// ---------- helpers
const plural = (n, w) => `${n.toLocaleString()} ${w}${n === 1 ? "" : "s"}`;
const hrefWork = w => `#t=works&w=${encodeURIComponent(w.id)}`;
const hrefPerson = p => `#t=people&p=${encodeURIComponent(p.key)}`;
const yearNum = w => { const m = /\d{4}/.exec(w.year || ""); return m ? +m[0] : Infinity; };
const sortName = w => fold(w.authors || w.editors || "~");
// A citation from the fields: Authors (or Editors, eds.). Year. Title. In Editors (ed.), Container. Series Volume. Place: Publisher. Pages.
function cite(f) {
  const out = [];
  const eds = f.editors ? htmlEsc(f.editors) + (f.editors.includes(";") ? ", eds." : ", ed.") : "";
  if (f.authors) out.push(htmlEsc(f.authors));
  else if (eds && !f.container) out.push(eds);
  if (f.year) out.push(htmlEsc(f.year));
  const book = !f.container && (f.type === "b" || f.type === "t");
  out.push(book ? `<i>${htmlEsc(f.title)}</i>` : `“${htmlEsc(f.title)}”`);
  if (f.container) {
    out.push((f.type === "c" && eds ? `In ${eds}, ` : f.type === "c" ? "In " : "") + `<i>${htmlEsc(f.container)}</i>` +
             (f.volume && !f.series ? " " + htmlEsc(f.volume) : "") + (f.pages && f.type === "a" ? ", " + htmlEsc(f.pages) : ""));
  }
  if (f.series) out.push(htmlEsc(f.series) + (f.volume ? " " + htmlEsc(f.volume) : ""));
  else if (f.volume && !f.container) out.push(htmlEsc(f.volume));
  const pub = [f.place, f.publisher].filter(Boolean).map(htmlEsc).join(": ");
  if (pub) out.push(pub);
  if (f.pages && f.type !== "a") out.push(htmlEsc(f.pages));
  if (f.type === "t") out.push("Thesis");
  return out.join(". ").replace(/\.\./g, ".") + ".";
}
const short = w => `${htmlEsc((w.authors || w.editors || "").split("; ").map(n => n.split(",")[0]).slice(0, 2).join(", ") +
  ((w.authors || w.editors || "").split("; ").length > 2 ? " et al." : ""))}`;

// ---------- list
let tab = "works", selected = null, shown = LIST_MAX;
const SORT = {works: "cited", people: "works"};
let kindFilter = "";
function renderTabs() {
  const n = {works: WORKS.length, people: PEOPLE.length};
  $("tabs").innerHTML = TABS.map(t => `<a role="tab" aria-selected="${t.key === tab}" class="${t.key === tab ? "on" : ""}" href="#t=${t.key}">` +
    `${t.tab} <span>${n[t.key].toLocaleString()}</span></a>`).join("");
}
function renderList() {
  const t = TABS.find(x => x.key === tab), q = fold($("entfilter").value.trim());
  $("entsort").innerHTML = t.sorts.map(([v, l]) => `<option value="${v}">${l}</option>`).join("");
  const by = $("entsort").value = SORT[tab];
  $("kindctl").hidden = tab !== "works";
  $("entfilter").placeholder = `Filter ${t.many}`;
  let rows;
  if (tab === "works") {
    const list = WORKS.filter(w => (!kindFilter || w.kind === kindFilter) && (!q || q.split(/\s+/).every(x => w.hay.includes(x))));
    const cmp = {
      cited: (a, b) => b.articles.length - a.articles.length || sortName(a).localeCompare(sortName(b)) || yearNum(a) - yearNum(b),
      author: (a, b) => sortName(a).localeCompare(sortName(b)) || yearNum(a) - yearNum(b),
      year: (a, b) => yearNum(a) - yearNum(b) || sortName(a).localeCompare(sortName(b)),
      title: (a, b) => fold(a.title).localeCompare(fold(b.title)),
    }[by];
    list.sort(cmp);
    rows = list.map(w => `<a class="ent bw${w === selected ? " sel" : ""}" href="${hrefWork(w)}" title="${htmlEsc(w.title)}">` +
      `<span class="t"><span class="who">${short(w)}${w.year ? ` ${htmlEsc(w.year)}` : ""}</span> ${htmlEsc(w.title)}</span>` +
      `<span class="c" title="cited in ${plural(w.articles.length, "article")}">${w.articles.length}</span></a>`);
  } else {
    const list = PEOPLE.filter(p => p.list.length && (!q || q.split(/\s+/).every(x => p.hay.includes(x))));
    if (by === "works") list.sort((a, b) => b.list.length - a.list.length || b.arts.size - a.arts.size || fold(a.name).localeCompare(fold(b.name)));
    rows = list.map(p => `<a class="ent${p === selected ? " sel" : ""}" href="${hrefPerson(p)}">` +
      `<span class="t">${htmlEsc(p.name)}</span><span class="c" title="${plural(p.list.length, "work")}">${p.list.length}</span></a>`);
  }
  $("ents").innerHTML = (rows.slice(0, shown).join("") || `<p class="none">Nothing matches.</p>`) +
    (rows.length > shown ? `<button type="button" class="showall" id="more">Show all ${rows.length.toLocaleString()}</button>` : "");
}

// ---------- work view
const KINDNOTE = "kind and fields as read by " + htmlEsc(B.source);
// Web addresses and DOIs in an entry as written, made into links (the text itself is unchanged).
const URLISH = /\b(?:https?:\/\/|www\.)[^\s<>"“”]+|\bdoi:\s?10\.\d{4,9}\/[^\s<>"“”]+/gi;
function linkify(text) {
  let out = "", i = 0;
  for (const m of text.matchAll(URLISH)) {
    let u = m[0];
    while (/[.,;:!?’'”\]]$/.test(u) || (u.endsWith(")") && (u.match(/\(/g) || []).length < (u.match(/\)/g) || []).length)) u = u.slice(0, -1);
    const href = /^doi:/i.test(u) ? "https://doi.org/" + u.replace(/^doi:\s?/i, "") : /^www\./i.test(u) ? "https://" + u : u;
    out += htmlEsc(text.slice(i, m.index)) + `<a href="${htmlEsc(href)}" target="_blank" rel="noopener">${htmlEsc(u)}</a>`;
    i = m.index + u.length;
  }
  return out + htmlEsc(text.slice(i));
}
// The last part of a web address ("nature05357-s1.pdf"), to tell apart two links to the same site.
const linkTail = h => decodeURIComponent(h.replace(/[?#].*$/, "").replace(/\/+$/, "").split("/").pop() || h).slice(0, 40);
function linkLabel(h) {
  const host = h.replace(/^https?:\/\/(www\.)?/, "").split("/")[0];
  return /doi\.org$/.test(host) ? "DOI" : /worldcat/.test(host) ? "WorldCat" : /lccn\.loc\.gov/.test(host) ? "Library of Congress" :
    /jstor/.test(host) ? "JSTOR" : /hdl\.handle\.net/.test(host) ? "Handle" : host;
}
function renderWork(w) {
  const links = [...new Set(w.entries.flatMap(e => e.links))];
  const byArt = new Map();
  for (const e of w.entries) for (const uid of e.uids) {
    const u = BY_UID.get(uid);
    if (!u) continue;
    if (!byArt.has(u.a)) byArt.set(u.a, []);
    byArt.get(u.a).push({u, e});
  }
  const groups = [...byArt.entries()].sort((a, b) => a[0] - b[0]).map(([ai, list]) => {
    const a = ARTS[ai];
    return `<section class="pa"><div class="art"><span class="num">ISAW Papers ${htmlEsc(a.id)}${a.year ? ` (${htmlEsc(a.year)})` : ""}</span>` +
      `<div class="ttl">${htmlEsc(a.title)}</div></div>` + list.map(({u, e}) => {
        const href = a.full ? htmlEsc(fullHref(u)) : "";
        return `<div class="pm"><div class="h">${href ? `<a href="${href}" target="_blank" title="Read the bibliography at this entry">Bibliography${u.anchor ? " · " + htmlEsc(u.anchor) : ""}</a>` : "Bibliography"}` +
          (e.cite_key ? ` <span>cited as ${htmlEsc(e.cite_key)}</span>` : "") + `</div>` +
          `<div class="x">${linkify(u.text)}${href ? ` <a class="go" href="${href}" target="_blank">Read full text&nbsp;→</a>` : ""}</div></div>`;
      }).join("") + `</section>`;
  });
  const people = w.people.map(({p, roles}) => `<a href="${hrefPerson(p)}">${htmlEsc(p.name)}</a>${roles.includes("editor") && !roles.includes("author") ? " (ed.)" : ""}`);
  const report = `https://github.com/isawnyu/isaw-papers-browser/issues/new?title=${encodeURIComponent(`Bibliography: ${w.title.slice(0, 80)}`)}` +
    `&body=${encodeURIComponent(`Work: ${w.title} (${w.id})\nPage: ${location.href}\n\nWhat is wrong (fields, grouping, kind):\n`)}`;
  const variants = w.entries.length > 1 ? `<details class="bvar"><summary>${w.entries.length} entries, written differently, grouped as this work</summary>` +
    w.entries.map(e => `<div class="cite">${cite(e.fields)}</div>`).join("") + `</details>` : "";
  $("entview").innerHTML = `<div class="phead"><div class="pkind" title="${KINDNOTE}">${KINDS[w.kind] || "Work"}</div>` +
    `<h2>${htmlEsc(w.title)}</h2>` +
    `<div class="cite main">${cite(w)}</div>` +
    `<div class="pmeta">Cited in ${plural(w.articles.length, "article")}` + (people.length ? ` · ${people.join(", ")}` : "") + `</div>` +
    (links.length ? `<div class="pauth">${links.map(h => `<a href="${htmlEsc(h)}" target="_blank" rel="noopener" title="${htmlEsc(h)}">` +
      `${htmlEsc(linkLabel(h) + (links.filter(g => linkLabel(g) === linkLabel(h)).length > 1 ? ` (${linkTail(h)})` : ""))}</a>`).join(" · ")}</div>` : "") +
    `<div class="pacts"><a href="index.html#q=${encodeURIComponent('"' + w.title.split(/[:.]/)[0].trim() + '"')}">Search the articles for this title</a> · ` +
    `<a href="${htmlEsc(report)}" target="_blank">Report an error</a></div>${variants}</div>` + groups.join("");
}

// ---------- person view
function renderPerson(p) {
  const rows = p.list.slice().sort((a, b) => yearNum(a.w) - yearNum(b.w) || fold(a.w.title).localeCompare(fold(b.w.title)))
    .map(({w, roles}) => `<div class="pm bw"><div class="h">${roles.includes("author") ? "" : "editor · "}cited in ${plural(w.articles.length, "article")}: ` +
      w.articles.map(id => `ISAW Papers ${htmlEsc(id)}`).join(", ") + `</div>` +
      `<div class="x"><a href="${hrefWork(w)}">${htmlEsc(w.title)}</a> <span class="yr">${htmlEsc(w.year || "")}</span></div></div>`);
  $("entview").innerHTML = `<div class="phead"><div class="pkind">author or editor of works cited</div><h2>${htmlEsc(p.name)}</h2>` +
    `<div class="pmeta">${plural(p.list.length, "work")} · cited in ${plural(p.arts.size, "article")}` +
    (p.variants.length ? ` · also written ${p.variants.slice(0, 6).map(v => `<i>${htmlEsc(v)}</i>`).join(", ")}` : "") + `</div>` +
    `<div class="pacts"><a href="index.html#q=${encodeURIComponent('"' + p.name.split(",")[0] + '"')}">Search the articles for “${htmlEsc(p.name.split(",")[0])}”</a></div>` +
    `<p class="hint">Names are matched by surname and first initial, so two people who share both are shown together, and one person whose initials are written differently may appear twice.</p></div>` +
    rows.join("");
}

function renderStart() {
  const nArts = new Set(WORKS.flatMap(w => w.articles)).size, nEntries = WORKS.reduce((s, w) => s + w.entries.length, 0);
  $("entview").innerHTML = `<div class="intro"><p>${WORKS.length.toLocaleString()} works cited in the bibliographies of ${plural(nArts, "article")} ` +
    `(${nEntries.toLocaleString()} distinct entries), by ${PEOPLE.length.toLocaleString()} authors and editors. ` +
    `Choose one to see the articles that cite it, each with the entry as the article wrote it, linked to the full text.</p>` +
    `<p class="hint">The kinds (modern scholarship, editions and translations of ancient texts, reference works and corpora, digital resources) ` +
    `can be chosen under the list. Citations in the text of the articles are not linked yet: only the bibliographies are read.</p></div>`;
}
function renderQuality() {
  const s = B.method && B.method.split, g = B.method && B.method.group;
  $("quality").textContent = s && g ? `${B.source} (an AI model) split each entry into author, title and so on; ` +
    `in a hand check of ${s.checked} entries, ${s.right} were split as written. Entries were then grouped into works by rules: ` +
    `all ${g.pairs} groupings were checked and found right, and roughly ${Math.round(100 * g.pairs / (g.pairs + g.missed))}% of entries for the same work are grouped.` : "";
}

// ---------- state and events
function render() {
  const p = new URLSearchParams(location.hash.slice(1));
  tab = TABS.some(t => t.key === p.get("t")) ? p.get("t") : TABS[0].key;
  selected = tab === "works" ? BY_WID.get(p.get("w") || "") || null : BY_PKEY.get(p.get("p") || "") || null;
  $("entstatus").textContent = "";
  document.body.dataset.kind = tab;
  renderTabs();
  if (!selected) renderStart();
  else if (tab === "works") renderWork(selected);
  else renderPerson(selected);
  document.title = selected ? `${selected.title || selected.name} · ISAW Papers Browser: bibliography` : "ISAW Papers Browser: bibliography";
  renderList();
  const sel = document.querySelector("#ents .ent.sel");
  if (sel) sel.scrollIntoView({block: "nearest"});
}
window.addEventListener("hashchange", () => { render(); document.querySelector(".entmain").scrollTop = 0; });
$("entfilter").addEventListener("input", () => { shown = LIST_MAX; renderList(); });
$("entsort").addEventListener("change", () => { SORT[tab] = $("entsort").value; renderList(); });
$("kindsel").addEventListener("change", () => { kindFilter = $("kindsel").value; shown = LIST_MAX; renderList(); });
$("ents").addEventListener("click", e => { if (e.target.id === "more") { shown = Infinity; renderList(); } });

// ---------- start-up
const counts = {};
for (const w of WORKS) counts[w.kind] = (counts[w.kind] || 0) + 1;
$("kindsel").innerHTML = `<option value="">All kinds</option>` +
  Object.keys(KIND_SHORT).filter(k => counts[k]).map(k => `<option value="${k}">${KIND_SHORT[k]} (${counts[k].toLocaleString()})</option>`).join("");
renderQuality();
$("built").textContent = "bibliography built " + (B.built || "").replace("T", " ");
render();

})();
