"""Pages, API, access control and stored data, through Django's test client."""
import json

import pytest
from django.urls import reverse

from accounts.models import User
from chat import services as chat_services
from chat.models import Conversation, QueryLog
from library import services
from library.models import Document, DocumentChunk
from rag.vector_store import get_store

from .conftest import LEAVE, TRAVEL, FakeLLM, make_docx, make_pdf

PAGES = ["dashboard", "documents", "chat", "inspector", "analytics", "evaluation", "settings"]


def lines(response):
    return [json.loads(line) for line in b"".join(response.streaming_content).decode().splitlines()]


@pytest.fixture
def answers(monkeypatch):
    """Let the chat use a scripted model."""
    def use(reply, **options):
        llm = FakeLLM(reply, **options)
        real = chat_services.ask
        monkeypatch.setattr(chat_services, "ask", lambda *args: real(*args, llm=llm))
        return llm
    return use


def ask(client, question, **data):
    return client.post("/api/ask/", {"question": question, **data}, content_type="application/json")


# --- Accounts ---

def test_every_page_needs_an_account(client, db):
    for name in PAGES:
        response = client.get(reverse(name))
        assert response.status_code == 302 and response.url.startswith("/login/")
    for url in ("/api/documents/", "/api/conversations/", "/api/status/"):
        assert client.get(url).status_code == 403


def test_register_and_sign_in(client, db):
    data = {"username": "Asha", "email": "Asha@Example.test", "password": "a-long-password-1"}
    assert client.post("/register/", data).url == "/"
    user = User.objects.get()
    assert user.email == "asha@example.test" and user.password.startswith("pbkdf2_")
    client.logout()
    assert "already exists" in client.post("/register/", data).content.decode()
    assert "too common" in client.post("/register/", {**data, "email": "b@example.test", "password": "password"}).content.decode()
    assert client.post("/login/", {"username": "ASHA@example.test", "password": data["password"]}).url == "/"


def test_sign_in_locks_after_five_failures(client, user):
    wrong = {"username": user.email, "password": "wrong"}
    assert [client.post("/login/", wrong).status_code for _ in range(6)] == [200] * 5 + [429]
    assert client.post("/login/", {**wrong, "password": "a-long-password-1"}).status_code == 429


def test_all_pages_open(client, user, upload, answers):
    client.force_login(user)
    for _ in range(2):  # empty, then with data
        for name in PAGES:
            assert client.get(reverse(name)).status_code == 200, name
        upload(user, "Leave.pdf") if not user.documents.exists() else None
        answers("STATUS: ANSWERED\nEmployees receive 21 days [1].")
        lines(ask(client, "How many days of annual leave?"))
    assert client.get(f"/chat/{Conversation.objects.latest('pk').pk}/").status_code == 200
    assert client.get(f"/inspector/?log={QueryLog.objects.latest('pk').pk}").status_code == 200


# --- Documents ---

@pytest.mark.parametrize("name, content", [("a.pdf", make_pdf(LEAVE)), ("a.docx", make_docx(("heading", "Leave"), ("text", "21 days of leave."))), ("a.txt", b"21 days of leave.")])
def test_upload_indexes_the_document(client, user, upload, name, content):
    document = upload(user, name, content)
    assert (document.status, document.error) == ("ready", "")
    chunk = document.chunks.get()
    assert "21 days" in chunk.content and chunk.vector_id == f"{document.pk}:0"
    assert get_store(user.rag_config()).count_chunks(document.pk) == document.chunk_count == 1
    assert "a." not in document.file.name.split("/")[-1].replace(str(document.pk), "")


def test_upload_through_the_api(client, user, inline):
    from django.core.files.uploadedfile import SimpleUploadedFile as File

    client.force_login(user)
    content = make_pdf(LEAVE)
    assert client.post("/api/documents/", {"file": File("Leave.pdf", content)}).status_code == 201
    for file, message in ((File("Copy.pdf", content), "already in your library"), (File("a.exe", b"MZ"), "not supported"),
                          (File("b.pdf", b"not a pdf"), "not a valid PDF"), (None, "Choose a file")):
        response = client.post("/api/documents/", {"file": file} if file else {})
        assert response.status_code == 400 and message in response.json()["error"]
    [listed] = client.get("/api/documents/").json()
    assert listed["status"] == "ready" and listed["page_count"] == 1


def test_too_large_upload(client, user, inline, settings):
    from django.core.files.uploadedfile import SimpleUploadedFile as File

    settings.MAX_UPLOAD_BYTES = 10
    client.force_login(user)
    response = client.post("/api/documents/", {"file": File("a.txt", b"x" * 11)})
    assert response.status_code == 400 and "larger" in response.json()["error"]
    assert not any(p.is_file() for p in settings.MEDIA_ROOT.rglob("*"))


