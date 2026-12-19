import { BellRing, Building2, CarFront, CircleHelp, Flame, HeartPulse, Radio, Shield, Siren, Truck, Wrench } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { citiesOfIncident } from '../units';
import {
  CATEGORY_COLOR_CLASS,
  categoryOfIncident,
  isStagedForPd,
  type DispatchCategory,
} from '../categories';
import { formatFullTimestamp, formatRelativeTime } from '../time';
import {
  type DispatchIncident,
} from '../types';

interface IncidentCardProps {
  incident: DispatchIncident;
  selected: boolean;
  nowMs: number;
  onSelect: (id: number) => void;
}

const CATEGORY_ICON: Record<DispatchCategory, LucideIcon> = {
  Fire: Flame,
  EMS: HeartPulse,
  MVC: CarFront,
  PD: Shield,
  Alarm: BellRing,
  Service: Wrench,
  Other: CircleHelp,
};

const MAX_UNITS_SHOWN = 4;

function ChannelPill({ channel, className }: { channel: string; className: string }) {
  return (
    <span className={`${className} items-center gap-1 rounded-full border border-white/15 bg-white/5 px-2 py-1 font-mono text-xs font-semibold text-white/80`}>
      <Radio className="h-3.5 w-3.5 text-white/45" aria-hidden />
      {channel}
    </span>
  );
}

/*
 * Layout:
 *   <Incident Type> <Special Call>     <Channel>  <Time>
 *   <Address>                                    <City>
 *   <Units>
 */
export function IncidentCard({ incident, selected, nowMs, onSelect }: IncidentCardProps) {
  const incidentType = incident.incident_type.trim();
  const address = incident.address.trim();
  const category = categoryOfIncident(incident);
  const CategoryIcon = CATEGORY_ICON[category];
  const cityLabel = citiesOfIncident(incident.units).join(' · ') || 'Other';
  // The parser couldn't pull out a type or an address: say so instead of looking like normal data.
  const unparsed = !incidentType || !address;

  return (
    <button
      type="button"
      className={[
        'w-full rounded-xl border bg-slate-900/85 p-4 text-left transition hover:bg-slate-800',
        unparsed ? 'border-dashed border-white/25' : 'border-white/10',
        selected ? 'ring-2 ring-safety/70' : '',
      ].join(' ')}
      onClick={() => onSelect(incident.id)}
    >
      <div className="flex items-start gap-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          {incidentType ? (
            <span className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-bold ${CATEGORY_COLOR_CLASS[category]}`}>
              <CategoryIcon className="h-3.5 w-3.5 flex-none" aria-hidden />
              {incidentType}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-lg border border-dashed border-white/25 px-2 py-1 text-xs font-semibold text-white/55">
              <CircleHelp className="h-3.5 w-3.5 flex-none" aria-hidden />
              Unknown type
            </span>
          )}
          {incident.special_call ? (
            <span className="inline-flex items-center gap-1 rounded-lg bg-engine px-2 py-1 text-xs font-extrabold text-white">
              <Siren className="h-3.5 w-3.5" aria-hidden />
              Special Call
            </span>
          ) : null}
          {isStagedForPd(incident) ? (
            <span className="inline-flex items-center gap-1 rounded-lg bg-dispatch-pd px-2 py-1 text-xs font-extrabold text-white">
              <Shield className="h-3.5 w-3.5" aria-hidden />
              Stage for PD
            </span>
          ) : null}
        </div>
        {/* phones: channel moves to the units row so this row stays short */}
        <ChannelPill channel={incident.channel} className="hidden flex-none sm:inline-flex" />
        <time
          dateTime={incident.dispatched_at}
          title={formatFullTimestamp(incident.dispatched_at)}
          className="flex-none whitespace-nowrap py-1 text-xs text-white/50"
        >
          {formatRelativeTime(incident.dispatched_at, nowMs)}
        </time>
      </div>

      <div className="mt-3 flex items-baseline gap-3">
        {address ? (
          <span className="min-w-0 flex-1 text-base font-bold text-white">{address}</span>
        ) : (
          <span className="min-w-0 flex-1 text-base font-semibold italic text-white/45">Address not parsed</span>
        )}
        <span className="inline-flex max-w-[45%] flex-none items-center gap-1 text-xs font-semibold text-white/70" title={cityLabel}>
          <Building2 className="h-3.5 w-3.5 flex-none text-white/45" aria-hidden />
          <span className="truncate">{cityLabel}</span>
        </span>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <ChannelPill channel={incident.channel} className="inline-flex sm:hidden" />
        {incident.units.length > 0 ? (
          <>
          {incident.units.slice(0, MAX_UNITS_SHOWN).map((unit) => (
            <span key={unit} className="inline-flex items-center gap-1 rounded-full border border-white/15 bg-white/5 px-2 py-1 text-xs font-semibold text-white/80">
              <Truck className="h-3.5 w-3.5 text-white/45" aria-hidden />
              {unit}
            </span>
          ))}
          {incident.units.length > MAX_UNITS_SHOWN ? (
            <span className="rounded-full border border-white/15 bg-white/5 px-2 py-1 text-xs font-semibold text-white/60">
              +{incident.units.length - MAX_UNITS_SHOWN}
            </span>
          ) : null}
          </>
        ) : (
          <span className="text-xs italic text-white/45">No units parsed</span>
        )}
      </div>
    </button>
  );
}
