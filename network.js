/* ISAW Papers Browser: the network page. A network of *passages* (paragraphs, notes,
   captions): a line joins two passages in different articles that discuss similar things
   (the cf. links of related.js). Start from one passage (choose an article on the left, then
   one of its passages): it sits at the centre with the passages it links to. Click a passage
   to add the passages *it* links to. Every node is labelled with its article and place, and
   with what it is about (the specific terms it shares with linked passages, or its opening
   words). The side panel shows the selected passage, or the two passages of a selected line.
   The view is a pure function of the URL fragment (#p=…&exp=…&all=…&sel=…), so Back undoes a
   step and views can be shared. Uses window.IPB (shared.js) and D3 (vendor/).
   Sections: config · links between passages · URL state · graph model · drawing · legend ·
   side panel · article list · events · start-up. */
"use strict";
(() => {

const IPB = window.IPB;
const netStatus = document.getElementById("netstatus");
if (!IPB) { netStatus.textContent = "The search index (data.js) could not be loaded."; return; }
if (!IPB.REL) { netStatus.textContent = "The cf. index (related.js) is missing or out of date, so there is no network to show."; return; }
const {ARTS, BY_ID, BY_UID, REL, fullHref, where, htmlEsc, goLink, moreText} = IPB;
const $ = id => document.getElementById(id);

// ---------- config
const LIMIT = 6;           // links shown per passage (until "Show all"); most passages have fewer
const DWELL_MS = 350;      // hovering this long shows the tooltip and selects the node or line
const ABOUT_TERMS = 2;     // terms in a node's "about" line
const OPENING_WORDS = 5;   // words of the text used instead, when a passage has no shared terms
const SNIP = 160;          // characters of a passage in lists
const MAX_ZOOM_FIT = 1.4;  // fitting never zooms in further than this
// Colour = issue. Edited issues (volumes with contributions "N-M") get colours from PALETTE in
// volume order; the other articles share SINGLE. Derived from the data, so a newly published
// edited volume gets its colour without code changes.
const PALETTE = ["#4e79a7", "#e15759", "#59a14f", "#f28e2b", "#b07aa1", "#76b7b2", "#9c755f", "#edc948", "#ff9da7"];
const SINGLE = "#8d877a";
const issueOf = id => id.split("-")[0];
const ISSUE_COLOURS = Object.fromEntries([...new Set(ARTS.filter(a => a.id.includes("-")).map(a => issueOf(a.id)))]
  .sort((x, y) => Number(x) - Number(y)).map((v, i) => [v, PALETTE[i] || SINGLE]));
const artOf = uid => ARTS[BY_UID.get(uid).a];
const colourOf = uid => ISSUE_COLOURS[issueOf(artOf(uid).id)] || SINGLE;
const issueName = i => ISSUE_COLOURS[i] ? `Issue ${i}: ${BY_ID.get(i)?.title || ""}` : "Articles not in an edited issue";

// ---------- links between passages, from the cf. index, in both directions (a passage also
// links to the passages that list it), strongest first; and what each passage is about.
const LINKS = new Map();   // uid -> Map(uid -> {score, terms})
const TERMS = new Map();   // uid -> Map(term -> number of its links that share it)
for (const [src, cfs] of Object.entries(REL)) {
  if (!BY_UID.has(src)) continue;
  for (const [dst, score, terms] of cfs) {
    if (!BY_UID.has(dst)) continue;
    for (const [p, q] of [[src, dst], [dst, src]]) {
      if (!LINKS.has(p)) LINKS.set(p, new Map());
      const old = LINKS.get(p).get(q);
      if (!old || old.score < score) LINKS.get(p).set(q, {score, terms});
      if (!TERMS.has(p)) TERMS.set(p, new Map());
      for (const t of terms) TERMS.get(p).set(t, (TERMS.get(p).get(t) || 0) + 1);
    }
  }
}
const linksOf = uid => [...(LINKS.get(uid) || new Map())].sort((a, b) => b[1].score - a[1].score || (a[0] < b[0] ? -1 : 1));
function about(uid) {
  const terms = [...(TERMS.get(uid) || new Map())].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, ABOUT_TERMS).map(t => t[0]);
  if (terms.length) return terms.join(" · ");
  const words = BY_UID.get(uid).text.split(/\s+/);
  return words.slice(0, OPENING_WORDS).join(" ") + (words.length > OPENING_WORDS ? " …" : "");
}
const placeOf = uid => { const u = BY_UID.get(uid); return `${artOf(uid).id} ${u.anchor ? "¶ " + u.anchor : ""}`.trim(); };
const snip = (t, n = SNIP) => t.length > n ? t.slice(0, n).replace(/\s+\S*$/, "") + " …" : t;

// ---------- URL state: #p=18-6.12&exp=18-7.30_12.415&all=18-6.12&sel=18-7.30 (or sel=a~b)
// p: centre passage; exp: expanded passages (their links are added); all: passages showing all
// their links, not only the strongest LIMIT; sel: selected passage, or a line "uid~uid".
let state = {p: null, exp: [], all: new Set(), sel: null};
function readState() {
  const q = new URLSearchParams(location.hash.slice(1));
  const list = k => (q.get(k) || "").split("_").filter(uid => LINKS.has(uid));
  const p = LINKS.has(q.get("p")) ? q.get("p") : null;
  const sel = q.get("sel") || "";
  const ok = sel.includes("~") ? sel.split("~").every(u => LINKS.has(u)) : LINKS.has(sel);
  state = {p, exp: p ? list("exp").filter(u => u !== p) : [], all: new Set(p ? list("all") : []), sel: p ? (ok ? sel : p) : null};
}
function hrefFor(s) {
  const q = new URLSearchParams();
  if (s.p) q.set("p", s.p);
  if (s.exp.length) q.set("exp", s.exp.join("_"));
  if (s.all.size) q.set("all", [...s.all].join("_"));
  if (s.sel && s.sel !== s.p) q.set("sel", s.sel);
  return "#" + q.toString().replace(/%7E/gi, "~");
}
const copy = s => ({...s, exp: [...s.exp], all: new Set(s.all)});
const fresh = p => ({p, exp: [], all: new Set(), sel: p});
const go = s => { location.hash = hrefFor(s); };
const pairId = (a, b) => [a, b].sort().join("~");

// ---------- graph model: the centre passage and its links, plus each expanded passage's links.
// Lines only from a passage to the links it shows, so the network grows as a tree of steps.
function buildModel() {
  const nodes = new Map(), links = new Map(), counts = new Map();
  const addNode = (uid, parent) => {
    if (!nodes.has(uid)) nodes.set(uid, {id: uid, parent, colour: colourOf(uid), center: uid === state.p});
    return nodes.get(uid);
  };
  const grow = from => {
    const all = linksOf(from);
    const shown = state.all.has(from) ? all : all.slice(0, LIMIT);
    for (const [uid, l] of shown) {
      addNode(uid, from);
      const k = pairId(from, uid);
      if (!links.has(k)) links.set(k, {id: k, source: from, target: uid, score: l.score, terms: l.terms});
    }
    counts.set(from, {shown: shown.length, total: all.length});
  };
  addNode(state.p, null);
  grow(state.p);
  for (const uid of state.exp) {
    if (!nodes.has(uid)) continue;           // no longer on the graph
    nodes.get(uid).expanded = true;
    grow(uid);
  }
  return {nodes: [...nodes.values()], links: [...links.values()], counts};
}

// ---------- drawing (D3 force layout; positions are kept across steps)
const svg = d3.select("#graph");
const root = svg.append("g");
const linkLayer = root.append("g"), nodeLayer = root.append("g");
const zoom = d3.zoom().scaleExtent([0.25, 4]).on("zoom", e => root.attr("transform", e.transform));
svg.call(zoom).on("dblclick.zoom", null);
const positions = new Map();
const sim = d3.forceSimulation()
  .force("link", d3.forceLink().id(d => d.id).distance(150).strength(0.3))
  .force("charge", d3.forceManyBody().strength(-1100))
  .force("collide", d3.forceCollide(48))
  .force("x", d3.forceX(0).strength(0.03))
  .force("y", d3.forceY(0).strength(0.03))
  .alphaDecay(0.05)
  .on("tick", ticked)
  .on("end", () => fitView(false));
let linkSel = linkLayer.selectAll("g"), nodeSel = nodeLayer.selectAll("g");
let model = null;
const radius = d => d.center ? 15 : d.expanded ? 11 : 9;

function render() {
  if (!state.p) { showStart(); return; }
  netStatus.textContent = "";
  model = buildModel();
  const {nodes, links} = model;
  for (const d of nodes) {
    if (positions.has(d.id)) Object.assign(d, positions.get(d.id));
    else { const p = (d.parent && positions.get(d.parent)) || {x: 0, y: 0}; Object.assign(d, {x: p.x + (Math.random() - 0.5) * 90, y: p.y + (Math.random() - 0.5) * 90}); }
    if (d.center) { d.fx = 0; d.fy = 0; }
  }
  linkSel = linkLayer.selectAll("g.link").data(links, l => l.id).join(enter => {
    const g = enter.append("g").attr("class", "link");
    g.append("line").attr("class", "hit");   // wide and invisible: easy to hover and click
    g.append("line").attr("class", "vis");
    return g;
  });
  linkSel.classed("sel", l => l.id === state.sel);
  linkSel.select("line.vis").attr("stroke-width", l => 1.5 + 30 * Math.max(0, l.score - 0.86));
  linkSel.on("click", (e, l) => { const s = copy(state); s.sel = l.id; go(s); })
    .on("mouseenter", (e, l) => dwell(e, l.id, tipForLink(l))).on("mousemove", moveTip).on("mouseleave", undwell);

  nodeSel = nodeLayer.selectAll("g.node").data(nodes, d => d.id).join(enter => {
    const g = enter.append("g").attr("class", "node");
    g.append("circle");
    g.append("text").attr("class", "place");
    g.append("text").attr("class", "about");
    return g.call(drag());
  });
  nodeSel.classed("center", d => d.center).classed("expanded", d => d.expanded).classed("sel", d => d.id === state.sel)
    .attr("tabindex", 0).attr("role", "button")
    .attr("aria-label", d => `${placeOf(d.id)}, ${artOf(d.id).title}: ${about(d.id)}`);
  nodeSel.select("circle").attr("r", radius).attr("fill", d => d.colour);
  nodeSel.select("text.place").attr("x", d => radius(d) + 5).attr("dy", "-0.15em").text(d => placeOf(d.id));
  nodeSel.select("text.about").attr("x", d => radius(d) + 5).attr("dy", "1.05em").text(d => about(d.id));
  nodeSel.on("click", onNodeClick)
    .on("keydown", (e, d) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onNodeClick(e, d); } })
    .on("mouseenter", (e, d) => { hover(d, true); dwell(e, d.id, tipForNode(d)); }).on("mousemove", moveTip)
    .on("mouseleave", (e, d) => { hover(d, false); undwell(); })
    .on("focus", (e, d) => selectQuietly(d.id));            // keyboard: Tab to a node shows it in the panel

  sim.nodes(nodes);
  sim.force("link").links(links);
  sim.alpha(positions.size ? 0.5 : 1).restart();
  renderLegend(nodes);
  renderPanel();
  markList();
}
function ticked() {
  linkSel.selectAll("line").attr("x1", l => l.source.x).attr("y1", l => l.source.y).attr("x2", l => l.target.x).attr("y2", l => l.target.y);
  nodeSel.attr("transform", d => `translate(${d.x},${d.y})`);
  for (const d of sim.nodes()) positions.set(d.id, {x: d.x, y: d.y});
}
function drag() {
  return d3.drag()
    .on("start", (e, d) => { if (!e.active) sim.alphaTarget(0.2).restart(); d.fx = d.x; d.fy = d.y; })
    .on("drag", (e, d) => { d.fx = e.x; d.fy = e.y; })
    .on("end", (e, d) => { if (!e.active) sim.alphaTarget(0); if (!d.center) { d.fx = null; d.fy = null; } });
}
function hover(d, on) {
  const g = $("graph");
  if (!on) { g.classList.remove("focus"); nodeSel.classed("near", false); linkSel.classed("near", false); return; }
  const near = new Set([d.id]);
  linkSel.classed("near", l => { const hit = l.source.id === d.id || l.target.id === d.id; if (hit) { near.add(l.source.id); near.add(l.target.id); } return hit; });
  nodeSel.classed("near", n => near.has(n.id));
  g.classList.add("focus");
}
// Tooltip (the page's own: browsers' built-in ones come late and can't be timed). Hovering a
// node or line for DWELL_MS shows it and selects that node or line: the side panel shows it,
// and keeps showing it after the pointer leaves. This selection replaces the URL's sel
// without adding a Back step; clicks still do.
let dwellTimer = null;
const tip = $("tip");
function tipForNode(d) {
  const u = BY_UID.get(d.id);
  return `<b>${htmlEsc(placeOf(d.id))}</b> · ${htmlEsc(artOf(d.id).title)}<div class="tiptext">${htmlEsc(snip(u.text, 300))}</div>` +
    `<div class="tiphint">${d.center ? "The passage you started from." : d.expanded ? "Click to hide the passages it adds." : `Click to add the passages it links to (${linksOf(d.id).length}).`}</div>`;
}
function tipForLink(l) {
  const [a, b] = l.id.split("~");
  return `<b>${htmlEsc(placeOf(a))}</b> and <b>${htmlEsc(placeOf(b))}</b>` +
    `<div class="tiptext">${l.terms.length ? "Shared: " + l.terms.map(htmlEsc).join(", ") : "Similar idea, different words"}</div><div class="tiphint">Click to compare the two passages.</div>`;
}
function dwell(e, id, html) {
  clearTimeout(dwellTimer);
  moveTip(e);
  dwellTimer = setTimeout(() => {
    tip.innerHTML = html;
    tip.hidden = false;
    selectQuietly(id);
  }, DWELL_MS);
}
// Select a node or line without a Back step (hover, keyboard focus): mark it, show it in the panel.
function selectQuietly(id) {
  if (state.sel === id) return;
  state.sel = id;
  history.replaceState(null, "", location.pathname + hrefFor(state));
  nodeSel.classed("sel", d => d.id === id);
  linkSel.classed("sel", l => l.id === id);
  renderPanel();
}
function undwell() { clearTimeout(dwellTimer); tip.hidden = true; }
function moveTip(e) {
  const box = $("graph").getBoundingClientRect(), main = tip.parentElement.getBoundingClientRect();
  const x = e.clientX - main.left + 14, y = e.clientY - main.top + 14;
  tip.style.left = Math.min(x, box.right - main.left - 330) + "px";
  tip.style.top = y + "px";
}
function centreView() {
  svg.call(zoom.transform, d3.zoomIdentity.translate($("graph").clientWidth / 2, $("graph").clientHeight / 2));
}
// After the layout settles: zoom out just enough to show every node and its labels, if needed.
function fitView(always) {
  const ns = sim.nodes();
  if (!ns.length) return;
  const w = $("graph").clientWidth, h = $("graph").clientHeight, pad = 24, labelW = 200;
  const x0 = d3.min(ns, d => d.x - radius(d)), x1 = d3.max(ns, d => d.x + radius(d) + labelW);
  const y0 = d3.min(ns, d => d.y - 18), y1 = d3.max(ns, d => d.y + 22);
  const t = d3.zoomTransform($("graph"));
  if (!always && t.applyX(x0) >= 0 && t.applyX(x1) <= w && t.applyY(y0) >= 0 && t.applyY(y1) <= h) return;
  const k = Math.min(MAX_ZOOM_FIT, (w - 2 * pad) / (x1 - x0), (h - 2 * pad) / (y1 - y0));
  svg.transition().duration(400).call(zoom.transform,
    d3.zoomIdentity.translate(w / 2 - k * (x0 + x1) / 2, h / 2 - k * (y0 + y1) / 2).scale(k));
}
// Click: select the passage and add (or, if added, remove) the passages it links to.
// ⌘/Ctrl-click: read it in the full text instead.
function onNodeClick(e, d) {
  if (e.metaKey || e.ctrlKey) { if (artOf(d.id).full) window.open(fullHref(BY_UID.get(d.id)), "_blank"); return; }
  const s = copy(state);
  s.sel = d.id;
  if (!d.center) { if (s.exp.includes(d.id)) s.exp = s.exp.filter(x => x !== d.id); else s.exp.push(d.id); }
  go(s);
}

