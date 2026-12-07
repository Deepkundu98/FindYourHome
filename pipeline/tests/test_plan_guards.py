import plan_ocr
import plan_reader


def test_a_cut_out_too_small_to_read_is_not_read_at_all():
    # a flat drawn small on a big sheet has labels a few pixels tall; the model completes those
    # from what a flat looks like rather than reading them
    class Crop:
        def __init__(self, size):
            self.size = size
    assert not plan_reader.legible(Crop((275, 167)))
    assert not plan_reader.legible(Crop((180, 420)))
    assert plan_reader.legible(Crop((340, 412)))
    assert plan_reader.legible(Crop((247, 345)))


def test_a_row_of_flats_is_not_one_flat():
    class Crop:
        def __init__(self, size):
            self.size = size
    assert not plan_reader.legible(Crop((1026, 511)))     # four flats side by side
    assert plan_reader.legible(Crop((628, 458)))          # one flat, drawn wide


def test_a_read_that_is_not_a_flat_is_rejected():
    # six bedrooms of exactly one size is a model that has stopped reading
    rooms = [{"label": f"BEDROOM {i}", "type": "bedroom", "size": "3050 X 3600"} for i in range(1, 7)]
    assert not plan_ocr.plausible(rooms)
    rooms = [{"label": "BEDROOM 1", "type": "bedroom", "size": "3050 X 3600"},
             {"label": "BEDROOM 2", "type": "bedroom", "size": "3050 X 3600"},
             {"label": "BEDROOM 3", "type": "bedroom", "size": "3050 X 3600"}]
    assert plan_ocr.plausible(rooms)


def test_two_kitchens_are_not_one_flat():
    rooms = [{"label": "KITCHEN", "type": "kitchen", "size": "8'-0\" X 10'-0\""},
             {"label": "KITCHEN", "type": "kitchen", "size": "8'-0\" X 10'-0\""}]
    assert not plan_ocr.plausible(rooms)


def test_a_flat_cannot_have_more_bedrooms_than_its_printed_type():
    rooms = [{"label": "BEDROOM", "type": "bedroom", "size": "10'-0\" X 12'-0\""} for _ in range(4)]
    assert not plan_ocr.plausible(rooms, "3 BHK")
    assert plan_ocr.plausible(rooms[:3], "3 BHK")


def test_a_plain_flat_passes():
    rooms = [{"label": "BEDROOM 1", "type": "bedroom", "size": "3050 X 3600"},
             {"label": "BEDROOM 2", "type": "bedroom", "size": "3050 X 3050"},
             {"label": "TOILET", "type": "toilet", "size": "1525 X 2150"},
             {"label": "KITCHEN", "type": "kitchen", "size": "1650 X 2450"},
             {"label": "DRAWING ROOM", "type": "living", "size": "3050 X 4880"}]
    assert plan_ocr.plausible(rooms, "TYPE-I")


def test_a_flat_is_whole_when_both_reads_found_the_same_bedrooms():
    agreed = [(10.007, 11.811), (10.007, 10.007)]
    whole, bhk = plan_ocr.whole_flat(agreed, agreed, agreed, None)
    assert whole and bhk == 2
    # the plan prints 3 BHK, but only two bedrooms were found: the flat was not read whole
    whole, bhk = plan_ocr.whole_flat(agreed, agreed, agreed, "3 BHK")
    assert not whole and bhk == 3
    # one read missed a bedroom: the flat was not read whole either
    whole, bhk = plan_ocr.whole_flat(agreed, agreed, agreed[:1], None)
    assert not whole


def test_the_reader_keeps_the_judging_helpers():
    # plan_reader re-exports the judging so the reader and the build judge alike
    assert plan_reader.plausible is plan_ocr.plausible
    assert plan_reader.whole_flat is plan_ocr.whole_flat
    assert plan_reader.corroborate is plan_ocr.corroborate
