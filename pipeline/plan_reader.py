"""Read room sizes off floor plans with a vision model, and publish only what two reads agree on.

The model is a reader, not a judge: it reports the room labels and the size strings it can see,
exactly as printed. The code decides what counts as a bedroom, what a plausible size is, and what
may be published. A mis-scaled or invented dimension is rejected here rather than shown to a user.

How a page is read:
  1. The flat layouts on the sheet are found in code, from the ink of the drawing. The model cannot
     be trusted to point at them: asked where the flats were on a real sheet, it answered with a
     tidy 3x2 grid that was not where the flats were.
  2. Each flat is cut out of the sheet and read on its own, so one flat's rooms are never mixed
     with the next one's.
  3. Every flat is read twice, and a size is published only when both reads report it. The second
     read is made on the same flat drawn in black on white: a dimension crossed by a line is
     ambiguous in grey and clear in black and white, so the two renderings really do disagree when
     one of them misreads a digit. A one-digit difference is tolerated; anything larger means the
     two reads disagree and the room is not published at all.

Nothing here is a hand reading, so a size read this way is never a "match": it is at best a
"likely match", the tier every other machine read gets.
"""
import json
import re

import flat_finder
import pdf_read
import plan_ocr
import vision_client as vc
from plan_ocr import bhk_from_text, bedrooms_from_rooms, close, corroborate, plausible, room_kind, whole_flat

# A: read the flat the way a person would, room by room.
PROMPT_A = """This is the plan of one flat. Read the sizes printed on it.
For every room whose printed size you can read give:
  label: the room name exactly as printed
  type: one of bedroom, toilet, kitchen, living, balcony, other
  size: the dimension exactly as printed, for example 12'-0" X 16'-0" or 3050 X 3600
Skip a room whose size is cut off, blurred or missing. Do not guess and do not convert units.
Also give unit_type: the unit type printed on the plan, for example 3 BHK, or null.
Answer with JSON only:
{"rooms": [{"label": "MASTER BEDROOM", "type": "bedroom", "size": "3050 X 3600"}], "unit_type": "3 BHK"}"""

# B: a second, differently worded read of the same flat.
PROMPT_B = """Look at this flat plan drawing and report the sizes of the rooms drawn on it.
For every room where a dimension is legible, output the dimension exactly as written on the drawing
(it may be feet and inches, or millimetres) and say what the room is used for.
A bedroom is a room whose name says bedroom, master bedroom or kids room. A kitchen, toilet,
living room, balcony, parking bay or store is not a bedroom.
Do not include a room with no readable dimension and do not invent dimensions.
Reply with JSON only:
{"rooms": [{"room": "BEDROOM", "kind": "bedroom", "dimensions": "3050 X 3600"}], "unit_type": "3 BHK"}"""

# A cheap look at a page, to find the pages worth the expensive read.
TRIAGE_PROMPT = """This is one page of a property brochure or a regulatory filing.
Decide whether it shows a floor plan: a drawing of rooms where the size of each room is printed.
Answer with JSON only:
{"is_plan": true, "unit_type": "3 BHK or null", "bedrooms_shown": 3}
Use null for unit_type and bedrooms_shown when the page does not show them."""

# rendering zoom, crop margin, picture treatment, prompt
VARIANTS = {
    "a": {"zoom": 1.0, "pad": 0.06, "treat": "plain", "prompt": PROMPT_A},
    "b": {"zoom": 1.0, "pad": 0.08, "treat": "binary", "prompt": PROMPT_B},
}

TILE = 1024          # the model is given about 1000 tokens of image whatever the resolution,
                     # so a tile is kept at the page's own pixels and never blown up
MIN_CROP_PX = 200    # a cut-out smaller than this on its short side cannot be read
MIN_CROP_LONG_PX = 300
MAX_CROP_ASPECT = 1.7   # a row of flats drawn side by side, not one flat
BHK_TEXT = re.compile(r"\b([1-6])\s*(?:\+\s*\d\s*)?(?:BHK|B\.H\.K|BED\s*-?\s*ROOMS?|BR\b)", re.I)


