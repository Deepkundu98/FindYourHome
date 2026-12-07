"""Fetch residential areas and building footprints for a city bbox from Overpass, once.

usage: python osm_fetch.py <city>            -> out/<city>/osm_areas.geojson, out/<city>/osm_buildings.geojson
       python osm_fetch.py <city> --refresh  # ask Overpass again and merge, keeping what is already there

A refresh re-asks for the same tiles and merges the answer into the file on disk: a footprint that
appeared since the last run is added and nothing is taken away, so the map keeps every building it
has ever seen.
"""
import json
import pathlib
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).parent
CACHE = ROOT / "cache" / "osm"
OUT = ROOT / "out"
CITIES = json.loads((ROOT.parent / "data" / "cities.json").read_text(encoding="utf-8"))
CITY = next((a for a in sys.argv[1:] if a in CITIES), "gurgaon")
BBOX = tuple(CITIES[CITY]["bbox"])  # south, west, north, east
OUT = OUT / CITY
CACHE = CACHE / CITY
MIRRORS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.osm.jp/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
BUILDING_TILE_DEG = 0.30  # split the buildings query into tiles of this size so a big city cannot time out


def set_city(city):
    """Point the fetcher at a city. Used when another script drives the fetcher."""
    global CITY, BBOX, OUT, CACHE
    CITY = city
    BBOX = tuple(CITIES[city]["bbox"])
    OUT = ROOT / "out" / city
    CACHE = ROOT / "cache" / "osm" / city
    return CITY


def overpass(query, name, refresh=False):
    """Run a query, cached per tile. A refresh asks again even though the answer is cached."""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{name}.json"
    if f.exists() and not refresh:
        return json.loads(f.read_text(encoding="utf-8"))
    body = urllib.parse.urlencode({"data": query}).encode()
    for url in MIRRORS * 2:
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": "flat-finder/0.1"})
            raw = urllib.request.urlopen(req, timeout=300).read()
            data = json.loads(raw)
            f.write_bytes(raw)
            return data
        except Exception as e:
            print("mirror failed", url, e, flush=True)
            time.sleep(10)
    if f.exists():  # every mirror failed: keep the last good answer rather than losing the data
        print("all mirrors failed, keeping the cached answer for", name, flush=True)
        return json.loads(f.read_text(encoding="utf-8"))
    raise SystemExit("all Overpass mirrors failed")


def merge_features(old, new):
    """Merge features by their OSM id. The result never loses a feature."""
    merged = {f.get("properties", {}).get("osm"): f for f in old}
    for f in new:
        merged[f.get("properties", {}).get("osm")] = f
    return [f for f in merged.values() if f.get("properties", {}).get("osm")]


def _pts(geom):
    return [(round(p["lon"], 6), round(p["lat"], 6)) for p in geom]


def ring_from_relation(el):
    """Join a multipolygon relation's outer member ways into closed rings."""
    segs = [_pts(m["geometry"]) for m in el.get("members", []) if m.get("role") == "outer" and m.get("geometry")]
    rings = []
    while segs:
        ring = segs.pop(0)
        changed = True
        while ring[0] != ring[-1] and changed:
            changed = False
            for i, s in enumerate(segs):
                if s[0] == ring[-1]:
                    ring += s[1:]
                elif s[-1] == ring[-1]:
                    ring += s[::-1][1:]
                elif s[-1] == ring[0]:
                    ring = s[:-1] + ring
                elif s[0] == ring[0]:
                    ring = s[::-1][:-1] + ring
                else:
                    continue
                segs.pop(i)
                changed = True
                break
        if ring[0] != ring[-1]:
            ring.append(ring[0])
        if len(ring) >= 4:
            rings.append(ring)
    return rings


def height_of(tags):
    try:
        if tags.get("height"):
            return float(str(tags["height"]).split()[0])
        if tags.get("building:levels"):
            return float(tags["building:levels"]) * 3.2
    except ValueError:
        pass
    return None


def _tiles(s, w, n, e, step):
    """Split a bbox into tiles of at most `step` degrees on a side."""
    out, i, lat = [], 0, s
    while lat < n - 1e-9:
        j, lng = 0, w
        while lng < e - 1e-9:
            out.append((i, j, lat, lng, min(lat + step, n), min(lng + step, e)))
            j += 1
            lng += step
        i += 1
        lat += step
    return out


