-- Where each incident is, looked up from its address (roadmap Phase 4, decision D2).
--
-- geocode_status:
--   NULL       not looked up (no address, or stored before this migration)
--   ok         lat/lon are set (WGS 84 degrees)
--   not_found  the geocoder had no match we trust
--   error      the geocoder could not be reached; safe to retry
BEGIN;

ALTER TABLE incidents
    ADD COLUMN IF NOT EXISTS lat DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS lon DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS geocode_status TEXT;

ALTER TABLE incidents DROP CONSTRAINT IF EXISTS incidents_geocode_check;
ALTER TABLE incidents ADD CONSTRAINT incidents_geocode_check CHECK (
    (geocode_status IS NULL OR geocode_status IN ('ok', 'not_found', 'error'))
    AND (lat IS NOT NULL) = (geocode_status IS NOT DISTINCT FROM 'ok')
    AND (lon IS NOT NULL) = (geocode_status IS NOT DISTINCT FROM 'ok')
);

UPDATE schema_version SET active = false WHERE active = true;
INSERT INTO schema_version (version, active) VALUES ('1.5.0', true);

COMMIT;
