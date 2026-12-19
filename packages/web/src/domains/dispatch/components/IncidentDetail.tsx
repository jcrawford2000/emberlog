import {
  ArrowUpRight,
  BellRing,
  Building2,
  CarFront,
  CircleHelp,
  Flame,
  HeartPulse,
  Link,
  MapPinOff,
  Radio,
  Shield,
  Siren,
  Truck,
  Wrench,
  X,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { useState } from 'react';
import { AudioPlayer } from './AudioPlayer';
import { IncidentMap } from './IncidentMap';
import { missingLocationLabel } from '../location';
import { cityOfUnit, citiesOfIncident } from '../units';
import { formatFullTimestamp, formatRelativeTime } from '../time';
import {
  CATEGORY_COLOR_CLASS,
  categoryOfIncident,
  isStagedForPd,
  type DispatchCategory,
} from '../categories';
import {
  type DispatchIncident,
} from '../types';

interface IncidentDetailProps {
  incident: DispatchIncident | null;
  nowMs: number;
  onPlayAudio?: () => void;
  liveAudioOn: boolean;
  /** Shows an X in the top-right corner, for the detail laid over the map. */
  onClose?: () => void;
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

function formatClock(timestamp: string): string {
  const parsed = new Date(timestamp);
  if (Number.isNaN(parsed.getTime())) {
    return 'Unknown';
  }
  return parsed.toLocaleTimeString(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-white/10 bg-white/5 p-3">
      <dt className="text-[11px] font-semibold uppercase tracking-[0.14em] text-white/45">{label}</dt>
      <dd className="mt-2 flex flex-wrap gap-2 text-sm font-semibold text-white/90">{children}</dd>
    </div>
  );
}

export function IncidentDetail({ incident, nowMs, onPlayAudio, liveAudioOn, onClose }: IncidentDetailProps) {
  const [raw, setRaw] = useState(false);

  if (!incident) {
    return (
      <section className="flex min-h-80 items-center justify-center rounded-xl border border-white/10 bg-slate-900/85 p-8 text-sm text-white/55">
        Select an incident to see its transcript and details.
      </section>
    );
  }

  const category = categoryOfIncident(incident);
  const CategoryIcon = CATEGORY_ICON[category];
  const cities = citiesOfIncident(incident.units);
  const transcript = raw ? incident.original_text : incident.transcript;

  return (
    <section className="relative space-y-4 rounded-xl border border-white/10 bg-slate-900/90 p-5">
      {onClose ? (
        <button
          type="button"
          className="absolute right-3 top-3 inline-flex h-8 w-8 items-center justify-center rounded-lg border border-white/15 bg-white/5 text-white/80 hover:bg-white/15 hover:text-white"
          aria-label="Close incident details"
          title="Close (Esc)"
          onClick={onClose}
        >
          <X className="h-4 w-4" aria-hidden />
        </button>
      ) : null}
      <div className={`flex flex-wrap items-start justify-between gap-3 ${onClose ? 'pr-10' : ''}`}>
        <div>
          <span className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-bold ${CATEGORY_COLOR_CLASS[category]}`}>
            <CategoryIcon className="h-4 w-4" aria-hidden />
            {category} · {incident.incident_type}
          </span>
          <h2 className="mt-3 text-2xl font-extrabold text-white">{incident.address}</h2>
          <p className="mt-1 text-sm text-white/55">
            Dispatched <time dateTime={incident.dispatched_at} title={formatFullTimestamp(incident.dispatched_at)}>{formatClock(incident.dispatched_at)}</time> · {formatRelativeTime(incident.dispatched_at, nowMs)} · incident #{incident.id}
          </p>
        </div>
        {incident.special_call || isStagedForPd(incident) ? (
          <div className="flex flex-wrap items-center gap-2">
            {incident.special_call ? (
              <span className="inline-flex items-center gap-1 rounded-lg bg-engine px-3 py-1.5 text-xs font-extrabold text-white">
                <Siren className="h-4 w-4" aria-hidden />
                SPECIAL CALL
              </span>
            ) : null}
            {isStagedForPd(incident) ? (
              <span className="inline-flex items-center gap-1 rounded-lg bg-dispatch-pd px-3 py-1.5 text-xs font-extrabold text-white">
                <Shield className="h-4 w-4" aria-hidden />
                STAGE FOR PD
              </span>
            ) : null}
          </div>
        ) : null}
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <dl className="grid gap-3 sm:grid-cols-2">
          <Field label="City">
            <span className="inline-flex items-center gap-1">
              <Building2 className="h-4 w-4 text-white/45" aria-hidden />
              {cities.join(', ') || 'Other'}
            </span>
          </Field>
          <Field label="Channel">
            <span className="inline-flex items-center gap-1 font-mono">
              <Radio className="h-4 w-4 text-white/45" aria-hidden />
              {incident.channel}
            </span>
          </Field>
          <div className="sm:col-span-2">
            <Field label="Units">
              {incident.units.map((unit) => (
                <span key={unit} className="inline-flex items-center gap-1 rounded-lg border border-white/15 bg-white/5 px-2 py-1 text-xs">
                  <Truck className="h-3.5 w-3.5 text-white/45" aria-hidden />
                  {unit}
                  <span className="font-normal text-white/45">· {cityOfUnit(unit)}</span>
                </span>
              ))}
            </Field>
          </div>
        </dl>
        {incident.lat !== null && incident.lon !== null ? (
          <div className="flex flex-col gap-2">
            {incident.inferred_address !== null ? (
              <p className="text-sm text-white/70">
                <span className="font-semibold text-white">Likely location:</span> {incident.inferred_address}
                <span className="text-white/45"> · worked out from what was heard</span>
              </p>
            ) : null}
            <IncidentMap
              lat={incident.lat}
              lon={incident.lon}
              address={incident.inferred_address ?? incident.address}
              category={category}
              inferred={incident.inferred_address !== null}
            />
          </div>
        ) : (
          <div className="flex min-h-24 items-center justify-center gap-2 rounded-xl border border-dashed border-white/15 bg-slate-950 p-4 text-sm text-white/55">
            <MapPinOff className="h-4 w-4" aria-hidden />
            {missingLocationLabel(incident.geocode_status)}
          </div>
        )}
      </div>

      <div className="rounded-xl border border-white/15 bg-slate-950 p-4">
        <div className="mb-3 text-[11px] font-semibold uppercase tracking-[0.14em] text-white/45">Audio</div>
        <AudioPlayer
          key={incident.id}
          incidentId={incident.id}
          createdAt={incident.created_at}
          category={category}
          onPlay={onPlayAudio}
          liveAudioOn={liveAudioOn}
        />
      </div>

      <div>
        <div className="mb-2 flex items-center justify-between gap-3">
          <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-white/45">Transcript</span>
          <span className="inline-flex overflow-hidden rounded-lg border border-white/20">
            <button
              type="button"
              className={`px-3 py-1.5 text-xs font-semibold ${!raw ? 'bg-white/15 text-white' : 'text-white/60 hover:bg-white/10'}`}
              onClick={() => setRaw(false)}
            >
              Cleaned
            </button>
            <button
              type="button"
              className={`px-3 py-1.5 text-xs font-semibold ${raw ? 'bg-white/15 text-white' : 'text-white/60 hover:bg-white/10'}`}
              onClick={() => setRaw(true)}
            >
              Raw STT
            </button>
          </span>
        </div>
        <div className={`rounded-lg border border-white/10 bg-white/5 p-4 text-sm leading-6 text-white/85 ${raw ? 'font-mono text-xs text-white/70' : ''}`}>
          {transcript || 'No transcript available.'}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        {incident.correlation_id ? (
          <a
            className="inline-flex items-center gap-2 rounded-full border border-brass/40 bg-brass/10 px-3 py-1.5 text-sm font-semibold text-yellow-100 hover:bg-brass/15"
            href={`/traffic?correlation_id=${encodeURIComponent(incident.correlation_id)}`}
          >
            <Link className="h-4 w-4" aria-hidden />
            Linked Traffic call
            <span className="font-mono text-xs">{incident.correlation_id}</span>
            <ArrowUpRight className="h-4 w-4" aria-hidden />
          </a>
        ) : (
          <span className="text-sm text-white/45">No linked Traffic call.</span>
        )}
      </div>
    </section>
  );
}