def read_crop(png_bytes, variant="a"):
    """One read of one flat."""
    v = VARIANTS[variant]
    tiles = pdf_read.tiles(png_bytes, tile=TILE)
    rooms, unit_type, calls, failed = [], None, 0, 0
    for t in tiles:
        try:
            d = vc.ask_json_cached(v["prompt"], t["png"], max_tokens=1200)
        except Exception:
            failed += 1
            continue
        calls += 1
        answer = d.get("data") or {}
        rooms.extend(answer.get("rooms") or [])
        if not unit_type:
            unit_type = answer.get("unit_type")
    return {"rooms": rooms, "unit_type": unit_type, "calls": calls, "failed": failed}


def legible(crop):
    """Whether a cut-out is one flat big enough for its room labels to be read at all.

    A flat drawn small on a big sheet has labels a few pixels tall. The model does not read those,
    it completes them from what a flat looks like, and two such reads agree on the same invention.
    A cut-out smaller than this is not read at all.

    A cut-out much wider than it is tall is a row of flats drawn side by side, not one flat, and
    the rooms read out of it belong to different homes.
    """
    w, h = crop.size
    if min(w, h) < MIN_CROP_PX or max(w, h) < MIN_CROP_LONG_PX:
        return False
    return max(w / h, h / w) <= MAX_CROP_ASPECT


def read_page(doc, page, max_regions=14):
    """Read one page of a plan: find the flats on it, and read each flat twice."""
    dpi = pdf_read.native_dpi(doc, page)
    png = pdf_read.render_capped(doc, page, dpi=dpi)
    try:
        boxes = flat_finder.flat_boxes(png)
    except Exception:
        boxes = []
    if not boxes:
        boxes = [(0.0, 0.0, 1.0, 1.0)]
    boxes = boxes[:max_regions]
    png_b = None
    flats = []
    for box in boxes:
        crop_a = flat_finder.crop_region(png, box, pad=VARIANTS["a"]["pad"])
        if not legible(crop_a):
            continue                      # too small on the sheet to be read: not read at all
        png_a = pdf_read.upscale(flat_finder.region_png(crop_a))
        # the second read sees the same flat as black on white, which reads a dimension crossed by a
        # line differently, so a size both reads report is not one misread twice
        if png_b is None:
            png_b = pdf_read.render_capped(doc, page, dpi=dpi * VARIANTS["b"]["zoom"])
        crop_b = flat_finder.crop_region(png_b, box, pad=VARIANTS["b"]["pad"])
        png_b_crop = pdf_read.binary(flat_finder.region_png(crop_b))
        a = read_crop(png_a, "a")
        if not plausible(a["rooms"], a.get("unit_type")):
            continue                      # the read does not describe a flat: it is a pattern
        beds_a = bedrooms_from_rooms(a["rooms"])
        if beds_a:
            # the second read only matters where the first read found a bedroom to corroborate
            b = read_crop(png_b_crop, "b")
            beds_b = bedrooms_from_rooms(b["rooms"]) if plausible(b["rooms"], b.get("unit_type")) else []
        else:
            b = {"rooms": [], "unit_type": None, "calls": 0, "failed": 0}
            beds_b = []
        agreed = corroborate(beds_a, beds_b)
        unit_type = a.get("unit_type") or b.get("unit_type")
        whole, bhk = whole_flat(agreed, beds_a, beds_b, unit_type)
        flats.append({
            "box": [round(v, 3) for v in box],
            "bedrooms": [list(x) for x in agreed],
            "read_a": [list(x) for x in beds_a],
            "read_b": [list(x) for x in beds_b],
            "agree": len(agreed),
            "bhk": bhk,
            "unit_type": unit_type,
            "rooms_read": "all" if whole else "partial",
            "calls": a["calls"] + b["calls"],
        })
    return {"page": page + 1, "flats": flats}


def mostly_white(png_bytes):
    """Whether a page is mostly white paper, which is what a drawing is.

    A brochure is mostly photographs, and a photograph is a picture rather than a sheet of paper.
    Telling them apart here costs nothing, and the pages that are clearly not drawings never reach
    the model at all.
    """
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(png_bytes)).convert("L")
    small = im.resize((min(200, im.width), min(200, im.height)))
    pixels = list(small.getdata())
    white = sum(1 for p in pixels if p > 200)
    return white / max(1, len(pixels)) >= 0.55


