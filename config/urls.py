from django.contrib.auth.views import LogoutView
from django.urls import path

from accounts import views as accounts
from chat import api as chat_api
from chat import views as chat
from insights import api as insights_api
from insights import views as insights
from library import api as library_api
from library import views as library

urlpatterns = [
    path("login/", accounts.LoginView.as_view(), name="login"),
    path("register/", accounts.register, name="register"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("", insights.dashboard, name="dashboard"),
    path("documents/", library.documents, name="documents"),
    path("documents/<uuid:pk>/file/", library.document_file, name="document-file"),
    path("chat/", chat.chat, name="chat"),
    path("chat/<int:pk>/", chat.chat, name="conversation"),
    path("inspector/", insights.inspector, name="inspector"),
    path("analytics/", insights.analytics, name="analytics"),
    path("evaluation/", insights.evaluation, name="evaluation"),
    path("settings/", accounts.settings_page, name="settings"),
    path("api/status/", insights_api.Status.as_view(), name="api-status"),
    path("api/search/", insights_api.Search.as_view(), name="api-search"),
    path("api/documents/", library_api.Documents.as_view(), name="api-documents"),
    path("api/documents/reindex/", library_api.ReindexAll.as_view(), name="api-reindex-all"),
    path("api/documents/<uuid:pk>/", library_api.DocumentDetail.as_view(), name="api-document"),
    path("api/documents/<uuid:pk>/reindex/", library_api.Reindex.as_view(), name="api-reindex"),
    path("api/ask/", chat_api.Ask.as_view(), name="api-ask"),
    path("api/conversations/", chat_api.Conversations.as_view(), name="api-conversations"),
    path("api/conversations/<int:pk>/", chat_api.ConversationDetail.as_view(), name="api-conversation"),
]
