import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { useEffect, useRef } from 'react';
import { CATEGORY_TEXT_CLASS, type DispatchCategory } from '../categories';
import { DARK_TILES_CLASS, MAX_ZOOM, PIN_ANCHOR, PIN_SIZE, TILE_ATTRIBUTION, TILE_URL, pinSvg } from '../mapStyle';

interface IncidentMapProps {
  lat: number;
  lon: number;
  address: string;
  category: DispatchCategory;
  /** The pin is a likely location worked out from what was heard: drawn hollow and dashed. */
  inferred?: boolean;
}

const DEFAULT_ZOOM = 15;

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
        html: pinSvg(inferred),
        iconSize: PIN_SIZE,
        iconAnchor: PIN_ANCHOR,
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
