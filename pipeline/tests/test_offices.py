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
