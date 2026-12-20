import json

from django.conf import settings
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import services
from .models import Conversation


class QuestionSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=settings.MAX_QUESTION_LENGTH, error_messages={
        "blank": "Write a question first.", "required": "Write a question first.",
        "max_length": f"The question is longer than {settings.MAX_QUESTION_LENGTH} characters."})
    conversation = serializers.IntegerField(required=False, allow_null=True)
    documents = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=200)


def first_error(serializer):
    errors = next(iter(serializer.errors.values()))
    return str(errors[0] if isinstance(errors, list) else "The request is not valid.")


class Ask(APIView):
    """Answer a question. The response is a stream with one JSON object per line."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ask"

    def post(self, request):
        data = QuestionSerializer(data=request.data)
        if not data.is_valid():
            return Response({"error": first_error(data)}, status=status.HTTP_400_BAD_REQUEST)
        conversation = None
        if data.validated_data.get("conversation"):
            conversation = get_object_or_404(Conversation, pk=data.validated_data["conversation"], user=request.user)
        question = data.validated_data["question"]
        conversation, history = services.start(request.user, question, conversation)
        events = services.answer_events(request.user, conversation, question, history, data.validated_data.get("documents"))
        response = StreamingHttpResponse(_lines(events), content_type="application/x-ndjson")
        response["Cache-Control"] = "no-store"
        response["X-Accel-Buffering"] = "no"
        return response


def _lines(events):
    try:
        for event in events:
            yield json.dumps(event, ensure_ascii=False) + "\n"
    finally:
        events.close()


class Conversations(APIView):
    def get(self, request):
        return Response([{"id": c.pk, "title": c.title, "updated_at": c.updated_at}
                         for c in Conversation.objects.filter(user=request.user)[:100]])


class ConversationDetail(APIView):
    def get(self, request, pk):
        conversation = get_object_or_404(Conversation, pk=pk, user=request.user)
        messages = conversation.messages.select_related("query_log").prefetch_related("citations")
        return Response({"id": conversation.pk, "title": conversation.title,
                         "messages": [services.message_data(m) for m in messages]})

    def delete(self, request, pk):
        get_object_or_404(Conversation, pk=pk, user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
