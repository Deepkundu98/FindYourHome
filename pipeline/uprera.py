"""Read UP RERA filings for the Uttar Pradesh cities: Noida, Greater Noida and Ghaziabad.

usage: python uprera.py <city> [limit]        -> data/verified/<city>-uprera.json

up-rera.in is public and needs no login. Its certificate chain is incomplete, so requests are made
with an unverified TLS context; that is a defect on the site, not a session trick. Pages are fetched
one per second and the parsed result of every filing is cached, so a run is resumable.

Two pages per project:

  registry  https://up-rera.in/frm_allprojectdistrictwise.aspx?districtname=<district>
            one row per registered project: registration number, project name, promoter, type.
  filing    https://www.up-rera.in/Frm_View_Project_Details.aspx?id=<numeric registration id>
            the promoter's own filing: the project details and every document filed with the
            authority, including the sanctioned building and layout plans (the approved plans) and
            the floor plans of all types (the unit brochures).

Documents are linked, never copied. Room sizes still have to be read from those PDFs, which needs
macOS Vision (see brochure_ocr.py) and is therefore left to a Mac run.
"""
import html
import json
import pathlib
import re
import ssl
import sys
import threading
import time
import urllib.parse
import urllib.request
import http.cookiejar
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).parent
CACHE = ROOT / "cache" / "uprera"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
LIST_URL = "https://up-rera.in/frm_allprojectdistrictwise.aspx?districtname={district}"
FILING_URL = "https://www.up-rera.in/Frm_View_Project_Details.aspx?id={pid}"
DOC_URL = "https://www.up-rera.in/ViewDocument?Param={name}"

# Gautam Buddha Nagar is the district that covers Noida and Greater Noida. Projects that sit inside
# these three cities are sometimes registered under a neighbouring district, so all three nearby
# district lists are read for every city.
DISTRICTS = {
    "noida": ["Gautam Buddha Nagar", "Ghaziabad", "Hapur"],
    "greater-noida": ["Gautam Buddha Nagar", "Ghaziabad", "Hapur"],
    "ghaziabad": ["Ghaziabad", "Gautam Buddha Nagar", "Hapur"],
}

# document kinds. "approved_plan" is the sanctioned plan the authority approved, "brochure" is the
# promoter's floor plan of every unit type.
BROCHURE = re.compile(r"floor\s*plan", re.I)
APPROVED = re.compile(r"sanctioned\s*(layout|building)|approved\s*(layout|map|building)", re.I)
SANCTION = re.compile(r"authentic\s*copy\s*of\s*approval|sanction\s*letter|approval\s*letter", re.I)
SPECS = re.compile(r"specification", re.I)

CTX = ssl._create_unverified_context()
_LOCAL = threading.local()


def _opener():
    """One opener per thread: the shared cookie jar is not thread safe."""
    op = getattr(_LOCAL, "opener", None)
    if op is None:
        jar = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                         urllib.request.HTTPSHandler(context=CTX))
        _LOCAL.opener = op
    return op


class Rate:
    """Keeps the request rate under one per second, whatever the number of workers."""

    def __init__(self, gap=1.0):
        self.gap = gap
        self.lock = threading.Lock()
        self.last = 0.0

    def wait(self):
        with self.lock:
            now = time.time()
            if now - self.last < self.gap:
                time.sleep(self.gap - (now - self.last))
            self.last = time.time()


RATE = Rate(1.0)


def get(url, cache_name=None, refresh=False):
    """Fetch a page, cached on disk. up-rera.in needs one request per second.

    A refresh asks for the page again even though a copy is cached, so a registration made since the
    last run shows up. A page that comes back empty is thrown away and the cached copy is kept.
    """
    path = CACHE / cache_name if cache_name else None
    if path and path.exists() and not refresh:
        body = path.read_text(encoding="utf-8", errors="replace")
        if body.strip():
            return body
    RATE.wait()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
    try:
        with _opener().open(req, timeout=180) as r:
            body = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        return body
    except Exception as e:  # the site is unreachable: keep the page that was read earlier
        print("  unreachable, keeping the cached page", url, e, flush=True)
        if path and path.exists():
            return path.read_text(encoding="utf-8", errors="replace")
        return ""
    if not body.strip() and path and path.exists():
        return path.read_text(encoding="utf-8", errors="replace")
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return body


def cells_of(row):
    return [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]


def numeric_ids(text):
    """Every numeric registration id in a RERA id string: 'UPRERAPRJ403668/11/2025' -> ['403668'].

    Portals sometimes write the prefix as 'UPRERAAPRJ', so that variant is read too.
    """
    return re.findall(r"UPRERA?APRJ\s*(\d+)", (text or "").upper())


