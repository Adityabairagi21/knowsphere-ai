import io
import zipfile

import docx
import pymupdf
import pytest
from docx.oxml import OxmlElement

from rag.chunking import chunk_segments, split_sentences, split_text
from rag.cleaning import clean_segments, clean_text
from rag.errors import DocumentError
from rag.extraction import extract
from rag.types import Segment
from rag.validation import clean_filename, file_type_of, validate_file

from .conftest import make_docx, make_pdf


def save(tmp_path, name, content):
    path = tmp_path / name
    path.write_bytes(content)
    return path


def words(text):
    return len(text.split())


# --- Extraction ---

def test_pdf_keeps_page_numbers(tmp_path):
    result = extract(save(tmp_path, "a.pdf", make_pdf("First page text", "Second page text")), "pdf")
    assert [(s.page, s.text) for s in result.segments] == [(1, "First page text"), (2, "Second page text")]
    assert result.page_count == 2


def test_docx_keeps_sections_lists_and_tables(tmp_path):
    document = docx.Document()
    document.add_heading("Leave", 1)
    document.add_paragraph("Twenty days.")
    document.add_heading("Limits", 1)
    table = document.add_table(1, 2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Hotel", "7,500"
    document.save(tmp_path / "a.docx")
    result = extract(tmp_path / "a.docx", "docx")
    assert [(s.section, s.text) for s in result.segments] == [("Leave", "Leave\n\nTwenty days."), ("Limits", "Limits\n\nHotel | 7,500")]
    assert all(s.page is None for s in result.segments), "Word files without saved page breaks have no page numbers"


def test_docx_uses_page_breaks_that_word_saved(tmp_path):
    document = docx.Document()
    document.add_paragraph("On page one.")
    document.add_paragraph("On page two.").runs[0]._element.insert(0, OxmlElement("w:lastRenderedPageBreak"))
    document.save(tmp_path / "a.docx")
    assert [s.page for s in extract(tmp_path / "a.docx", "docx").segments] == [1, 2]


@pytest.mark.parametrize("raw", ["Café ₹500".encode(), b"\xef\xbb\xbf" + "Café ₹500".encode(), "Café ₹500".encode("utf-16")])
def test_txt_encodings(tmp_path, raw):
    assert extract(save(tmp_path, "a.txt", raw), "txt").segments[0].text == "Café ₹500"


def test_empty_documents_are_refused(tmp_path):
    for name, content in (("a.pdf", make_pdf("")), ("a.docx", make_docx()), ("a.txt", b" \n ")):
        with pytest.raises(DocumentError, match="No text"):
            extract(save(tmp_path, name, content), name[2:])


def test_scanned_pdf_gets_a_clear_message(tmp_path):
    pdf = pymupdf.open()
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50), False)
    pdf.new_page().insert_image(pymupdf.Rect(50, 50, 200, 200), pixmap=picture)
    with pytest.raises(DocumentError, match="OCR"):
        extract(save(tmp_path, "a.pdf", pdf.tobytes()), "pdf")


def test_password_and_damaged_pdf(tmp_path):
    pdf = pymupdf.open(stream=make_pdf("secret"))
    locked = pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    with pytest.raises(DocumentError, match="password"):
        extract(save(tmp_path, "a.pdf", locked), "pdf")
    with pytest.raises(DocumentError):
        extract(save(tmp_path, "b.pdf", b"%PDF-1.7 broken"), "pdf")


# --- Upload validation ---

def test_file_content_must_match_the_extension(tmp_path):
    other_zip = io.BytesIO()
    with zipfile.ZipFile(other_zip, "w") as archive:
        archive.writestr("hello.txt", "hi")
    for name, content in (("a.pdf", b"MZ program"), ("a.docx", b"not a zip"), ("b.docx", other_zip.getvalue()),
                          ("a.txt", b"\x00\x01\x02"), ("c.txt", b"")):
        with pytest.raises(DocumentError):
            validate_file(save(tmp_path, name, content), name.split(".")[1], 1000)
    with pytest.raises(DocumentError, match="larger"):
        validate_file(save(tmp_path, "d.txt", b"a" * 2000), "txt", 1000)


