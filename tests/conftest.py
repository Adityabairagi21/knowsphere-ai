"""Shared fixtures. The tests use the real embedding model and a real ChromaDB in a temporary folder.

Only Ollama is replaced, by a scripted model, so the tests are fast and always give the same result.
Tests marked `ollama` use the real server: pytest -m ollama
"""
import io

import docx
import pymupdf
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from accounts.models import User
from library import services
from library.models import Document
from rag.config import RagConfig


def make_pdf(*pages):
    pdf = pymupdf.open()
    for text in pages:
        pdf.new_page().insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=11)
    return pdf.tobytes()


def make_docx(*parts):
    """("heading", text) or ("text", text)"""
    document, buffer = docx.Document(), io.BytesIO()
    for kind, text in parts:
        document.add_heading(text, 1) if kind == "heading" else document.add_paragraph(text)
    document.save(buffer)
    return buffer.getvalue()


LEAVE = "Leave policy\n\nEvery permanent employee receives 21 days of paid annual leave in a year."
TRAVEL = "Travel policy\n\nThe limit for a hotel night is 7,500 rupees in large cities."


@pytest.fixture(autouse=True)
def storage(tmp_path, settings, monkeypatch):
    """Keep every test away from the real database of vectors and the real uploads."""
    settings.MEDIA_ROOT = tmp_path / "uploads"
    monkeypatch.setenv("KNOWSPHERE_CHROMA_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("KNOWSPHERE_OLLAMA_URL", "http://127.0.0.1:9")  # nothing listens here
    from django.core.cache import cache

    cache.clear()


@pytest.fixture
def config():
    return RagConfig.from_env()


class Inline:
    """Runs background work at once, so a test can look at the result."""

    def submit(self, function, *args):
        function(*args)


@pytest.fixture
def inline(monkeypatch):
    monkeypatch.setattr(services, "_worker", Inline())
    monkeypatch.setattr(services, "close_old_connections", lambda: None)
    monkeypatch.setattr(services.transaction, "on_commit", lambda function: function())


@pytest.fixture
def user(db):
    return User.objects.create_user("Asha", "asha@example.test", "a-long-password-1")


@pytest.fixture
def other(db):
    return User.objects.create_user("Ravi", "ravi@example.test", "a-long-password-2")


@pytest.fixture
def upload(inline):
    def run(owner, name="Leave.pdf", content=None):
        services.add_document(owner, SimpleUploadedFile(name, content or make_pdf(LEAVE)))
        return Document.objects.filter(owner=owner).latest("uploaded_at")

    return run


class FakeLLM:
    """Plays back prepared replies and remembers what it was asked."""

    def __init__(self, reply, supported=True):
        self.reply, self.supported, self.prompts, self.checked = reply, supported, [], []

    def stream(self, messages, limit=None):
        self.prompts.append(messages)
        yield from (self.reply[i:i + 7] for i in range(0, len(self.reply), 7))

    def complete(self, messages, limit=200, schema=None):
        self.checked.append(messages[-1]["content"])
        verdict = self.supported(messages[-1]["content"]) if callable(self.supported) else self.supported
        return '{"supported": %s}' % str(verdict).lower() if schema else "rewritten question"
