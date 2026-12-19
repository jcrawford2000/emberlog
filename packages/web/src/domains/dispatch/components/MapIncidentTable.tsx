import { MapPinOff } from 'lucide-react';
import { formatRelativeTime, formatShortTimestamp, formatFullTimestamp } from '../time';
import type { DispatchIncident } from '../types';

interface MapIncidentTableProps {
  incidents: DispatchIncident[];
  selectedId: number | null;
  nowMs: number;
  onSelect: (id: number) => void;
}

/** The incidents behind the map, one row each; a row opens the incident over the map. */
export function MapIncidentTable({ incidents, selectedId, nowMs, onSelect }: MapIncidentTableProps) {
  if (incidents.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-white/20 p-6 text-center text-sm text-white/55">
        No incidents in the last 30 minutes.
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-white/15 bg-slate-950">
      <table className="w-full min-w-[40rem] text-left text-sm">
        <thead className="border-b border-white/10 text-[11px] font-semibold uppercase tracking-[0.14em] text-white/45">
          <tr>
            <th scope="col" className="px-4 py-2.5">Date/Time</th>
            <th scope="col" className="px-4 py-2.5">Incident Type</th>
            <th scope="col" className="px-4 py-2.5">Address</th>
            <th scope="col" className="px-4 py-2.5">Channel</th>
            <th scope="col" className="px-4 py-2.5">Units</th>
          </tr>
        </thead>
        <tbody>
          {incidents.map((incident) => {
            const located = incident.lat !== null && incident.lon !== null;
            const selected = incident.id === selectedId;
            return (
              <tr
                key={incident.id}
                className={`cursor-pointer border-b border-white/5 last:border-b-0 ${
                  selected ? 'bg-white/10' : 'hover:bg-white/5'
                }`}
                aria-selected={selected}
                tabIndex={0}
                onClick={() => onSelect(incident.id)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    onSelect(incident.id);
                  }
                }}
              >
                <td className="whitespace-nowrap px-4 py-2 align-top">
                  <time dateTime={incident.dispatched_at} title={formatFullTimestamp(incident.dispatched_at)} className="text-white/90">
                    {formatShortTimestamp(incident.dispatched_at)}
                  </time>
                  <div className="text-xs text-white/45">{formatRelativeTime(incident.dispatched_at, nowMs)}</div>
                </td>
                <td className="px-4 py-2 align-top font-semibold text-white">{incident.incident_type || 'Unknown'}</td>
                <td className="px-4 py-2 align-top text-white/80">
                  <span className="inline-flex items-start gap-1.5">
                    {located ? null : (
                      <MapPinOff className="mt-0.5 h-4 w-4 flex-none text-white/45" aria-label="Not on the map" />
                    )}
                    <span>
                      {incident.address || 'Address not parsed'}
                      {incident.inferred_address ? (
                        <span className="block text-xs text-white/50">Likely {incident.inferred_address}</span>
                      ) : null}
                    </span>
                  </span>
                </td>
                <td className="whitespace-nowrap px-4 py-2 align-top font-mono text-white/80">{incident.channel}</td>
                <td className="px-4 py-2 align-top text-white/80">{incident.units.join(', ')}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
