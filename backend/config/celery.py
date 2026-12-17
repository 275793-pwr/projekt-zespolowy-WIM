"""Aplikacja Celery: worker uruchamiany jako `celery -A config worker` (osobny kontener, ten sam obraz)."""
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("config")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
