/** inferred: the locator worked out the real address meant; see inferred_address. */
export type GeocodeStatus = 'ok' | 'inferred' | 'not_found' | 'error';

export interface IncidentLocation {
  lat: number | null;
  lon: number | null;
  /** null: never looked up, e.g. the incident has no address. */
  geocode_status: GeocodeStatus | null;
  /** The real address the pin is at, set only when geocode_status is "inferred". */
  inferred_address: string | null;
}

const GEOCODE_STATUSES: readonly unknown[] = ['ok', 'inferred', 'not_found', 'error'] satisfies GeocodeStatus[];

const NO_LOCATION: IncidentLocation = { lat: null, lon: null, geocode_status: null, inferred_address: null };

/**
 * Reads the location fields of an incident payload. Coordinates are kept only for a
 * complete "ok" or "inferred" location, so the map never gets half of one, and never
 * shows an inferred pin without saying which address it is.
 */
export function normalizeLocation(record: Record<string, unknown>): IncidentLocation {
  const { lat, lon, inferred_address: inferredAddress } = record;
  const status = GEOCODE_STATUSES.includes(record.geocode_status)
    ? (record.geocode_status as GeocodeStatus)
    : null;

  if (status !== 'ok' && status !== 'inferred') {
    return { ...NO_LOCATION, geocode_status: status };
  }
  if (typeof lat !== 'number' || typeof lon !== 'number' || !Number.isFinite(lat) || !Number.isFinite(lon)) {
    return NO_LOCATION;
  }
  if (status === 'ok') {
    return { lat, lon, geocode_status: 'ok', inferred_address: null };
  }
  if (typeof inferredAddress !== 'string' || inferredAddress.trim() === '') {
    return NO_LOCATION;
  }
  return { lat, lon, geocode_status: 'inferred', inferred_address: inferredAddress };
}

/** What to show in place of the map when there is no pin. */
export function missingLocationLabel(status: GeocodeStatus | null): string {
  return status === null ? 'No location for this incident' : 'Location not found';
}
