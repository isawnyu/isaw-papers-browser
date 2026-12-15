/* ISAW Papers Browser: data shared by the search page (app.js) and the network page
   (network.js) and the places page (entities-page.js). Reads window.ISAW_DATA (data.js), and
   window.ISAW_RELATED (related.js) and window.ISAW_ENTITIES (entities.js) where loaded, and
   exposes window.IPB, or null if data.js did not load. Plain script, loaded after the
   two data files and before the page's own script. See CLAUDE.md for the data formats. */
"use strict";
window.IPB = (() => {
  const D = window.ISAW_DATA;
  if (!D || !Array.isArray(D.articles)) return null;

  const AWDL = "https://awdl.dlib.nyu.edu/isaw/isaw-papers/";
  const htmlEsc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

  // Articles, and their passages with uids "articleId.position" (as in build_related.py),
  // in document order. a.full is where "Read full text" goes: the handle (persistent; it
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

  const fullHref = u => ARTS[u.a].full + (u.anchor ? "#" + encodeURIComponent(u.anchor) : ""); // the article at this passage
  const where = u => u.anchor ? "¶ " + htmlEsc(u.anchor) : "article";                          // HTML

  return {D, ARTS, BY_ID, BY_UID, REL, ENT, cfOf, entitiesOf, fullHref, where, htmlEsc};
})();
