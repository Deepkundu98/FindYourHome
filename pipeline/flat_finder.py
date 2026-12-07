"""Find the separate flat layouts on a plan page from the ink of the drawing.

The model cannot be trusted to point at a flat: asked for the flats on a sheet it returned a tidy
3x2 grid of boxes whether or not that is where the flats are. The drawing itself can be read: a
flat is a dense patch of ink on a mostly empty sheet, and the flats on a sheet are separated by
white space.

So the code finds the patches and the model reads what is inside each one.
"""
import io


def _libs():
    """numpy and scipy, imported only when a page is actually read.

    The rest of the pipeline must be able to use this module's helpers without them.
    """
    import numpy
    from scipy import ndimage
    return numpy, ndimage

SCALE = 4          # the ink map is one cell per 4x4 pixels of the page
WINDOW = 8         # cells averaged when deciding how dense a patch is
DENSITY = 0.30     # a cell this dense is part of a drawing
MIN_AREA = 0.006   # a flat smaller than this is a label, not a layout
MAX_AREA = 0.50    # a patch bigger than this is the sheet, not a flat
MAX_ASPECT = 1.7   # a flat is roughly square; a patch much wider than it is tall is a row of flats


def ink_map(png_bytes, scale=SCALE):
    """True where the drawing puts ink, at 1/scale of the page."""
    np, _ = _libs()
    from PIL import Image
    im = Image.open(io.BytesIO(png_bytes)).convert("L")
    a = np.asarray(im)
    ink = a < 200
    h, w = ink.shape
    hh, ww = h // scale, w // scale
    ink = ink[:hh * scale, :ww * scale]
    return ink.reshape(hh, scale, ww, scale).any(axis=(1, 3))


def flat_boxes(png_bytes, scale=SCALE, window=WINDOW, density=DENSITY):
    """The flat layouts on a page, as (x0, y0, x1, y1) fractions of the page."""
    np, ndimage = _libs()
    ink = ink_map(png_bytes, scale)
    h, w = ink.shape
    mask = ndimage.uniform_filter(ink.astype(float), size=window) > density
    labels, n = ndimage.label(mask)
    boxes = []
    for i in range(1, n + 1):
        ys, xs = np.where(labels == i)
        if len(xs) == 0:
            continue
        x0, x1 = float(xs.min()) / w, float(xs.max() + 1) / w
        y0, y1 = float(ys.min()) / h, float(ys.max() + 1) / h
        area = (x1 - x0) * (y1 - y0)
        if area < MIN_AREA or area > MAX_AREA:
            continue
        if (x1 - x0) / max(1e-6, y1 - y0) > MAX_ASPECT or (y1 - y0) / max(1e-6, x1 - x0) > MAX_ASPECT:
            continue
        boxes.append((x0, y0, x1, y1))
    return sorted(boxes, key=lambda b: (round(b[1], 2), b[0]))


def crop_region(png_bytes, box, pad=0.06):
    """The picture of one flat, with a little margin so the outer walls are not cut off."""
    from PIL import Image
    im = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    W, H = im.size
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    x0 = max(0.0, x0 - bw * pad)
    y0 = max(0.0, y0 - bh * pad)
    x1 = min(1.0, x1 + bw * pad)
    y1 = min(1.0, y1 + bh * pad)
    return im.crop((int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)))


def region_png(crop):
    buf = io.BytesIO()
    crop.save(buf, "PNG", optimize=True)
    return buf.getvalue()
