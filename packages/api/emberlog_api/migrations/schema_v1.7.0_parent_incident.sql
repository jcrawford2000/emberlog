-- Links a dispatch to the incident it adds to (roadmap Phase 5, decision D4).
--
-- parent_incident_id:
--   NULL       the dispatch starts its own incident (or nothing matched)
--   set        the first incident at the same address within the matching
--              window. Always a root: a parent never has a parent of its own,
--              so links never nest.
--
-- Set by the API when the dispatch is stored; never edited by hand.
--
-- Additive: the running API (1.6.0 code) never reads or writes the column, so
-- it keeps working before and after this migration.
BEGIN;

ALTER TABLE incidents
    ADD COLUMN IF NOT EXISTS parent_incident_id BIGINT
        REFERENCES incidents (id) ON DELETE SET NULL;

ALTER TABLE incidents DROP CONSTRAINT IF EXISTS incidents_parent_not_self;
ALTER TABLE incidents ADD CONSTRAINT incidents_parent_not_self CHECK (
    parent_incident_id IS DISTINCT FROM id
);

-- Finds an incident's linked dispatches.
CREATE INDEX IF NOT EXISTS idx_incidents_parent_incident_id
    ON incidents (parent_incident_id)
    WHERE parent_incident_id IS NOT NULL;

UPDATE schema_version SET active = false WHERE active = true;
INSERT INTO schema_version (version, active) VALUES ('1.7.0', true);

COMMIT;