def registry(district, refresh=False):
    """The authority's project list for a district: registration number, name, promoter, type."""
    doc = html.unescape(get(LIST_URL.format(district=urllib.parse.quote(district)),
                             f"district_{district.replace(' ', '_')}.html", refresh=refresh))
    out = []
    for m in re.finditer(r'<span id="ctl00_ContentPlaceHolder1_GridView1_ctl(\d+)_lblRegistrationNo">(.*?)</span>', doc, re.S):
        ctl = m.group(1)
        row = m.group(0)
        end = doc.find("</tr>", m.end())
        row = doc[m.start():end]

        def field(tag):
            g = re.search(rf'lbl{tag}">(.*?)</span>', row, re.S)
            return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", g.group(1))).strip() if g else ""

        promoter = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", field("Promoter"))).strip()
        promoter = re.sub(r"^Promoter\s*", "", promoter).strip()
        out.append({"reg": re.sub(r"\s+", " ", m.group(2)).strip(), "name": field("ProjectName"),
                    "promoter": promoter, "district": field("District"), "type": field("ProjectType"), "ctl": ctl})
    return out


def label(doc, field):
    """A page field. The filing page renders most of them as readonly inputs, some as labels."""
    m = re.search(rf'<label[^>]*id="ctl00_ContentPlaceHolder1_{field}"[^>]*>(.*?)</label>', doc, re.S)
    if m:
        v = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1))).strip()
        if v:
            return v
    for tag in re.findall(r"<input[^>]*>", doc):
        if f'id="ctl00_ContentPlaceHolder1_{field}"' in tag:
            v = re.search(r'value="([^"]*)"', tag)
            return html.unescape(v.group(1)).strip() if v else None
    return None


def heading(doc, field):
    v = label(doc, field)
    if not v:
        return None
    return v.split(":", 1)[1].strip().strip("()") if ":" in v else v


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def filing(pid):
    """One project's filing: its details and the documents filed with the authority."""
    doc = html.unescape(get(FILING_URL.format(pid=pid), None))
    if "Oops" in doc and "Project Id" not in doc:
        return None
    out = {"id": pid, "name": heading(doc, "lblProjectNameHeading"), "reg": heading(doc, "lblProjectNameWithID"),
           "registered": heading(doc, "lblregisdate"), "promoter": heading(doc, "lblPromoterNameHeading"),
           "promoter_id": heading(doc, "lblPromoterNameWithID"), "category": label(doc, "lblProjectCategory"),
           "status": label(doc, "lblProjectType"), "area_sqm": number(label(doc, "lblTotalArea")),
           "start_date": label(doc, "lblOriginalStartDate"), "end_date": label(doc, "lblEndDate"),
           "cost_lacs": number(label(doc, "lblProjectCost")), "architect": label(doc, "lblArchName"),
           "engineer": label(doc, "lblEnggName"), "lat": number(label(doc, "lblLat1")),
           "lat_max": number(label(doc, "lblLat2")), "lng": number(label(doc, "lblLong1")),
           "lng_max": number(label(doc, "lblLong2")), "collection_account": label(doc, "lblAccNo"),
           "bank": label(doc, "lblBankName"), "docs": [], "permits": [], "units": [], "land": []}

    # the document grid: SNo, document name, the file the promoter uploaded
    grid = re.search(r'id="ctl00_ContentPlaceHolder1_grvdocumentdetails".*?</table>', doc, re.S)
    if grid:
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", grid.group(0), re.S):
            c = cells_of(row)
            if len(c) < 3:
                continue
            name, fname = c[1].strip(), c[2].strip()
            if not fname or fname.lower().startswith("promoter select"):
                continue
            kind = "brochure" if BROCHURE.search(name) else "approved_plan" if APPROVED.search(name) else \
                   "sanction_letter" if SANCTION.search(name) else "specification" if SPECS.search(name) else "filing"
            out["docs"].append({"name": name, "file": fname, "kind": kind,
                                "url": DOC_URL.format(name=urllib.parse.quote(fname, safe=""))})
    # the permit grid: the permits the authority sanctioned, with the letter filed for each
    pgrid = re.search(r'id="ctl00_ContentPlaceHolder1_grdPermitDetails".*?</table>', doc, re.S)
    seen = set()
    if pgrid:
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", pgrid.group(0), re.S):
            c = cells_of(row)
            if len(c) >= 3 and c[0].isdigit():
                permit = {"permit_no": c[1], "permit_date": c[2] if len(c) > 2 else None,
                          "valid_upto": c[3] if len(c) > 3 else None}
                key = tuple(permit.values())
                if key not in seen:
                    seen.add(key)
                    out["permits"].append(permit)
    # the unit table the promoter filed: block, floor, unit type, number of flats, carpet area.
    # The authority lists one row per block and floor, so the rows are aggregated by unit type.
    ugrid = re.search(r'id="ctl00_ContentPlaceHolder1_grd_PlanDetails_ForAdmin".*?</table>', doc, re.S)
    if ugrid:
        agg = {}
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", ugrid.group(0), re.S):
            c = cells_of(row)
            if len(c) < 6 or not c[0].isdigit() or not c[3]:
                continue
            key = (c[3], number(c[5]))
            entry = agg.setdefault(key, {"type": c[3], "carpet_sqm": number(c[5]), "flats": 0, "blocks": set()})
            entry["flats"] += number(c[4]) or 0
            if c[1]:
                entry["blocks"].add(c[1])
        for entry in agg.values():
            entry["blocks"] = len(entry["blocks"])
            if entry["carpet_sqm"]:
                entry["carpet_sqft"] = round(entry["carpet_sqm"] * 10.763910416709, 1)
        out["units"] = sorted((u for u in agg.values() if u["flats"]), key=lambda u: (u["type"], u["carpet_sqm"] or 0))
    # the land table: plot and khasra numbers with their area
    lgrid = re.search(r'id="ctl00_ContentPlaceHolder1_grdLadDetail".*?</table>', doc, re.S)
    if lgrid:
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", lgrid.group(0), re.S):
            c = cells_of(row)
            if len(c) >= 4 and c[1] and c[1].lower() != "type":
                out["land"].append({"type": c[1], "khasra": c[2], "area_sqm": number(c[3])})
    return out


