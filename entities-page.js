/* ISAW Papers Browser: the entities page (entities.html). Places, people, and events and periods of the ancient
   world, recognised automatically in the passages (entities.js, from build_entities.py): for each kind a filterable
   list (and for places a map), and a view of each entity with every passage that names it.
   Plain script, no modules, so it also works from file://.
   Sections: config · data · helpers · list · map · entity view · state and events · start-up.
   See CLAUDE.md, "entities.js" and "Entities page". */
"use strict";
(() => {

// ---------- config
const KINDS = [                              // tab order; the first is the default
  {key: "places", one: "place", many: "places", tab: "Places"},
  {key: "people", one: "person", many: "people", tab: "People"},
  {key: "events", one: "event or period", many: "events and periods", tab: "Events & periods"},
];
const MAP_EXTENT = [[-10, 22], [58, 48]];   // initial map view: the Mediterranean and the Near East (lon, lat)
const PLACE_ZOOM = 5;                        // map zoom when a place is selected
const LESS_SURE = 70;                        // mentions below this confidence (%) are marked "less certain"
const SNIP = 260;                            // characters of context shown around a mention
const PER_ARTICLE = 12;                      // passages shown per article before "show all"
const WITH_MAX = 12;                         // entities listed under "Often named with"

// ---------- data
const $ = id => document.getElementById(id);
const IPB = window.IPB, E = window.ISAW_ENTITIES;
if (!IPB) { $("entstatus").textContent = "The search index (data.js) could not be loaded."; return; }
if (!E || E.data_version !== IPB.D.version || !E.mentions || !E.places) {
  $("entstatus").textContent = "The entities index (entities.js) is missing or was built from another version of the search index; rebuild it with build_entities.py.";
  return;
}
const {ARTS, BY_ID, BY_UID, fullHref, where, htmlEsc} = IPB;
const KIND = Object.fromEntries(KINDS.map(k => [k.key, k]));
const ENT = {}, BY_EID = new Map(), LISTED = {};   // ENT[kind][i]; BY_EID: "kind:id" -> entity
const UNIT_ENTS = new Map();                        // uid -> [entity, ...] (all kinds), for "Often named with"
for (const {key} of KINDS) {
  ENT[key] = (E[key] || []).map((x, i) => ({...x, kind: key, i, ms: [], arts: new Map()}));
  for (const x of ENT[key]) BY_EID.set(key + ":" + x.id, x);
  for (const [uid, list] of Object.entries(E.mentions[key] || {})) {
    const u = unitOf(uid);
    if (!u) continue;
    for (const [xi, s, e, conf] of list) {
      const x = ENT[key][xi], m = {uid, u, s, e, conf};
      x.ms.push(m);
      if (!x.arts.has(u.a)) x.arts.set(u.a, []);
      x.arts.get(u.a).push(m);
      if (!UNIT_ENTS.has(uid)) UNIT_ENTS.set(uid, new Set());
      UNIT_ENTS.get(uid).add(x);
    }
  }
  for (const x of ENT[key]) x.nPass = new Set(x.ms.map(m => m.uid)).size;
  LISTED[key] = ENT[key].filter(x => x.ms.length)
    .sort((a, b) => b.arts.size - a.arts.size || b.ms.length - a.ms.length || a.label.localeCompare(b.label));
}

// A passage, or an article's title ("<id>.title", which is not a passage).
function unitOf(uid) {
  if (uid.endsWith(".title")) {
    const a = BY_ID.get(uid.slice(0, -6));
    return a ? {a: a.idx, kind: "title", anchor: "", section: "", text: a.title, uid, title: true} : null;
  }
  return BY_UID.get(uid) || null;
}

// ---------- helpers
const fold = s => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/ς/g, "σ");
const plural = (n, w) => `${n.toLocaleString()} ${w}${n === 1 ? "" : "s"}`;
const hrefFor = x => `#k=${x.kind}&p=${encodeURIComponent(x.id)}`;
const year = y => y == null ? "?" : y < 0 ? `${-y} BCE` : `${y} CE`;
const dates = x => x.dates ? `${x.dates_from ? "c. " : ""}${year(x.dates[0])} – ${year(x.dates[1])}`.replace(/ – \?$/, "") : "";
const start = x => x.dates ? x.dates[0] ?? x.dates[1] : null, end = x => x.dates ? x.dates[1] ?? x.dates[0] : null;
const authority = x => !x.uri ? "" : x.uri.includes("pleiades") ? "Pleiades" : "Wikidata";

// ---------- list
let kind = "places", selected = null;
function renderTabs() {
  $("tabs").innerHTML = KINDS.map(k => `<a role="tab" aria-selected="${k.key === kind}" class="${k.key === kind ? "on" : ""}" href="#k=${k.key}">` +
    `${k.tab} <span>${LISTED[k.key].length}</span></a>`).join("");
}
const DATE_OPT = Object.assign(document.createElement("option"), {value: "date", textContent: "Date"});
const SORT = {places: "arts", people: "arts", events: "date"};   // each tab keeps its own sort; events default to date
function renderList() {
  const q = fold($("entfilter").value.trim());
  const list = LISTED[kind].filter(x => !q || fold(x.label).includes(q) || (x.title && fold(x.title).includes(q)));
  // chronological order: events and periods only (an option added and removed, since Safari ignores hidden options)
  if (kind === "events" && !DATE_OPT.parentNode) $("entsort").append(DATE_OPT);
  if (kind !== "events" && DATE_OPT.parentNode) DATE_OPT.remove();
  const by = $("entsort").value = SORT[kind];
  if (by === "az") list.sort((a, b) => a.label.localeCompare(b.label));
  // by start, then end; undated last, A–Z
  if (by === "date") list.sort((a, b) => (start(a) ?? Infinity) - (start(b) ?? Infinity) || (end(a) ?? Infinity) - (end(b) ?? Infinity) ||
                                         a.label.localeCompare(b.label));
  $("entfilter").placeholder = `Filter ${KIND[kind].many}`;
  $("ents").innerHTML = list.map(x =>
    `<a class="ent${x === selected ? " sel" : ""}" href="${hrefFor(x)}" title="${htmlEsc(x.desc || x.title || x.label)}">` +
    `<span class="t">${htmlEsc(x.label)}${by === "date" && start(x) != null ? ` <span class="d">${htmlEsc(year(start(x)))}</span>` : ""}</span>` +
    `<span class="c" title="${plural(x.arts.size, "article")}">${x.arts.size}</span></a>`).join("") ||
    `<p class="none">Nothing matches.</p>`;
}

// ---------- map (places only; d3-geo, land outlines from Natural Earth)
const svg = d3.select("#map"), gRoot = svg.append("g");
const projection = d3.geoMercator();   // true shapes at every latitude, as in web maps
const path = d3.geoPath(projection);
const gLand = gRoot.append("path").attr("class", "land");
const gDots = gRoot.append("g");
const MAPPED = LISTED.places.filter(p => p.lat != null);
let zoomK = 1;
const radius = p => (2 + Math.sqrt(p.arts.size) * 1.6) * (p === selected ? 1.6 : 1) / zoomK;   // constant size on screen
const zoom = d3.zoom().scaleExtent([0.05, 60]).on("zoom", e => {
  zoomK = e.transform.k;
  gRoot.attr("transform", e.transform);
  gLand.attr("stroke-width", 0.6 / zoomK);
  gDots.selectAll("circle").attr("r", radius).attr("stroke-width", 1.2 / zoomK);
});
svg.call(zoom).on("dblclick.zoom", null);
function sizeMap() {
  const box = svg.node().getBoundingClientRect();
  const w = Math.max(300, box.width), h = Math.max(200, box.height);
  svg.attr("viewBox", `0 0 ${w} ${h}`);
  projection.fitExtent([[8, 8], [w - 8, h - 8]], {type: "MultiPoint", coordinates: MAP_EXTENT});
  gLand.attr("d", path(window.ISAW_LAND || {type: "MultiPolygon", coordinates: []}));
  gDots.selectAll("circle").attr("cx", p => projection([p.lon, p.lat])[0]).attr("cy", p => projection([p.lon, p.lat])[1]);
  return [w, h];
}
function drawDots() {
  gDots.selectAll("circle").data(MAPPED, p => p.id).join("circle")
    .attr("class", p => "dot" + (p.id.startsWith("wd:") ? " modern" : ""))
    .attr("cx", p => projection([p.lon, p.lat])[0]).attr("cy", p => projection([p.lon, p.lat])[1])
    .attr("r", radius)
    .on("mouseenter", (e, p) => showTip(e, p)).on("mousemove", moveTip).on("mouseleave", () => { $("maptip").hidden = true; })
    .on("click", (e, p) => { location.hash = hrefFor(p); });
  gDots.selectAll("circle").sort((a, b) => b.arts.size - a.arts.size);   // small dots on top, so they stay clickable
}
function showTip(e, p) {
  const t = $("maptip");
  t.innerHTML = `<b>${htmlEsc(p.label)}</b>${p.title && p.title !== p.label ? ` <span>${htmlEsc(p.title)}</span>` : ""}<br>${plural(p.arts.size, "article")} · ${plural(p.nPass, "passage")}`;
  t.hidden = false;
  moveTip(e);
}
function moveTip(e) {
  const t = $("maptip"), box = t.parentNode.getBoundingClientRect();
  const x = Math.min(e.clientX - box.left + 12, box.width - t.offsetWidth - 4), y = e.clientY - box.top + 12;
  t.style.left = Math.max(4, x) + "px";
  t.style.top = (y + t.offsetHeight > box.height ? y - t.offsetHeight - 20 : y) + "px";
}
function mapShow(p, related) {
  const near = new Set(related.filter(r => r.x.kind === "places").map(r => r.x.id));
  gDots.selectAll("circle")
    .classed("sel", d => d === p).classed("near", d => near.has(d.id)).classed("faded", d => p && d !== p && !near.has(d.id))
    .attr("r", radius);
  gDots.selectAll("circle.near").raise();     // places often named with it above the rest,
  gDots.selectAll("circle.sel").raise();      // the selected place on top
  if (p && p.lat != null) {
    const [w, h] = sizeMap(), [x, y] = projection([p.lon, p.lat]);
    const k = Math.max(zoomK, PLACE_ZOOM);
    svg.transition().duration(500).call(zoom.transform, d3.zoomIdentity.translate(w / 2 - k * x, h / 2 - k * y).scale(k));
  }
}
// "Whole map": every place that has coordinates, wherever it is (Yinxu, Teotihuacan), not just the starting view
function fitAll() {
  const [w, h] = sizeMap(), xy = MAPPED.map(p => projection([p.lon, p.lat]));
  const [x0, x1] = d3.extent(xy, d => d[0]), [y0, y1] = d3.extent(xy, d => d[1]);
  const k = Math.min(60, 0.92 * Math.min(w / Math.max(1, x1 - x0), h / Math.max(1, y1 - y0)));
  return d3.zoomIdentity.translate(w / 2 - k * (x0 + x1) / 2, h / 2 - k * (y0 + y1) / 2).scale(k);
}
$("mapfit").onclick = () => svg.transition().duration(500).call(zoom.transform, fitAll());

// ---------- entity view
function snippet(m) {
  const t = m.u.text, a = Math.max(0, m.s - SNIP / 2), b = Math.min(t.length, m.e + SNIP / 2);
  const cut = i => { const j = t.indexOf(" ", i); return j < 0 ? i : j; };
  const s = a > 0 ? cut(a) + 1 : 0, e = b < t.length ? cut(b) : t.length;
  return (s > 0 ? "… " : "") + htmlEsc(t.slice(s, m.s)) + `<mark>${htmlEsc(t.slice(m.s, m.e))}</mark>` + htmlEsc(t.slice(m.e, e)) + (e < t.length ? " …" : "");
}
// Entities of any kind named in the same passages, most distinctive first (shared passages / √(passages of each)).
function namedWith(x) {
  const mine = new Set(x.ms.map(m => m.uid)), co = new Map();
  for (const uid of mine) for (const y of UNIT_ENTS.get(uid) || []) if (y !== x) co.set(y, (co.get(y) || 0) + 1);
  return [...co].map(([y, n]) => ({x: y, n, score: n / Math.sqrt(mine.size * y.nPass)}))
    .filter(r => r.n >= 2 || mine.size < 4).sort((a, b) => b.score - a.score || b.n - a.n).slice(0, WITH_MAX);
}
function renderEntity(x) {
  const rel = namedWith(x);
  const src = authority(x);
  const auth = x.uri ? `<a href="${htmlEsc(x.uri)}" target="_blank">${htmlEsc(x.title || x.label)} in ${src}</a>` +
    (x.wikidata ? ` · <a href="https://www.wikidata.org/wiki/${htmlEsc(x.wikidata)}" target="_blank">Wikidata</a>` : "")
    : `<span class="nolink">Not linked to ${x.kind === "places" ? "Pleiades or Wikidata" : "Wikidata"}: the name is shown as it appears${x.kind === "people" ? " (it may stand for more than one person)" : ""}.</span>`;
  const names = [...new Set(x.ms.map(m => m.u.text.slice(m.s, m.e)))];
  const unsure = x.ms.filter(m => m.conf < LESS_SURE).length;
  const groups = [...x.arts.entries()].sort((a, b) => a[0] - b[0]).map(([ai, ms]) => {
    const a = ARTS[ai];
    ms.sort((p, q) => (p.u.pos ?? -1) - (q.u.pos ?? -1) || p.s - q.s);
    const seen = new Set(), cards = [];
    for (const m of ms) {                      // one card per passage, with its first mention marked
      if (seen.has(m.uid)) continue;
      seen.add(m.uid);
      const href = a.full ? htmlEsc(m.u.title ? a.full : fullHref(m.u)) : "";
      const loc = m.u.title ? "title" : where(m.u);
      cards.push(`<div class="pm${m.conf < LESS_SURE ? " unsure" : ""}"${cards.length >= PER_ARTICLE ? " hidden" : ""}>` +
        `<div class="h">${href ? `<a href="${href}" target="_blank" title="Read the full text at this passage">${loc}</a>` : loc}` +
        (m.u.section ? ` <span>${htmlEsc(m.u.section)}</span>` : "") +
        (m.conf < LESS_SURE ? ` <span class="lsure" title="The method is less sure of this one (${m.conf}%)">less certain</span>` : "") + `</div>` +
        `<div class="x">${snippet(m)}${href ? ` <a class="go" href="${href}" target="_blank">Read full text&nbsp;→</a>` : ""}</div></div>`);
    }
    const more = cards.length > PER_ARTICLE ? `<button type="button" class="showall">Show all ${cards.length} passages</button>` : "";
    return `<section class="pa"><div class="art"><span class="num">ISAW Papers ${htmlEsc(a.id)}${a.year ? ` (${htmlEsc(a.year)})` : ""} · ${plural(cards.length, "passage")}</span>` +
      `<div class="ttl">${htmlEsc(a.title)}</div></div>${cards.join("")}${more}</section>`;
  });
  const report = `https://github.com/isawnyu/isaw-papers-browser/issues/new?title=${encodeURIComponent(`${KIND[x.kind].tab}: ${x.label}`)}` +
    `&body=${encodeURIComponent(`${KIND[x.kind].one}: ${x.label} (${x.id})\nPage: ${location.href}\n\nWhat is wrong:\n`)}`;
  const withLinks = rel.map(r => `<a href="${hrefFor(r.x)}" class="w-${r.x.kind}" title="${KIND[r.x.kind].one}">${htmlEsc(r.x.label)}</a>`);
  $("entview").innerHTML = `<div class="phead"><div class="pkind">${KIND[x.kind].one}</div><h2>${htmlEsc(x.label)}</h2>` +
    `<div class="pmeta">${plural(x.arts.size, "article")} · ${plural(x.nPass, "passage")}` +
    (dates(x) ? ` · ${htmlEsc(dates(x))}` + (x.dates_from ? ` <span class="dsrc">(dates: ${x.dates_from.startsWith("PeriodO")
      ? `<a href="https://perio.do" title="median of the PeriodO definitions of this period">${htmlEsc(x.dates_from)}</a>` : htmlEsc(x.dates_from)})</span>` : "") : "") +
    (names.length > 1 ? ` · written ${names.slice(0, 6).map(n => `<i>${htmlEsc(n)}</i>`).join(", ")}` : "") + `</div>` +
    `<div class="pauth">${auth}</div>` + (x.desc ? `<p class="pdesc">${htmlEsc(x.desc)}</p>` : "") +
    `<div class="pacts"><a href="index.html#q=${encodeURIComponent('"' + x.label + '"')}">Search for “${htmlEsc(x.label)}”</a> · <a href="${htmlEsc(report)}" target="_blank">Report an error</a>` +
    (unsure ? ` · <span class="lsure">less certain</span> marks ${plural(unsure, "mention")} the method is less sure of` : "") + `</div>` +
    (rel.length ? `<div class="pwith"><b>Often named with:</b> ${withLinks.join(" · ")}</div>` : "") +
    `</div>${groups.join("")}`;
  return rel;
}
$("entview").addEventListener("click", e => {
  const b = e.target.closest("button.showall");
  if (!b) return;
  b.parentNode.querySelectorAll(".pm[hidden]").forEach(el => { el.hidden = false; });
  b.remove();
});
function renderStart() {
  const k = KIND[kind], n = new Set(LISTED[kind].flatMap(x => [...x.arts.keys()])).size;
  const count = LISTED[kind].length;
  $("entview").innerHTML = `<div class="intro"><p>${count.toLocaleString()} ${count === 1 ? k.one : k.many} named in ${plural(n, "article")}. ` +
    `Choose one${kind === "places" ? " from the list or the map" : ""} to see every passage that names it, each linked to the full text.</p>` +
    (kind === "places" ? `<p class="hint">Places are linked to <a href="https://pleiades.stoa.org">Pleiades</a> where they are known in antiquity, otherwise to <a href="https://www.wikidata.org">Wikidata</a>. Dot size: number of articles; grey dots: places Pleiades does not have.</p>`
      : `<p class="hint">${k.tab} are linked to <a href="https://www.wikidata.org">Wikidata</a> where the name points to one entry; otherwise the name is listed as written.</p>`) + `</div>`;
}
function renderQuality() {
  const ev = (E.method[kind] || {}).evaluation || {}, all = ev.all || {}, lk = ev.linking || {};
  $("quality").textContent = all.precision ? `${KIND[kind].tab}, checked against ${plural(all.passages, "hand-annotated passage")}: ` +
    `about ${Math.round(all.precision * 100)}% of the names marked are right, about ${Math.round(all.recall * 100)}% of the names are found` +
    (lk.judged ? `, and ${Math.round(lk.accuracy * 100)}% of the links checked point to the right entry.` : ".") : "";
}

// ---------- state and events
function render() {
  const p = new URLSearchParams(location.hash.slice(1));
  kind = KIND[p.get("k")] ? p.get("k") : KINDS[0].key;
  const id = p.get("p") || "";
  const x = BY_EID.get(kind + ":" + id);
  selected = x && x.ms.length ? x : null;
  $("entstatus").textContent = "";
  document.body.dataset.kind = kind;
  renderTabs();
  renderQuality();
  const rel = selected ? renderEntity(selected) : (renderStart(), []);
  document.title = selected ? `${selected.label} · ISAW Papers Browser: ${KIND[kind].many}` : "ISAW Papers Browser: places, people, events";
  if (kind === "places") { sizeMap(); mapShow(selected, rel); }
  renderList();
  const sel = document.querySelector("#ents .ent.sel");
  if (sel) sel.scrollIntoView({block: "nearest"});
}
window.addEventListener("hashchange", () => { render(); document.querySelector(".entmain").scrollTop = 0; });
$("entfilter").addEventListener("input", renderList);
$("entsort").addEventListener("change", () => { SORT[kind] = $("entsort").value; renderList(); });
window.addEventListener("resize", () => { if (kind === "places") sizeMap(); });

// ---------- start-up
$("built").textContent = "entities found " + (E.built || "").replace("T", " ");
sizeMap();
drawDots();
render();

})();
