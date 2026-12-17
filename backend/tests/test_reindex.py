import math
import re
import zlib
from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from accounts.models import Role, User
from chat import rag
from chat.models import AnswerStatus, Citation, Conversation, Message, MessageRole
from documents import vectorstore
from documents.indexing import index_document
from documents.models import Document, DocumentChunk, DocumentStatus
from llm import client as llm

SAMPLE_PDF = Path(__file__).resolve().parent.parent / "eval" / "regulamin_studiow.pdf"


def fake_vector(text, dim=64):
    vector = [0.0] * dim
    for word in re.findall(r"\w+", text.lower()):
        vector[zlib.crc32(word.encode()) % dim] += 1
    norm = math.sqrt(sum(x * x for x in vector)) or 1
    return [x / norm for x in vector]


@pytest.fixture(autouse=True)
def isolated(settings, tmp_path, monkeypatch):
    settings.CHROMA_PATH = str(tmp_path / "chroma")
    settings.MEDIA_ROOT = str(tmp_path / "media")
    monkeypatch.setattr(llm, "embed", lambda texts, model=None: [fake_vector(t) for t in texts])


def client_for(role):
    user = User.objects.create_user(f"{role}@example.com", "pw123456", role=role)
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def admin_client(db):
    return client_for(Role.CORPUS_ADMIN)


@pytest.fixture
def document(admin_client):
    response = admin_client.post(
        "/api/documents/",
        {"title": "Regulamin", "file": SimpleUploadedFile("r.pdf", SAMPLE_PDF.read_bytes(), "application/pdf")},
        format="multipart",
    )
    assert response.status_code == 201 and response.json()["status"] == "ready"
    return Document.objects.get(pk=response.json()["id"])


def test_reindex_replaces_chunks_and_leaves_no_orphan_vectors(admin_client, document):
    old_ids = set(document.chunks.values_list("chroma_id", flat=True))
    assert old_ids

    response = admin_client.post(f"/api/documents/{document.id}/reindex/")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    new_ids = set(DocumentChunk.objects.filter(document=document).values_list("chroma_id", flat=True))
    assert new_ids and not (new_ids & old_ids)
    # w Chroma zostały tylko nowe wektory
    assert set(vectorstore.collection().get()["ids"]) == new_ids


def test_failed_reindex_keeps_old_index(admin_client, document, monkeypatch):
    old_ids = set(document.chunks.values_list("chroma_id", flat=True))

    def broken(texts, model=None):
        raise llm.LLMError("boom")

    monkeypatch.setattr(llm, "embed", broken)
    response = admin_client.post(f"/api/documents/{document.id}/reindex/")

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert set(document.chunks.values_list("chroma_id", flat=True)) == old_ids
    assert set(vectorstore.collection().get()["ids"]) == old_ids


def test_reindex_is_admin_only(db, document):
    assert client_for(Role.STUDENT).post(f"/api/documents/{document.id}/reindex/").status_code == 403
    assert APIClient().post(f"/api/documents/{document.id}/reindex/").status_code in (401, 403)


def test_reindex_unknown_document_is_404(admin_client):
    assert admin_client.post("/api/documents/00000000-0000-0000-0000-000000000000/reindex/").status_code == 404


def test_reindex_refused_while_processing(admin_client, document):
    Document.objects.filter(pk=document.pk).update(status=DocumentStatus.PROCESSING)
    assert admin_client.post(f"/api/documents/{document.id}/reindex/").status_code == 409


def test_stale_processing_status_does_not_block_reindex(admin_client, document):
    """Po awarii procesu status "processing" nie może blokować dokumentu na zawsze."""
    old = timezone.now() - timedelta(hours=2)
    Document.objects.filter(pk=document.pk).update(status=DocumentStatus.PROCESSING, updated_at=old)

    response = admin_client.post(f"/api/documents/{document.id}/reindex/")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_retried_indexing_does_not_duplicate_chunks_or_vectors(document):
    """Ponowne uruchomienie zadania na tym samym dokumencie zastępuje indeks, a nie dokłada drugi."""
    chunk_count = document.chunks.count()

    index_document(document)
    index_document(document)

    ids = set(document.chunks.values_list("chroma_id", flat=True))
    assert document.chunks.count() == chunk_count
    assert set(vectorstore.collection().get()["ids"]) == ids


def test_search_uses_only_ready_documents(document, settings):
    settings.SIMILARITY_THRESHOLD = 0.0
    assert rag.retrieve("regulamin studiów")

    for not_ready in (DocumentStatus.PROCESSING, DocumentStatus.FAILED, DocumentStatus.UPLOADED):
        Document.objects.filter(pk=document.pk).update(status=not_ready)
        assert rag.retrieve("regulamin studiów") == [], not_ready


def test_delete_removes_chunks_vectors_file_and_search_results(admin_client, document, settings):
    settings.SIMILARITY_THRESHOLD = 0.0
    path = Path(document.file.path)
    assert path.exists() and rag.retrieve("regulamin studiów")

    assert admin_client.delete(f"/api/documents/{document.id}/").status_code == 204

    assert not Document.objects.filter(pk=document.pk).exists()
    assert not DocumentChunk.objects.exists()
    assert vectorstore.collection().count() == 0
    assert not path.exists()
    assert rag.retrieve("regulamin studiów") == []


def test_delete_keeps_conversation_but_drops_its_citations_of_that_document(admin_client, document):
    """Przyjęta decyzja: źródło, którego już nie ma w korpusie, znika z historii; wiadomości zostają."""
    user = User.objects.get(email__startswith="corpus_admin")
    conversation = Conversation.objects.create(user=user, title="Pytanie")
    answer = Message.objects.create(
        conversation=conversation, role=MessageRole.ASSISTANT, content="Odpowiedź [1].", status=AnswerStatus.ANSWERED
    )
    chunk = document.chunks.first()
    Citation.objects.create(
        message=answer, document=document, chunk=chunk, position=1, page=chunk.page, excerpt=chunk.text[:50]
    )

    assert admin_client.delete(f"/api/documents/{document.id}/").status_code == 204

    assert Message.objects.filter(pk=answer.pk).exists()
    assert not Citation.objects.exists()


def test_student_cannot_manage_documents(db, document):
    student = client_for(Role.STUDENT)
    assert student.get("/api/documents/").status_code == 403
    assert student.delete(f"/api/documents/{document.id}/").status_code == 403
    assert Document.objects.filter(pk=document.pk).exists()