def test_file_names():
    assert clean_filename("..\\..\\windows\\a<b>.pdf") == "ab.pdf"
    assert clean_filename("../../etc/passwd.txt") == "passwd.txt"
    with pytest.raises(DocumentError, match="not supported"):
        file_type_of("virus.exe")


# --- Cleaning ---

def test_cleaning_keeps_meaning():
    assert clean_text("H\u00a0 ello\u200b\x07  x² ± 0.5 °C\r\n\r\n\r\n\r\nEﬃcient") == "H ello x² ± 0.5 °C\n\nEfficient"
    assert clean_text("infor-\nmation") == "information"


def test_wrapped_lines_are_joined_but_lists_are_not():
    text = "This sentence was broken because the page was\nnot wide enough.\n- first item in the list\n- second item"
    assert clean_text(text) == "This sentence was broken because the page was not wide enough.\n- first item in the list\n- second item"
    assert clean_text("Every permanent employee gets paid leave. Leave is\n\ncredited monthly.").endswith("Leave is credited monthly.")


def test_repeated_headers_and_footers_are_removed():
    pages = [Segment(f"ACME Handbook\nText number {n} {'abc' * n}\nPage {n} of 4", page=n) for n in range(1, 5)]
    assert [s.text for s in clean_segments(pages)] == [f"Text number {n} {'abc' * n}" for n in range(1, 5)]


def test_empty_segments_are_dropped():
    assert clean_segments([Segment(" \n "), Segment("x")]) == [Segment("x")]


# --- Chunking ---

TEXT = "\n\n".join(f"Paragraph {p} begins here. " + " ".join(f"Sentence {p}-{n} has exactly six words." for n in range(6)) for p in range(8))


@pytest.mark.parametrize("strategy", ["fixed", "overlap", "paragraph"])
def test_chunks_respect_the_size_and_lose_nothing(strategy):
    chunks = split_text(TEXT, strategy, 60, 12, words)
    assert len(chunks) > 1
    assert all(words(chunk) <= 60 for chunk in chunks)
    assert set(TEXT.split()) == set(" ".join(chunks).split())


def test_overlap_repeats_whole_sentences():
    chunks = split_text(TEXT, "overlap", 60, 12, words)
    for before, after in zip(chunks, chunks[1:]):
        first = split_sentences(after)[0]
        assert first in before
        assert first.endswith((".", "here."))
    fixed = split_text(TEXT, "fixed", 60, 12, words)
    assert " ".join(fixed) == " ".join(TEXT.split()), "fixed chunks do not overlap"


def test_paragraphs_stay_whole_when_they_fit():
    paragraphs = TEXT.split("\n\n")
    chunks = split_text(TEXT, "paragraph", 100, 0, words)
    assert all(any(p in chunk for chunk in chunks) for p in paragraphs)


def test_a_huge_sentence_is_still_split():
    assert all(words(c) <= 50 for c in split_text("word " * 500, "paragraph", 50, 10, words))


def test_sentences_are_not_cut_at_abbreviations_or_decimals():
    assert split_sentences("Dr. Rao paid Rs. 4.5 lakh. It was late.") == ["Dr. Rao paid Rs. 4.5 lakh.", "It was late."]


def test_chunks_carry_their_metadata():
    segments = [Segment("One.", page=1), Segment("Two.", page=2)]
    chunks = chunk_segments(segments, "doc", "paragraph", 50, 0, words, filename="a.pdf", file_type="pdf", uploaded_at="now")
    assert [(c.id, c.page, c.index, c.filename, c.uploaded_at) for c in chunks] == [("doc:0", 1, 0, "a.pdf", "now"), ("doc:1", 2, 1, "a.pdf", "now")]
