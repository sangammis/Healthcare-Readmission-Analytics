"""Versioned, locally validated RAG output and bounded citation context."""
import json
import logging
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.prompts import RAG_CONTEXT_MAX_CHARS
from app.ollama import OllamaError

RAG_CONTRACT_VERSION = "rag-v2"
logger = logging.getLogger(__name__)
INSUFFICIENT_MESSAGE = "The approved knowledge base does not contain enough evidence to answer this question."
CitationId = Literal["C1", "C2", "C3", "C4", "C5"]

# Reject citation-shaped text while allowing analytical intervals such as [60-70).
INLINE_CITATION = re.compile(
    r"\bC\d+\b|https?://|\[(?:\d+(?:\s*[,;]\s*\d+)*|\^[^\]\n]+|[^\]\n]*#[^\]\n]*|"
    r"[^\]\n]*\.(?i:md|pdf|txt)(?:[^\]\n]*)|"
    r"(?i:source|citation|ref)\s*[:=][^\]\n]*)\]|\[[^\]\n]*\]\("
)
NUMERIC_INTERVAL = re.compile(
    r"(?i)\b(?:interval|range|bounds)\s*(?:is\s*|of\s*|[=:]\s*)?"
    r"\[\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*[\])]"
)


class RagOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal["rag-v2"]
    outcome: Literal["answered", "insufficient_evidence"]
    answer: str = Field(max_length=1600)
    citations: list[CitationId] = Field(max_length=5)


def structured_context(chunks):
    """Assign IDs only to included excerpts. Bound serialized context, not raw text."""
    lines, sources, seen = [], {}, set()
    for item in chunks:
        key = (item["source"], item["chunk"])
        if key in seen or len(sources) == 5:
            continue
        seen.add(key)
        citation = f"C{len(sources) + 1}"
        content = item["content"]
        if not isinstance(content, str) or not content.strip():
            continue
        def encode(text):
            return json.dumps({"id": citation, "text": text}, ensure_ascii=True)
        available = RAG_CONTEXT_MAX_CHARS - sum(map(len, lines)) - len(lines)
        lo, hi = 0, len(content)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if len(encode(content[:mid])) <= available:
                lo = mid
            else:
                hi = mid - 1
        if not lo or not content[:lo].strip():
            continue
        lines.append(encode(content[:lo]))
        sources[citation] = item
        if lo < len(content):
            break
    return "\n".join(lines), sources


def parse_output(raw, sources):
    def reject(reason):
        # Reasons are application-controlled codes, never model or request text.
        logger.warning("RAG response rejected: %s", reason)
        raise OllamaError(502, "The local model returned an invalid grounded response.") from None

    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    if not isinstance(raw, str) or len(raw) > 16000:
        reject("invalid_payload")
    try:
        data = json.loads(raw, object_pairs_hook=unique_keys)
    except (ValueError, TypeError):
        reject("invalid_json")
    try:
        result = RagOutput.model_validate(data)
    except ValidationError:
        reject("invalid_schema")
    ids = result.citations
    if len(ids) != len(set(ids)) or any(cid not in sources for cid in ids):
        reject("invalid_citation")
    if result.outcome == "insufficient_evidence":
        if ids:
            reject("unexpected_citations")
        # Never expose generated abstention text to the caller.
        return {"answer": INSUFFICIENT_MESSAGE, "citations": []}
    answer = result.answer.strip()
    # Numeric pairs are ambiguous. Allow them in explicit interval notation.
    citation_check = NUMERIC_INTERVAL.sub("", answer)
    if not answer or not ids:
        reject("missing_answer_or_citations")
    if INLINE_CITATION.search(citation_check):
        reject("inline_citation")
    citations = [{"source": sources[cid]["source"], "chunk": sources[cid]["chunk"]} for cid in ids]
    markers = " ".join(f"[{c['source']}#{c['chunk']}]" for c in citations)
    return {"answer": f"{answer} {markers}", "citations": citations}
