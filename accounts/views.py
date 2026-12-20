import hashlib

from django.contrib import messages
from django.contrib.auth import login, views
from django.contrib.auth.decorators import login_not_required
from django.core.cache import cache
from django.shortcuts import redirect, render

from library.models import Document
from rag.errors import LLMError
from rag.llm import OllamaClient

from .forms import LoginForm, RegisterForm, SettingsForm
from .models import USER_SETTINGS

MAX_FAILURES, LOCK_SECONDS = 5, 300


class LoginView(views.LoginView):
    """After 5 wrong passwords, an email address must wait 5 minutes on that connection."""

    template_name = "login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def _key(self):
        who = f"{self.request.POST.get('username', '').lower()}|{self.request.META.get('REMOTE_ADDR')}"
        return "login:" + hashlib.sha256(who.encode()).hexdigest()

    def post(self, request, *args, **kwargs):
        if cache.get(self._key(), 0) >= MAX_FAILURES:
            return render(request, self.template_name, {"form": LoginForm(request), "locked": True}, status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        cache.add(self._key(), 0, LOCK_SECONDS)
        cache.incr(self._key())
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete(self._key())
        return super().form_valid(form)


@login_not_required
def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        return redirect("dashboard")
    return render(request, "register.html", {"form": form})


def settings_page(request):
    config = request.user.rag_config()
    if request.method == "POST" and "reset" in request.POST:
        request.user.rag_settings = {}
        request.user.save(update_fields=["rag_settings"])
        messages.success(request, "The default settings are restored.")
        return redirect("settings")
    try:
        with OllamaClient(config) as llm:
            models = llm.models()
    except LLMError:
        models = None
    form = SettingsForm(request.POST or None, models=models or [], initial={k: getattr(config, k) for k in USER_SETTINGS})
    if request.method == "POST" and form.is_valid():
        request.user.rag_settings = form.changed_settings()
        request.user.save(update_fields=["rag_settings"])
        messages.success(request, "Settings saved.")
        return redirect("settings")
    outdated = [d for d in Document.objects.filter(owner=request.user, status=Document.READY) if d.index_settings != d.settings_of(config)]
    return render(request, "settings.html", {"form": form, "config": config, "models": models, "outdated": len(outdated),
                                             "changed": bool(request.user.rag_settings)})
