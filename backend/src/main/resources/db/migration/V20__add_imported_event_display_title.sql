ALTER TABLE imported_events
    ADD COLUMN display_title varchar(500),
    ADD COLUMN title_evidence text,
    ADD COLUMN title_enrichment_attempted boolean NOT NULL DEFAULT false;
