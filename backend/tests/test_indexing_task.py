"""Zadanie Celery indeksujące PDF: poprawny plik, skan, błąd embeddingów, brak dokumentu, awaria brokera."""
import io

import pytest
from django.core.files.base import ContentFile
from pypdf import PdfWriter

from documents import tasks, vectorstore
from documents.models import Document, DocumentStatus
from documents.views import enqueue_indexing
from llm import client as llm

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def isolated_storage(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    settings.CHROMA_PATH = str(tmp_path / "chroma")
    settings.CHROMA_HOST = ""
    vectorstore._client.cache_clear()


def _text_pdf(text):
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, xref))
    return out.getvalue()


def _blank_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _document(content):
    return Document.objects.create(title="test", file=ContentFile(content, name="test.pdf"))


@pytest.fixture
def fake_embeddings(monkeypatch):
    monkeypatch.setattr(llm, "embed", lambda texts: [[1.0, 0.0] for _ in texts])


def test_valid_pdf_becomes_ready(fake_embeddings):
    document = _document(_text_pdf("Regulamin studiow. Student ma prawo do urlopu dziekanskiego."))
    assert tasks.index_document_task(str(document.id)) == DocumentStatus.READY
    document.refresh_from_db()
    assert document.status == DocumentStatus.READY
    assert document.chunks.count() >= 1
    assert vectorstore.collection().count() == document.chunks.count()


def test_scan_without_text_fails_with_reason(fake_embeddings):
    document = _document(_blank_pdf())
    tasks.index_document_task(str(document.id))
    document.refresh_from_db()
    assert document.status == DocumentStatus.FAILED
    assert "skan" in document.failure_reason
    assert vectorstore.collection().count() == 0


def test_embedding_provider_error_fails_document(monkeypatch):
    def broken(texts):
        raise llm.LLMError("HTTP 503")

    monkeypatch.setattr(llm, "embed", broken)
    document = _document(_text_pdf("Tekst dokumentu o egzaminach i zaliczeniach"))
    tasks.index_document_task(str(document.id))
    document.refresh_from_db()
    assert document.status == DocumentStatus.FAILED
    assert "embedding" in document.failure_reason


def test_unexpected_crash_does_not_leave_document_processing(monkeypatch):
    def boom(texts):
        raise RuntimeError("niespodzianka")

    monkeypatch.setattr(llm, "embed", boom)
    document = _document(_text_pdf("Tekst dokumentu o egzaminach i zaliczeniach"))
    tasks.index_document_task(str(document.id))
    document.refresh_from_db()
    assert document.status == DocumentStatus.FAILED
    assert "niespodzianka" in document.failure_reason


def test_missing_document_is_skipped():
    assert tasks.index_document_task("00000000-0000-0000-0000-000000000000") == "missing"


def test_rerun_after_worker_restart_replaces_vectors(fake_embeddings):
    """Zadanie wróciło do kolejki po śmierci workera: drugi przebieg nie dubluje fragmentów ani wektorów."""
    document = _document(_text_pdf("Tekst dokumentu o egzaminach i zaliczeniach"))
    tasks.index_document_task(str(document.id))
    first = vectorstore.collection().count()
    tasks.index_document_task(str(document.id))
    assert vectorstore.collection().count() == first == document.chunks.count()


def test_broker_down_marks_document_failed(monkeypatch):
    def unreachable(*args, **kwargs):
        raise ConnectionError("redis down")

    monkeypatch.setattr(tasks.index_document_task, "delay", unreachable)
    document = _document(_text_pdf("Tekst dokumentu o egzaminach i zaliczeniach"))
    enqueue_indexing(document)
    document.refresh_from_db()
    assert document.status == DocumentStatus.FAILED
    assert "redis down" in document.failure_reason


def test_worker_start_requeues_only_processing_documents(monkeypatch):
    queued = []
    monkeypatch.setattr(tasks.index_document_task, "delay", queued.append)
    stuck = _document(b"x")
    stuck.status = DocumentStatus.PROCESSING
    stuck.save()
    ready = _document(b"y")
    ready.status = DocumentStatus.READY
    ready.save()
    tasks.requeue_interrupted_documents()
    assert queued == [str(stuck.id)]
    stuck.refresh_from_db()
    assert stuck.status == DocumentStatus.UPLOADED  # zwolniony, inaczej _claim odrzuciłby zadanie


def test_requeued_document_can_be_claimed_and_indexed(fake_embeddings, monkeypatch):
    document = _document(_text_pdf("Tekst dokumentu o egzaminach i zaliczeniach"))
    document.status = DocumentStatus.PROCESSING  # zostawiony przez zabitego workera
    document.save()
    monkeypatch.setattr(tasks.index_document_task, "delay", lambda _id: None)
    tasks.requeue_interrupted_documents()
    assert tasks.index_document_task(str(document.id)) == DocumentStatus.READY


def test_task_skips_document_already_being_indexed(fake_embeddings):
    document = _document(_text_pdf("Tekst dokumentu o egzaminach i zaliczeniach"))
    document.status = DocumentStatus.PROCESSING
    document.save()
    assert tasks.index_document_task(str(document.id)) == "busy"
