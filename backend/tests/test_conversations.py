from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role, User
from chat.models import AnswerStatus, Citation, Conversation, Message, MessageRole
from documents.models import Document, DocumentChunk


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def student(db):
    return User.objects.create_user("s@example.com", "pw123456", role=Role.STUDENT)


@pytest.fixture
def conversation(student):
    """Rozmowa z pytaniem i odpowiedzią, która ma jedno źródło."""
    document = Document.objects.create(title="Regulamin studiów", file="pdfs/r.pdf")
    chunk = DocumentChunk.objects.create(
        document=document, chunk_index=0, page=3, chapter="§ 9", text="Za semestr 30 ECTS.", chroma_id="c1"
    )
    conv = Conversation.objects.create(user=student, title="Ile ECTS?")
    Message.objects.create(conversation=conv, role=MessageRole.USER, content="Ile ECTS?")
    answer = Message.objects.create(
        conversation=conv, role=MessageRole.ASSISTANT, content="30 [1].", status=AnswerStatus.ANSWERED
    )
    Citation.objects.create(
        message=answer, document=document, chunk=chunk, position=1, page=3, chapter="§ 9", excerpt="Za semestr 30 ECTS."
    )
    return conv


def test_conversations_require_login(db):
    assert APIClient().get("/api/conversations/").status_code in (401, 403)


def test_list_returns_own_conversations(student, conversation):
    data = client_for(student).get("/api/conversations/").json()
    assert [c["id"] for c in data] == [str(conversation.id)]
    assert set(data[0]) == {"id", "title", "updated_at"}
    assert data[0]["title"] == "Ile ECTS?"


def test_detail_has_messages_in_order_with_sources(student, conversation):
    data = client_for(student).get(f"/api/conversations/{conversation.id}/").json()
    assert [m["role"] for m in data["messages"]] == ["user", "assistant"]
    user_message, assistant = data["messages"]
    assert "sources" not in user_message
    assert assistant["status"] == "answered"
    assert assistant["sources"] == [
        {"document_title": "Regulamin studiów", "page": 3, "chapter": "§ 9", "excerpt": "Za semestr 30 ECTS."}
    ]


def test_other_user_gets_404_and_empty_list(conversation):
    other = User.objects.create_user("x@example.com", "pw123456", role=Role.STUDENT)
    client = client_for(other)
    assert client.get("/api/conversations/").json() == []
    assert client.get(f"/api/conversations/{conversation.id}/").status_code == 404


def test_list_sorted_by_latest_message(student, conversation):
    newer = Conversation.objects.create(user=student, title="Druga")
    Message.objects.create(conversation=newer, role=MessageRole.USER, content="Druga")
    client = client_for(student)
    assert [c["title"] for c in client.get("/api/conversations/").json()] == ["Druga", "Ile ECTS?"]

    Message.objects.filter(conversation=conversation).update(created_at=timezone.now() + timedelta(minutes=5))
    assert [c["title"] for c in client.get("/api/conversations/").json()] == ["Ile ECTS?", "Druga"]
