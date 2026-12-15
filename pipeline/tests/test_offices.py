import json

import offices


def test_every_office_has_a_point_and_a_source():
    rows = offices.load()
    assert rows
    for r in rows:
        assert r["source"].startswith("https://www.openstreetmap.org/"), r
        assert -90 <= float(r["lat"]) <= 90 and -180 <= float(r["lng"]) <= 180, r
        assert r["name"] and r["city"] and r["id"], r


def test_ids_are_unique():
    rows = offices.load()
    assert len({r["id"] for r in rows}) == len(rows)


def test_each_built_city_has_offices():
    cities = {r["city"] for r in offices.load()}
    assert {"gurgaon", "noida", "greater-noida", "ghaziabad"} <= cities


def test_published_copy_matches_the_source():
    """The site reads the published copy, so it must never drift from data/offices.json."""
    published = json.loads((offices.WEB / "offices.json").read_text(encoding="utf-8"))
    assert published == offices.load()


def test_every_office_is_in_the_same_metro_as_its_city():
    """The app shows the offices of the metro a city is in, so an office must not disagree."""
    cfg = offices.cities()
    for r in offices.load():
        city = cfg[r["city"]]
        assert r["metro"] == city.get("metro", r["city"]), r


def test_the_app_keeps_every_published_office():
    """The rule the app uses to pick offices must never drop a row we published."""
    cfg = offices.cities()
    for r in offices.load():
        metro = cfg[r["city"]].get("metro", r["city"])
        assert (r.get("metro") or cfg[r["city"]].get("metro")) == metro, r


def _write_broken(rows):
    path = offices.ROOT / "cache" / "offices-broken.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


def test_a_row_without_a_metro_is_rejected():
    """A row that the app would drop must not reach the published file."""
    broken = dict(offices.load()[0])
    broken.pop("metro")
    try:
        offices.load(_write_broken([broken]))
    except SystemExit as e:
        assert "metro" in str(e)
    else:
        raise AssertionError("a row without a metro was accepted")


def test_a_row_in_the_wrong_metro_is_rejected():
    broken = dict(offices.load()[0])
    broken["metro"] = "somewhere-else"
    try:
        offices.load(_write_broken([broken]))
    except SystemExit as e:
        assert "metro" in str(e)
    else:
        raise AssertionError("a row in the wrong metro was accepted")
