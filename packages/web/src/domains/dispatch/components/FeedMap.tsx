import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { Maximize } from 'lucide-react';
import { useCallback, useEffect, useRef } from 'react';
import { CATEGORY_TEXT_CLASS, categoryOfIncidentType } from '../categories';
import { pinOpacity, type MapPin } from '../feedMap';
import { DARK_TILES_CLASS, MAX_ZOOM, PIN_ANCHOR, PIN_SIZE, TILE_ATTRIBUTION, TILE_URL, pinSvg } from '../mapStyle';
import type { DispatchIncident } from '../types';

interface FeedMapProps {
  pins: MapPin<DispatchIncident>[];
  selectedId: number | null;
  /** The incident auto-play is playing: its pin pulses. */
  playingId: number | null;
  nowMs: number;
  onSelect: (id: number) => void;
  className?: string;
}

// Phoenix, for a map with nothing on it yet.
const EMPTY_CENTER: [number, number] = [33.45, -112.07];
const EMPTY_ZOOM = 10;
const FIT_MAX_ZOOM = 15;
const FIT_PADDING: [number, number] = [40, 40];

function pinHtml(pin: MapPin<DispatchIncident>, selected: boolean, pulsing: boolean): string {
  const count = pin.incidents.length;
  return (
    '<div class="relative h-10 w-[30px]">' +
    (pulsing
      ? '<span class="absolute left-1/2 top-3 h-8 w-8 -translate-x-1/2 -translate-y-1/2 animate-ping rounded-full bg-current opacity-60"></span>'
      : '') +
    (selected
      ? '<span class="absolute left-1/2 top-3 h-9 w-9 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white"></span>'
      : '') +
    pinSvg(pin.latest.inferred_address !== null) +
    (count > 1
      ? `<span class="absolute -right-2 -top-1 min-w-5 rounded-full bg-white px-1 text-center text-[11px] font-bold leading-5 text-slate-900">${count}</span>`
      : '') +
    '</div>'
  );
}

function pinTitle(pin: MapPin<DispatchIncident>): string {
  const { latest } = pin;
  const where = latest.inferred_address ? `Likely ${latest.inferred_address}` : latest.address;
  const count = pin.incidents.length;
  return `${latest.incident_type} · ${where}${count > 1 ? ` · ${count} dispatches` : ''}`;
}

function boundsOf(pins: MapPin<DispatchIncident>[]): L.LatLngBounds | null {
  return pins.length > 0 ? L.latLngBounds(pins.map((pin) => [pin.lat, pin.lon] as [number, number])) : null;
}

/**
 * Recent incidents as pins. Fits all pins when it opens and then never moves by itself:
 * pins are added, updated and removed in place.
 */
export function FeedMap({ pins, selectedId, playingId, nowMs, onSelect, className = '' }: FeedMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markersRef = useRef<Map<string, { marker: L.Marker; html: string }>>(new Map());
  const fittedRef = useRef(false);
  const pinsRef = useRef(pins);
  const onSelectRef = useRef(onSelect);
  pinsRef.current = pins;
  onSelectRef.current = onSelect;

  const fitAll = useCallback(() => {
    const map = mapRef.current;
    const bounds = boundsOf(pinsRef.current);
    if (map && bounds) {
      map.fitBounds(bounds, { padding: FIT_PADDING, maxZoom: FIT_MAX_ZOOM });
    }
  }, []);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }
    const map = L.map(container, { center: EMPTY_CENTER, zoom: EMPTY_ZOOM, scrollWheelZoom: true });
    map.attributionControl.setPrefix(false);
    L.tileLayer(TILE_URL, { attribution: TILE_ATTRIBUTION, className: DARK_TILES_CLASS, maxZoom: MAX_ZOOM }).addTo(map);
    mapRef.current = map;
    const markers = markersRef.current;

    // Leaflet only notices window resizes, not the panel around it changing.
    const resizeObserver = new ResizeObserver(() => map.invalidateSize());
    resizeObserver.observe(container);

    return () => {
      resizeObserver.disconnect();
      markers.clear();
      map.remove();
      mapRef.current = null;
      fittedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) {
      return;
    }
    const markers = markersRef.current;
    const seen = new Set<string>();

    pins.forEach((pin, rank) => {
      seen.add(pin.key);
      const selected = pin.incidents.some((incident) => incident.id === selectedId);
      const pulsing = playingId !== null && pin.incidents.some((incident) => incident.id === playingId);
      const html = pinHtml(pin, selected, pulsing);
      const className = CATEGORY_TEXT_CLASS[categoryOfIncidentType(pin.latest.incident_type)];
      const signature = `${className}|${html}`;
      const icon = () => L.divIcon({ className, html, iconSize: PIN_SIZE, iconAnchor: PIN_ANCHOR });
      let entry = markers.get(pin.key);
      if (!entry) {
        const created = L.marker([pin.lat, pin.lon], { icon: icon(), keyboard: true, riseOnHover: true })
          .on('click', () => {
            const current = pinsRef.current.find((candidate) => candidate.key === pin.key);
            if (current) {
              onSelectRef.current(current.latest.id);
            }
          })
          .addTo(map);
        entry = { marker: created, html: signature };
        markers.set(pin.key, entry);
      } else if (entry.html !== signature) {
        entry.marker.setIcon(icon());
        entry.html = signature;
      }
      const { marker } = entry;
      marker.setLatLng([pin.lat, pin.lon]);
      marker.setOpacity(pinOpacity(pin.latestMs, nowMs));
      // Newer pins on top; the selected one above all.
      marker.setZIndexOffset((selected ? 10_000 : 0) + (pins.length - rank) * 10);
      const element = marker.getElement();
      if (element) {
        element.setAttribute('title', pinTitle(pin));
        element.setAttribute('aria-label', pinTitle(pin));
      }
    });

    for (const [key, { marker }] of markers) {
      if (!seen.has(key)) {
        marker.remove();
        markers.delete(key);
      }
    }

    if (!fittedRef.current && pins.length > 0) {
      fittedRef.current = true;
      fitAll();
    }
  }, [fitAll, nowMs, pins, playingId, selectedId]);

  return (
    // isolate: keeps Leaflet's high z-indexes below the sticky page header
    <div className={`relative isolate overflow-hidden rounded-xl border border-white/15 ${className}`}>
      <div
        ref={containerRef}
        role="region"
        aria-label="Map of recent incidents"
        className="absolute! inset-0 bg-slate-950! [&_.leaflet-bar_a]:border-white/15! [&_.leaflet-bar_a]:bg-slate-900! [&_.leaflet-bar_a]:text-white! [&_.leaflet-control-attribution]:bg-slate-950/80! [&_.leaflet-control-attribution]:text-white/60! [&_.leaflet-control-attribution_a]:text-white/80!"
      />
      <button
        type="button"
        className="absolute right-3 top-3 z-[1000] inline-flex items-center gap-1.5 rounded-lg border border-white/15 bg-slate-900/90 px-3 py-1.5 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
        onClick={fitAll}
        disabled={pins.length === 0}
      >
        <Maximize className="h-4 w-4" aria-hidden />
        Fit all
      </button>
      {pins.length === 0 ? (
        <div className="pointer-events-none absolute inset-x-0 bottom-10 z-[1000] text-center text-sm text-white/70">
          No located incidents in the last 30 minutes.
        </div>
      ) : null}
    </div>
  );
}