def test_empty_document_fails_with_a_reason(user, upload):
    document = upload(user, "empty.pdf", make_pdf(""))
    assert document.status == "failed" and "No text" in document.error


def test_delete_removes_everything(client, user, upload, answers, settings):
    document = upload(user)
    client.force_login(user)
    answers("STATUS: ANSWERED\nEmployees receive 21 days [1].")
    lines(ask(client, "How many days of annual leave?"))
    assert client.delete(f"/api/documents/{document.pk}/").status_code == 204
    assert not DocumentChunk.objects.exists() and not any(p.is_file() for p in settings.MEDIA_ROOT.rglob("*"))
    assert get_store(user.rag_config()).count_chunks(document.pk) == 0
    assert "21 days of paid" not in json.dumps(QueryLog.objects.get().candidates)
    message = client.get(f"/api/conversations/{Conversation.objects.get().pk}/").json()["messages"][1]
    assert message["citations"][0]["excerpt"] == "" and message["citations"][0]["document"] is None
    assert lines(ask(client, "How many days of annual leave?"))[-1]["message"]["status"] == "refused"


def test_reindex_uses_new_chunk_settings(client, user, upload):
    document = upload(user, "long.txt", " ".join(f"Sentence number {n} is here." for n in range(100)).encode())
    client.force_login(user)
    assert document.chunk_count == 1
    user.rag_settings = {"chunk_size": 100, "chunk_overlap": 10}
    user.save()
    assert client.get("/api/documents/").json()[0]["outdated"] is True
    assert client.post(f"/api/documents/{document.pk}/reindex/").status_code == 202
    document.refresh_from_db()
    assert document.chunk_count > 4 and get_store(user.rag_config()).count_chunks(document.pk) == document.chunk_count
    assert client.get("/api/documents/").json()[0]["outdated"] is False


def test_interrupted_documents_are_reported(client, user, upload):
    document = upload(user)
    Document.objects.filter(pk=document.pk).update(status="processing")
    client.force_login(user)
    assert "interrupted" in client.get("/api/documents/").json()[0]["error"]


def test_a_document_deleted_while_indexing_does_not_come_back(user, upload, monkeypatch):
    document = upload(user)
    real = services.index_document

    def slow(*args, **kwargs):
        result = real(*args, **kwargs)
        Document.objects.filter(pk=document.pk).delete()
        return result

    monkeypatch.setattr(services, "index_document", slow)
    services.index(document.pk)
    assert get_store(user.rag_config()).count_chunks(document.pk) == 0


# --- Chat ---

def test_answer_is_streamed_and_stored(client, user, upload, answers):
    document = upload(user)
    client.force_login(user)
    answers("STATUS: ANSWERED\nEmployees receive 21 days [1].")
    events = lines(ask(client, "How many days of annual leave?"))
    assert [e["type"] for e in events if e["type"] != "token"] == ["start", "stage", "stage", "stage", "answer"]
    message = events[-1]["message"]
    assert message["citations"][0]["document"] == str(document.pk) and message["citations"][0]["page"] == 1
    log = QueryLog.objects.get()
    assert (log.answer_status, log.retrieved_chunks) == ("answered", 1) and log.response_time > 0
    assert log.candidates[0]["selected"] and "21 days" in log.candidates[0]["text"]


def test_follow_up_uses_the_conversation(client, user, upload, answers):
    upload(user)
    client.force_login(user)
    llm = answers("STATUS: ANSWERED\nEmployees receive 21 days [1].")
    first = lines(ask(client, "How many days of annual leave?"))[0]["conversation"]
    assert llm.checked and "Conversation:" not in llm.checked[0]
    assert lines(ask(client, "And for staff?", conversation=first))[0]["conversation"] == first
    assert any("How many days of annual leave?" in p and "And for staff?" in p for p in llm.checked)
    assert Conversation.objects.get().messages.count() == 4


def test_bad_questions(client, user):
    client.force_login(user)
    assert ask(client, "  ").json()["error"] == "Write a question first."
    assert ask(client, "x" * 1001).status_code == 400
    assert ask(client, "hello", conversation=999).status_code == 404


def test_ollama_down_is_reported_in_the_chat(client, user, upload):
    upload(user)
    client.force_login(user)
    message = lines(ask(client, "How many days of annual leave?"))[-1]["message"]
    assert message["status"] == "error" and "Ollama is not running" in message["content"]
    status = {part["name"]: part["ok"] for part in client.get("/api/status/").json()}
    assert status["Ollama"] is False and status["Vector database"] is True


