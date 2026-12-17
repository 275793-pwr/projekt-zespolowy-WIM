import pytest

from config.celery import app


@pytest.fixture(autouse=True)
def celery_eager():
    """W testach zadania Celery wykonują się od razu w procesie testu (bez Redisa i workera)."""
    app.conf.task_always_eager = True
    yield
    app.conf.task_always_eager = False


@pytest.fixture(autouse=True)
def local_chroma(settings):
    """Testy zawsze używają lokalnej bazy Chroma (nie serwera z CHROMA_HOST, który może być w środowisku)."""
    settings.CHROMA_HOST = ""
