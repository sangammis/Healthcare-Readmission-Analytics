"""Local embedding, hybrid pgvector/full-text retrieval and grounded Ollama answers."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import hashlib
import json

import psycopg
from pgvector.psycopg import register_vector
from sentence_transformers import CrossEncoder, SentenceTransformer

from app.config import get_settings
from app.ollama import OllamaError, generate_structured
from app.prompts import build_structured_rag_prompt
from app.rag.contract import (
    RAG_CONTRACT_VERSION, INSUFFICIENT_MESSAGE, RagOutput, parse_output, structured_context,
)

# sql/platform/002_knowledge.sql stores VECTOR(384). Keep this explicit until
# a versioned migration supports a different embedding dimension.
DATABASE_EMBEDDING_DIMENSIONS = 384


@lru_cache(maxsize=1)
def _embedding_model():
    try:
        model = SentenceTransformer(get_settings().embedding_model, device="cpu",
                                    local_files_only=True, trust_remote_code=False)
    except (OSError, ValueError, RuntimeError):
        raise OllamaError(503, "The required local embedding model is not cached. "
                          "Provision the approved model cache before enabling RAG.") from None
    actual_dimensions = model.get_sentence_embedding_dimension()
    if actual_dimensions != DATABASE_EMBEDDING_DIMENSIONS:
        raise RuntimeError(
            f"Embedding model outputs {actual_dimensions} dimensions, but the "
            f"knowledge_chunks table expects {DATABASE_EMBEDDING_DIMENSIONS}. "
            "Use a 384-dimensional model or add a database migration before "
            "changing EMBEDDING_MODEL."
        )
    return model


@lru_cache(maxsize=1)
def _reranker_model():
    settings = get_settings()
    try:
        return CrossEncoder(settings.reranker_model, device="cpu",
                            local_files_only=True, trust_remote_code=False)
    except (OSError, ValueError, RuntimeError):
        raise OllamaError(503, "The required local reranker model is not cached.") from None


def chunk_text(text: str, chunk_words: int = 450, overlap_words: int = 60) -> list[str]:
    words = text.split()
    if chunk_words < 1 or overlap_words < 0 or overlap_words >= chunk_words:
        raise ValueError("Invalid chunk and overlap sizes")
    chunks = []
    step = chunk_words - overlap_words
    for start in range(0, len(words), step):
        part = words[start:start + chunk_words]
        if not part:
            break
        chunks.append(" ".join(part))
        if start + chunk_words >= len(words):
            break
    return chunks


def read_document(path: str | Path) -> str:
    source = Path(path)
    if source.suffix.lower() in {".txt", ".md"}:
        return source.read_text(encoding="utf-8")
    if source.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(source)).pages)
    raise ValueError("Only approved .txt, .md and .pdf files are supported")


def ingest_document(path: str | Path) -> int:
    source = Path(path)
    text = read_document(source)
    chunks = chunk_text(text)
    if not chunks:
        raise ValueError(f"No text extracted from {source.name}")
    model = _embedding_model()
    vectors = model.encode(chunks, normalize_embeddings=True)
    settings = get_settings()
    source_path = str(source.resolve())
    digest = hashlib.sha256()
    with source.open("rb") as source_file:
        for block in iter(lambda: source_file.read(1024 * 1024), b""):
            digest.update(block)
    file_hash = digest.hexdigest()
    source_key = hashlib.sha256(
        f"{source_path}:{file_hash}".encode("utf-8")
    ).hexdigest()[:10]
    source_name = f"{source.stem}-{source_key}{source.suffix}"
    with psycopg.connect(**settings.database_connection_kwargs()) as connection:
        register_vector(connection)
        with connection.cursor() as cursor:
            # Re-ingesting a changed file at the same path replaces its old chunks.
            cursor.execute(
                "DELETE FROM public.knowledge_chunks WHERE source_path = %s",
                (source_path,),
            )
            for index, (chunk, vector) in enumerate(zip(chunks, vectors)):
                cursor.execute(
                    """
                    INSERT INTO public.knowledge_chunks
                      (source_name, source_path, chunk_index, content, metadata, embedding)
                    VALUES (%s, %s, %s, %s, %s::jsonb, %s)
                    """,
                    (
                        source_name,
                        source_path,
                        index,
                        chunk,
                        json.dumps({
                            "filename": source.name,
                            "file_type": source.suffix.lower(),
                            "sha256": file_hash,
                        }),
                        vector,
                    ),
                )
    return len(chunks)


def retrieve_chunks(question: str, top_k: int = 5) -> list[dict]:
    if not question.strip() or len(question) > 1500:
        raise ValueError("Question must contain between 1 and 1500 characters")
    if not 1 <= top_k <= 20:
        raise ValueError("top_k must be between 1 and 20")
    settings = get_settings()
    vector = _embedding_model().encode(question, normalize_embeddings=True)
    candidate_limit = min(max(top_k * 3, 15), 60)
    sql = """
    WITH vector_hits AS (
      SELECT chunk_id, ROW_NUMBER() OVER (ORDER BY embedding <=> %s) AS rank
      FROM public.knowledge_chunks ORDER BY embedding <=> %s LIMIT %s
    ), text_hits AS (
      SELECT chunk_id, ROW_NUMBER() OVER (
        ORDER BY ts_rank_cd(search_vector, plainto_tsquery('english', %s)) DESC
      ) AS rank
      FROM public.knowledge_chunks
      WHERE search_vector @@ plainto_tsquery('english', %s)
      LIMIT %s
    ), fused AS (
      SELECT chunk_id, 1.0 / (60 + rank) AS score FROM vector_hits
      UNION ALL
      SELECT chunk_id, 1.0 / (60 + rank) AS score FROM text_hits
    )
    SELECT k.source_name, k.chunk_index, k.content, SUM(f.score) AS score
    FROM fused f JOIN public.knowledge_chunks k USING (chunk_id)
    GROUP BY k.chunk_id, k.source_name, k.chunk_index, k.content
    ORDER BY score DESC LIMIT %s
    """
    with psycopg.connect(**settings.api_database_connection_kwargs()) as connection:
        register_vector(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                sql,
                (
                    vector, vector, candidate_limit,
                    question, question, candidate_limit, candidate_limit,
                ),
            )
            candidates = [
                {
                    "source": row[0],
                    "chunk": row[1],
                    "content": row[2],
                    "score": float(row[3]),
                }
                for row in cursor.fetchall()
            ]

    if settings.enable_reranker and candidates:
        pairs = [[question, item["content"]] for item in candidates]
        rerank_scores = _reranker_model().predict(pairs)
        for item, rerank_score in zip(candidates, rerank_scores):
            item["rerank_score"] = float(rerank_score)
        candidates.sort(key=lambda item: item["rerank_score"], reverse=True)
    else:
        candidates.sort(key=lambda item: item["score"], reverse=True)
    return candidates[:top_k]


def ask_knowledge(question: str) -> dict:
    settings = get_settings()
    chunks = retrieve_chunks(question)
    context, sources = structured_context(chunks)
    if not sources:
        return {"answer": INSUFFICIENT_MESSAGE, "citations": []}
    prompt = build_structured_rag_prompt(question, context)
    payload = generate_structured(prompt, settings, RagOutput.model_json_schema())
    result = parse_output(payload.get("response"), sources)
    return {
        **result,
        "llm_metrics": {
            "model": settings.model_name,
            "prompt_version": RAG_CONTRACT_VERSION,
            "prompt_tokens": payload.get("prompt_eval_count"),
            "completion_tokens": payload.get("eval_count"),
            "total_duration_ms": (
                round(payload["total_duration"] / 1_000_000, 2)
                if payload.get("total_duration") is not None else None
            ),
        },
    }
