import rera_reader as rr


def test_a_floor_plan_is_worth_reading():
    assert rr.wants_bedrooms({"file": "PRJ15574Tower 1-4 Floor Plans.pdf"})
    assert rr.wants_bedrooms({"file": "PRJ4506TYPICAL FLOOR PLAN.pdf"})
    assert rr.wants_bedrooms({"file": "PRJ2126180 Sqyds Villa (Type 2)Floor Plans.pdf"})


def test_a_site_plan_is_not():
    assert not rr.wants_bedrooms({"file": "PRJ6831SITE MAP.pdf"})
    assert not rr.wants_bedrooms({"file": "PRJ6831LAYOUT PLAN.pdf"})
    assert not rr.wants_bedrooms({"file": "PRJ6831SITE PLAN.pdf"})


def test_the_paperwork_is_not():
    assert not rr.wants_bedrooms({"file": "PRJ6831project approval letter.pdf"})
    assert not rr.wants_bedrooms({"file": "PRJ6831Affidavit Form-B.pdf"})
    assert not rr.wants_bedrooms({"file": "PRJ6831Registry Document Own Land.pdf"})


def test_the_service_drawings_are_not():
    assert not rr.wants_bedrooms({"file": "PRJ7066Service Floor Plan -01.pdf"})
    assert not rr.wants_bedrooms({"file": "PRJ70662nd Basement Floor Plan.pdf"})
    assert not rr.wants_bedrooms({"file": "PRJ5489DRG-34 GROUND-PODIUM 1 - FLOOR PLAN.pdf"})


def test_a_document_with_no_hint_is_not_sent_to_the_model():
    assert not rr.wants_bedrooms({"file": "PRJ6831.pdf"})