// ---------- legend: what nodes, labels, lines and colours mean
function renderLegend(nodes) {
  const issues = [...new Set(nodes.map(n => ISSUE_COLOURS[issueOf(artOf(n.id).id)] ? issueOf(artOf(n.id).id) : "single"))]
    .sort((a, b) => (a === "single") - (b === "single") || Number(a) - Number(b));
  $("legend").innerHTML =
    `<span>Each circle is a passage (a paragraph, note or caption), labelled with its article and place, and below that with what it is about: the specific terms it shares with the passages it links to, or its first words. A line joins two passages in different articles that discuss similar things. Click a passage to add the passages it links to; click a line to compare the two passages.</span>` +
    issues.map(i => `<span><i class="swatch" style="background:${i === "single" ? SINGLE : ISSUE_COLOURS[i]}"></i>${htmlEsc(issueName(i))}</span>`).join("") +
    `<button type="button" id="fit">Fit to window</button>`;
  $("fit").onclick = () => fitView(true);
}

// ---------- side panel: the selected passage, or the two passages of a selected line
const swatch = uid => `<i class="swatch" style="background:${colourOf(uid)}"></i>`;
function passageBlock(uid, full) {
  const u = BY_UID.get(uid), a = artOf(uid);
  return `<div class="ps"><div class="dnum">${swatch(uid)}ISAW Papers ${htmlEsc(a.id)}${a.year ? ` (${htmlEsc(a.year)})` : ""} · ${where(u)}</div>` +
    `<h2>${htmlEsc(a.title)}</h2><div class="dmeta">${htmlEsc(a.authors.join("; "))}${u.section ? " · " + htmlEsc(u.section) : ""}</div>` +
    `<div class="pstext">${full ? htmlEsc(u.text) : moreText(htmlEsc(snip(u.text, 600)), htmlEsc(u.text))}</div>` +
    (a.full ? goLink(htmlEsc(fullHref(u)), "") : "") + `</div>`;
}
function renderPanel() {
  const box = $("detail");
  if (state.sel.includes("~")) {
    const [a, b] = state.sel.split("~");
    const l = LINKS.get(a)?.get(b) || {terms: []};
    box.innerHTML = `<p class="kicker">${l.terms.length ? `These two passages share: <b>${l.terms.map(htmlEsc).join(", ")}</b>` : "These two passages discuss a similar idea in different words."}</p>` +
      passageBlock(a, false) + passageBlock(b, false) +
      `<div class="actions"><a href="index.html#trail=${encodeURIComponent(a)}_${encodeURIComponent(b)}">Open the two as a trail in search</a></div>`;
  } else {
    const uid = state.sel, node = model.nodes.find(n => n.id === uid), c = model.counts.get(uid);
    const acts = [];
    if (node && !node.center) {
      const s = copy(state); s.sel = uid;
      if (node.expanded) s.exp = s.exp.filter(x => x !== uid); else s.exp.push(uid);
      acts.push(`<a href="${htmlEsc(hrefFor(s))}">${node.expanded ? "Hide the passages it adds" : "Add the passages it links to"}</a>`);
    }
    if (c && c.total > c.shown) { const s = copy(state); s.all.add(uid); acts.push(`<a href="${htmlEsc(hrefFor(s))}">Show all ${c.total} linked passages (${c.shown} shown)</a>`); }
    else if (c && state.all.has(uid) && c.total > LIMIT) { const s = copy(state); s.all.delete(uid); acts.push(`<a href="${htmlEsc(hrefFor(s))}">Show only the strongest ${LIMIT}</a>`); }
    if (uid !== state.p) acts.push(`<a href="${htmlEsc(hrefFor(fresh(uid)))}">Start again from this passage</a>`);
    acts.push(`<a href="index.html#trail=${encodeURIComponent(uid)}">Open in search</a>`);
    const linked = linksOf(uid).map(([v, l]) => {
      const s = copy(state); s.sel = pairId(uid, v);
      return `<li>${swatch(v)}<a href="${htmlEsc(hrefFor(s))}"><b>${htmlEsc(placeOf(v))}</b></a> ${htmlEsc(snip(artOf(v).title, 60))}` +
        `<div class="why">${l.terms.length ? "shared: " + l.terms.map(htmlEsc).join(", ") : "similar idea, different words"}</div></li>`;
    }).join("");
    box.innerHTML = passageBlock(uid, true) + `<div class="actions">${acts.join("")}</div>` +
      `<h3>Linked passages (${linksOf(uid).length})</h3><p class="hint">Click one to compare it with this passage.</p><ul class="linked">${linked}</ul>`;
  }
  box.scrollTop = 0;
}

