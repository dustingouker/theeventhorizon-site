#!/usr/bin/env python3
"""Build static, crawlable pages from legislation/data.json.

- legislation/<state>/index.html: one page per jurisdiction with prediction market bills
- legislation/index.html: refreshes the "Browse by jurisdiction" block and JSON-LD between markers
- sitemap.xml: every page, with lastmod

Runs after the daily LegiScan update (see .github/workflows/legiscan.yml). Safe to run by hand.
"""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEG = ROOT / "legislation"
BASE = "https://data.theeventhorizon.news"
NEWS = "https://www.theeventhorizon.news"
TOPIC = "pm"

NAMES = {
    "US": "US Congress", "AK": "Alaska", "AL": "Alabama", "AR": "Arkansas", "AZ": "Arizona", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DC": "Washington, D.C.", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "IA": "Iowa", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "KS": "Kansas", "KY": "Kentucky",
    "LA": "Louisiana", "MA": "Massachusetts", "MD": "Maryland", "ME": "Maine", "MI": "Michigan", "MN": "Minnesota",
    "MO": "Missouri", "MS": "Mississippi", "MT": "Montana", "NC": "North Carolina", "ND": "North Dakota",
    "NE": "Nebraska", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NV": "Nevada", "NY": "New York",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "PR": "Puerto Rico", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VA": "Virginia",
    "VT": "Vermont", "WA": "Washington", "WI": "Wisconsin", "WV": "West Virginia", "WY": "Wyoming",
}
STAGES = ["Prefiled", "Introduced", "In committee", "Passed one chamber", "Passed both chambers", "Law"]
OUT = {"enacted": "Enacted", "active": "Active", "pre": "Prefiled for 2027", "died": "Died", "dropped": "Dropped"}
ES = {"in_effect": "in effect", "later": "takes effect later", "blocked": "blocked in court"}
IM = {"market": "Market-shaping", "targeted": "Targeted", "incidental": "Incidental", "unrated": "Not yet rated"}
RANK = {"enacted": 4, "active": 3, "pre": 2, "died": 0, "dropped": 0}
MO = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]

SEP = '<i aria-hidden="true">·</i>'
e = lambda s: html.escape(str(s or ""), quote=True)


def slug(j):
    return "us-congress" if j == "US" else re.sub(r"[^a-z]+", "-", NAMES.get(j, j).lower()).strip("-")


def nice_date(d):
    if not d or len(d) < 10:
        return ""
    y, m, dd = d[:10].split("-")
    return f"{MO[int(m) - 1]} {int(dd)}, {y}"


def status(b):
    o = b.get("o", "")
    s = OUT.get(o, o.title())
    if o == "enacted" and b.get("es") in ES:
        s += f" ({ES[b['es']]})"
    elif o == "active" and isinstance(b.get("st"), int) and 0 <= b["st"] < len(STAGES):
        s += f" · {STAGES[b['st']]}"
    return s


def bill_html(b):
    links = []
    for k, label in (("sl", "Bill page"), ("ls", "LegiScan"), ("u", "Source")):
        if b.get(k):
            links.append(f'<a href="{e(b[k])}" rel="noopener">{label}</a>')
    meta = [f'<span class="st st-{e(b.get("o"))}">{e(status(b))}</span>']
    if b.get("im") in IM:
        meta.append(f"<span>{IM[b['im']]} impact</span>")
    if b.get("ty"):
        meta.append(f"<span>{e(', '.join(b['ty']))}</span>")
    rows = []
    if b.get("sp"):
        rows.append(f"<dt>Sponsor</dt><dd>{e(b['sp'])}</dd>")
    if b.get("la"):
        rows.append(f"<dt>Last action</dt><dd>{e(b['la'])}{' (' + nice_date(b.get('ld')) + ')' if b.get('ld') else ''}</dd>")
    if b.get("c"):
        rows.append(f"<dt>Committee</dt><dd>{e(b['c'])}</dd>")
    if b.get("e"):
        rows.append(f"<dt>Effective</dt><dd>{e(nice_date(b['e']) or b['e'])}</dd>")
    nt = b.get("nt") or ""
    note = f'<p class="nt"><b>Why it matters:</b> {e(nt)}</p>' if nt and not nt.startswith("Found by the daily") else ""
    return f"""<article class="bill">
 <h2><span class="num">{e(b.get('n'))}</span> {e(b.get('t'))}</h2>
 <p class="meta">{SEP.join(meta)}</p>
 <p>{e(b.get('s'))}</p>
 {note}
 <dl>{''.join(rows)}</dl>
 <p class="links">{SEP.join(links)}</p>
</article>"""


