"""Upload, index, re-index and delete documents."""
import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import IntegrityError, close_old_connections, transaction
from django.utils import timezone

from rag.errors import DocumentError, RagError
from rag.indexing import index_document
from rag.validation import clean_filename, file_type_of, validate_file
from rag.vector_store import get_store

from .models import Document, DocumentChunk

logger = logging.getLogger(__name__)
# One document at a time, so a large upload does not slow down questions.
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="index")
_active = set()  # documents this process is working on or has waiting


def add_document(user, upload):
    """Check and store an uploaded file, then index it in the background."""
    filename = clean_filename(upload.name)
    file_type = file_type_of(filename)
    if upload.size > settings.MAX_UPLOAD_BYTES:
        raise DocumentError(f"The file is larger than {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    digest = hashlib.sha256()
    for part in upload.chunks():
        digest.update(part)
    existing = Document.objects.filter(owner=user, sha256=digest.hexdigest()).first()
    if existing:
        raise DocumentError(f"This file is already in your library as “{existing.filename}”.")
    document = Document(owner=user, filename=filename, file_type=file_type, size=upload.size, sha256=digest.hexdigest())
    upload.seek(0)
    document.file.save(filename, upload, save=False)
    try:
        validate_file(document.file.path, file_type, settings.MAX_UPLOAD_BYTES)
        with transaction.atomic():
            document.save(force_insert=True)
    except IntegrityError as error:
        document.file.delete(save=False)
        raise DocumentError("This file is already in your library.") from error
    except DocumentError:
        document.file.delete(save=False)
        raise
    start_indexing(document)
    return document


def start_indexing(document):
    """Put a document in the queue. Asking twice has no effect."""
    if document.pk in _active:
        return
    _active.add(document.pk)
    Document.objects.filter(pk=document.pk).update(status=Document.QUEUED, error="")
    document.status, document.error = Document.QUEUED, ""
    transaction.on_commit(lambda: _worker.submit(_run, document.pk))


def _run(pk):
    close_old_connections()
    try:
        index(pk)
    finally:
        _active.discard(pk)
        close_old_connections()


def index(pk):
    """Index one document now, and record the result."""
    document = Document.objects.select_related("owner").filter(pk=pk).first()
    if not document:
        return
    Document.objects.filter(pk=pk).update(status=Document.PROCESSING)
    config = document.owner.rag_config()
    store = None
    try:
        store = get_store(config)
        result = index_document(config, document.file.path, owner_id=document.owner_id, document_id=pk,
                                filename=document.filename, file_type=document.file_type,
                                uploaded_at=document.uploaded_at.isoformat())
        with transaction.atomic():
            # The row is locked or gone: a document deleted in the meantime must not come back.
            if not Document.objects.select_for_update().filter(pk=pk).exists():
                store.delete_document(pk)
                return
            DocumentChunk.objects.filter(document_id=pk).delete()
            DocumentChunk.objects.bulk_create([
                DocumentChunk(document_id=pk, chunk_index=c.index, page_number=c.page, section=c.section,
                              content=c.text, tokens=c.tokens, vector_id=c.id) for c in result.chunks], batch_size=500)
            Document.objects.filter(pk=pk).update(
                status=Document.READY, error="", warnings=result.warnings, page_count=result.page_count,
                chunk_count=len(result.chunks), index_settings=Document.settings_of(config), indexed_at=timezone.now())
        logger.info("Indexed document %s: %s chunks", pk, len(result.chunks))
    except Exception as error:
        known = isinstance(error, RagError)
        if not known:
            logger.exception("Indexing document %s failed", pk)
        message = str(error) if known else "The document could not be processed. Try to index it again."
        if store:
            store.delete_document(pk)
        DocumentChunk.objects.filter(document_id=pk).delete()
        Document.objects.filter(pk=pk).update(status=Document.FAILED, error=message[:300], chunk_count=0)


def delete_document(document):
    """Remove the vectors first, so a deleted document can never appear in an answer."""
    from chat.models import forget_document

    get_store(document.owner.rag_config()).delete_document(document.pk)
    file = document.file
    with transaction.atomic():
        forget_document(document)
        document.delete()
    file.delete(save=False)


def mark_interrupted(user):
    """Documents that were being indexed when the server stopped would otherwise wait forever."""
    Document.objects.filter(owner=user, status__in=[Document.QUEUED, Document.PROCESSING]).exclude(
        pk__in=list(_active)).update(status=Document.FAILED, error="Processing was interrupted. Index the document again.")


def ready_ids(user, wanted=None):
    """Ids of this user's searchable documents. Ids of other people's documents are ignored."""
    documents = Document.objects.filter(owner=user, status=Document.READY)
    if wanted:
        documents = documents.filter(pk__in=wanted)
    return [str(pk) for pk in documents.values_list("pk", flat=True)]