// ---------- article list (left): articles; an article opens to its linked passages
let openArt = null;
function renderList() {
  const q = $("artfilter").value.trim().toLowerCase();
  $("arts").innerHTML = ARTS.filter(a => !q || `${a.id} ${a.title} ${a.authors.join(" ")}`.toLowerCase().includes(q)).map(a => {
    const ps = a.passages.filter(u => LINKS.has(u.uid));
    const label = `<span class="n">${htmlEsc(a.id)}</span><span class="t">${htmlEsc(a.title)}</span><span class="c">${ps.length || ""}</span>`;
    if (!ps.length) return `<span class="none" title="${htmlEsc(a.title)} · no linked passages">${label}</span>`;
    const open = a.id === openArt;
    return `<button type="button" class="artbtn${open ? " open" : ""}" data-art="${htmlEsc(a.id)}" aria-expanded="${open}" title="${htmlEsc(a.title)} · ${ps.length} linked passages">${label}</button>` +
      (open ? `<ul class="ps-list">${ps.map(u => `<li><a href="${htmlEsc(hrefFor(fresh(u.uid)))}" data-uid="${htmlEsc(u.uid)}"><b>${where(u)}</b> ${htmlEsc(snip(u.text, 90))}</a></li>`).join("")}</ul>` : "");
  }).join("");
  markList();
}
function markList() { for (const el of $("arts").querySelectorAll("a[data-uid]")) el.classList.toggle("sel", el.dataset.uid === state.p); }
$("arts").addEventListener("click", e => {
  const b = e.target.closest("button.artbtn");
  if (!b) return;
  openArt = openArt === b.dataset.art ? null : b.dataset.art;
  renderList();
  $("arts").querySelector(`button.artbtn[data-art="${CSS.escape(b.dataset.art)}"]`)?.scrollIntoView({block: "nearest"});
});

