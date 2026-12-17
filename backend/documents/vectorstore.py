"""Dostęp do bazy wektorowej Chroma.

Z `CHROMA_HOST` (Docker Compose) API i worker łączą się z jednym serwerem Chroma, bo plik wbudowanej bazy (sqlite)
nie nadaje się do zapisu z dwóch procesów naraz. Bez `CHROMA_HOST` (testy, uruchomienie bez Dockera) baza jest lokalna.
"""
from functools import cache

import chromadb
from django.conf import settings


@cache
def _client(host, port, path):
    if host:
        return chromadb.HttpClient(host=host, port=port)
    return chromadb.PersistentClient(path=path)


def collection():
    client = _client(settings.CHROMA_HOST, settings.CHROMA_PORT, settings.CHROMA_PATH)
    return client.get_or_create_collection("chunks", metadata={"hnsw:space": "cosine"})


def delete_ids(ids):
    if ids:
        collection().delete(ids=list(ids))


def query(vector, k, document_ids=None):
    """Zwraca [(chroma_id, podobieństwo)], najlepsze pierwsze. podobieństwo = 1 - odległość kosinusowa.

    document_ids ogranicza szukanie do podanych dokumentów (pusta lista = brak wyników)."""
    chunks = collection()
    count = chunks.count()
    if count == 0 or document_ids is not None and not document_ids:
        return []
    where = {"document_id": {"$in": list(document_ids)}} if document_ids is not None else None
    result = chunks.query(query_embeddings=[vector], n_results=min(k, count), where=where)
    return [(chroma_id, 1.0 - distance) for chroma_id, distance in zip(result["ids"][0], result["distances"][0])]
