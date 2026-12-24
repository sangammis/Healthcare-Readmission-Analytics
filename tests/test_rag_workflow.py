"""Exercise structured RAG without a database, model download or inference."""
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

from app.ollama import OllamaError


@pytest.fixture
def service(monkeypatch):
    embeddings = ModuleType("sentence_transformers")
    embeddings.CrossEncoder = object
    embeddings.SentenceTransformer = object
    monkeypatch.setitem(sys.modules, "sentence_transformers", embeddings)
    path = Path(__file__).resolve().parents[1] / "app/rag/service.py"
    spec = importlib.util.spec_from_file_location("rag_test_service", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "get_settings", lambda: SimpleNamespace(
        model_name="test", embedding_model="cached-model"))
    return module


def output(outcome="answered", answer="Supported answer", citations=None):
    return json.dumps({"version": "rag-v2", "outcome": outcome, "answer": answer,
                       "citations": ["C1"] if citations is None else citations})


def test_answer_resolves_server_side_sources(service, monkeypatch):
    chunks = [{"source": "guide.md", "chunk": 4, "content": "First passage"},
              {"source": "guide.md", "chunk": 8, "content": "Second passage"}]
    monkeypatch.setattr(service, "retrieve_chunks", lambda _: chunks)
    def generate(prompt, settings, schema):
        assert '"id": "C2"' in prompt and "guide.md" not in prompt
        assert schema["additionalProperties"] is False
        return {"response": output(citations=["C2"])}
    monkeypatch.setattr(service, "generate_structured", generate)
    result = service.ask_knowledge("Question")
    assert result["citations"] == [{"source": "guide.md", "chunk": 8}]
    assert result["answer"] == "Supported answer [guide.md#8]"
    assert result["llm_metrics"]["prompt_version"] == "rag-v2"


@pytest.mark.parametrize("answer", ["", " ", "Untrusted model text"])
def test_abstention_is_fixed_and_has_no_citations(service, monkeypatch, answer):
    monkeypatch.setattr(service, "retrieve_chunks", lambda _: [
        {"source": "guide", "chunk": 0, "content": "Architecture"}])
    monkeypatch.setattr(service, "generate_structured", lambda *args: {
        "response": output("insufficient_evidence", answer, [])})
    result = service.ask_knowledge("Unrelated question")
    assert result["answer"] == service.INSUFFICIENT_MESSAGE
    assert result["citations"] == []


def test_no_retrieval_does_not_generate(service, monkeypatch):
    monkeypatch.setattr(service, "retrieve_chunks", lambda _: [])
    monkeypatch.setattr(service, "generate_structured", lambda *args: pytest.fail("Unexpected inference"))
    assert service.ask_knowledge("Question")["citations"] == []


@pytest.mark.parametrize("raw", [
    output(citations=[]), output(citations=["C5"]), output(citations=["C1", "C1"]),
    output(citations=["C99"]), output(answer="Claim [fake.md#2]"),
    output(answer="Claim C9"), output(answer="   "),
    output("insufficient_evidence", "", ["C1"]),
    output("insufficient_evidence", "Untrusted model text", ["C1"]),
    "not JSON", "{}", '{"version":"rag-v2","version":"rag-v2"}',
    '{"version":"rag-v1","outcome":"answered","answer":"x","citations":["C1"]}',
    '{"version":"rag-v2","outcome":"answered","answer":"x","citations":["C1"],"extra":1}',
])
def test_invalid_output_is_502(service, monkeypatch, raw):
    monkeypatch.setattr(service, "retrieve_chunks", lambda _: [
        {"source": "guide", "chunk": 0, "content": "Passage"}])
    monkeypatch.setattr(service, "generate_structured", lambda *args: {"response": raw})
    with pytest.raises(OllamaError) as caught:
        service.ask_knowledge("Question")
    assert caught.value.status_code == 502


@pytest.mark.parametrize(("raw", "reason"), [
    ("private-prompt-and-output", "invalid_json"),
    (output(outcome="private-invalid-outcome"), "invalid_schema"),
    (output(citations=["C5"], answer="private-generated-text"), "invalid_citation"),
    (output("insufficient_evidence", "private-generated-text", ["C1"]), "unexpected_citations"),
    (output(answer="private-generated-text C9"), "inline_citation"),
])
def test_rejection_logs_only_sanitized_reason(service, caplog, raw, reason):
    with pytest.raises(OllamaError) as caught:
        service.parse_output(raw, {"C1": {"source": "private-source", "chunk": 0}})
    assert caught.value.status_code == 502
    assert f"RAG response rejected: {reason}" in caplog.text
    assert "private-" not in caplog.text


def test_missing_cached_embedding_fails_without_download(service, monkeypatch):
    calls = []
    def missing(*args, **kwargs):
        calls.append(kwargs)
        raise OSError("not cached")
    monkeypatch.setattr(service, "SentenceTransformer", missing)
    with pytest.raises(OllamaError) as caught:
        service._embedding_model()
    assert caught.value.status_code == 503
    assert calls[0]["local_files_only"] is True
    assert calls[0]["trust_remote_code"] is False


def test_timeout_propagates(service, monkeypatch):
    monkeypatch.setattr(service, "retrieve_chunks", lambda _: [
        {"source": "guide", "chunk": 0, "content": "Passage"}])
    def timeout(*args):
        raise OllamaError(504, "Local model generation timed out.")
    monkeypatch.setattr(service, "generate_structured", timeout)
    with pytest.raises(OllamaError) as caught:
        service.ask_knowledge("Question")
    assert caught.value.status_code == 504
