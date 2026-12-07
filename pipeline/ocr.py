"""OCR dispatcher: pick a local OCR backend and read an image into text boxes.

The box contract is fixed: [(text, cx, cy, height, confidence)] with x, y in 0..1 of the whole
image, measured from the top-left. plan_ocr.bedrooms_from_boxes() pairs each printed size with the
room label beside it using nothing else.

Backends:
  vision   macOS's Vision framework, free and local, but macOS only.
  text     the text layer of a PDF page, read with PyMuPDF: free and exact, but only for pages that
           have one. A scanned plan has none, so it falls to the model reader, which is not a box
           backend: plan_reader reads a scanned plan semantically instead.

Which one is used is decided by the caller, not here: a local box is better than a model box, and a
model is the only thing that can read a scan.
"""
import sys


def backend(preferred=None):
    """Return the name of the backend to use."""
    if preferred:
        return preferred
    if sys.platform == "darwin":
        return "vision"
    return "text"


def ocr(path, backend_name=None):
    """Read an image into boxes. Raises when the chosen backend cannot run here."""
    name = backend(backend_name)
    if name == "vision":
        from ocr_vision import ocr as _ocr
        return _ocr(path)
    raise RuntimeError(f"no image OCR backend {name!r} on this platform")


def boxes_from_page(doc, page):
    """The boxes of one PDF page, read from its text layer. Empty for a scanned page."""
    from pdf_read import local_sizes
    return local_sizes(doc, page)


if __name__ == "__main__":
    for t in ocr(sys.argv[1]):
        print(f"{t[1]:.3f} {t[2]:.3f} {t[0]}")