CSS = """:root{color-scheme:light dark;--bg:light-dark(#fbfbf2,#0b1419);--ink:light-dark(#13242e,#e9efe9);--mut:light-dark(#4d5f68,#9fb2b8);--line:light-dark(#d8dccd,#26404b);--card:light-dark(#fff,#132630);--acc:light-dark(#2f5bff,#7d96ff);--grn:light-dark(#1d8f4e,#2fb36a);--blu:light-dark(#1f5fbf,#4a8cf0);--yel:light-dark(#a37b00,#e3b521);--red:light-dark(#c8352a,#e5574b)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.6 Overpass,system-ui,sans-serif}
a{color:var(--acc)}.in{max-width:900px;margin:0 auto;padding-inline:max(5vw,16px)}
header{border-bottom:1px solid var(--line)}header .in{display:flex;justify-content:space-between;align-items:center;gap:12px;padding-block:12px;max-width:1200px}
.brand{display:flex;align-items:center;gap:10px;color:var(--ink);text-decoration:none;font:700 18px Montserrat,sans-serif}.brand span{color:#808080}
h1,h2{text-wrap:balance}
.brand,header .sub{white-space:nowrap}
header{position:sticky;top:0;z-index:5;background:var(--bg)}header .in{flex-wrap:wrap}header .tn{display:flex;gap:20px;margin:0 auto 0 24px}header .tn a{font-size:15px;font-weight:600;color:var(--mut);padding:6px 0;border-bottom:2px solid transparent;text-decoration:none}header .tn a[aria-current]{color:var(--ink);border-bottom-color:#2f5bff}@media(max-width:820px){header .tn{order:3;width:100%;margin:0;gap:14px;overflow-x:auto}header .tn a{font-size:13.5px;white-space:nowrap}}
@media(max-width:480px){.brand{font-size:16px}.fr{display:none}}
.sub{background:#2f5bff;color:#fff;border-radius:999px;padding:8px 16px;font-weight:600;text-decoration:none}
nav.crumbs{font-size:14px;color:var(--mut);margin:24px 0 8px}nav.crumbs a{color:var(--mut)}
h1{font:800 clamp(30px,4.5vw,44px)/1.1 Overpass,sans-serif;margin:0 0 12px}
.lede{color:var(--mut);font-size:19px;margin:0 0 28px}
.bill{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:16px}
.bill h2{font-size:21px;line-height:1.3;margin:0 0 6px}.num{color:var(--acc)}
.meta{font-size:14px;color:var(--mut);margin:0 0 10px}.meta,.links{display:flex;flex-wrap:wrap;gap:0 8px}.meta i,.links i{font-style:normal;color:var(--mut)}
.st{font-weight:700}.st-active{color:var(--grn)}.st-enacted{color:var(--blu)}.st-pre{color:var(--yel)}.st-died,.st-dropped{color:var(--red)}
.bill p{margin:0 0 10px}.nt{border-left:3px solid var(--acc);padding-left:12px}
dl{display:grid;grid-template-columns:auto 1fr;gap:2px 14px;font-size:15px;margin:0 0 10px}dt{color:var(--mut)}dd{margin:0}
.links{font-size:15px}
.cta{border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin:32px 0}
.cta h2{margin:0 0 6px;font-size:22px}
.states{display:flex;flex-wrap:wrap;gap:8px 16px;font-size:15px;padding:0;list-style:none}
footer{border-top:1px solid var(--line);margin-top:40px;padding-block:24px;font-size:14px;color:var(--mut)}
h3{font-size:18px;margin:32px 0 10px}"""


