/* ISAW Papers Browser: data shared by the search page (app.js) and the network page
   (network.js) and the places page (entities-page.js). Reads window.ISAW_DATA (data.js), and
   window.ISAW_RELATED (related.js), window.ISAW_ENTITIES (entities.js) and window.ISAW_BIBLIOGRAPHY
   (bibliography.js) where loaded, and
   exposes window.IPB, or null if data.js did not load. Plain script, loaded after the
   two data files and before the page's own script. See CLAUDE.md for the data formats. */
"use strict";
window.IPB = (() => {
  const D = window.ISAW_DATA;
  if (!D || !Array.isArray(D.articles)) return null;

  const AWDL = "https://awdl.dlib.nyu.edu/isaw/isaw-papers/";
  const htmlEsc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

  // Articles, and their passages with uids "articleId.position" (as in build_related.py),
  // in document order. a.full is where "Go to article" goes: the handle (persistent; it
  // redirects to AWDL and keeps a #fragment), else the AWDL page (issue 7 contributions
  // have no handles yet).
  const ARTS = D.articles;
  const BY_ID = new Map();    // article id -> article
  const BY_UID = new Map();   // passage uid -> passage {a: article index, kind, anchor, section, text, uid, pos}
  ARTS.forEach((a, ai) => {
    a.idx = ai;
    a.awdl = AWDL + a.id + "/";
    a.full = a.handle || (a.published ? a.awdl : null);
    a.passages = a.units.map(([kind, anchor, section, text], i) => {
      const u = {a: ai, kind, anchor, section, text, uid: `${a.id}.${i}`, pos: i};
      BY_UID.set(u.uid, u);
      return u;
    });
    BY_ID.set(a.id, a);
  });

  // cf. index: uid -> [[uid, score, [shared terms]], ...], best first. Used only if it was
  // built from this exact data.js.
  const R = window.ISAW_RELATED;
  const REL = R && R.data_version === D.version && R.related ? R.related : null;
  if (R && !REL) console.warn("related.js does not match data.js (rebuild with build_related.py); cf. links are off");
  const cfOf = u => (REL && u.uid && REL[u.uid]) || [];

  // Entities recognised in a passage (entities.js, optional), only if built from this data.js:
  // entitiesOf(uid, kind) -> [{id, label, …}] for kind "places", "people" or "events".
  const EN = window.ISAW_ENTITIES;
  const ENT = EN && EN.data_version === D.version && EN.mentions && EN.places ? EN : null;
  const entitiesOf = (uid, kind) => {
    const ms = ENT && ENT.mentions[kind] && ENT.mentions[kind][uid];
    if (!ms) return [];
    const seen = new Set();
    return ms.map(m => ENT[kind][m[0]]).filter(x => x && !seen.has(x.id) && seen.add(x.id));
  };

  // The work a bibliography passage belongs to (bibliography.js, optional), only if built from this data.js:
  // workOf(uid) -> {id, title, n: number of articles citing it} or null.
  const BI = window.ISAW_BIBLIOGRAPHY;
  const BIB = BI && BI.data_version === D.version && Array.isArray(BI.works) ? BI : null;
  const WORK_OF = new Map();
  if (BIB) for (const w of BIB.works) for (const e of w.entries) for (const uid of e.uids)
    WORK_OF.set(uid, {id: w.id, title: w.entries[0].fields.title, n: w.articles.length});
  const workOf = uid => WORK_OF.get(uid) || null;

  const fullHref = u => ARTS[u.a].full + (u.anchor ? "#" + encodeURIComponent(u.anchor) : ""); // the article at this passage
  const where = u => u.anchor ? "¶ " + htmlEsc(u.anchor) : "article";                          // HTML

  // The link from a passage or article to the published article (href already escaped), the same on every page:
  // "Go to article" with an external-link icon; it opens in a new tab.
  const EXT_ICON = `<svg class="ext" viewBox="0 0 12 12" width="11" height="11" aria-hidden="true"><path d="M5 2.5H2.5v7h7V7M7 1.5h3.5V5M10.5 1.5 5.5 6.5" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  const goLink = (href, cls = "go") =>
    `<a class="${cls}" href="${href}" target="_blank" rel="noopener" title="Open the published article at this point (new tab)">Go to article${EXT_ICON}</a>`;

  // A cut passage with "[more]"/"[less]" to show the whole of it (both as html); the uncut passage as is.
  // Must sit directly inside its container. Pages that rebuild the text themselves (app.js) use their own button.more.
  const moreText = (cut, whole) => cut === whole ? whole :
    `<span class="xs">${cut}</span><span class="xf" hidden>${whole}</span><button type="button" class="more" data-swap aria-expanded="false">[more]</button>`;
  document.addEventListener("click", e => {
    const b = e.target.closest("button.more[data-swap]");
    if (!b) return;
    const open = b.getAttribute("aria-expanded") !== "true", box = b.parentElement;
    box.querySelector(":scope > .xs").hidden = open;
    box.querySelector(":scope > .xf").hidden = !open;
    b.setAttribute("aria-expanded", String(open));
    b.textContent = open ? "[less]" : "[more]";
  });

  return {D, ARTS, BY_ID, BY_UID, REL, ENT, BIB, cfOf, entitiesOf, workOf, fullHref, where, htmlEsc, goLink, moreText};
})();
