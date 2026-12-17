export type GeocodeStatus = 'ok' | 'not_found' | 'error';

export interface IncidentLocation {
  lat: number | null;
  lon: number | null;
  /** null: never looked up, e.g. the incident has no address. */
  geocode_status: GeocodeStatus | null;
}

const GEOCODE_STATUSES: readonly unknown[] = ['ok', 'not_found', 'error'] satisfies GeocodeStatus[];

/**
 * Reads the location fields of an incident payload. Coordinates are kept only for a
 * complete "ok" location, so the map never gets half of one.
 */
export function normalizeLocation(record: Record<string, unknown>): IncidentLocation {
  const { lat, lon } = record;
  const status = GEOCODE_STATUSES.includes(record.geocode_status)
    ? (record.geocode_status as GeocodeStatus)
    : null;

  if (status !== 'ok') {
    return { lat: null, lon: null, geocode_status: status };
  }
  if (typeof lat !== 'number' || typeof lon !== 'number' || !Number.isFinite(lat) || !Number.isFinite(lon)) {
    return { lat: null, lon: null, geocode_status: null };
  }
  return { lat, lon, geocode_status: 'ok' };
}

/** What to show in place of the map when there is no pin. */
export function missingLocationLabel(status: GeocodeStatus | null): string {
  return status === null ? 'No location for this incident' : 'Location not found';
}
