#!/usr/bin/env python3
"""Validate the daily digest data and stop repeated reads.

Standard library only, so it runs anywhere `python3` exists (CI, the
scheduled digest task, a laptop).

Usage:
  python3 scripts/check_entries.py                 # validate everything (CI)
  python3 scripts/check_entries.py --seen          # print every URL already used
  python3 scripts/check_entries.py --check-url URL [URL ...]
                                                   # exit 1 if any URL was used before

Checks:
  * each data/entries/YYYY-MM-DD.json matches the schema in README.md
  * the file name matches its "date", and "focus" is one of its item titles
  * data/index.json lists exactly the entry files, in date order, with the
    same areas as the items
  * no URL appears twice, within a day or across days (URLs are normalized
    first, so http/https, "www.", trailing slashes, #fragments, utm_* params
    and arXiv abs/pdf/html/version variants count as the same read;
    known mirrors listed in WORK_ALIASES also compare equal)
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
ENTRIES = ROOT / "data" / "entries"
INDEX = ROOT / "data" / "index.json"

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ITEM_FIELDS = ("title", "url", "source", "area", "why", "summary", "exercise")
ITEMS_PER_DAY = 4

# Repeats that were published before this check existed. They stay on the
# site as they are; any new repeat fails. Keyed by normalized URL -> the
# later date on which the repeat was allowed.
GRANDFATHERED = {
    "https://go.dev/doc/gc-guide": {"2026-12-03"},
    "https://arxiv.org/abs/2211.17192": {"2026-12-03"},
}

TRACKING_PARAMS = re.compile(r"^(utm_.*|ref|ref_src|fbclid|gclid|mc_cid|mc_eid)$", re.I)
ARXIV_RE = re.compile(r"^/(?:abs|pdf|html)/([^/]+?)(?:v\d+)?(?:\.pdf)?/?$")


def normalize_url(url):
    """Reduce a URL to a canonical form so trivial variants compare equal."""
    parts = urlsplit(url.strip())
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path or "/"
    if host in ("arxiv.org", "export.arxiv.org"):
        m = ARXIV_RE.match(path)
        if m:
            host, path = "arxiv.org", "/abs/" + m.group(1)
    if len(path) > 1:
        path = path.rstrip("/")
    query = urlencode(
        sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
               if not TRACKING_PARAMS.match(k))
    )
    return urlunsplit(("https", host, path, query, ""))


# Explicit publication aliases. URL normalization alone cannot establish that
# two unrelated domains host the same work; add review-confirmed aliases here.
WORK_ALIASES = {
    "https://courses.cs.duke.edu/spring15/cps210/readings/spanner-osdi2012.pdf":
        "https://research.google/pubs/spanner-googles-globally-distributed-database-2",
}


def work_url(url):
    normalized = normalize_url(url)
    return WORK_ALIASES.get(normalized, normalized)


def load_entries(errors):
    days = []
    for path in sorted(ENTRIES.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            errors.append(f"{path.name}: not valid JSON ({e})")
            continue
        days.append((path, data))
    return days


def check_entry(path, data, errors):
    name = path.name
    stem = path.stem
    if not DATE_RE.match(stem):
        errors.append(f"{name}: file name must be YYYY-MM-DD.json")
    if not isinstance(data, dict):
        errors.append(f"{name}: top level must be an object")
        return
    extra = set(data) - {"date", "focus", "items"}
    if extra:
        errors.append(f"{name}: unexpected keys {sorted(extra)}")
    if data.get("date") != stem:
        errors.append(f"{name}: \"date\" is {data.get('date')!r}, expected {stem!r}")
    items = data.get("items")
    if not isinstance(items, list) or not items:
        errors.append(f"{name}: \"items\" must be a non-empty list")
        return
    if len(items) != ITEMS_PER_DAY:
        errors.append(f"{name}: expected {ITEMS_PER_DAY} items, found {len(items)}")
    for i, item in enumerate(items):
        where = f"{name} item {i + 1}"
        if not isinstance(item, dict):
            errors.append(f"{where}: must be an object")
            continue
        missing = [f for f in ITEM_FIELDS if f not in item]
        extra = sorted(set(item) - set(ITEM_FIELDS))
        if missing:
            errors.append(f"{where}: missing {missing}")
        if extra:
            errors.append(f"{where}: unexpected keys {extra}")
        for f in ITEM_FIELDS:
            if f in item and (not isinstance(item[f], str) or not item[f].strip()):
                errors.append(f"{where}: \"{f}\" must be a non-empty string")
        url = item.get("url")
        if isinstance(url, str) and not re.match(r"^https?://[^\s/]+\.[^\s]+$", url):
            errors.append(f"{where}: \"url\" is not an http(s) URL: {url!r}")
    titles = [it.get("title") for it in items if isinstance(it, dict)]
    if data.get("focus") not in titles:
        errors.append(f"{name}: \"focus\" must equal one item's title")


def check_index(days, errors):
    try:
        index = json.loads(INDEX.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        errors.append(f"index.json: not readable ({e})")
        return
    listed = index.get("days") if isinstance(index, dict) else None
    if not isinstance(listed, list):
        errors.append("index.json: must be {\"days\": [...]}")
        return
    dates = [d.get("date") for d in listed if isinstance(d, dict)]
    if dates != sorted(dates):
        errors.append("index.json: days must be in ascending date order")
    if len(dates) != len(set(dates)):
        errors.append("index.json: a date is listed more than once")
    files = {p.stem: data for p, data in days}
    for d in sorted(set(dates) - set(files)):
        errors.append(f"index.json: lists {d} but data/entries/{d}.json is missing")
    for d in sorted(set(files) - set(dates)):
        errors.append(f"index.json: data/entries/{d}.json exists but is not listed")
    for entry in listed:
        if not isinstance(entry, dict) or entry.get("date") not in files:
            continue
        items = files[entry["date"]].get("items") or []
        areas = [it.get("area") for it in items if isinstance(it, dict)]
        if entry.get("areas") != areas:
            errors.append(
                f"index.json: areas for {entry['date']} are {entry.get('areas')}, "
                f"but the items' areas are {areas}"
            )


def collect_urls(days):
    """Return {canonical_work_url: [(date, original_url), ...]} in date order."""
    seen = {}
    for path, data in days:
        if not isinstance(data, dict):
            continue
        for item in data.get("items") or []:
            if isinstance(item, dict) and isinstance(item.get("url"), str):
                seen.setdefault(work_url(item["url"]), []).append((path.stem, item["url"]))
    return seen


def check_repeats(days, errors):
    for norm, uses in collect_urls(days).items():
        first_date = uses[0][0]
        allowed = GRANDFATHERED.get(norm, set())
        for date, url in uses[1:]:
            if date in allowed:
                continue
            when = "earlier the same day" if date == first_date else f"already used on {first_date}"
            errors.append(f"{date}.json: repeated URL {url} ({when})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seen", action="store_true", help="print every URL already used, one per line")
    ap.add_argument("--check-url", nargs="+", metavar="URL", help="exit 1 if any URL was used before")
    args = ap.parse_args()

    errors = []
    days = load_entries(errors)

    if args.seen:
        for norm, uses in sorted(collect_urls(days).items(), key=lambda kv: kv[1][0][0]):
            print(f"{uses[0][0]}\t{norm}")
        return 0

    if args.check_url:
        seen = collect_urls(days)
        status = 0
        for url in args.check_url:
            uses = seen.get(work_url(url))
            if uses:
                print(f"USED   {url} (on {', '.join(d for d, _ in uses)})")
                status = 1
            else:
                print(f"NEW    {url}")
        return status

    for path, data in days:
        check_entry(path, data, errors)
    check_index(days, errors)
    check_repeats(days, errors)

    if errors:
        for e in errors:
            print(f"::error::{e}" if "GITHUB_ACTIONS" in os.environ else f"error: {e}")
        print(f"{len(errors)} problem(s) found in {len(days)} day file(s).", file=sys.stderr)
        return 1
    print(f"OK: {len(days)} day file(s), no new repeated works (normalized URLs and known aliases).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