def filing_cached(pid):
    """Filings are cached as parsed json, so a long crawl resumes without re-downloading pages."""
    path = CACHE / "filings" / f"{pid}.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    data = filing(pid)
    if data is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def match(society, reg_by_id):
    """The authority's filing for a society, found by its RERA registration id."""
    ids = numeric_ids(society.get("rera_id"))
    hits = [reg_by_id[i] for i in ids if i in reg_by_id]
    return hits


def main(city, limit=None, refresh=False):
    """Match the city's societies to the authority's filings.

    A society that is already matched is not fetched again: the filing of every project that was read
    is cached, so a run only pulls the registrations that are new.
    """
    data = json.loads((ROOT.parent / "web" / "public" / "data" / f"{city}.json").read_text(encoding="utf-8"))
    out_file = ROOT.parent / "data" / "verified" / f"{city}-uprera.json"
    done = json.loads(out_file.read_text(encoding="utf-8"))["societies"] if out_file.exists() else {}

    reg_by_id = {}
    for district in DISTRICTS[city]:
        rows = registry(district, refresh=refresh)
        print(f"UP RERA {district}: {len(rows)} registered projects", flush=True)
        for r in rows:
            for n in numeric_ids(r["reg"]):
                reg_by_id.setdefault(n, dict(r, district=district))

    pool = [s for s in data["societies"] if s.get("rera_id")]
    print(f"{city}: {len(pool)} of {len(data['societies'])} societies carry a RERA id", flush=True)
    if limit:
        pool = pool[:limit]

    hits = 0
    todo = []
    for s in pool:
        sid = s["id"]
        if sid in done and done[sid].get("status") == "matched":
            continue
        found = match(s, reg_by_id)
        if not found:
            done[sid] = {"status": "no UP RERA match", "rera_id": s.get("rera_id")}
            continue
        todo.append((sid, s, found))
    print(f"{len(todo)} projects to fetch", flush=True)

    # the authority renders each filing page in about eight seconds, so the pages are fetched by a few
    # workers. The rate limiter still keeps the site to one request per second.
    filings = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        futures = {ex.submit(filing_cached, numeric_ids(f[0]["reg"])[0]): sid for sid, s, f in todo}
        for i, (fut, sid) in enumerate(futures.items(), 1):
            filings[sid] = fut.result()
            if i % 25 == 0 or i == len(futures):
                print(f"{i}/{len(futures)} filings fetched", flush=True)

    for i, (sid, s, found) in enumerate(todo, 1):
        r = found[0]
        pid = numeric_ids(r["reg"])[0]
        f = filings.get(sid)
        rec = {"status": "matched", "rera_no": r["reg"], "rera_name": r["name"], "promoter": r["promoter"],
               "district": r["district"], "project_type": r["type"], "rera_id": s.get("rera_id"),
               "project": FILING_URL.format(pid=pid)}
        if len(found) > 1:
            rec["also_registered"] = [x["reg"] for x in found[1:]]
        if f:
            rec.update({"registered": f["registered"], "promoter_id": f["promoter_id"],
                        "project_status": f["status"], "category": f["category"], "area_sqm": f["area_sqm"],
                        "start_date": f["start_date"], "end_date": f["end_date"], "cost_lacs": f["cost_lacs"],
                        "architect": f["architect"], "engineer": f["engineer"], "permits": f["permits"],
                        "units": f["units"], "land": f["land"], "docs": f["docs"]})
        else:
            rec["docs"] = []
            rec["docs_status"] = "filing page not published for this registration"
        done[sid] = rec
        hits += 1
        if i % 25 == 0 or i == len(todo):
            out_file.write_text(json.dumps({"societies": done}, indent=0, ensure_ascii=False), encoding="utf-8")
            print(f"{i}/{len(todo)} societies written, {hits} matched", flush=True)
    out_file.write_text(json.dumps({"societies": done}, indent=0, ensure_ascii=False), encoding="utf-8")
    with_docs = sum(1 for v in done.values() if v.get("docs"))
    plans = sum(len([d for d in v.get("docs", []) if d["kind"] == "approved_plan"]) for v in done.values())
    brochures = sum(len([d for d in v.get("docs", []) if d["kind"] == "brochure"]) for v in done.values())
    print(f"matched {hits} societies, {with_docs} with filing documents, {plans} approved plans, {brochures} brochures")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(args[0] if args else "noida", int(args[1]) if len(args) > 1 else None,
         refresh="--refresh" in sys.argv)
