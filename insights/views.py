from django.http import Http404
from django.shortcuts import render

from . import services

RANGES = (7, 30, 90)


def dashboard(request):
    return render(request, "dashboard.html", {"totals": services.totals(request.user),
                                              "activity": services.recent_activity(request.user)})


def inspector(request):
    """Show a past question (?log=id), or let the user try a search."""
    config = request.user.rag_config()
    log, data = None, None
    if request.GET.get("log"):
        wanted = request.GET["log"]
        log = request.user.queries.filter(pk=wanted).first() if wanted.isdigit() else None
        if not log:
            raise Http404
        data = {"question": log.question, "processed": log.processed_question, "queries": log.queries,
                "candidates": log.candidates, "seconds": round(log.retrieval_time, 3),
                "status": services.STATUS_NAMES.get(log.answer_status, "")}
    return render(request, "inspector.html", {"log": log, "data": data, "recent": request.user.queries.all()[:15], "config": config})


def analytics(request):
    days = request.GET.get("days", "30")
    days = int(days) if days in map(str, RANGES) else 30
    return render(request, "analytics.html", {"data": services.analytics(request.user, days), "days": days, "ranges": RANGES})


def evaluation(request):
    result, comparison = services.evaluation_result("test.json"), services.evaluation_result("compare.json")
    return render(request, "evaluation.html", {"result": result, "comparison": comparison})