def fetch_buildings(s, w, n, e, refresh=False):
    """Every building footprint in the bbox, fetched in tiles so no single query is too big."""
    ts = _tiles(s, w, n, e, BUILDING_TILE_DEG)
    bf = []
    for (i, j, s0, w0, n0, e0) in ts:
        bb = f"({s0},{w0},{n0},{e0})"
        name = "buildings" if len(ts) == 1 else f"buildings_{i}_{j}"
        data = overpass(f'[out:json][timeout:280];way["building"]{bb};out geom;', name, refresh=refresh)
        for el in data["elements"]:
            if "geometry" not in el:
                continue
            r = _pts(el["geometry"])
            if r[0] != r[-1]:
                r.append(r[0])
            bf.append({"type": "Feature", "properties": {"osm": el["id"], "h": height_of(el.get("tags", {}))},
                       "geometry": {"type": "Polygon", "coordinates": [r]}})
    if refresh:
        old_file = OUT / "osm_buildings.geojson"
        if old_file.exists():
            old = json.loads(old_file.read_text(encoding="utf-8"))["features"]
            bf = merge_features(old, bf)
    return bf


def main(refresh=False):
    s, w, n, e = BBOX
    bb = f"({s},{w},{n},{e})"
    areas = overpass(f'[out:json][timeout:280];(way["landuse"="residential"]["name"]{bb};relation["landuse"="residential"]["name"]{bb};);out geom;', "areas", refresh=refresh)
    feats = []
    for el in areas["elements"]:
        rings = ring_from_relation(el) if el["type"] == "relation" else [_pts(el["geometry"])]
        for r in rings:
            feats.append({"type": "Feature", "properties": {"osm": f"{el['type']}/{el['id']}", "name": el["tags"]["name"]},
                          "geometry": {"type": "Polygon", "coordinates": [r]}})
    OUT.mkdir(parents=True, exist_ok=True)
    area_file = OUT / "osm_areas.geojson"
    if refresh and area_file.exists():
        feats = merge_features(json.loads(area_file.read_text(encoding="utf-8"))["features"], feats)
    area_file.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    print("areas", len(feats))

    bf = fetch_buildings(s, w, n, e, refresh=refresh)
    (OUT / "osm_buildings.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": bf}))
    print("buildings", len(bf))


POI_QUERY = """[out:json][timeout:280];(
  way["leisure"="park"]{bb};relation["leisure"="park"]{bb};node["leisure"="park"]{bb};
  node["railway"="station"]{bb};node["station"="subway"]{bb};node["railway"="halt"]{bb};
  node["amenity"="school"]{bb};way["amenity"="school"]{bb};
  node["amenity"="hospital"]{bb};way["amenity"="hospital"]{bb};
  node["shop"="mall"]{bb};way["shop"="mall"]{bb};way["shop"="supermarket"]{bb};node["shop"="supermarket"]{bb};
);out center tags;"""


def poi_kind(t):
    if t.get("leisure") == "park":
        return "park"
    if t.get("station") == "subway" or "metro" in (t.get("name") or "").lower() or t.get("subway") == "yes":
        return "metro"
    if t.get("railway") in ("station", "halt"):
        return "rail"
    if t.get("amenity") in ("school", "hospital"):
        return t["amenity"]
    if t.get("shop") in ("mall", "supermarket"):
        return "shopping"
    return None


def fetch_pois(refresh=False):
    s, w, n, e = BBOX
    data = overpass(POI_QUERY.replace("{bb}", f"({s},{w},{n},{e})"), "pois", refresh=refresh)
    out = []
    for el in data["elements"]:
        c = el.get("center") or ({"lat": el["lat"], "lon": el["lon"]} if "lat" in el else None)
        k = poi_kind(el.get("tags", {}))
        if c and k:
            out.append({"k": k, "name": el.get("tags", {}).get("name"), "lng": round(c["lon"], 5), "lat": round(c["lat"], 5)})
    OUT.mkdir(parents=True, exist_ok=True)
    poi_file = OUT / "osm_pois.json"
    if refresh and poi_file.exists():
        old = json.loads(poi_file.read_text(encoding="utf-8"))
        seen = {(p["k"], p["name"], p["lng"], p["lat"]) for p in old}
        out = old + [p for p in out if (p["k"], p["name"], p["lng"], p["lat"]) not in seen]
    poi_file.write_text(json.dumps(out))
    from collections import Counter
    print("pois", Counter(p["k"] for p in out))


if __name__ == "__main__":
    refresh = "--refresh" in sys.argv
    if "pois" in sys.argv:
        fetch_pois(refresh=refresh)
    else:
        main(refresh=refresh)
        fetch_pois(refresh=refresh)
