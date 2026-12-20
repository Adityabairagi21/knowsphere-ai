"""Read text from PDF, DOCX and TXT files and keep track of where it came from."""
import logging

import docx
import pymupdf
from docx.oxml.ns import qn
from docx.table import Table

from .errors import DocumentError
from .types import Extraction, Segment

logger = logging.getLogger(__name__)
MAX_PAGES = 2000
EMPTY = "No text was found in this document."
SCANNED = (
    "This PDF contains only scanned images. Reading text from images (OCR) is not supported. "
    "Upload a PDF with selectable text."
)


def extract(path, file_type):
    """Return the text of a document, split into pages or sections."""
    reader = {"pdf": _extract_pdf, "docx": _extract_docx, "txt": _extract_txt}[file_type]
    try:
        result = reader(str(path))
    except DocumentError:
        raise
    except Exception as error:
        logger.warning("Could not read a %s file: %s", file_type, error)
        raise DocumentError("The file is damaged and could not be read.") from error
    if not any(segment.text.strip() for segment in result.segments):
        raise DocumentError(EMPTY)
    return result


def _extract_pdf(path):
    with pymupdf.open(path) as pdf:
        if pdf.needs_pass:
            raise DocumentError("This PDF is protected with a password. Remove the password and upload it again.")
        if len(pdf) > MAX_PAGES:
            raise DocumentError(f"This PDF has more than {MAX_PAGES} pages.")
        segments, image_only = [], []
        for number, page in enumerate(pdf, start=1):
            blocks = [block[4].strip() for block in page.get_text("blocks") if block[6] == 0]
            text = "\n\n".join(block for block in blocks if block)
            segments.append(Segment(text=text, page=number))
            if len(text) < 20 and page.get_images():
                image_only.append(number)
        if image_only and len(image_only) == len(segments):
            raise DocumentError(SCANNED)
        warnings = []
        if image_only:
            pages = ", ".join(map(str, image_only[:10])) + (" and more" if len(image_only) > 10 else "")
            warnings.append(f"Pages without selectable text were skipped: {pages}.")
        return Extraction(segments, page_count=len(segments), warnings=warnings)


def _extract_docx(path):
    """Word files have no fixed pages. Page numbers are kept only if Word saved its page breaks."""
    document = docx.Document(path)
    body = document.element.body
    saved_breaks = next(body.iter(qn("w:lastRenderedPageBreak")), None) is not None
    segments, lines, section, page, start_page = [], [], "", 1, 1

    def close():
        if any(line.strip() for line in lines):
            segments.append(Segment("\n\n".join(lines), start_page if saved_breaks else None, section))
        lines.clear()

    for item in document.iter_inner_content():
        if isinstance(item, Table):
            lines.append("\n".join(_row_text(row) for row in item.rows))
            page += sum(1 for _ in item._element.iter(qn("w:lastRenderedPageBreak")))
            continue
        breaks = sum(1 for _ in item._element.iter(qn("w:lastRenderedPageBreak")))
        text, style = item.text.strip(), (item.style.name or "").lower() if item.style else ""
        if breaks:
            close()
            page += breaks
            start_page = page
        if text and style.startswith(("heading", "title")):
            close()
            section, start_page = text[:150], page
            lines.append(text)
        elif text:
            lines.append(f"- {text}" if "list" in style else text)
    close()
    return Extraction(segments, page_count=page if saved_breaks else None)


def _row_text(row):
    cells = []
    for cell in row.cells:
        text = " ".join(cell.text.split())
        if not cells or text != cells[-1]:
            cells.append(text)
    return " | ".join(cells)


def _extract_txt(path):
    with open(path, "rb") as handle:
        raw = handle.read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
    parts = text.replace("\r\n", "\n").split("\f")
    if len(parts) == 1:
        return Extraction([Segment(text)])
    return Extraction([Segment(part, page=n) for n, part in enumerate(parts, 1)], page_count=len(parts))
