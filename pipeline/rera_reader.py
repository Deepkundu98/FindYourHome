"""The floor plans filed with the Uttar Pradesh RERA, and which of them can hold a bedroom.

usage: uv run --with pymupdf --with pillow --with numpy --with scipy python rera_reader.py noida
       -> data/verified/<city>-vlm-rera.json

Every society that filed a plan with the authority has its plan read here, so the room sizes in the
city's own approved drawings are on the map instead of "not checked yet".

Only documents that can hold a bedroom are sent to the model: a site plan, a layout plan, a podium
or a landscape plan never has one, and asking costs money and time for nothing. The rest are read
twice, and only a size both reads agree on is kept.

The run is resumable: every document that has been read is written out as it finishes, so an
interrupted run continues where it stopped.
"""
import argparse
import json
import pathlib
import re
import ssl

import plan_reader

ROOT = pathlib.Path(__file__).parent
DATA = ROOT.parent / "web" / "public" / "data"
VERIFIED = ROOT.parent / "data" / "verified"

# A document that can hold a bedroom.
FLOORISH = re.compile(r"floor|typical|typ[ _-]?floor|unit[ _-]?plan|flat[ _-]?plan|apartment[ _-]?plan|"
                       r"tower[ _-]?plan|villa|block[ _-]?plan|wing[ _-]?plan|drawing", re.I)
# A document that cannot: the site, the layout, the structure, the services, the paperwork.
NOT_BED = re.compile(r"site[ _-]?plan|layout|structure|landscape|open[ _-]?space|master[ _-]?plan|location|"
                     r"green[ _-]?space|fire[ _-]?fighting|sprinkler|water[ _-]?supply|drainage|sewage|sajra|"
                     r"podium|basement|community|club|amenity|stall|parking|stilt|terrace|machine[ _-]?room|"
                     r"service[ _-]?(floor|plan|room)|utility[ _-]?room|plant[ _-]?room|"
                     r"electrical|pump|transformer|gate[ _-]?house|security|approach|road|terrain|"
                     r"affidavit|letter|certificate|proforma|lease|title|khata|encumbrance|allotment|"
                     r"completion|commencement|environment|composite|survey|permission|sanction|approval|"
                     r"index|cover|schedule|statement|soil|analysis|report|map\b|drawing[ _-]?sheet", re.I)

CTX = ssl._create_unverified_context()   # up-rera.in serves an incomplete certificate chain


def wants_bedrooms(doc):
    """Whether a filed document is one that can hold a bedroom."""
    name = doc.get("file") or doc.get("name") or ""
    if NOT_BED.search(name):
        return False
    return bool(FLOORISH.search(name))


def documents(city):
    """The filed documents worth reading, for every society in the city."""
    data = json.loads((DATA / f"{city}.json").read_text(encoding="utf-8"))
    out = []
    for s in data["societies"]:
        for p in (s.get("rera_plans") or []):
            if p.get("kind") not in ("approved_plan", "brochure"):
                continue
            if not wants_bedrooms(p):
                continue
            out.append({"sid": s["id"], "name": p.get("name"), "kind": p.get("kind"),
                        "file": p.get("file"), "url": p["url"]})
    return out


def read_doc(doc):
    r = plan_reader.read_document(doc["url"], name=doc.get("name"), kind=doc.get("kind"),
                                   max_pages=30, max_plan_pages=6, context=CTX)
    r["file"] = doc.get("file")
    return doc["sid"], r


def main():
    import brochure_ocr
    ap = argparse.ArgumentParser()
    ap.add_argument("cities", nargs="+")
    ap.add_argument("--workers", type=int, default=14)
    ap.add_argument("--limit", type=int, default=0, help="read only this many documents (a calibration run)")
    args = ap.parse_args()
    for city in args.cities:
        brochure_ocr.run(city, documents(city), brochure_ocr.read_rera, f"{city}-vlm-rera.json",
                         args.workers, args.limit)


if __name__ == "__main__":
    main()
