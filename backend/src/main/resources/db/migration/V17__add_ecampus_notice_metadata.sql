ALTER TABLE ecampus_documents
    ADD COLUMN author VARCHAR(255),
    ADD COLUMN published_at TIMESTAMPTZ;

CREATE INDEX idx_ecampus_documents_notice_list
    ON ecampus_documents(user_id, source_type, published_at DESC);
