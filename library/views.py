from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render

from .api import MAX_UPLOAD_MB
from .models import Document

CONTENT_TYPES = {"pdf": "application/pdf", "txt": "text/plain; charset=utf-8"}


def documents(request):
    return render(request, "documents.html", {"max_mb": MAX_UPLOAD_MB})


def document_file(request, pk):
    """Send the original file, only to its owner. PDF and text open in the browser, Word files download."""
    document = get_object_or_404(Document, pk=pk, owner=request.user)
    try:
        handle = document.file.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    kind = CONTENT_TYPES.get(document.file_type, "application/octet-stream")
    response = FileResponse(handle, as_attachment=document.file_type == "docx", filename=document.filename, content_type=kind)
    # Nothing inside an uploaded file may run as part of this site.
    response["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; object-src 'self'"
    return response
