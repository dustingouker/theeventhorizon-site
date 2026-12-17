#!/usr/bin/env python3
"""Daily LegiScan update for the legislation tracker.

- Updates status, last action and sponsors for bills already on the tracker.
- Finds new bills matching the search terms in legiscan_config.json and puts
  them in scripts/legiscan_review.json for a person to approve. Nothing new is
  published automatically.

Editorial fields (title, summary, policy types, editor's note, categories) are
never overwritten.

Usage: LEGISCAN_API_KEY=... python3 scripts/update_legiscan.py [--dry-run]
Stdlib only.
"""
import json, os, re, sys, time, datetime, urllib.error, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "legislation", "data.json")
REVIEW = os.path.join(ROOT, "scripts", "legiscan_review.json")
STATE = os.path.join(ROOT, "scripts", "legiscan_state.json")
CONFIG = os.path.join(ROOT, "scripts", "legiscan_config.json")
API = "https://api.legiscan.com/"

calls = 0


def api(op, **params):
    global calls
    key = os.environ.get("LEGISCAN_API_KEY")
    if not key:
        sys.exit("LEGISCAN_API_KEY is not set")
    q = urllib.parse.urlencode({"key": key, "op": op, **params})
    for attempt in range(3):
        try:
            req = urllib.request.Request(API + "?" + q, headers={
                "User-Agent": "EventHorizonLegislationTracker/1.0 (+https://data.theeventhorizon.news/legislation/)",
                "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    calls += 1
                    d = json.load(r)
            except urllib.error.HTTPError as e:
                body = e.read(500).decode("utf-8", "replace")
                if e.code in (401, 403):
                    sys.exit(f"LegiScan refused the request (HTTP {e.code}) for {op}. Response: {body!r}")
                raise
            if d.get("status") != "OK":
                msg = d.get("alert", {}).get("message") if isinstance(d.get("alert"), dict) else d.get("alert", d)
                sys.exit(f"LegiScan returned an error for {op} ({params}): {msg}")
            return d
        except (OSError, ValueError) as e:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
        f.write("\n")


CANON = {"S": "SB", "H": "HB"}


def norm(num, ours=True):
    """'S. 4160' / 'SB 1252' / 'A 4689 / S 3692' / 'A09251' -> keys like 'SB4160', 'A9251'.
    On our side 'H.R.' means a House bill (LegiScan HB); on LegiScan's side HR is a resolution."""
    out = []
    for part in str(num).split("/"):
        m = re.match(r"\s*([A-Za-z][A-Za-z. ]*?)\s*0*(\d+)", part)
        if not m:
            continue
        letters = re.sub(r"[^A-Z]", "", m.group(1).upper())
        if ours and letters == "HR":
            letters = "HB"
        letters = CANON.get(letters, letters)
        out.append(letters + m.group(2))
    return out


def party(p):
    return {"D": "D", "R": "R", "I": "I", "L": "L"}.get(p or "", p or "")


def sponsors(bill):
    sp = [s for s in bill.get("sponsors", []) if s.get("sponsor_type_id") == 1] or bill.get("sponsors", [])[:2]
    names = []
    for s in sp[:3]:
        role = s.get("role") or ""
        role = {"Sen": "Sen.", "Rep": "Rep."}.get(role, role)
        st = bill.get("state", "")
        tag = party(s.get("party")) + ("-" + st if st == "US" and s.get("district") else "")
        names.append(f"{role} {s.get('name', '').strip()} ({tag})".strip())
    extra = len(bill.get("sponsors", [])) - len(sp[:3])
    txt = ", ".join(names)
    if extra > 0:
        txt += f" and {extra} cosponsor{'s' if extra != 1 else ''}"
    return txt


def stage_and_outcome(bill, rec, last_action=""):
    """Never moves a bill backwards, and never revives one a person marked dead or dropped."""
    status = bill.get("status") or 1
    sess = bill.get("session") or {}
    cur = rec.get("st", 0)
    if status == 4:
        rec.setdefault("es", "in_effect")
        return 5, "enacted"
    if status in (5, 6):
        return cur, "died"
    st = max(cur, {1: 2 if bill.get("committee") else 1, 2: 3, 3: 4}.get(status, cur))
    if rec.get("o") in ("died", "dropped", "enacted"):
        return st, rec["o"]
    if re.search(r"continued to (the )?next session|carried over|carryover", last_action, re.I):
        return st, "pre"
    ended = sess.get("sine_die") == 1 and int(sess.get("year_end") or 9999) < datetime.date.today().year
    if ended:
        return st, "died"
    if sess.get("prefile") == 1 and status == 1:
        return 0, "pre"
    return st, rec.get("o") if rec.get("o") == "pre" else "active"


def tidy(action):
    """'REFERRED TO RULES' -> 'Referred to rules'."""
    action = (action or "").strip()
    if action.isupper():
        action = action.capitalize()
    return action


def apply_bill(rec, bill):
    """Update the factual fields of a tracker record from a getBill result."""
    changed = {}
    hist = sorted(bill.get("history") or [], key=lambda h: h.get("date", ""))
    new = {}
    la = ""
    if hist:
        last = hist[-1]
        la = tidy(last.get("action"))
        if last.get("date", "") > (rec.get("ld") or ""):  # keep a same-day or newer hand-written last action
            new.update(la=la, ld=last.get("date", ""))
        if not rec.get("i"):
            new["i"] = hist[0].get("date", "")
    st, o = stage_and_outcome(bill, rec, la)
    new.update({"st": st, "o": o})
    if bill.get("committee"):
        new["c"] = bill["committee"].get("name", "")
    if not rec.get("sp") and bill.get("sponsors"):
        new["sp"] = sponsors(bill)
    new["ls"] = bill.get("url", "")
    if bill.get("state_link"):
        new["sl"] = bill["state_link"]
    for k, v in new.items():
        if v and rec.get(k) != v:
            changed[k] = (rec.get(k), v)
            rec[k] = v
    return changed


def main():
    dry = "--dry-run" in sys.argv
    cfg = load(CONFIG, {})
    data = load(DATA, {"bills": [], "watch": []})
    review = load(REVIEW, {"pending": [], "dismissed": []})
    state = load(STATE, {"hash": {}})

    bills = data["bills"]
    by_lid = {str(b["lid"]): b for b in bills if b.get("lid")}
    companions = {str(x): b for b in bills for x in b.get("xl", [])}  # companion / carried-over bill ids
    by_num = {}
    for b in bills:
        for k in norm(b.get("n", "")):
            by_num[(b["j"], k)] = b
    pending_ids = {str(p["bill_id"]) for p in review["pending"]}
    dismissed = {str(x) for x in review["dismissed"]}

    # 1. Search every topic's terms across all states and Congress.
    hits = {}
    for topic, terms in cfg.get("topics", {}).items():
        for term in terms:
            for page in range(1, cfg.get("max_pages_per_query", 3) + 1):
                d = api("getSearch", state="ALL", query=term, year=cfg.get("year", 2), page=page)["searchresult"]
                summ = d.pop("summary", {})
                for r in d.values():
                    if r.get("relevance", 100) < cfg.get("min_relevance", 0):
                        continue
                    h = hits.setdefault(str(r["bill_id"]), {**r, "topics": set(), "terms": set()})
                    h["topics"].add(topic)
                    h["terms"].add(term)
                total = int(summ.get("page_total", 1) or 1)
                if page >= total:
                    break
            else:
                print(f"WARNING: {term!r} has more than {page} pages of results; raise max_pages_per_query to see them all.")

    # 2. Link existing tracker records to LegiScan ids by state + number.
    for bid, h in hits.items():
        if bid in by_lid or bid in companions:
            continue
        for k in norm(h.get("bill_number", ""), ours=False):
            rec = by_num.get((h["state"], k))
            if not rec:
                continue
            if not rec.get("lid"):
                rec["lid"] = int(bid)
                by_lid[bid] = rec
            elif rec.get("o") not in ("died", "dropped", "enacted"):
                # same number, different LegiScan id: a companion in the record, or a carried-over bill
                rec.setdefault("xl", []).append(int(bid))
                companions[bid] = rec
            break

    # 3. Refresh tracked bills whose change_hash moved (or that we have never fetched).
    log = []
    tracked_hash = {bid: hits[bid]["change_hash"] for bid in by_lid if bid in hits}
    for bid, rec in by_lid.items():
        h = tracked_hash.get(bid)
        if h and state["hash"].get(bid) == h:
            continue
        if not h and state["hash"].get(bid):
            continue  # not in today's search; skip to save queries (re-checked when it reappears)
        bill = api("getBill", id=bid)["bill"]
        ch = apply_bill(rec, bill)
        state["hash"][bid] = bill.get("change_hash", h)
        if ch:
            log.append(f"{rec['j']} {rec['n']}: " + "; ".join(f"{k} -> {v[1]}" for k, v in ch.items() if k in ("o", "la", "st")))

    # 4. New bills: add straight to the tracker when they name prediction markets
    #    (house rule: any mention counts); queue the rest, e.g. a lone "event contract", for review.
    auto_terms = set(cfg.get("auto_add_terms", []))
    auto = []
    for bid, h in sorted(hits.items(), key=lambda x: -x[1].get("relevance", 0)):
        if bid in by_lid or bid in companions or bid in pending_ids or bid in dismissed or not (h["terms"] & auto_terms):
            continue
        m = re.match(r"([A-Z]+)0*(\d+)", h.get("bill_number", ""))
        rec = {"j": h["state"], "n": f"{m.group(1)} {m.group(2)}" if m else h.get("bill_number", ""),
               "t": h.get("title", "")[:120], "s": h.get("title", "").rstrip(".") + ".", "ty": [], "st": 1, "o": "active",
               "y": str(datetime.date.today().year + (1 if datetime.date.today().month == 12 else 0)),
               "tp": sorted(h["topics"]), "lid": int(bid), "u": h.get("url", ""), "im": "unrated",
               "nt": "Added automatically by the daily LegiScan search. Summary is the official description until we write our own."}
        bill = api("getBill", id=bid)["bill"]
        if bill.get("description"):
            rec["s"] = bill["description"].rstrip(".") + "."
        sess = bill.get("session") or {}
        rec["y"] = sess.get("session_name") or rec["y"]
        apply_bill(rec, bill)
        state["hash"][bid] = bill.get("change_hash")
        bills.append(rec)
        by_lid[bid] = rec
        auto.append(rec)
        log.append(f"{rec['j']} {rec['n']}: added ({rec['t'][:80]})")

    # 5. Queue the rest for review.
    added = []
    for bid, h in sorted(hits.items(), key=lambda x: -x[1].get("relevance", 0)):
        if bid in by_lid or bid in companions or bid in pending_ids or bid in dismissed:
            continue
        item = {
            "bill_id": int(bid), "j": h["state"], "n": h.get("bill_number", ""), "t": h.get("title", ""),
            "la": h.get("last_action", ""), "ld": h.get("last_action_date", ""), "ls": h.get("url", ""),
            "sl": h.get("text_url", ""), "relevance": h.get("relevance"),
            "topics": sorted(h["topics"]), "matched": sorted(h["terms"]),
            "found": datetime.date.today().isoformat(),
        }
        review["pending"].append(item)
        added.append(item)

    if log or added:
        data["updated"] = datetime.date.today().isoformat()

    print(f"API calls: {calls}. Search hits: {len(hits)}. Added automatically: {len(auto)}. Tracked bills updated: {len(log) - len(auto)}. New bills for review: {len(added)}.")
    for line in log:
        print("  updated", line)
    for a in added:
        print(f"  review  {a['j']} {a['n']}: {a['t'][:90]}")

    if not dry:
        save(DATA, data)
        save(REVIEW, review)
        save(STATE, state)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"updated={len(log)}\nnew={len(added)}\n")
    summary = os.environ.get("REVIEW_MD")
    if summary:
        with open(summary, "w") as f:
            if log:
                f.write("### Added or moved\n\n" + "\n".join(f"- {l}" for l in log) + "\n\n")
            if added:
                f.write("### Bills to review\n\nThese matched only looser terms (like a lone \"event contract\"), which often means something else. "
                        "Say which to add (and which to dismiss) and they will be written up.\n\n")
                for a in added:
                    f.write(f"- [ ] **{a['j']} {a['n']}**: {a['t']} ({a['ld']}: {a['la']}) [LegiScan]({a['ls']}), matched {', '.join(a['matched'])}\n")


if __name__ == "__main__":
    main()
