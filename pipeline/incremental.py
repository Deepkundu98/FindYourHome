"""Import what is new in a city, without reading again what is already there.

usage: python incremental.py <city> [--with-osm] [--read-plans]

Steps, in order:
  1. the portal's list pages are read again and the projects they name are merged into the index
  2. only the project pages that are not on disk yet are downloaded
  3. OpenStreetMap is asked again for the building footprints (only with --with-osm)
  4. the city is rebuilt, so the authority's registry can be matched against the new projects
  5. the authority's registry is read again and only the registrations that are new are fetched
  6. the city is rebuilt with the new filings

Every list only grows: a project, a building or a filing that is already in the data stays in it,
and a project the portal has dropped is kept rather than removed.

Nothing here calls the vision model and no tokens are spent. The plans of the new documents are
read only with --read-plans, which asks the model and costs money.
"""
import json
import pathlib
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))

import build_city
import mb_crawl
import osm_fetch
import uprera

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "out"
WEB = ROOT.parent / "web" / "public" / "data"
VERIFIED = ROOT.parent / "data" / "verified"
LOGS = ROOT / "logs"


def counts(city):
    """What the city holds right now, for the before and after report."""
    out = {"portal projects": 0, "societies on the map": 0, "room sizes read": 0,
           "RERA matched": 0, "RERA documents": 0}
    proj = OUT / city / "mb_projects.json"
    if proj.exists():
        out["portal projects"] = len(json.loads(proj.read_text(encoding="utf-8")))
    city_file = WEB / f"{city}.json"
    if city_file.exists():
        c = json.loads(city_file.read_text(encoding="utf-8"))["counts"]
        out["societies on the map"] = c.get("on_map", 0)
        out["room sizes read"] = c.get("rooms_read", 0)
    rera = VERIFIED / f"{city}-uprera.json"
    if rera.exists():
        socs = json.loads(rera.read_text(encoding="utf-8"))["societies"]
        out["RERA matched"] = sum(1 for v in socs.values() if v.get("status") == "matched")
        out["RERA documents"] = sum(len(v.get("docs") or []) for v in socs.values())
    return out


def report(city, before, after, took):
    """What this run added, and what the city holds now."""
    lines = ["", f"{city}: what this run added", "-" * 52]
    for k in before:
        lines.append(f"  {k:<22} {before[k]} -> {after[k]}   ({after[k] - before[k]:+d})")
    lines.append(f"  {'time':<22} {took:.0f}s")
    lines.append("")
    return "\n".join(lines)


def run(city, with_osm, read_plans):
    start = time.time()
    before = counts(city)
    print(f"=== {city}: incremental import ===", flush=True)
    print("before:", before, flush=True)

    mb_crawl.set_city(city)
    osm_fetch.set_city(city)

    print("\n--- 1. the portal's list pages", flush=True)
    new_listed = mb_crawl.crawl_list(refresh=True)
    print(f"new projects listed: {len(new_listed)}", flush=True)

    print("\n--- 2. the project pages that are not on disk yet", flush=True)
    mb_crawl.crawl_projects()

    if with_osm:
        print("\n--- 3. building footprints from OpenStreetMap", flush=True)
        osm_fetch.main(refresh=True)
        osm_fetch.fetch_pois(refresh=True)
    else:
        print("\n--- 3. building footprints: skipped (--with-osm asks OpenStreetMap again)", flush=True)

    print("\n--- 4. rebuild the city", flush=True)
    build_city.main(city)

    if city in uprera.DISTRICTS:
        print("\n--- 5. the authority's registry", flush=True)
        try:
            uprera.main(city, None, refresh=True)
        except Exception as e:  # the authority being down must not cost us the rebuild
            print(f"the authority's registry could not be read ({e}); the rest of the run continues",
                  flush=True)
    else:
        print(f"\n--- 5. the authority's registry: {city} has no UP RERA district", flush=True)

    print("\n--- 6. rebuild the city with the new filings", flush=True)
    build_city.main(city)

    if read_plans:
        print("\n--- 7. read the new plans with the vision model (this spends tokens)", flush=True)
        for source in ("rera", "brochure"):
            subprocess.run([sys.executable, str(ROOT / "run_reader.py"), source, city,
                            "--workers", "14", "--no-rebuild"], cwd=str(ROOT))
        build_city.main(city)
    else:
        print("\n--- 7. reading the plans: skipped (--read-plans asks the vision model and costs tokens)",
              flush=True)

    after = counts(city)
    text = report(city, before, after, time.time() - start)
    print(text, flush=True)

    LOGS.mkdir(parents=True, exist_ok=True)
    log = LOGS / f"incremental-{city}.json"
    history = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
    history.append({"at": time.strftime("%Y-%m-%d %H:%M"), "before": before, "after": after})
    log.write_text(json.dumps(history[-50:], indent=1), encoding="utf-8")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    with_osm = "--with-osm" in flags
    read_plans = "--read-plans" in flags

    if "--all" in flags:
        cities = [c for c in ("gurgaon", "noida", "greater-noida", "ghaziabad") if c in mb_crawl.CITIES]
    else:
        cities = [args[0]] if args else ["noida"]
    for c in cities:
        if c not in mb_crawl.CITIES:
            raise SystemExit(f"unknown city {c}; known: {', '.join(mb_crawl.CITIES)}")
    for city in cities:
        run(city, with_osm, read_plans)


if __name__ == "__main__":
    main()
