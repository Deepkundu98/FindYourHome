"""Run the plan reader until there is nothing left to read, then stop.

usage: python run_reader.py rera|brochure <city> [<city> ...] [--workers N]

The reader is resumable, so this loop can be killed and started again at any time: a document that
has been read is never read again, and every model answer is cached on disk.
"""
import argparse
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))

import brochure_ocr


def rebuild(cities):
    """Rebuild the city data so the site carries the readings that were just made."""
    import subprocess
    import sys
    for city in cities:
        print(f"rebuilding {city}", flush=True)
        subprocess.run([sys.executable, str(pathlib.Path(__file__).parent / "build_city.py"), city],
                       cwd=str(pathlib.Path(__file__).parent))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", choices=("rera", "brochure"))
    ap.add_argument("cities", nargs="+")
    ap.add_argument("--workers", type=int, default=14)
    ap.add_argument("--rounds", type=int, default=200, help="how many passes over the pool to make")
    ap.add_argument("--no-rebuild", action="store_true", help="do not rebuild the cities when done")
    args = ap.parse_args()

    for _ in range(args.rounds):
        left = 0
        for city in args.cities:
            if args.source == "brochure":
                jobs = brochure_ocr.brochure_jobs(city)
                name = f"{city}-vlm-brochures.json"
                reader = brochure_ocr.read_brochure
            else:
                import rera_reader
                jobs = rera_reader.documents(city)
                name = f"{city}-vlm-rera.json"
                reader = brochure_ocr.read_rera
            out_file = brochure_ocr.VERIFIED / name
            stored = {}
            if out_file.exists():
                stored = json.loads(out_file.read_text(encoding="utf-8")) or {}
            done = stored.get("societies") or {}
            seen = {(sid, d.get("file")) for sid, rec in done.items() for d in (rec.get("docs") or [])}
            pool = [j for j in jobs if (j["sid"], j.get("file")) not in seen]
            if not pool:
                print(f"{city}: nothing left to read", flush=True)
                continue
            left += len(pool)
            brochure_ocr.run(city, pool, reader, name, args.workers)
        if not left:
            print("all done", flush=True)
            if not args.no_rebuild:
                rebuild(args.cities)
            return
        time.sleep(5)


if __name__ == "__main__":
    main()
