import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { useEffect, useRef } from 'react';
import { CATEGORY_TEXT_CLASS, type DispatchCategory } from '../categories';

interface IncidentMapProps {
  lat: number;
  lon: number;
  address: string;
  category: DispatchCategory;
  /** The pin is a likely location worked out from what was heard: drawn hollow and dashed. */
  inferred?: boolean;
}

const TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const TILE_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors';
// OSM has no dark tiles: invert the light ones, then turn the hues back.
const DARK_TILES_CLASS = '[filter:invert(1)_hue-rotate(180deg)_brightness(0.95)_contrast(0.9)]';

const DEFAULT_ZOOM = 15;
const MAX_ZOOM = 19;

const PIN_SVG =
  '<svg viewBox="0 0 24 32" width="30" height="40" aria-hidden="true">' +
  '<path d="M12 1C5.9 1 1 5.9 1 12c0 8 11 19 11 19s11-11 11-19C23 5.9 18.1 1 12 1z" fill="currentColor" stroke="#fff" stroke-width="1.5"/>' +
  '<circle cx="12" cy="12" r="4" fill="#fff"/></svg>';

const INFERRED_PIN_SVG =
  '<svg viewBox="0 0 24 32" width="30" height="40" aria-hidden="true">' +
  '<path d="M12 1C5.9 1 1 5.9 1 12c0 8 11 19 11 19s11-11 11-19C23 5.9 18.1 1 12 1z" fill="#0f172a" fill-opacity="0.85" stroke="currentColor" stroke-width="2" stroke-dasharray="3 2"/>' +
  '<circle cx="12" cy="12" r="4" fill="currentColor"/></svg>';

export function IncidentMap({ lat, lon, address, category, inferred = false }: IncidentMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }

    // On touch screens one finger keeps scrolling the page; two fingers zoom the map.
    const touch = window.matchMedia('(pointer: coarse)').matches;
    const map = L.map(container, {
      center: [lat, lon],
      zoom: DEFAULT_ZOOM,
      dragging: !touch,
      touchZoom: 'center',
      scrollWheelZoom: false,
    });
    map.attributionControl.setPrefix(false);
    L.tileLayer(TILE_URL, {
      attribution: TILE_ATTRIBUTION,
      className: DARK_TILES_CLASS,
      maxZoom: MAX_ZOOM,
    }).addTo(map);
    L.marker([lat, lon], {
      icon: L.divIcon({
        className: CATEGORY_TEXT_CLASS[category],
        html: inferred ? INFERRED_PIN_SVG : PIN_SVG,
        iconSize: [30, 40],
        iconAnchor: [15, 40],
      }),
      interactive: false,
      keyboard: false,
    }).addTo(map);

    // Leaflet only notices window resizes, not the panel around it changing.
    const resizeObserver = new ResizeObserver(() => map.invalidateSize());
    resizeObserver.observe(container);

    return () => {
      resizeObserver.disconnect();
      map.remove();
    };
  }, [lat, lon, category, inferred]);

  return (
    // isolate: keeps Leaflet's high z-indexes below the sticky page header
    <div className="relative isolate h-56 overflow-hidden rounded-xl border border-white/15 xl:h-auto xl:min-h-56 xl:flex-1">
      <div
        ref={containerRef}
        role="region"
        aria-label={`Map of ${address}`}
        className="absolute! inset-0 bg-slate-950! [&_.leaflet-bar_a]:border-white/15! [&_.leaflet-bar_a]:bg-slate-900! [&_.leaflet-bar_a]:text-white! [&_.leaflet-control-attribution]:bg-slate-950/80! [&_.leaflet-control-attribution]:text-white/60! [&_.leaflet-control-attribution_a]:text-white/80!"
      />
    </div>
  );
}
