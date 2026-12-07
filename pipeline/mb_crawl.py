"""Polite, cached, resumable Magicbricks crawler.

usage: python mb_crawl.py list <city>            # all list pages -> out/<city>/mb_index.json
       python mb_crawl.py projects <city>        # every project page -> out/<city>/mb_projects.json
       python mb_crawl.py list <city> --refresh  # re-read the list pages and merge, keeping older projects
<city> is a key in data/cities.json (default gurgaon).

An incremental run only pulls what is new. The list pages are re-read when --refresh is given, the
projects they name are merged into the index (the index only grows, a project the portal drops stays
in it), and a project page is downloaded only when the project is not already on disk.
"""
import gzip
import hashlib
import json
import pathlib
import sys
import time
import urllib.parse
import urllib.request

import mb_parse

ROOT = pathlib.Path(__file__).parent
CACHE = ROOT / "cache" / "mb"
OUT = ROOT / "out"
CITIES = json.loads((ROOT.parent / "data" / "cities.json").read_text(encoding="utf-8"))
CITY = next((a for a in sys.argv[1:] if a in CITIES), "gurgaon")
CFG = CITIES[CITY]
LIST_URL = "https://www.magicbricks.com/residential-projects-in-" + CFG["magicbricks"] + "-nprid/page-{}"
OUT = OUT / CITY
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
DELAY = 1.0
REFRESH = "--refresh" in sys.argv


def set_city(city):
    """Point the crawler at a city. Used when another script drives the crawler."""
    global CITY, CFG, LIST_URL, OUT
    CITY = city
    CFG = CITIES[city]
    LIST_URL = "https://www.magicbricks.com/residential-projects-in-" + CFG["magicbricks"] + "-nprid/page-{}"
    OUT = ROOT / "out" / city
    return CITY


def _cache_file(url):
    return CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".html.gz")


def _read_cache(url):
    f = _cache_file(url)
    if f.exists() and f.stat().st_size > 2000:
        try:
            return gzip.decompress(f.read_bytes()).decode("utf-8", "ignore")
        except OSError:
            return None
    return None


def _write_cache(url, html):
    f = _cache_file(url)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(gzip.compress(html.encode("utf-8"), 9))


def fetch(url, refresh=False, usable=None):
    """The page for a url, cached on disk.

    With refresh the page is fetched again even though a copy is cached. A page that comes back
    unusable (the portal's blocked or captcha page) is thrown away and the cached copy is kept, so a
    blocked run can never replace good data with a block page.
    """
    url = urllib.parse.quote(url, safe=":/?&=%+#@!$'()*,;~")
    cached = _read_cache(url)
    if cached and not refresh:
        return cached
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            html = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "ignore")
            if usable is not None and not usable(html):
                print("  unusable page kept out of the cache", url, flush=True)
                return cached
            _write_cache(url, html)
            time.sleep(DELAY)
            return html
        except Exception as e:  # network hiccup: back off and retry
            print("  retry", attempt + 1, url, e, flush=True)
            time.sleep(5 * (attempt + 1))
    return cached


def _list_page_ok(html):
    """A list page that carries project cards. The portal's block page carries none."""
    return bool(html) and bool(mb_parse.parse_list_page(html))


def merge_index(old, fresh):
    """Merge freshly listed projects into the index. The index only grows.

    A project the portal lists again gets its card refreshed. A project it no longer lists is kept:
    the index is the list of every project ever seen, so it can only get longer.
    """
    merged = {p["mb_id"]: p for p in old}
    old_ids = set(merged)
    updated = 0
    for p in fresh:
        if p["mb_id"] in merged and merged[p["mb_id"]] != p:
            updated += 1
        merged[p["mb_id"]] = p
    new = [p for p in fresh if p["mb_id"] not in old_ids]
    return list(merged.values()), new, updated


def crawl_list(refresh=False):
    first = fetch(LIST_URL.format(1), refresh=refresh, usable=_list_page_ok)
    total = mb_parse.parse_total(first)
    pages = -(-total // 20) if total else 1
    projects = {}
    for n in range(1, pages + 1):
        html = fetch(LIST_URL.format(n), refresh=refresh, usable=_list_page_ok)
        if not html:
            continue
        for c in mb_parse.parse_list_page(html):
            projects[c["psmid"]] = mb_parse.card_to_project(c)
        print(f"list {n}/{pages}: {len(projects)} projects", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    fresh = list(projects.values())
    index_file = OUT / "mb_index.json"
    old = json.loads(index_file.read_text(encoding="utf-8")) if index_file.exists() else []
    merged, new, updated = merge_index(old, fresh)
    index_file.write_text(json.dumps(merged, indent=0))
    print(f"total reported {total}, listed now {len(fresh)}, index {len(merged)} "
          f"(new {len(new)}, refreshed {updated}, kept {len(merged) - len(new) - updated})")
    return new


def merge_projects(old, fresh):
    """Merge fetched project pages into the project list. The list only grows."""
    merged = {p["mb_id"]: p for p in old}
    for p in fresh:
        merged[p["mb_id"]] = p
    return list(merged.values())


def crawl_projects():
    """Fetch the project pages that are not on disk yet."""
    from concurrent.futures import ThreadPoolExecutor

    index = json.loads((OUT / "mb_index.json").read_text(encoding="utf-8"))
    proj_file = OUT / "mb_projects.json"
    old = json.loads(proj_file.read_text(encoding="utf-8")) if proj_file.exists() else []
    have = {p["mb_id"]: p for p in old}
    # a project whose page came back without a location was never really read, so it is fetched again
    todo = [p for p in index
            if p["mb_id"] not in have or not (have[p["mb_id"]].get("lat") and have[p["mb_id"]].get("lng"))]

    def one(p):
        html = fetch(p["url"], usable=lambda h: bool(h) and "SERVER_PRELOADED_STATE_" in h)
        try:
            detail = mb_parse.parse_project_page(html) if html else {}
        except Exception as e:
            print("  parse failed", p["url"], e, flush=True)
            detail = {}
        return {**p, **{k: v for k, v in detail.items() if v not in (None, [], "")}}

    out = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for i, merged in enumerate(ex.map(one, todo), 1):
            out.append(merged)
            if i % 25 == 0 or i == len(todo):
                print(f"project {i}/{len(todo)}", flush=True)
                (OUT / "mb_projects.json").write_text(json.dumps(merge_projects(old, out), indent=0))
    (OUT / "mb_projects.json").write_text(json.dumps(merge_projects(old, out), indent=0))
    print(f"{len(todo)} project pages fetched, {len(old)} kept, {len(merge_projects(old, out))} in total")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "list":
        crawl_list(refresh=REFRESH)
    elif cmd == "projects":
        crawl_projects()
    else:
        raise SystemExit("usage: mb_crawl.py list|projects <city> [--refresh]")
