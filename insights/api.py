from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from chat.api import QuestionSerializer, first_error
from library.services import ready_ids
from rag.errors import RagError
from rag.llm import OllamaClient
from rag.retrieval import retrieve

from .services import system_status


class Status(APIView):
    def get(self, request):
        return Response(system_status(request.user.rag_config()))


class Search(APIView):
    """Run only the search, without writing an answer. Nothing is stored."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ask"

    def post(self, request):
        data = QuestionSerializer(data=request.data)
        if not data.is_valid():
            return Response({"error": first_error(data)}, status=status.HTTP_400_BAD_REQUEST)
        config = request.user.rag_config()
        documents = ready_ids(request.user, data.validated_data.get("documents"))
        try:
            with OllamaClient(config) as llm:
                found = retrieve(config, data.validated_data["question"], request.user.pk, documents, llm=llm)
        except RagError as error:
            return Response({"error": str(error)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"question": found.question, "processed": found.processed, "queries": found.queries,
                         "seconds": round(found.seconds, 3), "threshold": config.threshold, "top_k": config.top_k,
                         "candidates": [c.as_dict() for c in found.candidates[:20]], "total": len(found.candidates)})
