"""Zadania Celery. Indeksowanie PDF działa w workerze, żeby nie blokować API i czatu."""
import logging

from celery import shared_task
from celery.signals import worker_ready

from .indexing import fail_document, index_document
from .models import Document, DocumentStatus

logger = logging.getLogger(__name__)


@shared_task(name="documents.index_document", acks_late=True, reject_on_worker_lost=True)
def index_document_task(document_id):
    """Indeksuje dokument o podanym id.

    `acks_late` + `reject_on_worker_lost`: gdy worker padnie w trakcie (restart, OOM), zadanie wraca do kolejki
    i jest wykonane od nowa. To bezpieczne, bo `index_document` jest idempotentne (zastępuje stare fragmenty).
    """
    try:
        document = Document.objects.get(pk=document_id)
    except Document.DoesNotExist:
        logger.warning("indexing task: document %s no longer exists, skipping", document_id)
        return "missing"

    logger.info("indexing task started: document=%s title=%r", document.id, document.title)
    try:
        index_document(document)
    except Exception as error:  # nieoczekiwany błąd: dokument nie może zostać w „przetwarzanie” na zawsze
        logger.exception("indexing task crashed: document=%s", document.id)
        fail_document(document, f"Nieoczekiwany błąd indeksowania: {error}")
        return DocumentStatus.FAILED
    logger.info("indexing task finished: document=%s status=%s", document.id, document.status)
    return document.status


@worker_ready.connect
def requeue_interrupted_documents(**kwargs):
    """Po starcie workera zleca ponownie dokumenty zostawione w „przetwarzanie”.

    Gdy kontener workera zostanie zabity (SIGKILL, OOM, restart serwera), Redis nie wie, że zadanie przepadło, i oddaje je
    dopiero po `visibility_timeout`. Bez tego dokument wisiałby w „przetwarzanie” przez godzinę. Zakładamy jeden worker
    (jak w docker-compose); przy kilku workerach wystarczy, że jeden z nich to zrobi, bo indeksowanie jest idempotentne.
    """
    ids = [str(pk) for pk in Document.objects.filter(status=DocumentStatus.PROCESSING).values_list("pk", flat=True)]
    for document_id in ids:
        logger.warning("worker started: re-queuing interrupted document %s", document_id)
        index_document_task.delay(document_id)
