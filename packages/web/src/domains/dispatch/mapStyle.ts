// Map tiles and pins shared by the incident map and the feed map.

// Stadia Alidade Smooth Dark: a muted dark basemap drawn from OSM data, made for overlaying pins.
// {r} asks for @2x tiles on high-DPI screens. Keyless on localhost; production domains must be
// registered on the Stadia account (no key goes in the URL).
export const TILE_URL = 'https://tiles.stadiamaps.com/tiles/alidade_smooth_dark/{z}/{x}/{y}{r}.png';
export const TILE_ATTRIBUTION =
  '&copy; <a href="https://stadiamaps.com/" target="_blank" rel="noreferrer">Stadia Maps</a> ' +
  '&copy; <a href="https://openmaptiles.org/" target="_blank" rel="noreferrer">OpenMapTiles</a> ' +
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors';
export const MAX_ZOOM = 19;

export const PIN_SIZE: [number, number] = [30, 40];
export const PIN_ANCHOR: [number, number] = [15, 40];

const PIN_PATH = 'M12 1C5.9 1 1 5.9 1 12c0 8 11 19 11 19s11-11 11-19C23 5.9 18.1 1 12 1z';

/** A solid pin in the current text color; hollow and dashed for a likely (inferred) location. */
export function pinSvg(inferred: boolean): string {
  return inferred
    ? '<svg viewBox="0 0 24 32" width="30" height="40" aria-hidden="true">' +
        `<path d="${PIN_PATH}" fill="#0f172a" fill-opacity="0.85" stroke="currentColor" stroke-width="2" stroke-dasharray="3 2"/>` +
        '<circle cx="12" cy="12" r="4" fill="currentColor"/></svg>'
    : '<svg viewBox="0 0 24 32" width="30" height="40" aria-hidden="true">' +
        `<path d="${PIN_PATH}" fill="currentColor" stroke="#fff" stroke-width="1.5"/>` +
        '<circle cx="12" cy="12" r="4" fill="#fff"/></svg>';
}
