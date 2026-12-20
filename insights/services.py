"""Numbers for the dashboard, the analytics page and the system status."""
import json
from datetime import timedelta
from pathlib import Path

import pandas as pd
from django.conf import settings
from django.db.models import Count, Sum
from django.utils import timezone

from chat.models import Citation, QueryLog
from library.models import Document
from rag.errors import RagError
from rag.llm import OllamaClient
from rag.pipeline import SUPPORTED
from rag.vector_store import get_store

STATUS_NAMES = {"answered": "Answered", "partial": "Partly answered", "conflict": "Conflicting sources",
                "clarify": "Asked back", "refused": "Not in the documents", "error": "Error"}


def system_status(config):
    """Check the parts the application needs. Quick, because the dashboard calls it."""
    try:
        with OllamaClient(config) as llm:
            installed = llm.models()
            ready = llm.has_model(installed)
        model = {"ok": ready, "detail": config.llm_model if ready else f"Run: ollama pull {config.llm_model}"}
        ollama = {"ok": True, "detail": "Running"}
    except RagError as error:
        ollama, model = {"ok": False, "detail": str(error)}, {"ok": False, "detail": config.llm_model}
    try:
        store = {"ok": True, "detail": f"{get_store(config).collection.count():,} vectors stored"}
    except Exception:
        store = {"ok": False, "detail": "ChromaDB could not be opened."}
    return [{"name": "Ollama", **ollama}, {"name": "Language model", **model}, {"name": "Vector database", **store},
            {"name": "Embedding model", "ok": True, "detail": config.embedding_model.split("/")[-1]}]


def totals(user):
    documents = Document.objects.filter(owner=user, status=Document.READY)
    return {"documents": documents.count(), "chunks": documents.aggregate(n=Sum("chunk_count"))["n"] or 0,
            "questions": user.queries.count()}


def recent_activity(user, limit=8):
    items = [{"kind": "document", "text": d.filename, "detail": d.get_status_display(), "when": d.uploaded_at, "log": None}
             for d in Document.objects.filter(owner=user)[:limit]]
    items += [{"kind": "question", "text": q.question, "detail": STATUS_NAMES.get(q.answer_status, ""),
               "when": q.created_at, "log": q.pk} for q in user.queries.all()[:limit]]
    return sorted(items, key=lambda item: item["when"], reverse=True)[:limit]


def analytics(user, days):
    """Figures for the last `days` days. Errors are counted, but left out of the quality figures."""
    first = timezone.localdate() - timedelta(days=days - 1)
    rows = list(QueryLog.objects.filter(user=user, created_at__date__gte=first).values(
        "created_at", "answer_status", "retrieved_chunks", "retrieval_time", "generation_time", "response_time"))
    frame = pd.DataFrame(rows, columns=["created_at", "answer_status", "retrieved_chunks", "retrieval_time",
                                        "generation_time", "response_time"])
    frame["day"] = [timezone.localtime(moment).date() for moment in frame["created_at"]]
    labels = [first + timedelta(days=n) for n in range(days)]
    per_day = frame.groupby("day").size()
    valid = frame[frame["answer_status"] != "error"]
    time_per_day = valid.groupby("day")["response_time"].mean()
    counts = frame["answer_status"].value_counts()
    total = len(valid)
    usage = (Citation.objects.filter(message__conversation__user=user, message__created_at__date__gte=first)
             .values("filename").annotate(answers=Count("message", distinct=True)).order_by("-answers", "filename")[:8])
    return {
        "total": len(frame), "valid": total,
        "retrieval_success": round(100 * (valid["retrieved_chunks"] > 0).mean()) if total else None,
        "answerable": round(100 * valid["answer_status"].isin(SUPPORTED).mean()) if total else None,
        "average_seconds": round(float(valid["response_time"].mean()), 1) if total else None,
        "days": [day.strftime("%d %b") for day in labels],
        "questions": [int(per_day.get(day, 0)) for day in labels],
        "seconds": [round(float(time_per_day[day]), 2) if day in time_per_day.index else None for day in labels],
        "statuses": [{"name": name, "key": key, "count": int(counts[key])} for key, name in STATUS_NAMES.items() if key in counts],
        "found": int((valid["retrieved_chunks"] > 0).sum()), "not_found": int((valid["retrieved_chunks"] == 0).sum()),
        "usage": list(usage),
        "split": {"retrieval": round(float(valid["retrieval_time"].mean()), 2), "generation": round(float(valid["generation_time"].mean()), 2)} if total else None,
    }


def evaluation_result(name):
    """A measured result from `python -m evaluation.run`, or None if it was never run."""
    path = Path(settings.BASE_DIR) / "evaluation" / "results" / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
