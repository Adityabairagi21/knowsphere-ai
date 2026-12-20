"""Run a question through the RAG engine and store the result."""
import logging

from django.db import transaction

from library.services import ready_ids
from rag.pipeline import ERROR, SUPPORTED, Answer, ask

from .models import Citation, Conversation, Message, QueryLog

logger = logging.getLogger(__name__)
SNIPPET = 600
KEPT_CANDIDATES = 20
STOPPED = "The answer was stopped before it was complete."
FAILED = "Something went wrong while answering. Try again."


def start(user, question, conversation=None):
    """Store the question. Returns the conversation and the earlier messages that give it context."""
    if conversation is None:
        title = question if len(question) <= 80 else question[:77].rsplit(" ", 1)[0] + "..."
        conversation = Conversation.objects.create(user=user, title=title)
    earlier = conversation.messages.exclude(status=ERROR).order_by("-pk")[:4]
    history = [{"role": m.role, "content": m.content} for m in reversed(earlier)]
    Message.objects.create(conversation=conversation, role=Message.USER, content=question)
    conversation.save(update_fields=["updated_at"])
    return conversation, history


def answer_events(user, conversation, question, history, wanted_documents=None):
    """Yield dictionaries for the browser. The answer is stored even if the browser goes away."""
    yield {"type": "start", "conversation": conversation.pk, "title": conversation.title}
    config = user.rag_config()
    answer = None
    try:
        for event, value in ask(config, question, user.pk, ready_ids(user, wanted_documents), history):
            if event == "answer":
                answer = value
            else:
                yield {"type": event, "value": value}
    except GeneratorExit:
        store(user, conversation, question, Answer(ERROR, STOPPED), config)
        raise
    except Exception:
        logger.exception("Answering a question failed")
        answer = Answer(ERROR, FAILED)
    yield {"type": "answer", "message": message_data(store(user, conversation, question, answer, config))}


@transaction.atomic
def store(user, conversation, question, answer, config):
    message = Message.objects.create(conversation=conversation, role=Message.ASSISTANT, content=answer.text,
                                     status=answer.status, checks=answer.checks)
    Citation.objects.bulk_create([
        Citation(message=message, document_id=c["document_id"], number=c["number"], filename=c["filename"],
                 page_number=c["page"], location=c["location"], excerpt=c["context_text"], similarity=c["similarity"])
        for c in answer.citations])
    found = answer.retrieval
    candidates = [c.as_dict() for c in found.candidates[:KEPT_CANDIDATES]] if found else []
    for candidate in candidates:
        candidate.pop("context_text")
        candidate["text"] = candidate["text"][:SNIPPET]
    QueryLog.objects.create(
        user=user, message=message, question=question, processed_question=found.processed if found else "",
        queries=found.queries if found else [], candidates=candidates,
        retrieved_chunks=len(found.selected) if found else 0, answer_status=answer.status,
        top_similarity=max((c.similarity for c in found.candidates), default=None) if found else None,
        retrieval_time=found.seconds if found else 0, generation_time=answer.generation_seconds,
        response_time=answer.total_seconds, llm_model=config.llm_model)
    conversation.save(update_fields=["updated_at"])
    return message


def message_data(message):
    log = getattr(message, "query_log", None)
    return {
        "id": message.pk, "role": message.role, "content": message.content, "status": message.status,
        "grounded": message.status in SUPPORTED, "checks": message.checks,
        "created_at": message.created_at.isoformat(), "log": log.pk if log else None,
        "seconds": round(log.response_time, 1) if log else None,
        "citations": [{"number": c.number, "document": str(c.document_id) if c.document_id else None, "filename": c.filename,
                       "page": c.page_number, "location": c.location, "excerpt": c.excerpt, "similarity": c.similarity}
                      for c in message.citations.all()],
    }
