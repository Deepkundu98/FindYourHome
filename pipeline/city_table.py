"""The city table for the README: societies, and how many have room sizes read."""
import json, pathlib

BASE = pathlib.Path(__file__).resolve().parent.parent
for city in ("gurgaon", "noida", "greater-noida", "ghaziabad"):
    f = BASE / f"web/public/data/{city}.json"
    if not f.exists():
        continue
    d = json.loads(f.read_text(encoding="utf-8"))
    c = d["counts"]
    sizes = 0
    flats = 0
    for s in d["societies"]:
        for u in s.get("unit_types") or []:
            if u.get("bedrooms"):
                flats += 1
                sizes += len(u["bedrooms"])
    rera = c.get("rera_filed") or 0
    plans = c.get("rera_plans") or 0
    print(f"| {d['city']['name']} | {c['on_map']:,} | {c['for_sale']:,} | {c['for_rent']:,} | "
          f"{c['verified']} verified by hand"
          + (f", {rera} UP RERA projects, {plans:,} plans linked" if rera else "")
          + f" | {c.get('rooms_read', 0):,} societies with room sizes read, {sizes:,} bedroom sizes |")
