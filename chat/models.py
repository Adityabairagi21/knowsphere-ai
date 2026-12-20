from django.conf import settings
from django.db import models


class Conversation(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="conversations")
    title = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["user", "-updated_at"])]

    def __str__(self):
        return self.title


class Message(models.Model):
    USER, ASSISTANT = "user", "assistant"

    conversation = models.ForeignKey(Conversation, models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=[(USER, "User"), (ASSISTANT, "Assistant")])
    content = models.TextField()
    status = models.CharField(max_length=10, blank=True)
    checks = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]


class Citation(models.Model):
    """A retrieved passage that an answer used."""

    message = models.ForeignKey(Message, models.CASCADE, related_name="citations")
    document = models.ForeignKey("library.Document", models.SET_NULL, null=True, related_name="citations")
    number = models.PositiveSmallIntegerField()
    filename = models.CharField(max_length=200)
    page_number = models.PositiveIntegerField(null=True, blank=True)
    location = models.CharField(max_length=180)
    excerpt = models.TextField(blank=True)
    similarity = models.FloatField()

    class Meta:
        ordering = ["number"]


class QueryLog(models.Model):
    """What the search did for one question. The Retrieval Inspector and Analytics read it."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="queries")
    message = models.OneToOneField(Message, models.SET_NULL, null=True, related_name="query_log")
    question = models.TextField()
    processed_question = models.TextField(blank=True)
    queries = models.JSONField(default=list)
    candidates = models.JSONField(default=list)
    retrieved_chunks = models.PositiveIntegerField(default=0)
    answer_status = models.CharField(max_length=10)
    top_similarity = models.FloatField(null=True)
    retrieval_time = models.FloatField(default=0)
    generation_time = models.FloatField(default=0)
    response_time = models.FloatField(default=0)
    llm_model = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
        indexes = [models.Index(fields=["user", "-created_at"])]


def forget_document(document):
    """Remove the text of a deleted document from old answers' sources and from the search log."""
    document.citations.update(excerpt="")
    for log in QueryLog.objects.filter(user_id=document.owner_id).only("candidates").iterator():
        touched = [c for c in log.candidates if c["document_id"] == str(document.pk)]
        if touched:
            for candidate in touched:
                candidate["text"], candidate["deleted"] = "", True
            log.save(update_fields=["candidates"])
