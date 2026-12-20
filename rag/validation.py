"""Checks made on an uploaded file before anything tries to read it."""
import re
import zipfile
from pathlib import Path

from .errors import DocumentError

ALLOWED_TYPES = ("pdf", "docx", "txt")
MAX_UNPACKED_DOCX = 200 * 1024 * 1024


def clean_filename(name):
    """Keep only a plain file name that is safe to show and store."""
    name = re.split(r"[\\/]", str(name))[-1]
    name = re.sub(r"[\x00-\x1f\x7f<>:\"|?*\u202a-\u202e\u2066-\u2069]", "", name).strip(". ")
    stem, dot, extension = name.rpartition(".")
    return f"{stem[:150]}{dot}{extension[:10]}" if dot else name[:150]


def file_type_of(name):
    extension = Path(name).suffix.lower().lstrip(".")
    if extension not in ALLOWED_TYPES:
        raise DocumentError("This file type is not supported. Upload a PDF, DOCX or TXT file.")
    return extension


def validate_file(path, file_type, max_bytes):
    """Compare the real content of the file with its extension."""
    path = Path(path)
    size = path.stat().st_size
    if size == 0:
        raise DocumentError("The file is empty.")
    if size > max_bytes:
        raise DocumentError(f"The file is larger than {max_bytes // (1024 * 1024)} MB.")
    with path.open("rb") as handle:
        head = handle.read(8192)
    if file_type == "pdf" and b"%PDF-" not in head[:1024]:
        raise DocumentError("This is not a valid PDF file.")
    if file_type == "docx":
        _validate_docx(path)
    if file_type == "txt" and b"\x00" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise DocumentError("This is not a plain text file.")


def _validate_docx(path):
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, OSError) as error:
        raise DocumentError("This DOCX file is damaged or is not a Word document.") from error
    if "word/document.xml" not in {entry.filename for entry in entries}:
        raise DocumentError("This DOCX file is damaged or is not a Word document.")
    if sum(entry.file_size for entry in entries) > MAX_UNPACKED_DOCX:
        raise DocumentError("This DOCX file is too large once unpacked.")
