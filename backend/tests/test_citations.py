import pytest
from rest_framework.test import APIClient

from accounts.models import Role, User
from chat import rag
from chat.models import AnswerStatus, Citation, Message, QueryLog, QueryStatus
from documents.models import Document, DocumentChunk
from llm import client as llm


@pytest.mark.parametrize(
    "text, hits, expected_text, expected_order",
    [
        ("A [1]. B [3].", 3, "A [1]. B [2].", [1, 3]),
        ("B [3]. A [1].", 3, "B [1]. A [2].", [3, 1]),
        ("Razem [1, 3].", 3, "Razem [1, 2].", [1, 3]),
        ("Raz [2], dwa [2].", 3, "Raz [1], dwa [1].", [2]),
        ("Brak źródła [9].", 3, "Brak źródła.", []),
        ("Mieszane [1][9].", 3, "Mieszane [1].", [1]),
        ("Zero [0].", 3, "Zero.", []),
        ("Bez cytatu.", 3, "Bez cytatu.", []),
        ("Zakres [1-2].", 3, "Zakres [1-2].", []),
    ],
)
def test_resolve_citations(text, hits, expected_text, expected_order):
    assert rag.resolve_citations(text, hits) == (expected_text, expected_order)


@pytest.fixture
def student_client(db):
    client = APIClient()
    client.force_authenticate(User.objects.create_user("s@example.com", "pw123456", role=Role.STUDENT))
    return client


@pytest.fixture
def hits(db):
    """Trzy trafienia z różnych stron, jakby zwróciło je wyszukiwanie."""
    document = Document.objects.create(title="Regulamin studiów", file="pdfs/r.pdf")
    chunks = [
        DocumentChunk.objects.create(
            document=document, chunk_index=i, page=page, chapter=f"§ {page}", text=f"Treść {i}", chroma_id=f"c{i}"
        )
        for i, page in enumerate((3, 5, 8))
    ]
    return [{"chunk": chunk, "score": 0.9 - index / 10} for index, chunk in enumerate(chunks)]


def ask(client, monkeypatch, hits, model_answer):
    calls = []

    def fake_chat(messages, **kwargs):
        calls.append(messages)
        return llm.ChatResult(model_answer, 100, 20, "fake-chat")

    monkeypatch.setattr(rag, "retrieve", lambda question: hits)
    monkeypatch.setattr(llm, "chat", fake_chat)
    response = client.post("/api/ask/", {"question": "Ile ECTS?"}, format="json")
    assert response.status_code == 200
    return response.json(), calls


def test_only_cited_sources_are_saved_and_numbers_match_the_list(student_client, monkeypatch, hits):
    data, _ = ask(student_client, monkeypatch, hits, "Pierwsza zasada [3]. Druga zasada [1].")

    assert data["status"] == AnswerStatus.ANSWERED
    assert data["answer"] == "Pierwsza zasada [1]. Druga zasada [2]."
    assert [(s["page"], s["chapter"]) for s in data["sources"]] == [(8, "§ 8"), (3, "§ 3")]
    saved = Citation.objects.filter(message_id=data["message_id"]).order_by("position")
    assert [(c.position, c.page) for c in saved] == [(1, 8), (2, 3)]


def test_answer_without_citation_is_refused_and_has_no_sources(student_client, monkeypatch, hits):
    data, calls = ask(student_client, monkeypatch, hits, "To zależy od uczelni, nie podaję źródła.")

    assert len(calls) == 1  # model był wołany, ale jego odpowiedź nie dotarła do studenta
    assert data["status"] == AnswerStatus.REFUSED
    assert data["answer"] == rag.REFUSAL_TEXT and data["sources"] == []
    assert Citation.objects.count() == 0
    log = QueryLog.objects.get()
    assert log.status == QueryStatus.REFUSED and log.tokens_in == 100


def test_answer_with_only_nonexistent_citation_is_refused(student_client, monkeypatch, hits):
    data, _ = ask(student_client, monkeypatch, hits, "Tak, 30 ECTS [7].")

    assert data["status"] == AnswerStatus.REFUSED and data["sources"] == []
    assert Message.objects.get(pk=data["message_id"]).content == rag.REFUSAL_TEXT


def test_nonexistent_citation_is_dropped_but_valid_one_stays(student_client, monkeypatch, hits):
    data, _ = ask(student_client, monkeypatch, hits, "30 ECTS [2][9].")

    assert data["status"] == AnswerStatus.ANSWERED and data["answer"] == "30 ECTS [1]."
    assert [s["page"] for s in data["sources"]] == [5]


def test_history_returns_the_same_sources_as_the_answer(student_client, monkeypatch, hits):
    data, _ = ask(student_client, monkeypatch, hits, "Wynik [2].")

    detail = student_client.get(f"/api/conversations/{data['conversation_id']}/").json()
    assistant = [m for m in detail["messages"] if m["role"] == "assistant"][0]
    assert assistant["content"] == "Wynik [1]." and assistant["sources"] == data["sources"]


def test_prompt_demands_citation_numbers_from_the_sources_list():
    prompt = rag.SYSTEM_PROMPT
    assert "[1]" in prompt and "nie wymyślaj numerów" in prompt