def page_is_plan(doc, page):
    """A cheap look at a page: is this a floor plan at all?"""
    png = pdf_read.render_capped(doc, page, dpi=90, max_px=1400)
    if not mostly_white(png):
        return {"is_plan": False, "skipped": "a picture, not a drawing"}
    try:
        d = vc.ask_json_cached(TRIAGE_PROMPT, png, max_tokens=300)
    except Exception as e:
        return {"is_plan": None, "error": str(e)[:120]}
    out = dict(d.get("data") or {})
    out["cost"] = (d.get("usage") or {}).get("cost")
    return out


def local_bhk(doc, page):
    """The BHK printed in the page's own text layer, if it has one."""
    m = BHK_TEXT.findall(pdf_read.page_text(doc, page) or "")
    found = [int(x[0] if isinstance(x, tuple) else x) for x in m]
    return max(set(found), key=found.count) if found else None


def local_sizes(doc, page):
    """The bedroom sizes in the page's own text layer, read exactly and for free.

    This is a cross-check, not a source: a size is published only when two model reads agree on it.
    """
    boxes = pdf_read.local_sizes(doc, page)
    if not boxes:
        return []
    return [list(x) for x in plan_ocr.bedrooms_from_boxes(boxes)]


def page_has_drawing(doc, page):
    """Whether the page carries a picture big enough to be a plan drawing."""
    try:
        rect = doc[page].rect
        area = max(1.0, rect.width * rect.height)
        for info in doc[page].get_images(full=True):
            for r in doc[page].get_image_rects(info[0]):
                if r.get_area() / area > 0.35:
                    return True
    except Exception:
        pass
    return False


def find_plan_pages(doc, max_pages=40):
    """The pages of a document that look like a floor plan.

    A page with a text layer is judged by its own words, which costs nothing. A scanned page, or a
    page that is mostly a picture, is judged by the model, cheaply, at low resolution.
    """
    n = min(pdf_read.page_count(doc), max_pages)
    out = []
    for i in range(n):
        text = pdf_read.page_text(doc, i) or ""
        if len(text.strip()) > 40:
            if re.search(r"BED\s*ROOM|BEDROOM|CARPET|FLOOR\s*PLAN|UNIT\s*TYPE|SQ\.?\s*FT|SUPER\s*AREA", text, re.I):
                out.append(i)
                continue
            if not page_has_drawing(doc, i):
                continue
        t = page_is_plan(doc, i)
        if t.get("is_plan"):
            out.append(i)
    return out


def read_document(url, name=None, kind=None, max_pages=40, max_plan_pages=8, context=None):
    """Read one document: find the pages that look like a floor plan, then read each of them."""
    rec = {"name": name, "kind": kind, "url": url, "status": None, "pages": []}
    try:
        data = pdf_read.download(url, context=context)
    except Exception as e:
        rec["status"] = "download failed"
        rec["error"] = str(e)[:160]
        return rec
    if data[:4] != b"%PDF":
        rec["status"] = "not a pdf"
        return rec
    try:
        doc = pdf_read.open_pdf(data)
    except Exception as e:
        rec["status"] = "not a pdf"
        rec["error"] = str(e)[:120]
        return rec
    try:
        for i in find_plan_pages(doc, max_pages)[:max_plan_pages]:
            r = read_page(doc, i)
            r["bhk"] = local_bhk(doc, i)
            r["local_sizes"] = local_sizes(doc, i)
            rec["pages"].append(r)
        n = sum(len(p["flats"]) for p in rec["pages"])
        got = sum(len(f["bedrooms"]) for p in rec["pages"] for f in p["flats"])
        if got:
            rec["status"] = "read"
        elif n:
            rec["status"] = "plans found, no agreed sizes"
        else:
            rec["status"] = "no unit plans found"
    finally:
        doc.close()
    return rec


if __name__ == "__main__":
    import sys
    doc = pdf_read.open_pdf(sys.argv[1])
    for i in range(pdf_read.page_count(doc)):
        print(json.dumps(read_page(doc, i)))
