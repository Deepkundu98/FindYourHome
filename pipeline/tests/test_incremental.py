import json
import pathlib

import mb_crawl
import osm_fetch

ROOT = pathlib.Path(__file__).parent.parent


def card(mb_id, name="P"):
    return {"mb_id": mb_id, "name": name, "url": "https://example.invalid/" + mb_id}


def test_index_keeps_projects_the_portal_dropped():
    """A project the portal stops listing stays in the index: the list only grows."""
    old = [card("1", "One"), card("2", "Two")]
    fresh = [card("2", "Two"), card("3", "Three")]
    merged, new, updated = mb_crawl.merge_index(old, fresh)
    assert {p["mb_id"] for p in merged} == {"1", "2", "3"}
    assert [p["mb_id"] for p in new] == ["3"]
    assert updated == 0
    assert len(merged) >= len(old)


def test_index_refreshes_a_card_the_portal_lists_again():
    old = [card("1", "One")]
    fresh = [card("1", "One renamed"), card("2", "Two")]
    merged, new, updated = mb_crawl.merge_index(old, fresh)
    assert [p["name"] for p in merged if p["mb_id"] == "1"] == ["One renamed"]
    assert updated == 1 and [p["mb_id"] for p in new] == ["2"]


def test_empty_listing_keeps_the_index():
    """A blocked or empty listing must not empty the index."""
    old = [card("1"), card("2")]
    merged, new, updated = mb_crawl.merge_index(old, [])
    assert len(merged) == 2 and new == [] and updated == 0


def test_project_list_only_grows():
    old = [card("1")]
    fresh = [card("2")]
    merged = mb_crawl.merge_projects(old, fresh)
    assert {p["mb_id"] for p in merged} == {"1", "2"}


def test_fetch_keeps_the_cached_copy_when_the_portal_blocks():
    """A page that comes back unusable is dropped and the cached copy is kept."""
    calls = []

    class Fake:
        def __init__(self, html):
            self.html = html

        def read(self):
            return self.html.encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        calls.append(req.full_url)
        return Fake("<html>the portal is blocked</html>")

    old_open = mb_crawl.urllib.request.urlopen
    old_cache = mb_crawl._read_cache
    mb_crawl.urllib.request.urlopen = fake_urlopen
    mb_crawl._read_cache = lambda url: "<html>good cached page</html>"
    try:
        got = mb_crawl.fetch("https://example.invalid/list", refresh=True,
                              usable=mb_crawl._list_page_ok)
    finally:
        mb_crawl.urllib.request.urlopen = old_open
        mb_crawl._read_cache = old_cache
    assert got == "<html>good cached page</html>"
    assert calls  # it did ask the portal


def test_buildings_merge_keeps_every_footprint():
    def feat(osm):
        return {"type": "Feature", "properties": {"osm": osm}, "geometry": {"type": "Polygon", "coordinates": []}}

    old = [feat(1), feat(2)]
    fresh = [feat(2), feat(3)]
    merged = osm_fetch.merge_features(old, fresh)
    assert {f["properties"]["osm"] for f in merged} == {1, 2, 3}
    assert len(merged) >= len(old)


def test_the_incremental_command_never_calls_the_model():
    """The import command must not spend OpenRouter tokens on its own."""
    src = (ROOT / "incremental.py").read_text(encoding="utf-8")
    assert "vision_client" not in src and "ask_json" not in src
    # the reader is only reached through the explicit --read-plans flag
    assert "--read-plans" in src
