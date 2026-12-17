#!/usr/bin/env python3
"""Browser smoke test of the interface (Playwright, headless Chromium).

  pip install playwright && python3 -m playwright install chromium
  python3 tests/smoke.py

Serves the repo over http on a free port (as GitHub Pages does) and also opens it
from file://. Covers search, URL state, type-ahead, cf. lists, trails, network.html, entities.html and bibliography.html.
Assertions avoid exact counts where a rebuild of data.js could change them. Runs every
check, then exits 1 if any failed; runs in CI on every push.
"""
import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve():
    handler = functools.partial(QuietHandler, directory=str(ROOT))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}/index.html"


def main():
    base = serve()
    failures = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            failures.append(msg)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1300, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def go(fragment="", url=None):
            page.goto("about:blank")
            page.goto(url or base + fragment)
            page.wait_for_function("document.getElementById('status').textContent !== 'Loading…'")
            page.wait_for_timeout(150)

        def status():
            return page.inner_text("#status")

        def n_passages():
            return int(status().split()[0].replace(",", "")) if status()[:1].isdigit() else 0

        def kinds_shown():
            return [k.inner_text().lower() for k in page.query_selector_all(".u .k")]

        go()
        check("articles" in page.inner_text("#built") and "passages" in page.inner_text("#built"), "header shows counts")
        check(page.is_visible(".intro") and len(page.query_selector_all(".intro a")) >= 3, "empty query shows intro with examples")
        check(len(page.query_selector_all("aside button.a")) > 50, "sidebar lists articles as buttons")

        go("#q=amphora%20stamp")
        check(n_passages() >= 1 and len(page.query_selector_all("mark")) >= 2, "AND search highlights both terms")
        href = page.get_attribute(".u a.go", "href") or ""
        check((href.startswith("https://hdl.handle.net/2333.1/") or href.startswith("https://awdl.dlib.nyu.edu/isaw/isaw-papers/7-"))
              and "#" in href and page.inner_text(".u a.go").strip() == "Go to article" and page.query_selector(".u a.go svg.ext") is not None,
              "passages link to the article at the passage ([Go to article] with the external-link icon), through the handle")

        check("AWDL" not in page.inner_text("body"), "the interface never shows the name AWDL")
        go("#q=triplicity")  # articles with handles of their own
        hrefs = [x.get_attribute("href") for x in page.query_selector_all(".art .meta a")]
        check(hrefs and all(h.startswith("https://hdl.handle.net/2333.1/") for h in hrefs)
              and all(x.inner_text().strip() == "Go to article" for x in page.query_selector_all(".art .meta a")),
              "article headings have one 'Go to article' link, to the handle")
        go("#q=Kansa")
        check(page.get_attribute(".art .meta a", "href") == "https://awdl.dlib.nyu.edu/isaw/isaw-papers/7-10/",
              "an article without its own handle links to its AWDL page")
        go("#q=ratzan")
        check("author" in kinds_shown(), "authors are searchable")
        go("#q=agoranomika")
        check(kinds_shown()[:1] == ["title"], "titles are searchable and come first")
        go("#q=%22linked%20open%20data%22")
        check(n_passages() >= 50, "phrase search")
        go("#q=Ptolemy")
        with_all = n_passages()
        go("#q=Ptolemy%20-Almagest")
        check(0 < n_passages() < with_all, "-exclude narrows results")
        go("#q=θεος")
        check(n_passages() >= 1, "accent-insensitive Greek")

        go("#q=amphora&mode=bogus&art=999&sort=bogus")
        check(page.input_value("#mode") == "start" and page.input_value("#sort") == "hits", "invalid URL state falls back to defaults")
        check("in ISAW Papers 999" not in status() and n_passages() > 0, "unknown article id is ignored")

        go("#q=amphora&sort=doc&kinds=note")
        check(page.input_value("#sort") == "doc" and set(kinds_shown()) == {"note"}, "sort and kinds read from URL")
        go("#q=amphora")
        check(all(b.is_checked() for b in page.query_selector_all("[data-kind]")), "kinds reset when the URL has none")

        go(url=base.replace("index.html", "index.html?q=honey"))
        check(page.url.endswith("#q=honey") and "?" not in page.url, "?q= is folded into the fragment")

        go("#q=coin")
        page.click("aside button.a[data-art='14']")
        page.wait_for_timeout(100)
        page.fill("#q", "solidus")
        page.wait_for_timeout(400)
        check("in ISAW Papers 14" in status() and "art=14" in page.url, "article filter survives typing")

        go("#q=Polybius")
        header_h = page.evaluate("document.querySelector('header.top').offsetHeight")
        stuck = False
        for _ in range(6):   # a heading may be on its way out with its article's last passage: scroll on a little
            page.mouse.wheel(0, 1500 if not _ else 250)
            page.wait_for_timeout(200)
            stuck = page.evaluate(f"[...document.querySelectorAll('.art')].some(h => Math.abs(h.getBoundingClientRect().top - {header_h}) < 2)")
            if stuck:
                break
        check(stuck, "article heading stays in view while its passages scroll")
        go("#q=coin")
        page.click("button.load")
        page.wait_for_timeout(300)
        heads = page.evaluate("[...document.querySelectorAll('.group')].map(g => g.querySelector('.art .num').textContent.split(' ')[2])")
        cards_outside = page.evaluate("document.querySelectorAll('#results > .u').length")
        check(len(heads) == len(set(heads)) and cards_outside == 0,
              "one group per article, also across 'Show more' pages")

        go("#q=Bransbourg")
        unit = page.query_selector(".u:has(button.more)")
        check(unit is not None, "long passages are cut with [more]")
        if unit:
            snippet = unit.inner_text()
            unit.query_selector("button.more").click()
            btn = unit.query_selector("button.more")
            check(btn is not None and btn.inner_text() == "[less]" and unit.query_selector("a.go") is not None
                  and len(unit.inner_text()) > len(snippet), "[more] expands and keeps the 'Go to article' link")
            btn.click()
            check(unit.inner_text() == snippet, "[less] collapses back to the snippet")

        go()
        page.click("#q")
        page.keyboard.type("amphith")
        page.wait_for_timeout(300)
        check(page.is_visible("#sugg") and page.get_attribute("#q", "aria-expanded") == "true", "type-ahead suggestions open")
        page.keyboard.press("Tab")
        page.wait_for_timeout(300)
        check(page.input_value("#q").lower().startswith("amphith") and page.input_value("#q").endswith(" ") and n_passages() > 0,
              "Tab accepts a suggestion and searches")

        # cf. and trails ("Demotic": its first cf. leads on to further cf.s)
        go("#q=Demotic")
        card = page.query_selector(".u:has(button.cfbtn)")
        check(card is not None, "results with similar passages get a cf. button")
        src_art = card.get_attribute("data-uid").rsplit(".", 1)[0]
        card.query_selector("button.cfbtn").click()
        cfs = [li.get_attribute("data-uid") for li in card.query_selector_all(".cflist li")]
        arts = [u.rsplit(".", 1)[0] for u in cfs]
        check(1 <= len(cfs) <= 5 and src_art not in arts and all(arts.count(x) <= 2 for x in arts),
              "cf. lists 1-5 passages from other articles, at most 2 per article")
        check(card.query_selector("button.cfbtn").get_attribute("aria-expanded") == "true", "cf. button reports expanded")
        check(card.query_selector(".cfkey") is not None and card.query_selector(".cflist mark:not(.shared)") is None
              and card.query_selector(".cflist mark.shared") is not None,
              "cf. lists mark shared terms distinctly from search terms, with a key")
        card.query_selector(".cflist a.follow").click()
        page.wait_for_timeout(300)
        check(status().startswith("Trail") and len(page.query_selector_all(".crumbs .crumb")) == 2 and "trail=" in page.url,
              "follow starts a two-step trail in the URL")
        check(len(page.query_selector_all("aside button.a")) <= 3, "sidebar lists only the trail's articles")
        trail_url = page.url
        nxt = page.query_selector("ul.cflist a.follow")
        check(nxt is not None, "a trail offers onward cf.s")
        if nxt:
            nxt.click()
            page.wait_for_timeout(300)
            check(len(page.query_selector_all(".crumbs .crumb")) == 3, "following again extends the trail")
            page.go_back()
            page.wait_for_timeout(300)
            check(page.url == trail_url, "browser Back steps back along the trail")
        page.click(".crumbs a.crumb")
        page.wait_for_timeout(300)
        check(len(page.query_selector_all(".crumbs .crumb")) == 1, "a breadcrumb cuts the trail back to it")
        page.click("#endtrail")
        page.wait_for_timeout(300)
        check("trail=" not in page.url and page.input_value("#q") == "Demotic" and n_passages() > 0,
              "back to search keeps the query")
        go("#q=amphora&trail=999.1")
        check(not status().startswith("Trail") and n_passages() > 0, "an invalid trail is ignored")

        stale = browser.new_page()
        stale.on("pageerror", lambda e: errors.append("stale related.js: " + str(e)))
        stale.route("**/related.js", lambda r: r.fulfill(content_type="text/javascript",
                    body=(ROOT / "related.js").read_text(encoding="utf-8").replace('"data_version":"', '"data_version":"x', 1)))
        stale.goto(base + "#q=triplicity")
        stale.wait_for_timeout(500)
        check(stale.query_selector("button.cfbtn") is None and stale.inner_text("#status")[:1].isdigit(),
              "a related.js from another data version is ignored; search still works")
        stale.close()

        page.set_viewport_size({"width": 390, "height": 800})
        go("#q=honey")
        check(n_passages() > 0, "narrow (phone) layout works")

        fpage = browser.new_page()
        fpage.on("pageerror", lambda e: errors.append("file:// " + str(e)))
        fpage.goto((ROOT / "index.html").as_uri() + "#q=amphora")
        fpage.wait_for_timeout(500)
        check(fpage.inner_text("#status")[:1].isdigit(), "works from file://")

        # network.html
        net = browser.new_page(viewport={"width": 1300, "height": 900})
        net.on("pageerror", lambda e: errors.append("network: " + str(e)))
        nbase = base.replace("index.html", "network.html")

        def ngo(fragment):
            net.goto("about:blank")
            net.goto(nbase + fragment)
            net.wait_for_timeout(600)

        def nclick(selector):
            net.click(selector + " circle", force=True)
            net.wait_for_timeout(500)

        def nodes(kind=""):
            return len(net.query_selector_all("g.node" + kind))

        ngo("")
        check(len(net.query_selector_all("#arts button.artbtn")) > 50 and len(net.query_selector_all("#netstatus .start li a")) >= 3,
              "network: article list and starting passages")
        page.goto("about:blank")
        page.goto(base)
        page.wait_for_timeout(300)
        check(page.query_selector('header a[href="network.html#p=1.3"]') is not None, "search page links to the network, opening at passage 1.3")
        views = []
        for name in ("index.html", "network.html", "entities.html", "bibliography.html"):
            page.goto("about:blank")
            page.goto(base.replace("index.html", name))
            page.wait_for_timeout(200)
            views.append(page.eval_on_selector_all("header nav.views a", "as => as.map(a => [a.getAttribute('href'), a.textContent, a.getAttribute('aria-current')])"))
        hrefs = [[h for h, _, _ in v] for v in views]
        check(all(h == ["index.html", "network.html#p=1.3", "entities.html", "bibliography.html"] for h in hrefs)
              and [[c for _, _, c in v].index("page") for v in views] == [0, 1, 2, 3]
              and all(sum(c == "page" for _, _, c in v) == 1 for v in views),
              "every page has the same view links, the current one marked")
        page.goto("about:blank")
        page.goto(base + "#q=Demotic")
        page.wait_for_timeout(500)
        nl = page.query_selector(".u .cfbar a.netlink")
        check(nl is not None and nl.get_attribute("href").startswith("network.html#p="), "passages with cf. link to the network view")
        net.click('button.artbtn[data-art="18-6"]')
        net.wait_for_timeout(200)
        check(len(net.query_selector_all("#arts .ps-list a")) > 5, "network: an article opens to its linked passages")
        net.click("#arts .ps-list a >> nth=3")
        net.wait_for_timeout(700)
        labels = [n.query_selector("text.about").text_content() for n in net.query_selector_all("g.node")]
        check(net.url.split("#")[1].startswith("p=18-6.") and 2 <= nodes() <= 7 and nodes(".center") == 1
              and all(l.strip() for l in labels) and all(n.query_selector("text.place").text_content().strip() for n in net.query_selector_all("g.node")),
              "network: a passage starts with its links (at most 6), every node labelled with place and topic")
        before = nodes()
        nclick("g.node:not(.center)")
        check("exp=" in net.url and nodes() > before, "network: clicking a passage adds the passages it links to")
        show_all = net.query_selector('#detail a:text-matches("^Show all")')
        if show_all:
            n0 = nodes()
            show_all.click()
            net.wait_for_timeout(500)
            check("all=" in net.url and nodes() > n0, "network: 'Show all' adds the remaining links")
            fewer = net.query_selector('#detail a:text-matches("^Show only the strongest")')
            check(fewer is not None, "network: after 'Show all', the panel offers to show only the strongest again")
            if fewer:
                fewer.click()
                net.wait_for_timeout(500)
                check("all=" not in net.url and nodes() == n0, "network: 'Show only the strongest' undoes 'Show all'")
        target = net.query_selector("g.node:not(.sel)")
        tid = target.get_attribute("aria-label").split(",")[0].split(" ", 1)   # [article id, "¶ anchor"]
        hist = net.evaluate("history.length")
        target.query_selector("circle").hover(force=True)
        net.wait_for_timeout(600)
        has = lambda: all(x in net.inner_text("#detail .dnum") for x in tid)
        shown = net.is_visible("#tip") and has()
        net.mouse.move(5, 5)
        net.wait_for_timeout(200)
        check(shown and not net.is_visible("#tip") and has() and net.evaluate("history.length") == hist,
              "network: hovering shows a tooltip and selects the passage; the panel keeps it after the pointer leaves")
        focus_target = net.query_selector("g.node:not(.sel)")
        fid = focus_target.get_attribute("aria-label").split(",")[0].split(" ", 1)
        hist = net.evaluate("history.length")
        net.evaluate("document.activeElement && document.activeElement.blur()")  # an earlier click may have focused it
        focus_target.focus()
        net.wait_for_timeout(200)
        check(all(x in net.inner_text("#detail .dnum") for x in fid) and net.evaluate("history.length") == hist,
              "network: focusing a passage with the keyboard shows it in the panel")
        net.click("g.link line.hit >> nth=0", force=True)
        net.wait_for_timeout(400)
        fulls = [a.get_attribute("href") for a in net.query_selector_all('#detail a:text-matches("^Go to article")')]
        check("~" in net.url and len(net.query_selector_all("#detail .ps")) == 2 and len(fulls) == 2 and all("#" in h for h in fulls),
              "network: clicking a line compares the two passages, each linked to its full text")
        url = net.url
        net.go_back()
        net.wait_for_timeout(400)
        check(net.url != url and "~" not in net.url, "network: Back undoes the last step")
        ngo("#p=999.1")
        check(nodes() == 0 and net.query_selector("#netstatus .start") is not None, "network: an unknown passage shows the start page")
        fnet = browser.new_page()
        fnet.on("pageerror", lambda e: errors.append("network file:// " + str(e)))
        fnet.goto((ROOT / "network.html").as_uri() + "#p=18-6.4")
        fnet.wait_for_timeout(800)
        check(fnet.query_selector("g.node.center") is not None, "network works from file:// (D3 is vendored)")

        # entities.html (places)
        ent = browser.new_page(viewport={"width": 1300, "height": 900})
        ent.on("pageerror", lambda e: errors.append("places: " + str(e)))
        ebase = base.replace("index.html", "entities.html")
        ent.goto(ebase)
        ent.wait_for_timeout(800)
        check(len(ent.query_selector_all("#ents a.ent")) > 100 and len(ent.query_selector_all("#map circle.dot")) > 100,
              "places: list and map of places")
        check("Identified automatically" in ent.inner_text("#auto") and "%" in ent.inner_text("#quality")
              and len(ent.query_selector_all("#tabs a")) == 4,
              "entities: tabs for places, people, events and the network; the page says they were found automatically, and how well")
        ent.fill("#entfilter", "kenchr")
        ent.wait_for_timeout(200)
        check([x.inner_text().split("\n")[0] for x in ent.query_selector_all("#ents a.ent")][:1] == ["Kenchreai"], "places: filter")
        ent.goto("about:blank")
        ent.goto(ebase + "#p=570182")
        ent.wait_for_timeout(800)
        fulls = [a.get_attribute("href") for a in ent.query_selector_all("#entview a.go")]
        check(ent.inner_text("#entview h2") == "Corinth" and ent.query_selector("#entview .pm mark") is not None
              and fulls and all(h.startswith(("https://hdl.handle.net/2333.1/", "https://awdl.dlib.nyu.edu/isaw/isaw-papers/7-")) for h in fulls) and any("#" in h for h in fulls)
              and "pleiades.stoa.org/places/570182" in (ent.get_attribute("#entview .pauth a", "href") or "")
              and ent.query_selector("#map circle.dot.sel") is not None,
              "places: a place shows its passages (mention marked, full text at the passage), its Pleiades link, and its dot")
        cut = ent.query_selector("#entview .pm .x:has(button.more)")
        if cut:
            before = cut.inner_text(); cut.query_selector("button.more").click()
            opened = cut.inner_text(); b = cut.query_selector("button.more")
            ok = b.inner_text() == "[less]" and len(opened) > len(before) and cut.query_selector("a.go") is not None
            b.click()
            ok = ok and cut.inner_text() == before
        check(cut is not None and ok, "places: a cut passage has [more]/[less], keeping 'Go to article'")
        ent.goto("about:blank")
        ent.goto(ebase + "#k=people")
        ent.wait_for_timeout(600)
        check(len(ent.query_selector_all("#ents a.ent")) > 50 and not ent.is_visible("#map") and "People" in ent.inner_text("#quality"),
              "people: list without the map, with its own figures")
        ent.goto("about:blank")
        ent.goto(ebase + "#k=people&p=Q1405")
        ent.wait_for_timeout(600)
        check(ent.inner_text("#entview h2") == "Augustus" and "wikidata.org/wiki/Q1405" in (ent.get_attribute("#entview .pauth a", "href") or "")
              and ent.query_selector("#entview .pm mark") is not None, "people: a person (Augustus) with Wikidata link and passages")
        ent.goto("about:blank")
        ent.goto(ebase + "#k=events")
        ent.wait_for_timeout(600)
        first = ent.query_selector("#ents a.ent")
        first.click()
        ent.wait_for_timeout(500)
        check("k=events" in ent.url and ent.query_selector("#entview .pm") is not None, "events: choosing one shows its passages")
        check(ent.eval_on_selector("#entsort", "s => s.value") == "date", "events: sorted by date by default")
        firsts = ent.eval_on_selector_all("#ents a.ent .d", "ds => ds.slice(0, 40).map(d => d.textContent)")
        yrs = [-int(t.split()[0]) if t.endswith("BCE") else int(t.split()[0]) for t in firsts]
        check(len(yrs) > 20 and yrs == sorted(yrs), "events: sorted by date, oldest first")
        ent.click("#tabs a[href='#k=places']")
        ent.wait_for_timeout(400)
        check(ent.query_selector("#entsort option[value='date']") is None and ent.eval_on_selector("#entsort", "s => s.value") == "arts",
              "places: no date sort")
        ent.goto("about:blank")
        ent.goto(ebase + "#p=570182")
        ent.wait_for_timeout(800)
        rel = ent.query_selector("#entview .pwith a")
        if rel:
            rel.click()
            ent.wait_for_timeout(500)
            check("&p=" in ent.url and ent.inner_text("#entview h2") != "Corinth", "entities: 'Often named with' opens another entity")
        ent.query_selector("#map circle.dot:not(.sel)").dispatch_event("click")
        ent.wait_for_timeout(500)
        check(ent.query_selector("#entview h2") is not None, "places: clicking a dot opens its place")
        ent.click("#mapfit")
        ent.wait_for_timeout(900)
        out = ent.evaluate("""() => { const b = document.getElementById('map').getBoundingClientRect();
            return [...document.querySelectorAll('#map circle.dot')].filter(c => { const r = c.getBoundingClientRect();
              return r.right < b.left - 1 || r.left > b.right + 1 || r.bottom < b.top - 1 || r.top > b.bottom + 1; }).length; }""")
        check(out == 0, "places: 'Whole map' shows every place, China and the Americas too")
        ent.goto(ebase + "#k=people"); ent.wait_for_timeout(300)
        ent.select_option("#entsort", "date"); ent.wait_for_timeout(200)
        yrs = ent.eval_on_selector_all("#ents a.ent .d", "ds => ds.map(d => d.textContent)")
        def num(t):
            v = int(t.replace("d. ", "").split()[0]); return -v if "BCE" in t else v
        check(len(yrs) > 150 and all(num(a) <= num(b) for a, b in zip(yrs, yrs[1:])),
              f"people: Date sort lists the {len(yrs)} dated people in order, undated after")
        ent.goto(ebase + "#k=places"); ent.wait_for_timeout(300)
        tiles = {}
        for k in ("hillshade", "satellite", "outline"):
            ent.click(f'#mapbase button[data-base="{k}"]'); ent.wait_for_timeout(100)
            tiles[k] = (ent.evaluate("document.querySelectorAll('#map g.tiles image').length"),
                        ent.evaluate("!document.querySelector('#mapcredit').hidden"),
                        ent.get_attribute(f'#mapbase button[data-base="{k}"]', "aria-pressed"))
        check(tiles["hillshade"][0] > 0 and tiles["satellite"][0] > 0 and tiles["outline"][0] == 0
              and tiles["hillshade"][1] and tiles["satellite"][1] and not tiles["outline"][1]
              and all(v[2] == "true" for v in tiles.values()),
              f"places: map background switches between outline, hillshade and satellite, with the credit ({tiles})")
        page.goto("about:blank")
        page.goto(base + "#q=Actium")
        page.wait_for_timeout(500)
        hrefs = [a.get_attribute("href") for a in page.query_selector_all(".u .plc a")]
        check(any(h.startswith("entities.html#k=places&p=") for h in hrefs) and any(h.startswith("entities.html#k=events&p=") for h in hrefs)
              and page.query_selector('header a[href="entities.html"]'),
              "search: passages list their places, people and events, linked to the entities page")
        fent = browser.new_page()
        fent.on("pageerror", lambda e: errors.append("places file:// " + str(e)))
        fent.goto((ROOT / "entities.html").as_uri() + "#p=570182")
        fent.wait_for_timeout(800)
        check(fent.inner_text("#entview h2") == "Corinth", "places page works from file://")

        # entities.html, Network tab
        ebase = base.replace("index.html", "entities.html")
        page.goto("about:blank")
        page.goto(ebase + "#k=places")
        page.wait_for_timeout(500)
        page.click("#tabs a[href='#k=network']")
        page.wait_for_timeout(60)                  # before the layout settles
        box = page.query_selector("#net").bounding_box()
        c = page.query_selector("#net .nn.center circle").bounding_box()
        check(abs(c["x"] + c["width"] / 2 - (box["x"] + box["width"] / 2)) < box["width"] / 6
              and abs(c["y"] + c["height"] / 2 - (box["y"] + box["height"] / 2)) < box["height"] / 6,
              "network tab: the starting entity is in the middle of the canvas from the start")
        page.wait_for_timeout(1500)
        page.evaluate("window.scrollTo(0, 0)")
        page.click("#ents a.ent:not(.sel) >> nth=3")
        page.wait_for_timeout(60)
        box = page.query_selector("#net").bounding_box()
        c = page.query_selector("#net .nn.center circle").bounding_box()
        check(abs(c["x"] + c["width"] / 2 - (box["x"] + box["width"] / 2)) < box["width"] / 6
              and abs(c["y"] + c["height"] / 2 - (box["y"] + box["height"] / 2)) < box["height"] / 6,
              "network tab: choosing another starting entity puts it in the middle at once")
        page.goto("about:blank")
        page.goto(ebase + "#k=network")
        page.wait_for_timeout(1500)
        n0 = len(page.query_selector_all("#net .nn"))
        check(page.inner_text("#entview h2") == "Ptolemy" and n0 >= 6 and page.query_selector("#net .nn.center.k-people") is not None
              and "Network" in page.inner_text("#tabs"), "network tab: opens on Ptolemy with what he is named with")
        page.evaluate("""() => [...document.querySelectorAll('#net .nl')].find(g => /^(Ptolemy and Hipparchus|Hipparchus and Ptolemy):/
                         .test(g.querySelector('title').textContent)).dispatchEvent(new MouseEvent('click', {bubbles: true}))""")
        page.wait_for_timeout(500)
        cards = page.query_selector_all("#entview .pm")
        check("~" in page.evaluate("location.hash") and " and " in page.inner_text("#entview h2") and len(cards) >= 10
              and all(len(c.query_selector_all("mark")) >= 2 for c in cards[:5]) and cards[0].query_selector("a.go") is not None,
              "network tab: a line shows the passages naming both, both marked, linked to the full text")
        page.evaluate("""() => [...document.querySelectorAll('#net .nn')].find(g => !g.classList.contains('center'))
                         .dispatchEvent(new MouseEvent('click', {bubbles: true}))""")
        page.wait_for_timeout(1200)
        check("exp=" in page.evaluate("location.hash") and len(page.query_selector_all("#net .nn.expanded")) == 1
              and len(page.query_selector_all("#net .nn")) >= n0,
              "network tab: clicking an entity adds what it is named with, and the URL keeps it")
        page.uncheck('#netctl input[data-k="places"]')
        page.wait_for_timeout(800)
        check("hide=places" in page.evaluate("location.hash") and not page.query_selector_all("#net .nn.k-places:not(.center)")
              and not page.query_selector_all("#ents a.ent.k-places"), "network tab: a kind can be hidden")
        page.goto("about:blank")
        page.goto(ebase + "#k=network&n=places%3A981503")
        page.wait_for_timeout(1200)
        n1 = len(page.query_selector_all("#net .nn"))
        page.select_option("#netmin", "3")
        page.wait_for_timeout(1000)
        check(page.inner_text("#entview h2") == "Egypt" and "min=3" in page.evaluate("location.hash")
              and 1 < len(page.query_selector_all("#net .nn")) <= n1, "network tab: starts anywhere (#n=), and filters by passages shared")
        fnet = browser.new_page()
        fnet.on("pageerror", lambda e: errors.append("network file:// " + str(e)))
        fnet.goto((ROOT / "entities.html").as_uri() + "#k=network")
        fnet.wait_for_timeout(1500)
        check(len(fnet.query_selector_all("#net .nn")) >= 6, "network tab works from file://")

        # bibliography.html
        bbase = base.replace("index.html", "bibliography.html")
        page.goto("about:blank")
        page.goto(bbase)
        page.wait_for_timeout(600)
        check(len(page.query_selector_all("#ents a.ent")) == 1500 and page.query_selector("#ents #more") is not None
              and "works cited" in page.inner_text("#entview"), "bibliography: works listed, most cited first, the rest behind 'Show all'")
        check("hand check" in page.inner_text("#quality"), "bibliography: the automatic split and grouping are labelled, with measured quality")
        page.fill("#entfilter", "Almagest Toomer")
        page.wait_for_timeout(200)
        page.click("#ents a.ent >> nth=0")
        page.wait_for_timeout(300)
        check("Almagest" in page.inner_text("#entview h2") and len(page.query_selector_all("#entview .pa")) >= 3
              and page.query_selector("#entview .pm a.go") is not None,
              "bibliography: a work shows each citing article, with the entry as written, linked to the full text")
        page.goto("about:blank")
        page.goto(bbase)
        page.wait_for_timeout(500)
        page.fill("#entfilter", "Decoding the ancient Greek astronomical calculator")
        page.wait_for_timeout(200)
        page.click("#ents a.ent >> nth=0")
        page.wait_for_timeout(300)
        live = [a.get_attribute("href") for a in page.query_selector_all("#entview .pm .x a:not(.go)")]
        labels = [a.inner_text() for a in page.query_selector_all("#entview .pauth a")]
        check(any(h.startswith("http://www.nature.com/") and not h.endswith(".") for h in live) and len(set(labels)) == len(labels),
              "bibliography: web addresses in an entry are live links; links to the same site are told apart")
        n_all = len(page.query_selector_all("#ents a.ent"))
        page.fill("#entfilter", "")
        page.select_option("#kindsel", "e")
        page.wait_for_timeout(200)
        n_e = len(page.query_selector_all("#ents a.ent"))
        check(0 < n_e < 1500, "bibliography: the list can be limited to editions and translations of ancient texts")
        page.goto("about:blank")
        page.goto(bbase + "#t=people")
        page.wait_for_timeout(400)
        page.fill("#entfilter", "Bagnall")
        page.wait_for_timeout(200)
        page.click("#ents a.ent >> nth=0")
        page.wait_for_timeout(300)
        check(page.inner_text("#entview h2").startswith("Bagnall") and len(page.query_selector_all("#entview .pm.bw a")) >= 5
              and all(a.get_attribute("href").startswith("#t=works&w=") for a in page.query_selector_all("#entview .pm.bw .x a")),
              "bibliography: an author lists their cited works, linked to each work")
        page.goto("about:blank")
        page.goto(base + "#q=Hephaestionis")
        page.wait_for_timeout(500)
        bl = [a.get_attribute("href") for a in page.query_selector_all('.u .plc a[href^="bibliography.html#t=works&w="]')]
        check(len(bl) >= 1, "search: a bibliography entry links to its work on the bibliography page")
        fbib = browser.new_page()
        fbib.on("pageerror", lambda e: errors.append("bibliography file:// " + str(e)))
        fbib.goto((ROOT / "bibliography.html").as_uri() + "#t=people")
        fbib.wait_for_timeout(800)
        check(len(fbib.query_selector_all("#ents a.ent")) > 100, "bibliography page works from file://")

        check(not errors, "no page errors" + (": " + "; ".join(errors) if errors else ""))
        browser.close()

    print(f"\n{'FAILED: ' + str(len(failures)) if failures else 'all passed'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
