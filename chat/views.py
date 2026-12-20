from django.conf import settings
from django.shortcuts import get_object_or_404, render

from library.models import Document

from .models import Conversation
from .services import message_data


def chat(request, pk=None):
    conversation = get_object_or_404(Conversation, pk=pk, user=request.user) if pk else None
    messages = conversation.messages.select_related("query_log").prefetch_related("citations") if conversation else []
    documents = Document.objects.filter(owner=request.user, status=Document.READY)
    return render(request, "chat.html", {
        "conversation": conversation,
        "conversations": Conversation.objects.filter(user=request.user)[:100],
        "documents": documents,
        "max_length": settings.MAX_QUESTION_LENGTH,
        "data": {"conversation": pk, "messages": [message_data(m) for m in messages]},
    })
