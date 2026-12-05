import type { DispatchIncident } from '../types';
import { IncidentCard } from './IncidentCard';

interface IncidentFeedProps {
  incidents: DispatchIncident[];
  selectedId: number | null;
  nowMs: number;
  onSelect: (id: number) => void;
}

export function IncidentFeed({ incidents, selectedId, nowMs, onSelect }: IncidentFeedProps) {
  return (
    // The feed is its own scroll panel only on desktop (fixed-height column). On phones
    // it must be plain page content: an overflow-auto box with overscroll-contain that
    // has nothing to scroll swallows every drag that starts on a card.
    <section className="flex flex-col lg:h-full lg:min-h-0 lg:overflow-hidden">
      <div className="mb-3 flex-none text-xs font-semibold uppercase tracking-[0.18em] text-white/45">
        Live Feed · {incidents.length} shown
      </div>
      <div className="space-y-3 pl-0.5 pt-0.5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:overscroll-contain lg:pr-2">
        {incidents.length > 0 ? (
          incidents.map((incident) => (
            <IncidentCard
              key={incident.id}
              incident={incident}
              selected={incident.id === selectedId}
              nowMs={nowMs}
              onSelect={onSelect}
            />
          ))
        ) : (
          <div className="rounded-xl border border-dashed border-white/20 p-8 text-center text-sm text-white/55">
            No incidents match these filters.
          </div>
        )}
      </div>
    </section>
  );
}
