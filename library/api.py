from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from rag.errors import DocumentError

from . import services
from .models import Document


class DocumentSerializer(serializers.ModelSerializer):
    status_text = serializers.CharField(source="get_status_display")
    outdated = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = ["id", "filename", "file_type", "size", "status", "status_text", "error", "warnings", "page_count",
                  "chunk_count", "uploaded_at", "indexed_at", "outdated"]

    def get_outdated(self, document):
        """True when the chunk settings changed after the document was indexed."""
        return document.status == Document.READY and document.index_settings != self.context["index_settings"]


def serialize(user, documents, many=True):
    context = {"index_settings": Document.settings_of(user.rag_config())}
    return DocumentSerializer(documents, many=many, context=context).data


class Documents(APIView):
    parser_classes = [MultiPartParser, FormParser]
    throttle_scope = "upload"

    def get_throttles(self):
        return [ScopedRateThrottle()] if self.request.method == "POST" else []

    def get(self, request):
        services.mark_interrupted(request.user)
        return Response(serialize(request.user, Document.objects.filter(owner=request.user)))

    def post(self, request):
        upload = request.FILES.get("file")
        if not upload:
            return Response({"error": "Choose a file to upload."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            document = services.add_document(request.user, upload)
        except DocumentError as error:
            return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize(request.user, document, many=False), status=status.HTTP_201_CREATED)


class DocumentDetail(APIView):
    def get(self, request, pk):
        return Response(serialize(request.user, get_object_or_404(Document, pk=pk, owner=request.user), many=False))

    def delete(self, request, pk):
        services.delete_document(get_object_or_404(Document, pk=pk, owner=request.user))
        return Response(status=status.HTTP_204_NO_CONTENT)


class Reindex(APIView):
    def post(self, request, pk):
        document = get_object_or_404(Document, pk=pk, owner=request.user)
        services.start_indexing(document)
        return Response(serialize(request.user, document, many=False), status=status.HTTP_202_ACCEPTED)


class ReindexAll(APIView):
    """Index every document again, for example after the chunk size was changed."""

    def post(self, request):
        documents = Document.objects.filter(owner=request.user)
        for document in documents:
            services.start_indexing(document)
        return Response({"queued": len(documents)}, status=status.HTTP_202_ACCEPTED)


MAX_UPLOAD_MB = settings.MAX_UPLOAD_BYTES // (1024 * 1024)