def test_questions_are_limited(client, user, answers):
    client.force_login(user)
    answers("")
    codes = []
    for _ in range(21):
        response = ask(client, "hello")
        codes.append(response.status_code)
        if response.streaming:
            lines(response)
    assert codes == [200] * 20 + [429]


def test_delete_conversation(client, user, answers):
    client.force_login(user)
    answers("")
    lines(ask(client, "hello"))
    pk = Conversation.objects.get().pk
    assert client.delete(f"/api/conversations/{pk}/").status_code == 204
    assert client.get("/api/conversations/").json() == []


# --- One user can never reach another user's data ---

def test_documents_are_private(client, user, other, upload, answers):
    secret = upload(other, "Secret.pdf", make_pdf(TRAVEL))
    upload(user)
    client.force_login(user)
    assert [d["filename"] for d in client.get("/api/documents/").json()] == ["Leave.pdf"]
    url = f"/api/documents/{secret.pk}/"
    assert [client.get(url).status_code, client.delete(url).status_code, client.post(f"{url}reindex/").status_code,
            client.get(f"/documents/{secret.pk}/file/").status_code] == [404] * 4
    for data in ({}, {"documents": [str(secret.pk)]}):
        found = client.post("/api/search/", {"question": "hotel limit per night", **data}, content_type="application/json").json()
        assert all(c["filename"] != "Secret.pdf" for c in found["candidates"])
    answers("STATUS: ANSWERED\nThe limit is 7,500 rupees [1].")
    assert "7,500" not in lines(ask(client, "What is the hotel limit?", documents=[str(secret.pk)]))[-1]["message"]["content"]
    assert Document.objects.filter(pk=secret.pk).exists()


def test_conversations_and_logs_are_private(client, user, other, upload, answers):
    upload(other)
    answers("STATUS: ANSWERED\nEmployees receive 21 days [1].")
    client.force_login(other)
    pk = lines(ask(client, "How many days of annual leave?"))[0]["conversation"]
    client.force_login(user)
    assert [client.get(f"/chat/{pk}/").status_code, client.get(f"/api/conversations/{pk}/").status_code, client.delete(f"/api/conversations/{pk}/").status_code,
            ask(client, "x", conversation=pk).status_code, client.get(f"/inspector/?log={QueryLog.objects.get().pk}").status_code] == [404] * 5


def test_security_headers_and_csrf(user, upload):
    from django.test import Client

    document = upload(user)
    client = Client(enforce_csrf_checks=True)
    client.force_login(user)
    assert client.delete(f"/api/documents/{document.pk}/").status_code == 403
    assert "script-src" not in client.get("/").headers["Content-Security-Policy"] and "default-src 'self'" in client.get("/").headers["Content-Security-Policy"]
    file = client.get(f"/documents/{document.pk}/file/")
    assert file.headers["Content-Type"] == "application/pdf" and file.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'none'" in file.headers["Content-Security-Policy"]
    file.close()


# --- Settings, analytics ---

def test_settings_are_saved_per_user(client, user, other):
    client.force_login(user)
    data = {"llm_model": user.rag_config().llm_model, "temperature": "0.1", "top_k": "3", "threshold": "0.4", "chunk_strategy": "overlap",
            "chunk_size": "400", "chunk_overlap": "50", "hybrid": "on", "query_rewrite": "on", "verify_answers": "on"}
    assert client.post("/settings/", data).status_code == 302
    user.refresh_from_db()
    assert user.rag_settings == {"top_k": 3, "threshold": 0.4, "chunk_strategy": "overlap", "chunk_size": 400, "chunk_overlap": 50}
    assert user.rag_config().top_k == 3 and other.rag_config().top_k == 5
    assert "more than half" in client.post("/settings/", {**data, "chunk_overlap": "300"}).content.decode()
    client.post("/settings/", {"reset": "1"})
    user.refresh_from_db()
    assert user.rag_settings == {}


def test_analytics_numbers(client, user, upload, answers):
    from insights.services import analytics

    upload(user)
    client.force_login(user)
    answers("STATUS: ANSWERED\nEmployees receive 21 days [1].")
    lines(ask(client, "How many days of annual leave?"))
    lines(ask(client, "Who painted the Mona Lisa?"))
    data = analytics(user, 7)
    assert (data["total"], data["found"], data["not_found"], data["answerable"], data["retrieval_success"]) == (2, 1, 1, 50, 50)
    assert data["questions"][-1] == 2 and data["usage"] == [{"filename": "Leave.pdf", "answers": 1}]
