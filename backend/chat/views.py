import logging

from django.db.models import Max, Prefetch
from rest_framework import serializers
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from . import rag
from .models import Citation, Conversation, Message, MessageRole

logger = logging.getLogger(__name__)


class AskSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=2000)
    conversation_id = serializers.UUIDField(required=False)


class AskView(APIView):
    def post(self, request):
        serializer = AskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            data = rag.ask(
                request.user,
                serializer.validated_data["question"],
                serializer.validated_data.get("conversation_id"),
            )
        except Exception:  # student nigdy nie dostaje 500
            logger.exception("ask failed")
            data = {"message_id": None, "status": "error", "answer": rag.ERROR_TEXT, "sources": []}
        return Response(data)


def _source_json(citation):
    return {
        "document_title": citation.document.title,
        "page": citation.page,
        "chapter": citation.chapter,
        "excerpt": citation.excerpt,
    }


def _message_json(message):
    data = {"id": str(message.id), "role": message.role, "content": message.content}
    if message.role == MessageRole.ASSISTANT:
        data["status"] = message.status
        data["sources"] = [_source_json(c) for c in message.citations.all()]
    return data


class ConversationListView(APIView):
    """Rozmowy zalogowanego użytkownika, od najnowszej aktywności."""

    def get(self, request):
        conversations = (
            Conversation.objects.filter(user=request.user)
            .annotate(updated_at=Max("messages__created_at"))
            .order_by("-updated_at", "-created_at")
        )
        return Response(
            [
                {"id": str(c.id), "title": c.title, "updated_at": (c.updated_at or c.created_at).isoformat()}
                for c in conversations
            ]
        )


class ConversationDetailView(APIView):
    """Wiadomości rozmowy ze źródłami. Cudza lub nieistniejąca rozmowa to 404."""

    def get(self, request, pk):
        conversation = get_object_or_404(Conversation.objects.filter(user=request.user), pk=pk)
        citations = Prefetch("citations", queryset=Citation.objects.select_related("document").order_by("position"))
        messages = conversation.messages.prefetch_related(citations).order_by("created_at")
        return Response(
            {"id": str(conversation.id), "title": conversation.title, "messages": [_message_json(m) for m in messages]}
        )
