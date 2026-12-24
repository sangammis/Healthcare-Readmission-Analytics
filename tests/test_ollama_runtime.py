"""Local tests for bounded Ollama requests and failure handling."""
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock
import sys

import pytest
import requests
import yaml
from pydantic import ValidationError
from pathlib import Path

from app.config import Settings
from app.ollama import OllamaError, generate
from app.prompts import RAG_CONTEXT_MAX_CHARS, bounded_rag_context


def settings(**overrides):
    return Settings(_env_file=None, **overrides)


def test_compose_limits_and_model_readiness():
    compose = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "docker-compose.yml").read_text()
    )
    service = compose["services"]["ollama"]
    env = service["environment"]
    assert env["OLLAMA_NUM_PARALLEL"] == "1"
    assert env["OLLAMA_MAX_LOADED_MODELS"] == "1"
    assert env["OLLAMA_CONTEXT_LENGTH"] == "2048"
    assert env["OLLAMA_KEEP_ALIVE"] == "1m"
    assert service["mem_limit"] == "3g"
    assert service["healthcheck"]["test"][:3] == ["CMD", "ollama", "show"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"ollama_num_ctx": 2049},
        {"ollama_num_ctx": 511},
        {"ollama_num_predict": -1},
        {"ollama_keep_alive_seconds": -1},
        {"ollama_read_timeout_seconds": 0},
    ],
)
def test_runtime_settings_are_bounded(overrides):
    with pytest.raises(ValidationError):
        settings(**overrides)


def test_generation_sends_limits_and_timeouts(monkeypatch):
    response = Mock()
    response.json.return_value = {"response": "answer", "eval_count": 4}
    post = Mock(return_value=response)
    monkeypatch.setattr(requests, "post", post)
    config = settings(ollama_num_ctx=1024, ollama_keep_alive_seconds=30)
    assert generate("question", config)["eval_count"] == 4
    kwargs = post.call_args.kwargs
    assert kwargs["json"]["options"] == {"num_ctx": 1024, "num_predict": 256}
    assert kwargs["json"]["keep_alive"] == 30
    assert kwargs["json"]["stream"] is False
    assert kwargs["timeout"] == (5, 120)


@pytest.mark.parametrize(
    ("error", "status"),
    [(requests.Timeout(), 504), (requests.ConnectionError(), 503)],
)
def test_connection_failures_are_translated(monkeypatch, error, status):
    monkeypatch.setattr(requests, "post", Mock(side_effect=error))
    with pytest.raises(OllamaError) as caught:
        generate("question", settings())
    assert caught.value.status_code == status


@pytest.mark.parametrize(("upstream", "status"), [(404, 503), (429, 503), (500, 502)])
def test_upstream_status_is_translated(monkeypatch, upstream, status):
    response = requests.Response()
    response.status_code = upstream
    monkeypatch.setattr(requests, "post", Mock(return_value=response))
    with pytest.raises(OllamaError) as caught:
        generate("question", settings())
    assert caught.value.status_code == status


@pytest.mark.parametrize("payload", [{}, {"response": ""}, []])
def test_invalid_responses_are_translated(monkeypatch, payload):
    response = Mock()
    response.json.return_value = payload
    monkeypatch.setattr(requests, "post", Mock(return_value=response))
    with pytest.raises(OllamaError) as caught:
        generate("question", settings())
    assert caught.value.status_code == 502


def test_fastapi_translates_model_timeout(monkeypatch):
    from fastapi import HTTPException
    from app import main

    monkeypatch.setattr(main, "settings", SimpleNamespace(enable_nl2sql=True))
    monkeypatch.setattr(
        main, "run_nl2sql", Mock(side_effect=OllamaError(504, "Model timed out"))
    )
    with pytest.raises(HTTPException) as caught:
        main.query_analytics(main.QuestionRequest(question="question"), {"username": "test"})
    assert caught.value.status_code == 504
    assert caught.value.detail == "Model timed out"


def test_rag_context_is_bounded_and_citations_follow_context():
    chunks = [
        {"source": "a", "chunk": 0, "content": "x" * 5000},
        {"source": "b", "chunk": 1, "content": "other"},
    ]
    context, included = bounded_rag_context(chunks)
    assert len(context) == RAG_CONTEXT_MAX_CHARS
    assert context.startswith("[a#0] ")
    assert included == chunks[:1]


def test_fastapi_translates_rag_model_failure(monkeypatch):
    from fastapi import HTTPException
    from app import main

    service = ModuleType("app.rag.service")
    service.ask_knowledge = Mock(side_effect=OllamaError(503, "Model unavailable"))
    monkeypatch.setitem(sys.modules, "app.rag.service", service)
    monkeypatch.setattr(main, "settings", SimpleNamespace(enable_rag=True))
    with pytest.raises(HTTPException) as caught:
        main.ask_knowledge(main.QuestionRequest(question="question"), {"username": "test"})
    assert caught.value.status_code == 503
