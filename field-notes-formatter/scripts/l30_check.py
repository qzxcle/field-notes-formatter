#!/usr/bin/env python3
"""Check an item's date and links against a last30days JSON report.

Usage:
  python3 l30_check.py REPORT.json --date "16 NOV 2026" --links URL [URL ...] [--match TERM ...]

REPORT.json is last30days' machine-readable output (the agent JSON profile,
`--emit=json`). Use `-` to read it from stdin.

  --date   the date the item will carry, as written in the item (optional)
  --links  the links pasted for the item, in order (optional)
  --match  words that a result must contain to count as being about this
           news, for example the product name (optional; any one term matches)

It prints, for the editor's check:
  - which sources last30days searched, and which ones failed (a failed source
    is not evidence that nobody posted about the news)
  - the earliest mentions of the news, as dates in US Pacific time
  - a verdict comparing the earliest mention with the item's date
  - for each pasted link: what kind of link it is, its own date if it has one,
    and whether last30days found it
  - links last30days found that look like primary sources (GitHub, Hugging
    Face, arXiv, X posts and other web pages) and were not pasted

Nothing here changes the item. The skill decides what to report.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from x_date import X_EPOCH_MS, pacific  # noqa: E402

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
OK_STATES = {"ok", "no-results"}
MAX_EARLIEST = 6
MAX_CANDIDATES = 8

# Link kinds, matched on the host. Order matters: the first match wins.
KINDS = [
    ("x", ("x.com", "twitter.com")),
    ("github", ("github.com",)),
    ("huggingface", ("huggingface.co", "hf.co")),
    ("paper", ("arxiv.org",)),
    ("youtube", ("youtube.com", "youtu.be")),
    ("reddit", ("reddit.com", "redd.it")),
    ("hackernews", ("news.ycombinator.com",)),
]
# Kinds that can be a primary source for an item. Reddit and Hacker News
# threads are discussion, never the source itself.
PRIMARY_KINDS = {"x", "github", "huggingface", "paper", "youtube", "web"}


def fmt_date(d):
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def parse_item_date(text):
    """'16 NOV 2026' or '[16 NOV 2026]' -> date. Ranges use their first day."""
    if not text:
        return None
    m = re.search(r"(\d{1,2})(?:\s*-\s*\d{1,2})?\s+([A-Za-z]{3})[A-Za-z]*\s+(\d{4})", text)
    if not m:
        return None
    day, mon, year = int(m.group(1)), m.group(2).upper(), int(m.group(3))
    if mon not in MONTHS:
        return None
    return dt.date(year, MONTHS.index(mon) + 1, day)


def host_of(url):
    try:
        host = urllib.parse.urlsplit(url.strip()).hostname or ""
    except ValueError:
        return ""
    host = host.lower()
    for prefix in ("www.", "mobile.", "m.", "old."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    return host


def kind_of(url):
    host = host_of(url)
    for kind, hosts in KINDS:
        if any(host == h or host.endswith("." + h) for h in hosts):
            return kind
    return "web" if host else "unknown"


def x_status(url):
    m = re.search(r"(?:x|twitter)\.com/([^/\s?#]+)/status(?:es)?/(\d+)", url)
    return (m.group(1), m.group(2)) if m else (None, None)


def x_post_date(url):
    _, sid = x_status(url)
    if not sid:
        return None
    ms = (int(sid) >> 22) + X_EPOCH_MS
    return pacific(dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc)).date()


def normalize(url):
    """A comparable form of a URL: X posts by ID, others by host + path."""
    _, sid = x_status(url)
    if sid:
        return "x:" + sid
    try:
        parts = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return url.strip().lower()
    path = re.sub(r"/+$", "", parts.path or "")
    if kind_of(url) == "youtube":
        vid = urllib.parse.parse_qs(parts.query).get("v", [""])[0]
        if vid:
            return "yt:" + vid
        if host_of(url) == "youtu.be":
            return "yt:" + path.strip("/")
    return host_of(url) + path.lower()


def result_date(result):
    """Pacific date for a result: from the X post ID when there is one,
    otherwise from published_at (a timestamp is converted, a bare date kept)."""
    url = result.get("url") or ""
    d = x_post_date(url)
    if d:
        return d, "post ID"
    raw = (result.get("published_at") or "").strip()
    if not raw:
        return None, None
    try:
        if len(raw) == 10:
            return dt.date.fromisoformat(raw), "listed date"
        t = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        return pacific(t).date(), "timestamp"
    except ValueError:
        m = re.match(r"(\d{4}-\d{2}-\d{2})", raw)
        if m:
            return dt.date.fromisoformat(m.group(1)), "listed date"
    return None, None


def headline_engagement(result):
    eng = result.get("engagement") or {}
    best = None
    for key, value in eng.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if best is None or value > best[1]:
                best = (key, value)
    if not best:
        return ""
    key, value = best
    value = f"{value / 1000:.1f}k" if value >= 1000 else f"{value:g}"
    return f"{value} {key}"


def matches(result, terms):
    if not terms:
        return True
    hay = " ".join(str(result.get(k) or "") for k in ("title", "summary", "url"))
    # Whole-word match, so "Nod" doesn't match "node".
    return any(
        re.search(r"(?<![A-Za-z0-9])" + re.escape(t) + r"(?![A-Za-z0-9])", hay, re.IGNORECASE)
        for t in terms
        if t.strip()
    )


def short(text, n=70):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def label_for(url):
    kind = kind_of(url)
    if kind == "x":
        handle, _ = x_status(url)
        return f"X post by @{handle}" if handle else "X link"
    return {
        "github": "GitHub",
        "huggingface": "Hugging Face",
        "paper": "arXiv paper",
        "youtube": "YouTube",
        "reddit": "Reddit thread",
        "hackernews": "Hacker News thread",
        "web": f"web page ({host_of(url)})",
    }.get(kind, "link")


def check(report, item_date=None, links=(), terms=()):
    lines = []
    results = [r for r in report.get("results", []) if isinstance(r, dict)]

    # What was searched
    status = report.get("source_status") or {}
    searched = sorted(s for s, state in status.items() if state in OK_STATES)
    failed = sorted(f"{s} ({state})" for s, state in status.items() if state not in OK_STATES)
    window = report.get("window_days")
    gen = (report.get("generated_at") or "")[:10]
    head = f"Searched: {', '.join(searched) or 'nothing'}"
    if window is not None and gen:
        head += f" · window: {window} days to {gen}"
    lines.append(head)
    if failed:
        lines.append(f"Not fully checked: {', '.join(failed)}. Missing results there prove nothing.")

    relevant = [r for r in results if matches(r, terms)]
    if terms:
        lines.append(f"Results about this news: {len(relevant)} of {len(results)} (matching {', '.join(terms)})")
    else:
        lines.append(f"Results: {len(results)}")

    # Earliest mentions
    dated = []
    for r in relevant:
        d, how = result_date(r)
        if d:
            dated.append((d, how, r))
    dated.sort(key=lambda x: (x[0], -(x[2].get("relevance_score") or 0)))
    lines.append("")
    if dated:
        lines.append("Earliest mentions (US Pacific):")
        for d, how, r in dated[:MAX_EARLIEST]:
            eng = headline_engagement(r)
            extra = f" · {eng}" if eng else ""
            lines.append(f"  {fmt_date(d):<12} {label_for(r.get('url') or ''):<28} {r.get('url') or '(no link)'}")
            lines.append(f"               \"{short(r.get('title'))}\" ({how}{extra})")
    else:
        lines.append("Earliest mentions: none of the results carry a date.")

    # Date verdict
    lines.append("")
    if item_date and dated:
        first = dated[0][0]
        gap = (item_date - first).days
        if gap == 0:
            lines.append(f"Date: the earliest mention matches the item date ({fmt_date(item_date)}).")
        elif gap > 0:
            lines.append(
                f"Date: the earliest mention ({fmt_date(first)}) is {gap} day{'s' if gap != 1 else ''} "
                f"BEFORE the item date ({fmt_date(item_date)}). Check whether that mention is the "
                f"announcement itself or an earlier leak, teaser or unrelated post."
            )
        else:
            lines.append(
                f"Date: nothing found before the item date ({fmt_date(item_date)}); the earliest "
                f"mention is {-gap} day{'s' if gap != -1 else ''} later ({fmt_date(first)})."
            )
    elif item_date:
        lines.append(f"Date: no dated results to compare with {fmt_date(item_date)}.")
    elif dated:
        lines.append(f"Date: the item has no date yet; the earliest mention is {fmt_date(dated[0][0])}.")

    # Pasted links
    found = {normalize(r.get("url") or ""): r for r in results if r.get("url")}
    pasted = set()
    if links:
        lines.append("")
        lines.append("Your links:")
        for i, url in enumerate(links, 1):
            key = normalize(url)
            pasted.add(key)
            own = x_post_date(url)
            hit = found.get(key)
            if not own and hit:
                own, _ = result_date(hit)
            date_txt = f", dated {fmt_date(own)}" if own else ""
            seen = "found by last30days" if hit else "not in last30days results"
            lines.append(f"  [{i}] {label_for(url)}{date_txt} · {seen}")
            lines.append(f"      {url}")

    # Primary-looking sources that were not pasted
    candidates = []
    seen_keys = set()
    for d, how, r in dated + [(None, None, r) for r in relevant if not result_date(r)[0]]:
        url = r.get("url") or ""
        key = normalize(url)
        if not url or key in pasted or key in seen_keys:
            continue
        if kind_of(url) not in PRIMARY_KINDS:
            continue
        seen_keys.add(key)
        candidates.append((d, r))
    # Repos, model pages and papers first: they are most often the official source.
    order = {"github": 0, "huggingface": 0, "paper": 0, "x": 1, "web": 2, "youtube": 2}
    candidates.sort(key=lambda c: (order.get(kind_of(c[1].get("url") or ""), 3), c[0] or dt.date.max))
    lines.append("")
    if candidates:
        lines.append("Other sources found, not pasted (judge which, if any, are official):")
        for d, r in candidates[:MAX_CANDIDATES]:
            url = r.get("url") or ""
            when = fmt_date(d) if d else "no date"
            eng = headline_engagement(r)
            lines.append(f"  {when:<12} {label_for(url):<28} {url}" + (f" ({eng})" if eng else ""))
    else:
        lines.append("Other sources found, not pasted: none.")

    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("report", help="last30days JSON report, or - for stdin")
    p.add_argument("--date", help='the item date, e.g. "16 NOV 2026"')
    p.add_argument("--links", nargs="*", default=[], help="the pasted links, in order")
    p.add_argument("--match", nargs="*", default=[], help="terms a result must contain")
    args = p.parse_args(argv)

    if args.report == "-":
        raw = sys.stdin.read()
    else:
        with open(args.report, encoding="utf-8") as f:
            raw = f.read()
    # Tolerate text around the JSON (for example a log line before it).
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end == -1:
        sys.exit("No JSON object found in the report.")
    try:
        report = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as e:
        sys.exit(f"Could not read the report as JSON: {e}")
    if "results" not in report:
        sys.exit("This JSON has no 'results'. Run last30days with --emit=json (agent profile).")

    item_date = parse_item_date(args.date) if args.date else None
    if args.date and not item_date:
        sys.exit(f"Could not read the date {args.date!r}. Use the item format, e.g. 16 NOV 2026.")
    print(check(report, item_date, args.links, args.match))


if __name__ == "__main__":
    main()