def page(j, bills, watch, all_js, updated):
    name = NAMES.get(j, j)
    where = "Congress" if j == "US" else name
    n = len(bills)
    counts = {}
    for b in bills:
        counts[b["o"]] = counts.get(b["o"], 0) + 1
    parts = []
    for k in ("enacted", "active", "pre", "died"):
        if counts.get(k):
            parts.append(f"{counts[k]} {OUT[k].lower() if k != 'pre' else 'prefiled for 2027'}")
    title = f"{'Federal' if j == 'US' else name} prediction market bills and laws (2026)"
    desc = (f"{n} {'bill' if n == 1 else 'bills'} in {where} on prediction markets and event contracts"
            f"{' (' + ', '.join(parts) + ')' if parts else ''}: status, sponsors and latest actions, updated daily by The Event Horizon.")
    url = f"{BASE}/legislation/{slug(j)}/"
    bills = sorted(bills, key=lambda b: (RANK.get(b.get("o"), 0), b.get("ld") or ""), reverse=True)
    w = ""
    if watch:
        w = "<h3>Expected in 2027</h3>" + "".join(
            f'<article class="bill"><h2>{e(x.get("h"))}</h2><p class="meta">{e(x.get("w"))}</p><p>{e(x.get("p"))}</p>'
            + (f'<p class="links"><a href="{e(x["u"])}" rel="noopener">Source</a></p>' if x.get("u") else "") + "</article>"
            for x in watch)
    others = "".join(f'<li><a href="../{slug(k)}/">{e(NAMES.get(k, k))}</a></li>' for k in all_js if k != j)
    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "The Event Horizon Data", "item": BASE + "/"},
                {"@type": "ListItem", "position": 2, "name": "Prediction markets legislation tracker", "item": BASE + "/legislation/"},
                {"@type": "ListItem", "position": 3, "name": name, "item": url}]},
            {"@type": "ItemList", "name": title, "numberOfItems": n, "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "name": f"{b.get('n')}: {b.get('t')}"} for i, b in enumerate(bills)]},
        ],
    }
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<script async src="https://www.googletagmanager.com/gtag/js?id=G-WF7BWG3P34"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','G-WF7BWG3P34',{{content_group:'tracker-state'}});</script>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)} | The Event Horizon</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="The Event Horizon">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}/legislation/og.png">
<meta name="twitter:image" content="{BASE}/legislation/og.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/favicon-192.png" sizes="192x192">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@700&family=Overpass:wght@400;600;800&display=swap" rel="stylesheet">
<style>{CSS}</style>
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
</head>
<body>
<header><div class="in"><a class="brand" href="../../"><img src="../../mark.png" alt="" width="32" height="32" style="background:#000;border-radius:6px;padding:3px"><b style="font:inherit"><span>The</span> Event Horizon</b></a><nav class="tn" aria-label="Site"><a href="../" aria-current="page">Legislation</a><a href="../../legality/">Legality map</a><a href="../../litigation/">Litigation</a><a href="{NEWS}/">Newsletter</a></nav><a class="sub" href="{NEWS}/subscribe">Subscribe<span class="fr"> free</span></a></div></header>
<main class="in">
<nav class="crumbs" aria-label="Breadcrumb"><a href="../../">Data</a> › <a href="../">Legislation tracker</a> › {e(name)}</nav>
<h1>{e(title)}</h1>
<p class="lede">{e(desc)} Last updated {nice_date(updated)}. <a href="../">See every state on the map →</a></p>
{''.join(bill_html(b) for b in bills)}
{w}
<section class="cta"><h2>Follow prediction market regulation</h2><p>The Event Horizon covers every bill, lawsuit and regulatory fight over prediction markets, almost every weekday.</p><p><a class="sub" href="{NEWS}/subscribe">Subscribe free</a> &nbsp; <a href="{NEWS}/">Read the newsletter</a></p></section>
<h3>Other jurisdictions</h3>
<ul class="states">{others}</ul>
</main>
<footer><div class="in">© 2026 The Event Horizon · <a href="../">Legislation tracker (beta)</a> · <a href="../../">Data home</a> · Bill data: <a href="https://legiscan.com/">LegiScan</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>)</div></footer>
</body>
</html>
"""


def replace_between(text, start, end, new):
    pat = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if not pat.search(text):
        raise SystemExit(f"marker {start} missing")
    return pat.sub(lambda m: start + new + end, text)


def main():
    d = json.loads((LEG / "data.json").read_text())
    updated = d.get("updated", "")
    bills = [b for b in d["bills"] if TOPIC in (b.get("tp") or [])]
    watch = d.get("watch", [])
    by = {}
    for b in bills:
        by.setdefault(b["j"], []).append(b)
    js = sorted(by, key=lambda k: (k != "US", NAMES.get(k, k)))

    keep = {slug(j) for j in js}
    for j in js:
        out = LEG / slug(j) / "index.html"
        out.parent.mkdir(exist_ok=True)
        out.write_text(page(j, by[j], [w for w in watch if w.get("j") == j], js, updated))
    # remove pages for jurisdictions that no longer have bills
    for p in LEG.iterdir():
        if p.is_dir() and p.name not in keep and (p / "index.html").exists():
            if "prediction market bills" in (p / "index.html").read_text():
                (p / "index.html").unlink()
                p.rmdir()

    # main tracker: crawlable state index + JSON-LD
    idx = LEG / "index.html"
    t = idx.read_text()
    links = "".join(f'<li><a href="{slug(j)}/">{e(NAMES.get(j, j))}</a> <span>({len(by[j])})</span></li>' for j in js)
    t = replace_between(t, "<!--states:start-->", "<!--states:end-->",
                        f'\n<section class="band" id="states"><div class="in"><h2>Bills by jurisdiction</h2><ul class="jlist">{links}</ul></div></section>\n')
    ds = {
        "@context": "https://schema.org", "@type": "Dataset",
        "name": "Prediction markets legislation tracker",
        "description": "Every state and federal bill in the US that bans, taxes, licenses or polices prediction markets and event contracts, with status, sponsors and latest actions.",
        "url": BASE + "/legislation/", "dateModified": updated, "isAccessibleForFree": True,
        "creator": {"@type": "Organization", "name": "The Event Horizon", "url": NEWS + "/"},
        "spatialCoverage": "United States", "keywords": ["prediction markets", "event contracts", "legislation", "Kalshi", "Polymarket", "CFTC"],
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "distribution": {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": BASE + "/legislation/data.json"},
    }
    t = replace_between(t, "<!--ld:start-->", "<!--ld:end-->", f'<script type="application/ld+json">{json.dumps(ds)}</script>')
    idx.write_text(t)

    # sitemap
    def last(bs):
        m = max((b.get("ld") or "" for b in bs), default=updated) or updated
        return min(m, updated) if updated else m  # never a future date
    urls = [(BASE + "/", updated), (BASE + "/legislation/", updated)]
    for pg in ("legality", "litigation"):
        pf = ROOT / pg / "data.json"
        if pf.exists():
            lu = json.loads(pf.read_text()).get("updated", "")
            urls.append((f"{BASE}/{pg}/", min(lu, updated) if updated and lu else lu))
    urls += [(f"{BASE}/legislation/{slug(j)}/", last(by[j])) for j in js]
    sm = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    sm += "".join(f"<url><loc>{u}</loc>{'<lastmod>' + m[:10] + '</lastmod>' if m else ''}</url>\n" for u, m in urls)
    sm += "</urlset>\n"
    (ROOT / "sitemap.xml").write_text(sm)
    print(f"built {len(js)} jurisdiction pages, {len(bills)} bills")


if __name__ == "__main__":
    main()
