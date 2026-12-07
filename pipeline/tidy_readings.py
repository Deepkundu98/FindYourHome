"""Tidy the reading files: one entry per document, and no societies with nothing in them.

A reading file holds what the model made of each document. The same document can end up in the
file more than once when a run is interrupted and restarted, so this keeps the first entry for
each document and drops the rest.
"""
import json
import pathlib

VERIFIED = pathlib.Path(__file__).resolve().parent.parent / "data" / "verified"


def tidy(path):
    d = json.loads(path.read_text(encoding="utf-8"))
    societies = d.get("societies") or {}
    before = sum(len(r.get("docs") or []) for r in societies.values())
    out = {}
    for sid, rec in societies.items():
        seen, docs = set(), []
        for doc in rec.get("docs") or []:
            key = doc.get("file") or doc.get("url")
            if key in seen:
                continue
            seen.add(key)
            docs.append(doc)
        if docs:
            out[sid] = {"docs": docs}
    after = sum(len(r["docs"]) for r in out.values())
    if before != after or len(out) != len(societies):
        path.write_text(json.dumps({"engine": d.get("engine"), "societies": out}, indent=0), encoding="utf-8")
    print(f"{path.name}: {before} -> {after} document entries, {len(societies)} -> {len(out)} societies")


for f in sorted(VERIFIED.glob("*-vlm-*.json")):
    tidy(f)
