import plan_ocr as pr


def test_only_bedrooms_are_kept():
    rooms = [
        {"label": "BEDROOM", "type": "bedroom", "size": "3050 X 3600"},
        {"label": "TOILET", "type": "toilet", "size": "1525 X 2100"},
        {"label": "DRAWING ROOM", "type": "living", "size": "3050 X 4850"},
    ]
    assert pr.bedrooms_from_rooms(rooms) == [(10.007, 11.811)]


def test_a_room_the_model_calls_a_bedroom_but_prints_as_a_toilet_is_dropped():
    rooms = [{"label": "TOILET", "type": "bedroom", "size": "3050 X 3600"}]
    assert pr.bedrooms_from_rooms(rooms) == []


def test_a_room_without_a_type_is_judged_by_its_label():
    rooms = [{"label": "MASTER BEDROOM", "size": "12'-0\" X 16'-0\""},
             {"label": "KITCHEN", "size": "10'-0\" X 12'-0\""}]
    assert pr.bedrooms_from_rooms(rooms) == [(12.0, 16.0)]


def test_an_impossible_size_is_rejected():
    # a 5 ft wide room is not a bedroom, it is a misread digit or the wrong room
    rooms = [{"label": "BEDROOM", "type": "bedroom", "size": "1525 X 2100"}]
    assert pr.bedrooms_from_rooms(rooms) == []


def test_two_reads_must_agree_before_a_size_is_published():
    a = [(10.007, 11.811), (10.007, 10.007)]
    b = [(10.007, 11.811), (10.007, 10.991)]
    # the first size is in both reads; the second is 3300 against 3050 and is not published
    assert pr.corroborate(a, b) == [(10.007, 11.811)]


def test_a_one_digit_difference_is_the_same_room():
    a = [(10.007, 11.811)]
    b = [(10.007, 12.008)]                                  # 3050 against 3100 is a misread digit
    assert pr.corroborate(a, b) == [(10.007, 11.811)]        # and the smaller of the two is published


def test_a_real_disagreement_is_not_published():
    a = [(10.007, 11.811)]
    b = [(11.154, 11.811)]                                  # 3050 against 3400 is not a misread digit
    assert pr.corroborate(a, b) == []


def test_the_published_size_is_never_the_larger_one():
    a = [(10.007, 11.811)]
    b = [(10.205, 12.008)]
    assert pr.corroborate(a, b) == [(10.007, 11.811)]


def test_one_size_cannot_carry_two_rooms():
    a = [(10.007, 11.811), (10.007, 11.811)]
    b = [(10.007, 11.811)]
    assert pr.corroborate(a, b) == [(10.007, 11.811)]


def test_bhk_is_read_from_the_printed_type():
    assert pr.bhk_from_text("3 BHK") == 3
    assert pr.bhk_from_text("4 BED ROOM") == 4
    assert pr.bhk_from_text("TYPE-I") is None
    assert pr.bhk_from_text(None) is None
