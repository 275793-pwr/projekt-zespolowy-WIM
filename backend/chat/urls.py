from django.urls import path

from .views import AskView, ConversationDetailView, ConversationListView

urlpatterns = [
    path("ask/", AskView.as_view()),
    path("conversations/", ConversationListView.as_view()),
    path("conversations/<uuid:pk>/", ConversationDetailView.as_view()),
]
