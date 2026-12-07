import plan_reader


def test_a_photograph_is_not_a_sheet_of_paper():
    # a brochure photo: dark, no white paper around it
    from PIL import Image
    import io
    photo = Image.new("RGB", (200, 200), (120, 110, 100))
    buf = io.BytesIO()
    photo.save(buf, "PNG")
    assert not plan_reader.mostly_white(buf.getvalue())


def test_a_plan_sheet_is_paper():
    from PIL import Image
    import io
    sheet = Image.new("RGB", (400, 400), (255, 255, 255))
    for x in range(20, 380, 17):        # a few lines of drawing
        for y in range(20, 380):
            sheet.putpixel((x, y), (30, 30, 30))
    buf = io.BytesIO()
    sheet.save(buf, "PNG")
    assert plan_reader.mostly_white(buf.getvalue())


def test_a_mostly_blank_page_is_paper():
    from PIL import Image
    import io
    blank = Image.new("RGB", (300, 300), (255, 255, 255))
    buf = io.BytesIO()
    blank.save(buf, "PNG")
    assert plan_reader.mostly_white(buf.getvalue())
