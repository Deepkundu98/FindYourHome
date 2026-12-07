"""Read bedroom sizes from builder brochures and from the plans filed with the UP RERA.

usage: uv run --with pymupdf --with pillow --with numpy --with scipy python brochure_ocr.py noida
       -> data/verified/<city>-vlm-plans.json

A brochure is read with the same reader as a filed plan: the flats on a page are found from the
ink of the drawing, each flat is read on its own, and a size is published only when two reads of
that flat agree on it.

The run is resumable: every document that has been read is written out as it finishes, so an
interrupted run continues where it stopped, and a document that has already been read is never
read again. Every model answer is cached on disk, so a run that is repeated costs nothing.
"""
import argparse
import collections
import json
import pathlib
import ssl
from concurrent.futures import ThreadPoolExecutor, as_completed

import plan_reader

ROOT = pathlib.Path(__file__).parent
DATA = ROOT.parent / "web" / "public" / "data"
VERIFIED = ROOT.parent / "data" / "verified"

CTX = ssl._create_unverified_context()   # up-rera.in serves an incomplete certificate chain


def brochure_jobs(city):
    """Every society in the city whose brochure is a PDF."""
    data = json.loads((DATA / f"{city}.json").read_text(encoding="utf-8"))
    out = []
    for s in data["societies"]:
        url = (s.get("brochure_url") or "").lower()
        if url.endswith(".pdf"):
            out.append({"sid": s["id"], "url": s["brochure_url"], "file": s["brochure_url"],
                        "name": "builder brochure", "kind": "brochure"})
    return out


def read_brochure(job):
    r = plan_reader.read_document(job["url"], name="builder brochure", kind="brochure",
                                   max_pages=40, max_plan_pages=8)
    r["file"] = job["file"]
    return job["sid"], r


def read_rera(job):
    r = plan_reader.read_document(job["url"], name=job.get("name"), kind=job.get("kind"),
                                   max_pages=30, max_plan_pages=6, context=CTX)
    r["file"] = job.get("file")
    return job["sid"], r


def run(city, jobs, reader, out_name, workers, limit=0):
    out_file = VERIFIED / out_name
    stored = json.loads(out_file.read_text(encoding="utf-8")) if out_file.exists() else {}
    done = stored.get("societies") or {}
    seen = set()
    for sid, rec in done.items():
        for d in rec.get("docs") or []:
            seen.add((sid, d.get("file")))
    pool = [j for j in jobs if (j["sid"], j.get("file")) not in seen]
    if limit:
        pool = pool[:limit]
    print(f"{city}: {len(pool)} documents to read, {len(seen)} already read", flush=True)
    results = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(reader, j): j for j in pool}
        for i, f in enumerate(as_completed(futs), 1):
            sid, r = f.result()
            results.setdefault(sid, []).append(r)
            if i % 5 == 0 or i == len(pool):
                for sid, docs in results.items():
                    prev = done.get(sid, {}).get("docs", [])
                    done[sid] = {"docs": prev + docs}
                VERIFIED.mkdir(parents=True, exist_ok=True)
                out_file.write_text(json.dumps({
                    "engine": "OpenRouter vision model, two independent reads per flat",
                    "societies": done}, indent=0), encoding="utf-8")
                print(f"  {i}/{len(pool)}", flush=True)
                results = {}      # these are written out; writing them again would duplicate them
    st = collections.Counter()
    for rec in done.values():
        for d in rec.get("docs") or []:
            st[d.get("status")] += 1
    print(f"{city}: {st.most_common()}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cities", nargs="+")
    ap.add_argument("--source", default="both", choices=("brochure", "rera", "both"))
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0, help="read only this many documents (a calibration run)")
    args = ap.parse_args()

    for city in args.cities:
        if args.source in ("brochure", "both"):
            run(city, brochure_jobs(city), read_brochure, f"{city}-vlm-brochures.json",
                args.workers, args.limit)
        if args.source in ("rera", "both"):
            import rera_reader
            run(city, rera_reader.documents(city), read_rera, f"{city}-vlm-rera.json",
                args.workers, args.limit)


if __name__ == "__main__":
    main()