// ---------- start page: what this is, and a few good starting passages (links to many articles)
function showStart() {
  sim.stop();
  linkLayer.selectAll("*").remove(); nodeLayer.selectAll("*").remove();
  positions.clear();
  $("detail").innerHTML = "";
  $("legend").innerHTML = "";
  // Passages linking to the most different articles (with at least two shared terms, so
  // their labels say something), the best one from each of five issues.
  const ranked = [...LINKS.keys()]
    .map(uid => [uid, new Set(linksOf(uid).map(([v]) => artOf(v).id)).size, TERMS.get(uid)?.size || 0])
    .filter(x => x[2] >= 2).sort((a, b) => b[1] - a[1] || b[2] - a[2] || (a[0] < b[0] ? -1 : 1));
  const seen = new Set(), starts = [];
  for (const [uid] of ranked) {
    const issue = issueOf(artOf(uid).id);
    if (seen.has(issue)) continue;
    seen.add(issue);
    starts.push(uid);
    if (starts.length === 5) break;
  }
  const items = starts.map(uid => `<li><a href="${htmlEsc(hrefFor(fresh(uid)))}"><b>${htmlEsc(placeOf(uid))}</b> ${htmlEsc(snip(artOf(uid).title, 70))}</a> <span class="hint">about: ${htmlEsc(about(uid))}</span></li>`);
  netStatus.innerHTML = `<div class="start"><p>This network follows the “cf.” links of the search page: each passage of an article is linked to similar passages in other articles.</p>` +
    `<p>Choose an article on the left (the number is how many of its passages have links), then one of its passages. That passage appears at the centre with the passages it links to; click any of them to add the passages it links to in turn.</p>` +
    `<p>Some passages to start from:</p><ul>${items.join("")}</ul></div>`;
  markList();
}

// ---------- events and start-up
let lastP = null;
function update() {
  readState();
  if (state.p !== lastP) { positions.clear(); if (state.p) centreView(); }   // a new start: fresh layout
  lastP = state.p;
  if (state.p && openArt !== artOf(state.p).id) { openArt = artOf(state.p).id; renderList(); }
  render();
}
$("artfilter").addEventListener("input", renderList);
window.addEventListener("hashchange", update);
renderList();
update();

})();
