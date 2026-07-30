CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE ecampus_documents (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    external_course_id VARCHAR(255),
    course_name VARCHAR(255),
    source_type VARCHAR(32) NOT NULL,
    external_id VARCHAR(512) NOT NULL,
    title VARCHAR(500) NOT NULL,
    body TEXT NOT NULL,
    source_url TEXT NOT NULL,
    content_hash CHAR(64) NOT NULL,
    last_synced_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_ecampus_document_source
        UNIQUE (user_id, source_type, external_id)
);

CREATE TABLE ecampus_document_chunks (
    id BIGSERIAL PRIMARY KEY,
    document_id BIGINT NOT NULL
        REFERENCES ecampus_documents(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    embedding vector(1536) NOT NULL,
    CONSTRAINT uq_ecampus_document_chunk
        UNIQUE (document_id, chunk_index)
);

CREATE INDEX idx_ecampus_documents_user
    ON ecampus_documents(user_id);
CREATE INDEX idx_ecampus_chunks_user
    ON ecampus_document_chunks(user_id);
CREATE INDEX idx_ecampus_chunks_embedding_hnsw
    ON ecampus_document_chunks
    USING hnsw (embedding vector_cosine_ops);
