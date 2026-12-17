import math
import re
import zlib
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from accounts.models import Role, User
from documents import indexing, vectorstore
from documents.models import Document, DocumentStatus
from documents.tasks import index_document_task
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
    settings.CELERY_BROKER_URL = "redis://broker.invalid:6379/0"  # tryb "w tle", bez prawdziwego Redisa
    monkeypatch.setattr(llm, "embed", lambda texts, model=None: [fake_vector(t) for t in texts])


@pytest.fixture
def queued(monkeypatch):
    """Zamiast wysyłać zadanie do Redisa zapisuje identyfikatory zakolejkowanych dokumentów."""
    ids = []
    monkeypatch.setattr(index_document_task, "delay", lambda document_id: ids.append(document_id))
    return ids


@pytest.fixture
def admin_client(db):
    client = APIClient()
    client.force_authenticate(User.objects.create_user("admin@example.com", "pw123456", role=Role.CORPUS_ADMIN))
    return client


def upload(client):
    return client.post(
        "/api/documents/",
        {"title": "Regulamin", "file": SimpleUploadedFile("r.pdf", SAMPLE_PDF.read_bytes(), "application/pdf")},
        format="multipart",
    )


def test_upload_returns_immediately_with_processing_status_and_queues_the_task(admin_client, queued):
    response = upload(admin_client)

    assert response.status_code == 201
    assert response.json()["status"] == "processing"
    document = Document.objects.get(pk=response.json()["id"])
    assert queued == [str(document.pk)]
    assert document.chunks.count() == 0  # nic nie zaindeksowano w żądaniu HTTP


def test_task_indexes_the_queued_document(admin_client, queued):
    document = Document.objects.get(pk=upload(admin_client).json()["id"])

    index_document_task(str(document.pk))

    document.refresh_from_db()
    assert document.status == DocumentStatus.READY and document.chunks.count() > 0


def test_task_is_safe_to_repeat_and_ignores_deleted_documents(admin_client, queued):
    document = Document.objects.get(pk=upload(admin_client).json()["id"])
    index_document_task(str(document.pk))
    first = document.chunks.count()

    Document.objects.filter(pk=document.pk).update(status=DocumentStatus.PROCESSING)  # ponowne dostarczenie zadania
    index_document_task(str(document.pk))

    ids = set(document.chunks.values_list("chroma_id", flat=True))
    assert document.chunks.count() == first
    assert set(vectorstore.collection().get()["ids"]) == ids
    document_id = str(document.pk)
    document.delete()
    index_document_task(document_id)  # brak błędu, gdy dokumentu już nie ma


def test_reindex_queues_the_task_and_second_request_gets_409(admin_client, queued):
    document = Document.objects.get(pk=upload(admin_client).json()["id"])
    index_document_task(str(document.pk))
    queued.clear()

    first = admin_client.post(f"/api/documents/{document.id}/reindex/")
    second = admin_client.post(f"/api/documents/{document.id}/reindex/")

    assert first.status_code == 202 and first.json()["status"] == "processing"
    assert second.status_code == 409
    assert queued == [str(document.pk)]  # drugie żądanie nie dołożyło zadania


def test_unavailable_broker_marks_document_failed_instead_of_leaving_it_processing(admin_client, monkeypatch):
    def broken(document_id):
        raise ConnectionError("redis down")

    monkeypatch.setattr(index_document_task, "delay", broken)

    response = upload(admin_client)

    assert response.status_code == 201 and response.json()["status"] == "failed"
    assert "kolejka" in response.json()["failure_reason"]


def test_unexpected_error_ends_in_failed_not_stuck_processing(admin_client, queued, monkeypatch):
    document = Document.objects.get(pk=upload(admin_client).json()["id"])

    def boom(document):
        raise RuntimeError("niespodzianka")

    monkeypatch.setattr(indexing, "_build_index", boom)
    index_document_task(str(document.pk))

    document.refresh_from_db()
    assert document.status == DocumentStatus.FAILED and "niespodzianka" in document.failure_reason


def test_without_broker_indexing_stays_synchronous(admin_client, settings):
    settings.CELERY_BROKER_URL = ""

    response = upload(admin_client)

    assert response.status_code == 201 and response.json()["status"] == "ready"
