CREATE TABLE IF NOT EXISTS knowledge_chunks (
    chunk_id BIGSERIAL PRIMARY KEY,
    source_name TEXT NOT NULL,
    source_path TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding VECTOR(384) NOT NULL,
    search_vector TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_name, chunk_index)
);
CREATE INDEX IF NOT EXISTS idx_knowledge_embedding_hnsw
    ON knowledge_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_knowledge_search_vector
    ON knowledge_chunks USING gin (search_vector);
