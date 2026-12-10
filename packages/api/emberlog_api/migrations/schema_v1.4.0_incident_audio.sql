-- Dispatch audio clips, one per incident (roadmap Phase 3, decision D1).
--
-- The transcriber cuts each dispatch out of its recording, encodes it as
-- Opus (audio/ogg) and uploads it to the API, which stores the bytes here.
-- Clips are kept 30 days; the API deletes older ones when a new clip is
-- uploaded, so no scheduler is needed.
BEGIN;

CREATE TABLE IF NOT EXISTS incident_audio (
    incident_id   BIGINT PRIMARY KEY REFERENCES incidents (id) ON DELETE CASCADE,
    content_type  TEXT NOT NULL,
    byte_size     INTEGER NOT NULL CHECK (byte_size > 0),
    data          BYTEA NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Opus is already compressed: skip TOAST compression, keep out-of-line storage.
ALTER TABLE incident_audio ALTER COLUMN data SET STORAGE EXTERNAL;

-- Retention deletes by age.
CREATE INDEX IF NOT EXISTS idx_incident_audio_created_at
    ON incident_audio (created_at);

UPDATE schema_version SET active = false WHERE active = true;
INSERT INTO schema_version (version, active) VALUES ('1.4.0', true);

COMMIT;
