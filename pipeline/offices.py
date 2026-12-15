"""Validate the curated office list and publish it for the web app.

The offices are a hand-curated seed (data/offices.json): the campuses people in these
cities commute to, each with a coordinate and the source it came from. Nothing here is
estimated: a row without a point and a source is rejected.

An office also says which metro it belongs to. The app shows the offices of the metro the
city belongs to, so the metro of an office has to be the metro of its own city, taken from
data/cities.json. A row that disagrees is rejected here rather than published and then
dropped by the app without a word.

usage: python offices.py  -> web/public/data/offices.json
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).parent
SRC = ROOT.parent / "data" / "offices.json"
CITIES = ROOT.parent / "data" / "cities.json"
WEB = ROOT.parent / "web" / "public" / "data"
REQUIRED = ("id", "city", "metro", "name", "lat", "lng", "source")


def cities():
    return json.loads(CITIES.read_text(encoding="utf-8"))


def load(path=SRC):
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise SystemExit(f"{path} must be a list of offices")
    cfg = cities()
    seen = set()
    out = []
    for i, row in enumerate(rows):
        missing = [k for k in REQUIRED if row.get(k) in (None, "")]
        if missing:
            raise SystemExit(f"office #{i} missing {', '.join(missing)}: {row}")
        if row["id"] in seen:
            raise SystemExit(f"duplicate office id {row['id']}")
        if not -90 <= float(row["lat"]) <= 90 or not -180 <= float(row["lng"]) <= 180:
            raise SystemExit(f"office {row['id']} has a coordinate out of range")
        city = cfg.get(row["city"])
        if city is None:
            raise SystemExit(f"office {row['id']} is in {row['city']}, which is not a city in data/cities.json")
        if row["metro"] != city.get("metro", row["city"]):
            raise SystemExit(f"office {row['id']} says metro {row['metro']}, but {row['city']} is in "
                             f"{city.get('metro', row['city'])}")
        seen.add(row["id"])
        out.append({k: row[k] for k in REQUIRED if k in row} | {k: v for k, v in row.items() if k not in REQUIRED})
    return out


def publish(rows, out_dir=WEB):
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "offices.json").write_text(json.dumps(rows, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    return out_dir / "offices.json"


def main():
    rows = load()
    p = publish(rows)
    cities = {}
    for r in rows:
        cities[r["city"]] = cities.get(r["city"], 0) + 1
    print(f"published {len(rows)} offices to {p}: {cities}")


if __name__ == "__main__":
    main()
