import pytest

from app.prompts import bounded_rag_context, cited_chunks


def test_citations_resolve_only_to_chunks_in_the_prompt():
    chunks = [
        {"source": "guide.md", "chunk": 0, "content": "First passage"},
        {"source": "guide.md", "chunk": 1, "content": "Second passage"},
    ]
    _, included = bounded_rag_context(chunks)
    assert cited_chunks(
        "A claim [guide.md#1]. Another [guide.md#1].", included
    ) == chunks[1:]
    with pytest.raises(ValueError, match="outside"):
        cited_chunks("A claim [other.md#0].", included)
    with pytest.raises(ValueError, match="no source"):
        cited_chunks("An uncited answer", included)
