#!/usr/bin/env python3
"""Daily docket check for the litigation tracker (litigation/data.json).

Reads each case's dockets (field `dk`: [{"ct": court id, "no": docket number}]) and looks
for new activity at the primary source:

  * ct == "scotus": the Supreme Court's public docket JSON
    (https://www.supremecourt.gov/RSS/Cases/JSON/<no>.json)
  * any other ct: CourtListener's REST API (v4), using CourtListener court ids
    (nysd, ca9, ...). Needs COURTLISTENER_TOKEN.

It never rewrites a case's status text. It only records each docket's link (`url`) and the
date of the latest docket activity on the case (`da`), and writes a review note listing new
entries, with orders and opinions flagged, so a person can update the status line.

State (docket ids, last seen entries) is kept in scripts/dockets_state.json.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "litigation" / "data.json"
STATE = ROOT / "scripts" / "dockets_state.json"
CL = "https://www.courtlistener.com"
UA = "EventHorizonLitigationTracker/1.0 (+https://data.theeventhorizon.news/litigation/)"
TOKEN = os.environ.get("COURTLISTENER_TOKEN", "").strip()
BUDGET = int(os.environ.get("CL_BUDGET", "90"))  # CourtListener requests per run; the rest wait for tomorrow
TODAY = time.strftime("%Y-%m-%d")
used = 0


class RateLimited(Exception):
    pass
KEY = re.compile(r"\b(order|opinion|judgment|injunction|restraining|mandate|ruling|memorandum|"
                 r"granted|granting|denied|denying|dismiss|remand|stay|vacat|affirm|revers|"
                 r"report and recommendation|distributed for conference|certiorari)", re.I)


def get(url, auth=False, tries=3):
    global used
    h = {"User-Agent": UA, "Accept": "application/json"}
    if auth:
        if used >= BUDGET:
            raise RateLimited(f"used this run's budget of {BUDGET} CourtListener requests")
        used += 1
        h["Authorization"] = f"Token {TOKEN}"
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                body = e.read().decode("utf-8", "replace")[:300]
                sys.exit(f"{url.split('?')[0]} refused the request (HTTP {e.code}): {body}")
            if e.code == 429:
                wait = int(e.headers.get("Retry-After") or 0)
                if not auth or wait > 60 or i:  # don't sit out a long throttle; resume next run
                    raise RateLimited(f"CourtListener rate limit (Retry-After {wait or '?'}s)")
                time.sleep(max(wait, 15))
                continue
            if e.code >= 500:
                time.sleep(10 * (i + 1))
                continue
            if e.code in (400, 404):
                return None
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5 * (i + 1))
    return None


def iso(d):
    """'Dec 22 2026' or 'December 22, 2026' or ISO -> YYYY-MM-DD."""
    if not d:
        return ""
    if re.match(r"\d{4}-\d\d-\d\d", d):
        return d[:10]
    for f in ("%b %d %Y", "%B %d, %Y", "%m/%d/%Y"):
        try:
            return time.strftime("%Y-%m-%d", time.strptime(d.strip(), f))
        except ValueError:
            pass
    return ""


def scotus(no, st):
    j = get(f"https://www.supremecourt.gov/RSS/Cases/JSON/{no}.json")
    url = f"https://www.supremecourt.gov/search.aspx?filename=/docket/docketfiles/html/public/{no}.html"
    if not j:
        return {"url": url, "err": "Supreme Court docket not found"}, []
    rows = [{"date": iso(p.get("Date", "")), "text": re.sub(r"\s+", " ", p.get("Text", "")).strip(),
             "link": (p.get("Links") or [{}])[0].get("DocumentUrl", "")} for p in j.get("ProceedingsandOrder", [])]
    seen = st.get("n", 0)
    new = rows[seen:] if seen else rows[-3:]  # first run: show only the latest few
    st["n"] = len(rows)
    last = max((r["date"] for r in rows if r["date"]), default="")
    return {"url": url, "last": last}, new


def resolve(ct, no):
    variants = [no]
    m = re.match(r"^\d:(.+)$", no)
    if m:
        variants.append(m.group(1))
    for v in variants:
        q = urllib.parse.urlencode({"court": ct, "docket_number": v,
                                    "fields": "id,absolute_url,case_name,date_last_filing,docket_number"})
        r = get(f"{CL}/api/rest/v4/dockets/?{q}", auth=True)
        time.sleep(1)
        if r and r.get("results"):
            # prefer the docket whose number matches exactly
            res = sorted(r["results"], key=lambda x: x.get("docket_number") != no)
            return res[0]
    return None


def courtlistener(ct, no, st):
    if "id" not in st:
        dk = resolve(ct, no)
        if not dk:
            return {"err": f"not found on CourtListener ({ct} {no})"}, []
        st["id"] = dk["id"]
        st["url"] = CL + dk["absolute_url"]
    q = urllib.parse.urlencode({"docket": st["id"], "order_by": "-date_filed",
                                "fields": "id,entry_number,date_filed,description,recap_documents"})
    r = get(f"{CL}/api/rest/v4/docket-entries/?{q}", auth=True)
    time.sleep(1)
    rows = []
    for e in (r or {}).get("results", []):
        docs = e.get("recap_documents") or []
        link = ""
        for doc in docs:
            if isinstance(doc, dict) and doc.get("absolute_url"):
                link = CL + doc["absolute_url"]
                break
        rows.append({"id": e.get("id"), "no": e.get("entry_number"), "date": iso(e.get("date_filed") or ""),
                     "text": re.sub(r"\s+", " ", e.get("description") or "").strip(), "link": link})
    seen = set(st.get("seen", []))
    new = [x for x in rows if x["id"] not in seen]
    if not seen:
        new = new[:3]
    st["seen"] = sorted(seen | {x["id"] for x in rows})[-400:]
    last = max((x["date"] for x in rows if x["date"]), default="")
    if not last:  # entries not yet in RECAP: fall back to the docket's own last-filing date
        d = get(f"{CL}/api/rest/v4/dockets/{st['id']}/?fields=date_last_filing", auth=True)
        time.sleep(1)
        last = iso((d or {}).get("date_last_filing") or "")
    return {"url": st["url"], "last": last}, new


# Sources we replace with the case's own docket once we have it.
SECONDARY = ("ticker-tracker.com", "foley.com", "predictionscout.com", "covers.com", "theblock.co", "defirate.com",
             "newsfromthestates.com", "rg.org", "cointelegraph.com")


def secondary(u):
    host = urllib.parse.urlparse(u).netloc.lower() if u else ""
    return not u or any(host == h or host.endswith("." + h) for h in SECONDARY)


def main():
    if not TOKEN:
        print("::warning::COURTLISTENER_TOKEN is not set; checking Supreme Court dockets only.")
    data = json.loads(DATA.read_text())
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    report, problems, changed = [], [], 0
    stopped, skipped = "", 0
    todo = [(c, dk) for c in data["cases"] for dk in c.get("dk", [])]
    # Supreme Court first, then the CourtListener dockets checked longest ago
    todo.sort(key=lambda x: (x[1]["ct"] != "scotus", state.get(f"{x[1]['ct']}|{x[1]['no']}", {}).get("checked", "")))
    for c, dk in todo:
            k = f"{dk['ct']}|{dk['no']}"
            st = state.setdefault(k, {})
            if dk["ct"] == "scotus":
                info, new = scotus(dk["no"], st)
            elif TOKEN and not stopped:
                # a docket we couldn't find is retried weekly, not daily
                if st.get("errseen") and st.get("errtry", "") > time.strftime("%Y-%m-%d", time.gmtime(time.time() - 6 * 86400)):
                    continue
                try:
                    info, new = courtlistener(dk["ct"], dk["no"], st)
                except RateLimited as e:
                    stopped = str(e)
                    skipped += 1
                    continue
                st["checked"] = TODAY
                if info.get("err"):
                    st["errtry"] = TODAY
            else:
                skipped += 1 if (TOKEN and stopped) else 0
                continue
            if info.get("err"):
                if not st.get("errseen"):  # report each broken docket once, not every day
                    problems.append(f"- {c['n']} ({c['st']}): {info['err']}")
                    st["errseen"] = 1
                continue
            st.pop("errseen", None)
            if info.get("url") and dk.get("url") != info["url"]:
                dk["url"] = info["url"]
                changed += 1
            # cite the court record instead of another tracker or news story
            if dk.get("url") and secondary(c.get("u", "")):
                c["u"] = dk["url"]
                changed += 1
            if info.get("last") and info["last"] > (c.get("da") or ""):
                c["da"] = info["last"]
                changed += 1
            if new:
                report.append((c, dk, new))
            print(f"{k}: {len(new)} new", flush=True)
    # Legality map: a state still citing a tracker or news story gets its newest case's court record instead
    LEGAL = DATA.parent.parent / "legality" / "data.json"
    if LEGAL.exists():
        legal = json.loads(LEGAL.read_text())
        lchanged = 0
        for j, v in legal["states"].items():
            pm = v.get("pm", {})
            if pm.get("s") == "none" or not secondary(pm.get("u", "")):
                continue
            cs = sorted((c for c in data["cases"] if c["st"] == j and not secondary(c.get("u", ""))),
                        key=lambda c: c.get("d", ""), reverse=True)
            if cs:
                pm["u"] = cs[0]["u"]
                lchanged += 1
        if lchanged:
            LEGAL.write_text(json.dumps(legal, indent=1, ensure_ascii=False) + "\n")
            print(f"legality map: {lchanged} state sources now cite court records")
    keyn = sum(1 for _, _, new in report for e in new if KEY.search(e["text"]))
    if changed:
        data["checked"] = time.strftime("%Y-%m-%d")
        DATA.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    STATE.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")

    if stopped:
        print(f"::warning::Stopped CourtListener checks early: {stopped}. {skipped} dockets wait for the next run.")
    md = ["New docket activity on cases in the litigation tracker. Entries that look like orders or opinions are "
          "marked **★**. Read them, then update the case's status line in `litigation/data.json` (and the state's "
          "legal status in `legality/data.json` if it changes).", ""]
    for c, dk, new in report:
        md.append(f"### {c['n']} ({c['st']}) · [{dk['ct']} {dk['no']}]({dk.get('url', '')})")
        for e in new:
            star = "★ " if KEY.search(e["text"]) else ""
            txt = (e["text"][:280] + "…") if len(e["text"]) > 280 else e["text"]
            num = f"#{e['no']} " if e.get("no") else ""
            link = f" ([doc]({e['link']}))" if e.get("link") else ""
            md.append(f"- {star}{e['date']} {num}{txt or '(no description)'}{link}")
        md.append("")
    if stopped:
        md += [f"_CourtListener checks stopped early ({stopped}); {skipped} dockets will be checked on the next run._", ""]
    if problems:
        md += ["### Dockets that need a fix", "Check the court id or docket number in `litigation/data.json`.", *problems, ""]
    out = os.environ.get("REVIEW_MD")
    if out:
        Path(out).write_text("\n".join(md))
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"cases={len(report)}\nkey={keyn}\nproblems={len(problems)}\n")
    print(f"{len(report)} cases with new activity ({keyn} likely orders); {len(problems)} docket problems")


if __name__ == "__main__":
    main()
