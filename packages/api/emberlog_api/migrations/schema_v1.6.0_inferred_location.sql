-- Locations inferred by the locator when the geocoder finds nothing
-- (docs/LOCATION_RECOVERY.md, step 2).
--
-- geocode_status gains:
--   inferred   lat/lon are set from inferred_address, a real address the
--              locator judged to be what was heard. address is never changed:
--              it stays what was heard.
--
-- inferred_address is set only when geocode_status is 'inferred'.
--
-- Additive: the running API (1.5.0 code) never writes 'inferred', so it keeps
-- working before and after this migration.
BEGIN;

ALTER TABLE incidents
    ADD COLUMN IF NOT EXISTS inferred_address TEXT;

ALTER TABLE incidents DROP CONSTRAINT IF EXISTS incidents_geocode_check;
ALTER TABLE incidents ADD CONSTRAINT incidents_geocode_check CHECK (
    (geocode_status IS NULL OR geocode_status IN ('ok', 'inferred', 'not_found', 'error'))
    AND (lat IS NOT NULL) = (geocode_status IS NOT NULL AND geocode_status IN ('ok', 'inferred'))
    AND (lon IS NOT NULL) = (geocode_status IS NOT NULL AND geocode_status IN ('ok', 'inferred'))
    AND (inferred_address IS NOT NULL) = (geocode_status IS NOT DISTINCT FROM 'inferred')
);

UPDATE schema_version SET active = false WHERE active = true;
INSERT INTO schema_version (version, active) VALUES ('1.6.0', true);

COMMIT;
