/* ISAW Papers Browser: the entities page (entities.html). Places, people, and events and periods of the ancient
   world, recognised automatically in the passages (entities.js, from build_entities.py): for each kind a filterable
   list (and for places a map), and a view of each entity with every passage that names it; and a Network tab, where
   entities of all kinds are joined when named in the same passage.
   Plain script, no modules, so it also works from file://.
   Sections: config · data · helpers · list · map · entity view · network · state and events · start-up.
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
// Background layers under the dots: web-map tiles (Web Mercator, like the map's own projection), drawn to match it.
const BASES = {
  outline: {label: "Outline"},
  hillshade: {label: "Hillshade", max: 13,
    url: (z, x, y) => `https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade/MapServer/tile/${z}/${y}/${x}`,
    credit: `Hillshade: <a href="https://www.arcgis.com/home/item.html?id=1b243539f4514b6ba35e7d995890db1d">Esri World Hillshade</a> (Esri, USGS, NGA, NASA, CGIAR and others)`},
  satellite: {label: "Satellite", max: 14,
    url: (z, x, y) => `https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/${z}/${y}/${x}.jpg`,
    credit: `<a href="https://s2maps.eu">Sentinel-2 cloudless - https://s2maps.eu</a> by <a href="https://eox.at">EOX IT Services GmbH</a> (Contains modified Copernicus Sentinel data 2016 &amp; 2017), CC BY 4.0`},
};
const LESS_SURE = 70;                        // mentions below this confidence (%) are marked "less certain"
const SNIP = 260;                            // characters of context shown around a mention
const PER_ARTICLE = 12;                      // passages shown per article before "show all"
const WITH_MAX = 12;                         // entities listed under "Often named with"
const NET_LIMIT = 12;                        // network: neighbours shown per entity until "Show all"
const NET_START = "people:Q34943";           // network: the entity it opens on (Claudius Ptolemy)
const NET_PASSAGES = 30;                     // network: passages shown for a link before "Show all"

// ---------- data
const $ = id => document.getElementById(id);
const IPB = window.IPB, E = window.ISAW_ENTITIES;
if (!IPB) { $("entstatus").textContent = "The search index (data.js) could not be loaded."; return; }
if (!E || E.data_version !== IPB.D.version || !E.mentions || !E.places) {
  $("entstatus").textContent = "The entities index (entities.js) is missing or was built from another version of the search index; rebuild it with build_entities.py.";
  return;
}
const {ARTS, BY_ID, BY_UID, fullHref, where, htmlEsc, goLink, moreText} = IPB;
const KIND = Object.fromEntries(KINDS.map(k => [k.key, k]));
const TABS = [...KINDS, {key: "network", tab: "Network"}];   // the kinds, then the network of all three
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
const plural = (n, w, ws) => `${n.toLocaleString()} ${n === 1 ? w : ws || w + "s"}`;
const hrefFor = x => `#k=${x.kind}&p=${encodeURIComponent(x.id)}`;
const year = y => y == null ? "?" : y < 0 ? `${-y} BCE` : `${y} CE`;
const dates = x => x.dates ? `${x.dates_from ? "c. " : ""}${year(x.dates[0])} – ${year(x.dates[1])}`.replace(/ – \?$/, "") : "";
const start = x => x.dates ? x.dates[0] ?? x.dates[1] : null, end = x => x.dates ? x.dates[1] ?? x.dates[0] : null;
const authority = x => !x.uri ? "" : x.uri.includes("pleiades") ? "Pleiades" : "Wikidata";

// ---------- list
let kind = "places", selected = null;
function renderTabs() {
  $("tabs").innerHTML = TABS.map(k => `<a role="tab" aria-selected="${k.key === kind}" class="${k.key === kind ? "on" : ""}" href="#k=${k.key}">` +
    `${k.tab}${LISTED[k.key] ? ` <span>${LISTED[k.key].length}</span>` : ""}</a>`).join("");
}
const DATE_OPT = Object.assign(document.createElement("option"), {value: "date", textContent: "Date"});
const SORT = {places: "arts", people: "arts", events: "date", network: "arts"};   // each tab keeps its own sort; events default to date
function renderList() {
  if (kind === "network") return renderNetList();
  const q = fold($("entfilter").value.trim());
  const list = LISTED[kind].filter(x => !q || fold(x.label).includes(q) || (x.title && fold(x.title).includes(q)));
  // chronological order: people and events (an option added and removed, since Safari ignores hidden options)
  const dated = kind === "events" || kind === "people";
  if (dated && !DATE_OPT.parentNode) $("entsort").append(DATE_OPT);
  if (!dated && DATE_OPT.parentNode) DATE_OPT.remove();
  const by = $("entsort").value = SORT[kind];
  if (by === "az") list.sort((a, b) => a.label.localeCompare(b.label));
  // by start (people: birth, or death where only that is known), then end; undated last, A–Z
  if (by === "date") list.sort((a, b) => (start(a) ?? Infinity) - (start(b) ?? Infinity) || (end(a) ?? Infinity) - (end(b) ?? Infinity) ||
                                         a.label.localeCompare(b.label));
  $("entfilter").placeholder = `Filter ${KIND[kind].many}`;
  $("ents").innerHTML = list.map(x =>
    `<a class="ent${x === selected ? " sel" : ""}" href="${hrefFor(x)}" title="${htmlEsc(x.desc || x.title || x.label)}">` +
    `<span class="t">${htmlEsc(x.label)}${by === "date" && start(x) != null ? ` <span class="d">${x.kind === "people" && x.dates[0] == null ? "d. " : ""}${htmlEsc(year(start(x)))}</span>` : ""}</span>` +
    `<span class="c" title="${plural(x.arts.size, "article")}">${x.arts.size}</span></a>`).join("") ||
    `<p class="none">Nothing matches.</p>`;
}

// ---------- map (places only; d3-geo, land outlines from Natural Earth)
const svg = d3.select("#map"), gRoot = svg.append("g");
const projection = d3.geoMercator();   // true shapes at every latitude, as in web maps
const path = d3.geoPath(projection);
const gLand = gRoot.append("path").attr("class", "land");
const gTiles = gRoot.append("g").attr("class", "tiles");   // between land and dots (hillshade is multiplied onto land and sea)
const gDots = gRoot.append("g");
const MAPPED = LISTED.places.filter(p => p.lat != null);
let zoomK = 1;
const radius = p => (2 + Math.sqrt(p.arts.size) * 1.6) * (p === selected ? 1.6 : 1) / zoomK;   // constant size on screen
const zoom = d3.zoom().scaleExtent([0.05, 60]).on("zoom", e => {
  zoomK = e.transform.k;
  gRoot.attr("transform", e.transform);
  drawTiles(e.transform);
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
  mapW = w; mapH = h;
  drawTiles(d3.zoomTransform(svg.node()));
  return [w, h];
}

// Tiles: the projection maps longitude λ (radians) to tx + s·λ, so at zoom k the whole world is 2π·s·k pixels wide;
// pick the tile level nearest that size (up to the layer's last level, then enlarge), find the tiles on screen, and
// place them in the zoomed group's own coordinates (screen position minus the zoom's offset, divided by its scale).
let base = "outline", mapW = 0, mapH = 0;
try { if (BASES[localStorage.getItem("ipb-map-base")]) base = localStorage.getItem("ipb-map-base"); } catch (e) {}
function drawTiles(t) {
  const b = BASES[base];
  if (!b.url || !mapW) { gTiles.selectAll("image").remove(); return; }
  const s = projection.scale(), [tx, ty] = projection.translate(), world = 2 * Math.PI * s * t.k;
  const z = Math.max(0, Math.min(b.max, Math.round(Math.log2(world / 256)))), n = 2 ** z, ts = world / n;
  const ox = t.x + t.k * (tx - Math.PI * s), oy = t.y + t.k * (ty - Math.PI * s);   // screen position of the world's top-left
  const tiles = [];
  for (let y = Math.max(0, Math.floor(-oy / ts)); y <= Math.min(n - 1, Math.floor((mapH - oy) / ts)); y++)
    for (let x = Math.floor(-ox / ts); x <= Math.floor((mapW - ox) / ts); x++)
      tiles.push({key: `${z}/${x}/${y}`, url: b.url(z, ((x % n) + n) % n, y), x: (ox + x * ts - t.x) / t.k, y: (oy + y * ts - t.y) / t.k});
  gTiles.selectAll("image").data(tiles, d => d.key).join("image")
    .attr("href", d => d.url).attr("x", d => d.x).attr("y", d => d.y)
    .attr("width", (ts + 0.5) / t.k).attr("height", (ts + 0.5) / t.k);   // + 0.5 px: no hairline seams between tiles
}
function setBase(k) {
  base = k;
  try { localStorage.setItem("ipb-map-base", k); } catch (e) {}
  svg.attr("data-base", k);
  for (const el of document.querySelectorAll("#mapbase button")) el.setAttribute("aria-pressed", String(el.dataset.base === k));
  $("mapcredit").innerHTML = BASES[k].credit || "";
  $("mapcredit").hidden = !BASES[k].credit;
  gTiles.selectAll("image").remove();
  drawTiles(d3.zoomTransform(svg.node()));
}
$("mapbase").innerHTML = Object.entries(BASES).map(([k, b]) => `<button type="button" data-base="${k}">${b.label}</button>`).join("");
$("mapbase").onclick = e => { const b = e.target.closest("button[data-base]"); if (b) setBase(b.dataset.base); };
setBase(base);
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
  const marked = (s, e) => htmlEsc(t.slice(s, m.s)) + `<mark>${htmlEsc(t.slice(m.s, m.e))}</mark>` + htmlEsc(t.slice(m.e, e));
  if (s === 0 && e === t.length) return marked(0, t.length);
  return moreText((s > 0 ? "… " : "") + marked(s, e) + (e < t.length ? " …" : ""), marked(0, t.length));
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
        `<div class="h">${href ? `<a href="${href}" target="_blank" title="Go to the article at this passage">${loc}</a>` : loc}` +
        (m.u.section ? ` <span>${htmlEsc(m.u.section)}</span>` : "") +
        (m.conf < LESS_SURE ? ` <span class="lsure" title="The method is less sure of this one (${m.conf}%)">less certain</span>` : "") + `</div>` +
        `<div class="x">${snippet(m)}${href ? " " + goLink(href) : ""}</div></div>`);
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
    `Choose one${kind === "places" ? " from the list or the map" : ""} to see every passage that names it, each linked to its place in the article.</p>` +
    (kind === "places" ? `<p class="hint">Places are linked to <a href="https://pleiades.stoa.org">Pleiades</a> where they are known in antiquity, otherwise to <a href="https://www.wikidata.org">Wikidata</a>. Dot size: number of articles; grey dots: places Pleiades does not have.</p>`
      : `<p class="hint">${k.tab} are linked to <a href="https://www.wikidata.org">Wikidata</a> where the name points to one entry; otherwise the name is listed as written.</p>`) + `</div>`;
}
function renderQuality() {
  if (kind === "network") {
    const pc = k => Math.round(((E.method[k] || {}).evaluation || {}).all.precision * 100);
    $("quality").textContent = `Links join entities named in the same passage, so they are only as good as the entities: ` +
      `about ${pc("places")}% of places, ${pc("people")}% of people and ${pc("events")}% of events and periods marked are right. ` +
      `Mentions the method is less sure of are left out.`;
    return;
  }
  const ev = (E.method[kind] || {}).evaluation || {}, all = ev.all || {}, lk = ev.linking || {};
  $("quality").textContent = all.precision ? `${KIND[kind].tab}, checked against ${plural(all.passages, "hand-annotated passage")}: ` +
    `about ${Math.round(all.precision * 100)}% of the names marked are right, about ${Math.round(all.recall * 100)}% of the names are found` +
    (lk.judged ? `, and ${Math.round(lk.accuracy * 100)}% of the links checked point to the right entry.` : ".") : "";
}

// ---------- network: entities named in the same passage
// A link joins two entities named in the same passage (paragraph, note, caption, table row, abstract, title), counting
// only mentions the method is reasonably sure of (≥ LESS_SURE). A passage naming n entities adds 1/(n−1) to each of its
// pairs, so a sentence naming two things counts fully and a list of thirty sites counts for little. Neighbours are
// ranked like "Often named with": weight / √(passages of each). The view grows from one entity, one step at a time
// (as on network.html), and is kept in the URL: #k=network&n=<entity>&exp=<entity>|…&all=…&sel=<entity or a~b>&min=&multi=&hide=.
const ekey = x => `${x.kind}:${x.id}`;
const SURE_PASS = new Map();                 // entity -> number of passages naming it with confidence
const NB = new Map();                        // entity -> Map(neighbour -> {w, uids: [], arts: Set})
{
  const byUnit = new Map();
  for (const {key} of KINDS) for (const x of LISTED[key]) for (const m of x.ms) {
    if (m.conf < LESS_SURE) continue;
    if (!byUnit.has(m.uid)) byUnit.set(m.uid, new Set());
    byUnit.get(m.uid).add(x);
  }
  for (const [uid, set] of byUnit) {
    const xs = [...set], a = unitOf(uid).a;
    for (const x of xs) SURE_PASS.set(x, (SURE_PASS.get(x) || 0) + 1);
    if (xs.length < 2) continue;
    const w = 1 / (xs.length - 1);
    for (const x of xs) for (const y of xs) {
      if (x === y) continue;
      if (!NB.has(x)) NB.set(x, new Map());
      const nb = NB.get(x);
      if (!nb.has(y)) nb.set(y, {w: 0, uids: [], arts: new Set()});
      const l = nb.get(y);
      l.w += w; l.uids.push(uid); l.arts.add(a);
    }
  }
}
const NETLIST = KINDS.flatMap(k => LISTED[k.key]).filter(x => NB.has(x))
  .sort((a, b) => NB.get(b).size - NB.get(a).size || a.label.localeCompare(b.label));
const BY_EKEY = new Map(NETLIST.map(x => [ekey(x), x]));
let net = {n: null, exp: [], all: new Set(), sel: null, min: 1, multi: false, hide: new Set()};
function readNet(p) {
  const ok = k => BY_EKEY.has(k), list = k => (p.get(k) || "").split("|").filter(ok);
  const n = ok(p.get("n")) ? p.get("n") : BY_EKEY.has(NET_START) ? NET_START : ekey(NETLIST[0]);
  const sel = p.get("sel") || "";
  net = {n, exp: list("exp").filter(k => k !== n), all: new Set(list("all")),
         sel: (sel.includes("~") ? sel.split("~").every(ok) : ok(sel)) ? sel : n,
         min: [1, 2, 3, 5].includes(+p.get("min")) ? +p.get("min") : 1, multi: p.get("multi") === "1",
         hide: new Set((p.get("hide") || "").split(",").filter(k => KIND[k]))};
}
function netHref(s) {
  const q = new URLSearchParams({k: "network", n: s.n});
  if (s.exp.length) q.set("exp", s.exp.join("|"));
  if (s.all.size) q.set("all", [...s.all].join("|"));
  if (s.sel && s.sel !== s.n) q.set("sel", s.sel);
  if (s.min > 1) q.set("min", s.min);
  if (s.multi) q.set("multi", "1");
  if (s.hide.size) q.set("hide", [...s.hide].join(","));
  return "#" + q.toString().replace(/%7E/gi, "~").replace(/%3A/gi, ":").replace(/%7C/gi, "|").replace(/%2C/gi, ",");
}
const netCopy = () => ({...net, exp: [...net.exp], all: new Set(net.all), hide: new Set(net.hide)});
const netGo = s => { location.hash = netHref(s); };
const pairKey = (a, b) => [ekey(a), ekey(b)].sort().join("~");
// The neighbours of x that pass the filters, strongest first.
function neighbours(x) {
  return [...(NB.get(x) || [])]
    .filter(([y, l]) => !net.hide.has(y.kind) && l.uids.length >= net.min && (!net.multi || l.arts.size > 1))
    .map(([y, l]) => ({y, l, score: l.w / Math.sqrt(SURE_PASS.get(x) * SURE_PASS.get(y))}))
    .sort((a, b) => b.score - a.score || b.l.uids.length - a.l.uids.length || a.y.label.localeCompare(b.y.label));
}
function netModel() {
  const nodes = new Map(), links = new Map(), counts = new Map();
  const add = (x, parent) => {
    if (!nodes.has(x)) nodes.set(x, {id: ekey(x), x0: x, parent, center: ekey(x) === net.n});
    return nodes.get(x);
  };
  const grow = x => {
    const all = neighbours(x), shown = net.all.has(ekey(x)) ? all : all.slice(0, NET_LIMIT);
    for (const {y, l} of shown) {
      add(y, x);
      const k = pairKey(x, y);
      if (!links.has(k)) links.set(k, {id: k, source: ekey(x), target: ekey(y), l});
    }
    counts.set(x, {shown: shown.length, total: all.length});
  };
  const c = BY_EKEY.get(net.n);
  add(c, null);
  grow(c);
  for (const k of net.exp) {
    const x = BY_EKEY.get(k);
    if (!nodes.has(x)) continue;             // no longer on the graph (a filter changed)
    nodes.get(x).expanded = true;
    grow(x);
  }
  // also draw links between entities already on the graph (they were named together too)
  const on = [...nodes.keys()];
  for (const x of on) for (const {y, l} of neighbours(x)) {
    if (!nodes.has(y)) continue;
    const k = pairKey(x, y);
    if (!links.has(k)) links.set(k, {id: k, source: ekey(x), target: ekey(y), l, extra: true});
  }
  return {nodes: [...nodes.values()], links: [...links.values()], counts};
}
const nsvg = d3.select("#net"), nroot = nsvg.append("g");
const nLinks = nroot.append("g"), nNodes = nroot.append("g");
const nzoom = d3.zoom().scaleExtent([0.2, 4]).on("zoom", e => nroot.attr("transform", e.transform));
nsvg.call(nzoom).on("dblclick.zoom", null);
const npos = new Map();
const nsim = d3.forceSimulation()
  .force("link", d3.forceLink().id(d => d.id).distance(l => l.extra ? 190 : 120).strength(l => l.extra ? 0.05 : 0.35))
  .force("charge", d3.forceManyBody().strength(-700))
  .force("collide", d3.forceCollide(34))
  .force("x", d3.forceX(0).strength(0.04)).force("y", d3.forceY(0).strength(0.04))
  .alphaDecay(0.05)
  .on("tick", () => {
    nLinkSel.selectAll("line").attr("x1", l => l.source.x).attr("y1", l => l.source.y).attr("x2", l => l.target.x).attr("y2", l => l.target.y);
    nNodeSel.attr("transform", d => `translate(${d.x},${d.y})`);
    for (const d of nsim.nodes()) npos.set(d.id, {x: d.x, y: d.y});
  })
  .on("end", () => netFit(false));
let nLinkSel = nLinks.selectAll("g"), nNodeSel = nNodes.selectAll("g"), nmodel = null, netCentred = null;
const nradius = d => (d.center ? 9 : d.expanded ? 7 : 5) + Math.min(6, Math.sqrt(d.x0.arts.size));
const ndash = l => l.l.uids.length;
function renderNet() {
  const {nodes, links, counts} = nmodel = netModel();
  for (const d of nodes) {
    if (npos.has(d.id)) Object.assign(d, npos.get(d.id));
    else { const p = (d.parent && npos.get(ekey(d.parent))) || {x: 0, y: 0}; Object.assign(d, {x: p.x + (Math.random() - 0.5) * 80, y: p.y + (Math.random() - 0.5) * 80}); }
    if (d.center) { d.fx = 0; d.fy = 0; } else { d.fx = d.fy = null; }
  }
  nLinkSel = nLinks.selectAll("g.nl").data(links, l => l.id).join(enter => {
    const g = enter.append("g").attr("class", "nl");
    g.append("line").attr("class", "hit");
    g.append("line").attr("class", "vis");
    g.append("title");
    return g;
  });
  nLinkSel.classed("sel", l => l.id === net.sel).classed("extra", l => !!l.extra);
  nLinkSel.select("line.vis").attr("stroke-width", l => Math.min(9, 0.8 + 1.6 * Math.sqrt(l.l.w)));
  nLinkSel.select("title").text(l => { const [a, b] = l.id.split("~").map(k => BY_EKEY.get(k).label);
    return `${a} and ${b}: named together in ${plural(l.l.uids.length, "passage")} (${plural(l.l.arts.size, "article")}). Click to read them.`; });
  nLinkSel.on("click", (e, l) => { e.stopPropagation(); const s = netCopy(); s.sel = l.id; netGo(s); });
  nNodeSel = nNodes.selectAll("g.nn").data(nodes, d => d.id).join(enter => {
    const g = enter.append("g").attr("class", "nn");
    g.append("circle");
    g.append("text");
    g.append("title");
    return g.call(d3.drag()
      .on("start", (e, d) => { if (!e.active) nsim.alphaTarget(0.2).restart(); d.fx = d.x; d.fy = d.y; })
      .on("drag", (e, d) => { d.fx = e.x; d.fy = e.y; })
      .on("end", (e, d) => { if (!e.active) nsim.alphaTarget(0); if (!d.center) { d.fx = null; d.fy = null; } }));
  });
  nNodeSel.attr("class", d => `nn k-${d.x0.kind}`).classed("center", d => d.center).classed("expanded", d => !!d.expanded)
    .classed("sel", d => d.id === net.sel).attr("tabindex", 0).attr("role", "button")
    .attr("aria-label", d => `${d.x0.label}, ${KIND[d.x0.kind].one}`);
  nNodeSel.select("circle").attr("r", nradius);
  nNodeSel.select("text").attr("x", d => nradius(d) + 4).attr("dy", "0.32em").text(d => {
    const c = counts.get(d.x0);
    return d.x0.label + (c && c.total > c.shown ? ` (+${c.total - c.shown})` : "");   // (+N): links not shown yet
  });
  nNodeSel.select("title").text(d => `${d.x0.label} (${KIND[d.x0.kind].one}): ${plural(SURE_PASS.get(d.x0), "passage")}, ` +
    `linked to ${plural(neighbours(d.x0).length, "entity", "entities")}. ` +
    (d.center ? "Where the network starts." : d.expanded ? "Click to remove what it added." : "Click to add what it is named with."));
  nNodeSel.on("click", (e, d) => { e.stopPropagation(); netClick(d); })
    .on("keydown", (e, d) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); netClick(d); } });
  // The centre entity sits at (0, 0): put that in the middle of the canvas at once (not only when the layout
  // settles), the first time the graph is shown and whenever the network starts from another entity.
  const el = $("net");
  if (el.clientWidth && netCentred !== net.n) {
    netCentred = net.n;
    nsvg.call(nzoom.transform, d3.zoomIdentity.translate(el.clientWidth / 2, el.clientHeight / 2));
  }
  nsim.nodes(nodes);
  nsim.force("link").links(links);
  nsim.alpha(npos.size ? 0.5 : 1).restart();
  renderNetPanel();
}
function netClick(d) {
  const s = netCopy();
  s.sel = d.id;
  if (!d.center) { if (s.exp.includes(d.id)) s.exp = s.exp.filter(k => k !== d.id); else s.exp.push(d.id); }
  netGo(s);
}
function netFit(always) {
  const ns = nsim.nodes(), el = $("net");
  if (!ns.length || !el.clientWidth) return;
  const w = el.clientWidth, h = el.clientHeight, pad = 20;
  const x0 = d3.min(ns, d => d.x - 12), x1 = d3.max(ns, d => d.x + 12 + 7 * Math.min(28, d.x0.label.length));
  const y0 = d3.min(ns, d => d.y - 14), y1 = d3.max(ns, d => d.y + 14);
  const t = d3.zoomTransform(el);
  if (!always && t.applyX(x0) >= 0 && t.applyX(x1) <= w && t.applyY(y0) >= 0 && t.applyY(y1) <= h) return;
  const k = Math.min(1.4, (w - 2 * pad) / (x1 - x0), (h - 2 * pad) / (y1 - y0));
  nsvg.transition().duration(400).call(nzoom.transform, d3.zoomIdentity.translate(w / 2 - k * (x0 + x1) / 2, h / 2 - k * (y0 + y1) / 2).scale(k));
}
$("netfit").onclick = () => netFit(true);
// A passage with the given entities' mentions marked; long passages are cut to the stretch that names them.
function markedPassage(u, xs) {
  const t = u.text, rs = xs.flatMap(x => x.ms.filter(m => m.uid === u.uid).map(m => [m.s, m.e])).sort((a, b) => a[0] - b[0]);
  let a = 0, b = t.length;
  if (t.length > 700 && rs.length) {
    a = Math.max(0, rs[0][0] - 200); b = Math.min(t.length, Math.max(rs[rs.length - 1][1], a + 300) + 200);
    if (a > 0) a = t.indexOf(" ", a) + 1;
    if (b < t.length) { const j = t.indexOf(" ", b); b = j < 0 ? t.length : j; }
  }
  const marked = (a, b) => {
    let out = "", i = a;
    for (const [s, e] of rs) {
      if (s < i || e > b) continue;
      out += htmlEsc(t.slice(i, s)) + `<mark>${htmlEsc(t.slice(s, e))}</mark>`;
      i = e;
    }
    return out + htmlEsc(t.slice(i, b));
  };
  if (a === 0 && b === t.length) return marked(0, t.length);
  return moreText((a > 0 ? "… " : "") + marked(a, b) + (b < t.length ? " …" : ""), marked(0, t.length));
}
function passageCard(u, xs, hidden) {
  const a = ARTS[u.a], href = a.full ? htmlEsc(u.title ? a.full : fullHref(u)) : "", loc = u.title ? "title" : where(u);
  return `<div class="pm"${hidden ? " hidden" : ""}><div class="h"><span>ISAW Papers ${htmlEsc(a.id)}</span>` +
    `${href ? `<a href="${href}" target="_blank" title="Go to the article at this passage">${loc}</a>` : loc}` +
    (u.section ? ` <span>${htmlEsc(u.section)}</span>` : "") + `</div>` +
    `<div class="x">${markedPassage(u, xs)}${href ? " " + goLink(href) : ""}</div></div>`;
}
const entLink = x => `<a href="${hrefFor(x)}" class="w-${x.kind}">${htmlEsc(x.label)}</a>`;
function renderNetPanel() {
  const sel = net.sel || net.n;
  if (sel.includes("~")) {
    const [x, y] = sel.split("~").map(k => BY_EKEY.get(k)), l = NB.get(x).get(y);
    const units = l.uids.map(unitOf).sort((p, q) => p.a - q.a || (p.pos ?? -1) - (q.pos ?? -1));
    $("entview").innerHTML = `<div class="phead"><div class="pkind">named together</div>` +
      `<h2>${htmlEsc(x.label)} <span class="amp">and</span> ${htmlEsc(y.label)}</h2>` +
      `<div class="pmeta">${plural(units.length, "passage")} · ${plural(l.arts.size, "article")}</div>` +
      `<div class="pacts">${entLink(x)} (${KIND[x.kind].one}) · ${entLink(y)} (${KIND[y.kind].one})</div></div>` +
      units.map((u, i) => passageCard(u, [x, y], i >= NET_PASSAGES)).join("") +
      (units.length > NET_PASSAGES ? `<button type="button" class="showall">Show all ${units.length} passages</button>` : "");
    return;
  }
  const x = BY_EKEY.get(sel), node = nmodel && nmodel.nodes.find(d => d.id === sel), c = nmodel && nmodel.counts.get(x);
  const nb = neighbours(x);
  const more = c && c.total > c.shown && !net.all.has(sel)
    ? `<button type="button" class="showall" id="netall">Show all ${nb.length} on the graph</button>` : "";
  $("entview").innerHTML = `<div class="phead"><div class="pkind">${KIND[x.kind].one}</div><h2>${htmlEsc(x.label)}</h2>` +
    `<div class="pmeta">${plural(x.arts.size, "article")} · ${plural(x.nPass, "passage")}${dates(x) ? " · " + htmlEsc(dates(x)) : ""}` +
    ` · named with ${plural(nb.length, "entity", "entities")}${net.min > 1 || net.multi || net.hide.size ? " (as filtered)" : ""}</div>` +
    (x.desc ? `<p class="pdesc">${htmlEsc(x.desc)}</p>` : "") +
    `<div class="pacts"><a href="${hrefFor(x)}">Every passage that names ${htmlEsc(x.label)}</a>` +
    (node && !node.center ? ` · <a href="${netHref({...netCopy(), n: sel, exp: [], all: new Set(), sel})}">Start the network here</a>` : "") + `</div>` +
    `<p class="hint">${node && node.center ? "The network starts here." : node && node.expanded ? "Its links are on the graph; click it again to remove them." : "Click it on the graph to add what it is named with."} ` +
    `Click a line to read the passages that name both.</p>${more}</div>` +
    `<table class="nbt"><thead><tr><th>Named with</th><th title="passages naming both">passages</th><th title="articles">articles</th></tr></thead><tbody>` +
    nb.slice(0, 40).map(({y, l}) => `<tr><td>${entLink(y)}</td>` +
      `<td><a href="${netHref({...netCopy(), sel: pairKey(x, y)})}" title="Read the passages">${l.uids.length}</a></td><td>${l.arts.size}</td></tr>`).join("") +
    `</tbody></table>${nb.length > 40 ? `<p class="hint">and ${nb.length - 40} more.</p>` : ""}`;
}
$("entview").addEventListener("click", e => {
  if (e.target.id !== "netall") return;
  const s = netCopy(); s.all.add(net.sel || net.n); netGo(s);
});
// Filters
for (const cb of document.querySelectorAll("#netctl input[data-k]")) cb.addEventListener("change", () => {
  const s = netCopy();
  if (cb.checked) s.hide.delete(cb.dataset.k); else s.hide.add(cb.dataset.k);
  netGo(s);
});
$("netmin").addEventListener("change", () => { const s = netCopy(); s.min = +$("netmin").value; netGo(s); });
$("netmulti").addEventListener("change", () => { const s = netCopy(); s.multi = $("netmulti").checked; netGo(s); });
function syncNetCtl() {
  for (const cb of document.querySelectorAll("#netctl input[data-k]")) cb.checked = !net.hide.has(cb.dataset.k);
  $("netmin").value = String(net.min);
  $("netmulti").checked = net.multi;
}
// Left list on the Network tab: every entity with links, of all kinds; clicking one starts the network there.
function renderNetList() {
  const q = fold($("entfilter").value.trim());
  if (DATE_OPT.parentNode) DATE_OPT.remove();
  $("entsort").value = SORT.network;
  const list = NETLIST.filter(x => !net.hide.has(x.kind) && (!q || fold(x.label).includes(q) || (x.title && fold(x.title).includes(q))));
  if (SORT.network === "az") list.sort((a, b) => a.label.localeCompare(b.label));
  else list.sort((a, b) => b.arts.size - a.arts.size || NB.get(b).size - NB.get(a).size || a.label.localeCompare(b.label));
  $("entfilter").placeholder = "Filter places, people, events";
  $("ents").innerHTML = list.map(x => `<a class="ent k-${x.kind}${ekey(x) === net.n ? " sel" : ""}" ` +
    `href="${netHref({...netCopy(), n: ekey(x), exp: [], all: new Set(), sel: ekey(x)})}" title="${htmlEsc(KIND[x.kind].one + (x.desc ? ": " + x.desc : ""))}">` +
    `<span class="t">${htmlEsc(x.label)}</span><span class="c" title="${plural(x.arts.size, "article")}">${x.arts.size}</span></a>`).join("") ||
    `<p class="none">Nothing matches.</p>`;
}

// ---------- state and events
function render() {
  const p = new URLSearchParams(location.hash.slice(1));
  kind = KIND[p.get("k")] || p.get("k") === "network" ? p.get("k") : KINDS[0].key;
  if (kind === "network") {
    readNet(p);
    selected = null;
    $("entstatus").textContent = "";
    document.body.dataset.kind = kind;
    renderTabs();
    renderQuality();
    syncNetCtl();
    renderNet();
    const c = BY_EKEY.get(net.n);
    document.title = `${c.label} · ISAW Papers Browser: network of places, people, events`;
    renderList();
    const sel = document.querySelector("#ents .ent.sel");
    if (sel) sel.scrollIntoView({block: "nearest"});
    return;
  }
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
let lastKind = null;
window.addEventListener("hashchange", () => {
  const was = lastKind;
  render();
  lastKind = kind;
  if (kind !== "network" || was !== "network") document.querySelector(".entmain").scrollTop = 0;
});
$("entfilter").addEventListener("input", renderList);
$("entsort").addEventListener("change", () => { SORT[kind] = $("entsort").value; renderList(); });
window.addEventListener("resize", () => { if (kind === "places") sizeMap(); });

// ---------- start-up
$("built").textContent = "entities found " + (E.built || "").replace("T", " ");
sizeMap();
drawDots();
render();
lastKind = kind;

})();
