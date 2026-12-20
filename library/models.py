import uuid

from django.conf import settings
from django.db import models


def upload_path(document, _filename):
    """Files are stored under a random name. The original name is only kept in the database."""
    return f"{document.owner_id}/{document.pk}.{document.file_type}"


class Document(models.Model):
    QUEUED, PROCESSING, READY, FAILED = "queued", "processing", "ready", "failed"
    STATUSES = [(QUEUED, "Waiting"), (PROCESSING, "Processing"), (READY, "Ready"), (FAILED, "Failed")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="documents")
    filename = models.CharField(max_length=200)
    file = models.FileField(upload_to=upload_path, max_length=200)
    file_type = models.CharField(max_length=4)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    status = models.CharField(max_length=10, choices=STATUSES, default=QUEUED)
    error = models.CharField(max_length=300, blank=True)
    warnings = models.JSONField(default=list, blank=True)
    page_count = models.PositiveIntegerField(null=True, blank=True)
    chunk_count = models.PositiveIntegerField(default=0)
    index_settings = models.JSONField(default=dict, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    indexed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]
        indexes = [models.Index(fields=["owner", "status"])]
        constraints = [models.UniqueConstraint(fields=["owner", "sha256"], name="one_copy_per_owner")]

    def __str__(self):
        return self.filename

    @staticmethod
    def settings_of(config):
        """The settings that decide how a document is stored. A change needs a new index."""
        return {"strategy": config.chunk_strategy, "size": config.chunk_size, "overlap": config.chunk_overlap,
                "model": config.embedding_model}


class DocumentChunk(models.Model):
    document = models.ForeignKey(Document, models.CASCADE, related_name="chunks")
    chunk_index = models.PositiveIntegerField()
    page_number = models.PositiveIntegerField(null=True, blank=True)
    section = models.CharField(max_length=150, blank=True)
    content = models.TextField()
    tokens = models.PositiveIntegerField(default=0)
    vector_id = models.CharField(max_length=64, db_index=True)

    class Meta:
        ordering = ["chunk_index"]
        constraints = [models.UniqueConstraint(fields=["document", "chunk_index"], name="one_chunk_per_position")]
