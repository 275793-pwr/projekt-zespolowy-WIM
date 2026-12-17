"""Indeksowanie w tle (Celery) z awaryjnym trybem synchronicznym.

Gdy ustawiono CELERY_BROKER_URL, indeksowanie idzie do kolejki, a żądanie HTTP wraca od razu ze statusem
"processing". Bez brokera (np. lokalnie bez Redisa) dokument indeksuje się w samym żądaniu, jak dotąd."""
import logging

from celery import shared_task
from django.conf import settings

from .indexing import IndexingBusy, claim_for_indexing, index_document
from .models import Document

logger = logging.getLogger(__name__)


@shared_task(name="documents.index_document", acks_late=True)
def index_document_task(document_id):
    """Zadanie jest bezpieczne do powtórzenia: ponowne uruchomienie zastępuje indeks, nie dubluje go.

    Status "processing" ustawia ten, kto zakolejkował zadanie (start_indexing), więc tu tylko indeksujemy."""
    document = Document.objects.filter(pk=document_id).first()
    if document is None:  # usunięty po zakolejkowaniu
        logger.info("document %s no longer exists, skipping", document_id)
        return
    index_document(document, claimed=True)


def background_enabled():
    return bool(settings.CELERY_BROKER_URL)


def start_indexing(document):
    """Rozpoczyna indeksowanie. Zwraca True, gdy poszło do kolejki, False, gdy wykonano je od razu.

    Rzuca IndexingBusy, gdy dokument jest już indeksowany."""
    if not background_enabled():
        index_document(document)
        return False
    if not claim_for_indexing(document):
        raise IndexingBusy(str(document.pk))
    try:
        index_document_task.delay(str(document.pk))
    except Exception:  # broker niedostępny: nie zostawiamy dokumentu w "processing" bez zadania
        logger.exception("could not enqueue indexing")
        document.status = "failed"
        document.failure_reason = "Nie udało się zakolejkować indeksowania (kolejka niedostępna). Spróbuj ponownie."
        document.save(update_fields=["status", "failure_reason", "updated_at"])
    return True
