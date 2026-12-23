"""One page of a PDF as an image, so that a reviewer sees each value where it is printed."""

import pymupdf

from doc_service.app.extraction.native import read_pdf

RENDER_DPI = 130
MAX_SIDE = 2200
"""Longest side of the image, in pixels, whatever the page size."""


class PageNotFound(Exception):
    """The document has fewer pages."""


def page_png(data: bytes, number: int) -> bytes:
    """Page ``number`` (from 1) as a PNG, drawn as displayed (rotation applied).

    Raises ``ExtractionError`` when the file is not a readable PDF and ``PageNotFound`` when it
    has no such page.
    """
    pages = read_pdf(data).page_count
    if not 1 <= number <= pages:
        raise PageNotFound(number)
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        page = pdf[number - 1]
        scale = min(RENDER_DPI / 72, MAX_SIDE / max(page.rect.width, page.rect.height))
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")
