"""PDF reading that behaves the same on macOS and on Windows.

poppler's pdftoppm and pdftotext are not installed on this machine, so PyMuPDF does the work:
it renders a page to an image, reads the text layer, and reports the resolution of the page's own
raster, which is the resolution worth reading a plan at.
"""
import io
import pathlib

import pymupdf

try:
    from PIL import Image
except ImportError:  # pragma: no cover - Pillow is a hard requirement of the plan reader
    Image = None


def open_pdf(src):
    """Open a PDF from bytes or from a path."""
    if isinstance(src, (bytes, bytearray)):
        return pymupdf.open(stream=bytes(src), filetype="pdf")
    return pymupdf.open(str(src))


def page_count(doc):
    return doc.page_count


def render(doc, page, dpi=150, clip=None):
    """PNG bytes of one page."""
    pix = doc[page].get_pixmap(dpi=int(dpi), clip=clip, alpha=False)
    return pix.tobytes("png")


MAX_RENDER_PX = 5120    # a sheet bigger than this is read at fewer pixels than it was drawn at


def render_capped(doc, page, dpi=150, max_px=MAX_RENDER_PX):
    """A page rendered at the given dpi, but never larger than the model can use.

    A few filed plans are sheets of several metres. Rendering one at its own resolution makes a
    picture of 100 megapixels, which no model reads any better and no machine wants to hold.
    """
    rect = doc[page].rect
    longest = max(rect.width, rect.height)
    if longest > 0:
        dpi = min(dpi, 72.0 * max_px / longest)
    return render(doc, page, dpi=max(12.0, dpi))


def page_text(doc, page):
    """The page's text layer, empty for a scanned or drawn page."""
    try:
        return doc[page].get_text()
    except Exception:
        return ""


def raster_size(doc, page):
    """(width, height) in pixels of the largest image on the page, or None for a page drawn in vectors."""
    best = None
    for info in doc[page].get_images(full=True):
        try:
            px = pymupdf.Pixmap(doc, info[0])
        except Exception:
            continue
        if best is None or px.width * px.height > best[0] * best[1]:
            best = (px.width, px.height)
    return best


def native_dpi(doc, page, cap=400, floor=72.0):
    """The dpi at which the page is drawn at its own raster resolution.

    A scanned plan is worth reading only at the resolution it was scanned at: rendering it higher
    invents pixels, rendering it lower throws away detail. A page drawn in vectors has no raster,
    so it is read at a fixed, legible resolution instead.
    """
    rect = doc[page].rect
    nat = raster_size(doc, page)
    if not nat or rect.width <= 0:
        return 150.0
    return float(min(cap, max(floor, 72.0 * nat[0] / rect.width)))


def _axis(total, tile, step, offset=0.0):
    """Tile start positions along one axis: full coverage, with the last tile ending at the edge."""
    if total <= tile:
        return [0]
    pos = list(range(0, total - tile, step))
    if pos[-1] + tile < total:
        pos.append(total - tile)
    if offset:
        pos = [min(total - tile, p + int(tile * offset)) for p in pos]
    return sorted(set(pos))


def tiles(png_bytes, tile=1024, overlap=0.12, offset=0.0):
    """Cut a page image into overlapping tiles.

    A whole page read degenerates: the model loops on the same room instead of walking the plan.
    Overlapping tiles give every room at least one whole view.

    The tile is sized in the page's own pixels on purpose. The model is given about 1000 tokens of
    image whatever the resolution, so a large tile is thrown away and a small one is sharp.
    """
    if Image is None:
        raise RuntimeError("Pillow is needed to tile a page: pip install pillow")
    im = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    w, h = im.size
    step = max(64, int(tile * (1 - overlap)))
    out = []
    for y0 in _axis(h, tile, step, offset):
        for x0 in _axis(w, tile, step, offset):
            box = (x0, y0, min(x0 + tile, w), min(y0 + tile, h))
            crop = im.crop(box)
            buf = io.BytesIO()
            crop.save(buf, "PNG", optimize=True)
            out.append({"png": buf.getvalue(), "box": box, "size": crop.size})
    return out


def binary(png_bytes, thresh=150, target=1024):
    """A picture reduced to black on white, which reads differently from the grey original.

    A dimension crossed by a line is ambiguous in grey: the line softens the digits and the model
    reads what a flat should look like. In black and white the line and the digits separate, and
    the same dimension is read correctly. Two reads of a plan that disagree are the point here, so
    the second read is made on this rendering.
    """
    if Image is None:
        return png_bytes
    im = Image.open(io.BytesIO(png_bytes)).convert("L")
    im = im.point(lambda p: 255 if p > thresh else 0).convert("RGB")
    return upscale_bytes(im, target)


def upscale_bytes(im, target=1024):
    buf = io.BytesIO()
    w, h = im.size
    if max(w, h) < target:
        s = target / max(w, h)
        im = im.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS)
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def upscale(png_bytes, target=1024):
    """A picture blown up so that the model reads it at a useful size.

    The provider gives an image about a thousand tokens whatever its size, and a small one is given
    fewer, so a cut-out that is small on the sheet reaches the model as a smudge. Enlarging it here
    costs nothing and gives the labels the room they need.
    """
    if Image is None:
        return png_bytes
    im = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    return upscale_bytes(im, target)


def local_sizes(doc, page):
    """Room sizes found in the page's own text layer, as the boxes the plan reader expects.

    A page with a text layer can be read for free and exactly, which is worth checking first: it
    costs nothing and it cannot misread a dimension.
    """
    try:
        words = doc[page].get_text("words")
    except Exception:
        return []
    w, h = doc[page].rect.width, doc[page].rect.height
    if not w or not h:
        return []
    out = []
    for x0, y0, x1, y1, text, block, line, word in words:
        out.append((text, (x0 + x1) / 2 / w, 1 - (y0 + y1) / 2 / h, (y1 - y0) / h, 1.0))
    return out


def download(url, timeout=120, limit=80_000_000, context=None):
    """Fetch a PDF over http(s). The UP RERA host has an incomplete certificate chain, so the
    caller may pass an unverified context."""
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"})
    if context is None:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(limit)
    with urllib.request.urlopen(req, timeout=timeout, context=context) as r:
        return r.read(limit)
