import { ArrowLeft, ArrowUp, BarChart3, ChevronDown, List, Map as MapIcon, Volume2, VolumeX } from 'lucide-react';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { fetchDispatchIncident } from '../api';
import { DispatchFilters } from '../components/DispatchFilters';
import { FeedMap } from '../components/FeedMap';
import { IncidentDetail } from '../components/IncidentDetail';
import { IncidentFeed } from '../components/IncidentFeed';
import { MapIncidentTable } from '../components/MapIncidentTable';
import { NowPlayingBar } from '../components/NowPlayingBar';
import { useDispatchIncidents } from '../hooks/useDispatchIncidents';
import { useIsDesktop } from '../hooks/useIsDesktop';
import { useLiveAudio } from '../hooks/useLiveAudio';
import { buildMapPins, mapIncidents } from '../feedMap';
import { playableQueue } from '../liveAudio';
import { citiesOfIncident } from '../units';
import { categoryOfIncidentType, type DispatchCategory } from '../categories';
import {
  type DispatchFiltersState,
  type DispatchIncident,
} from '../types';

const DEFAULT_FILTERS: DispatchFiltersState = {
  q: '',
  time: 'all',
  cities: [],
  units: [],
  types: [],
  categories: [],
  channels: [],
};

const STATS_HIDDEN_KEY = 'emberlog.dispatch.statsHidden';

// Per-browser convenience only; storage can be unavailable (private mode, blocked).
function readStatsHidden(): boolean {
  try {
    return window.localStorage.getItem(STATS_HIDDEN_KEY) === '1';
  } catch {
    return false;
  }
}

function writeStatsHidden(hidden: boolean): void {
  try {
    window.localStorage.setItem(STATS_HIDDEN_KEY, hidden ? '1' : '0');
  } catch {
    // ignore: the toggle still works for this page view
  }
}

function withinTimeWindow(incident: DispatchIncident, filters: DispatchFiltersState, nowMs: number): boolean {
  if (filters.time === 'all') {
    return true;
  }

  const dispatchedMs = Date.parse(incident.dispatched_at);
  if (!Number.isFinite(dispatchedMs)) {
    return false;
  }

  const ageSeconds = (nowMs - dispatchedMs) / 1000;
  if (filters.time === 'live') {
    return ageSeconds <= 120;
  }
  if (filters.time === '1h') {
    return ageSeconds <= 3600;
  }
  return ageSeconds <= 14400;
}

function matchesQuery(incident: DispatchIncident, query: string): boolean {
  const normalized = query.trim().toLowerCase();
  if (!normalized) {
    return true;
  }

  const haystack = [
    incident.address,
    incident.incident_type,
    incident.channel,
    incident.transcript,
    incident.original_text,
    incident.units.join(' '),
    citiesOfIncident(incident.units).join(' '),
  ].join(' ').toLowerCase();

  return haystack.includes(normalized);
}

function passesFilters(incident: DispatchIncident, filters: DispatchFiltersState, nowMs: number): boolean {
  if (!matchesQuery(incident, filters.q)) {
    return false;
  }
  if (!withinTimeWindow(incident, filters, nowMs)) {
    return false;
  }

  const incidentCities = citiesOfIncident(incident.units);
  if (filters.cities.length > 0 && !incidentCities.some((city) => filters.cities.includes(city))) {
    return false;
  }
  if (filters.units.length > 0 && !incident.units.some((unit) => filters.units.includes(unit))) {
    return false;
  }
  if (filters.types.length > 0 && !filters.types.includes(incident.incident_type)) {
    return false;
  }
  if (
    filters.categories.length > 0 &&
    !filters.categories.includes(categoryOfIncidentType(incident.incident_type))
  ) {
    return false;
  }
  if (filters.channels.length > 0 && !filters.channels.includes(incident.channel)) {
    return false;
  }
  return true;
}

function topCategory(incidents: DispatchIncident[]): { category: DispatchCategory; count: number } | null {
  const counts = new Map<DispatchCategory, number>();
  for (const incident of incidents) {
    const category = categoryOfIncidentType(incident.incident_type);
    counts.set(category, (counts.get(category) ?? 0) + 1);
  }

  const sorted = [...counts.entries()].sort((left, right) => right[1] - left[1]);
  const first = sorted[0];
  return first ? { category: first[0], count: first[1] } : null;
}

function ViewToggle({ view, onChange, wide = false }: { view: FeedView; onChange: (view: FeedView) => void; wide?: boolean }) {
  return (
    <div
      className={`${wide ? 'flex' : 'inline-flex'} rounded-full border border-white/20 bg-white/5 p-0.5 text-sm`}
      role="group"
      aria-label="Show incidents as"
    >
      {(
        [
          ['list', 'List', List],
          ['map', 'Map', MapIcon],
        ] as const
      ).map(([value, label, Icon]) => (
        <button
          key={value}
          type="button"
          className={`inline-flex items-center justify-center gap-1.5 rounded-full px-2.5 py-1 ${wide ? 'flex-1' : ''} ${
            view === value ? 'bg-white font-semibold text-slate-900' : 'text-white/80 hover:bg-white/10'
          }`}
          aria-pressed={view === value}
          title={`Show incidents as a ${label.toLowerCase()}`}
          onClick={() => onChange(value)}
        >
          <Icon className="h-4 w-4" aria-hidden />
          {label}
        </button>
      ))}
    </div>
  );
}

function Header({
  connectionStatus,
  isPollingFallback,
  pollIntervalMs,
  statsHidden,
  onToggleStats,
  liveAudioOn,
  onToggleLiveAudio,
  view,
  onChangeView,
}: {
  connectionStatus: 'connecting' | 'live' | 'reconnecting' | 'offline';
  isPollingFallback: boolean;
  pollIntervalMs: number;
  statsHidden: boolean;
  onToggleStats: () => void;
  liveAudioOn: boolean;
  onToggleLiveAudio: () => void;
  view: FeedView;
  /** Omitted on phones, where the switch has its own row. */
  onChangeView?: (view: FeedView) => void;
}) {
  const statusConfig =
    connectionStatus === 'live'
      ? { label: 'Live', dotClass: 'bg-lime-300' }
      : connectionStatus === 'reconnecting'
        ? { label: 'Reconnecting', dotClass: 'bg-amber-300' }
        : connectionStatus === 'connecting'
          ? { label: 'Connecting', dotClass: 'bg-sky-300' }
          : { label: 'Offline', dotClass: 'bg-rose-300' };

  return (
    <div className="flex items-center justify-between gap-3">
      <h1 className="min-w-0 text-xl font-semibold md:text-2xl">
        Dispatch<span className="hidden sm:inline"> Intelligence</span>
      </h1>
      <div className="flex flex-none items-center gap-2">
        {onChangeView ? <ViewToggle view={view} onChange={onChangeView} /> : null}
        <button
          type="button"
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm ${
            liveAudioOn
              ? 'border-safety bg-safety font-semibold text-black'
              : 'border-white/20 bg-white/5 text-white/80 hover:bg-white/10'
          }`}
          aria-pressed={liveAudioOn}
          aria-label="Auto-play new dispatches"
          title={liveAudioOn ? 'Stop playing new dispatches' : 'Play new dispatches as they arrive'}
          onClick={onToggleLiveAudio}
        >
          {liveAudioOn ? <Volume2 className="h-4 w-4" aria-hidden /> : <VolumeX className="h-4 w-4" aria-hidden />}
          <span className="hidden sm:inline">Auto-play</span>
        </button>
        <button
          type="button"
          className="inline-flex items-center gap-1.5 rounded-full border border-white/20 bg-white/5 px-3 py-1.5 text-sm text-white/80 hover:bg-white/10"
          aria-expanded={!statsHidden}
          aria-label={statsHidden ? 'Show stats' : 'Hide stats'}
          title={statsHidden ? 'Show stats' : 'Hide stats'}
          onClick={onToggleStats}
        >
          <BarChart3 className="h-4 w-4" aria-hidden />
          <ChevronDown className={`h-4 w-4 transition ${statsHidden ? '' : 'rotate-180'}`} aria-hidden />
        </button>
        <div className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-3 py-1.5 text-sm">
          <span className={`h-2 w-2 rounded-full ${statusConfig.dotClass}`} aria-hidden />
          <span>{isPollingFallback ? `Polling (${Math.floor(pollIntervalMs / 1000)}s)` : statusConfig.label}</span>
        </div>
      </div>
    </div>
  );
}

function KpiStrip({ incidents, nowMs }: { incidents: DispatchIncident[]; nowMs: number }) {
  const oneHourAgo = nowMs - 3600 * 1000;
  const fiveMinutesAgo = nowMs - 300 * 1000;
  const incidentsLastHour = incidents.filter((incident) => Date.parse(incident.dispatched_at) >= oneHourAgo);
  const incidentsLastFive = incidents.filter((incident) => Date.parse(incident.dispatched_at) >= fiveMinutesAgo);
  const activeUnits = new Set(incidentsLastHour.flatMap((incident) => incident.units));
  const activeCities = new Set(incidentsLastHour.flatMap((incident) => citiesOfIncident(incident.units)));
  const specialCalls = incidentsLastHour.filter((incident) => incident.special_call).length;
  const top = topCategory(incidentsLastHour);

  return (
    // phones: one swipeable row instead of four stacked full-width cards
    <div className="-mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-1 md:mx-0 md:grid md:grid-cols-2 md:gap-4 md:overflow-visible md:px-0 md:pb-0 xl:grid-cols-4 [&>*]:min-w-[9.5rem] [&>*]:flex-none [&>*]:snap-start md:[&>*]:min-w-0">
      <div className="card-surface p-3 md:p-4">
        <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted md:text-xs">Incidents · 1h</div>
        <div className="mt-1 text-2xl md:mt-2 md:text-3xl font-extrabold">{incidentsLastHour.length}</div>
        <div className="mt-0.5 text-xs text-muted md:mt-1 md:text-sm">{incidentsLastFive.length} in last 5 min</div>
      </div>
      <div className="card-surface p-3 md:p-4">
        <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted md:text-xs">Active Units</div>
        <div className="mt-1 text-2xl md:mt-2 md:text-3xl font-extrabold">{activeUnits.size}</div>
        <div className="mt-0.5 text-xs text-muted md:mt-1 md:text-sm">{activeCities.size} cities</div>
      </div>
      <div className="card-surface p-3 md:p-4">
        <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted md:text-xs">Special Calls</div>
        <div className="mt-1 text-2xl md:mt-2 md:text-3xl font-extrabold text-dispatch-fire">{specialCalls}</div>
        <div className="mt-0.5 text-xs text-muted md:mt-1 md:text-sm">last 1h</div>
      </div>
      <div className="card-surface p-3 md:p-4">
        <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted md:text-xs">Top Category</div>
        <div className="mt-1.5 text-lg font-extrabold md:mt-3">{top ? `${top.category} · ${top.count}` : 'n/a'}</div>
        <div className="mt-1 text-xs text-muted md:mt-2 md:text-sm">filtered from current snapshot</div>
      </div>
    </div>
  );
}

function LoadingPanels() {
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(22rem,28rem)_1fr]">
      <div className="space-y-3">
        {Array.from({ length: 4 }).map((_, index) => (
          <div key={index} className="rounded-xl border border-white/10 bg-slate-900/85 p-4">
            <div className="skeleton mb-3 h-6 w-36" />
            <div className="skeleton mb-3 h-5 w-52" />
            <div className="skeleton h-4 w-44" />
          </div>
        ))}
      </div>
      <div className="rounded-xl border border-white/10 bg-slate-900/85 p-5">
        <div className="skeleton mb-4 h-6 w-48" />
        <div className="skeleton mb-4 h-10 w-80" />
        <div className="skeleton h-48 w-full" />
      </div>
    </div>
  );
}

type LocationState = { fromList?: boolean } | null;

type FeedView = 'list' | 'map';

const NEW_INCIDENT_HOLD_SCROLL_Y = 300;
const NEW_INCIDENT_RELEASE_SCROLL_Y = 80;

function parseIncidentId(value: string | undefined): number | null {
  if (!value) {
    return null;
  }
  const id = Number(value);
  return Number.isInteger(id) && id > 0 ? id : null;
}

/**
 * Loads an incident that a /dispatch/:id link points at but that isn't in the
 * live snapshot (older than the latest 200).
 */
function useLinkedIncident(id: number | null, inSnapshot: boolean, snapshotLoaded: boolean) {
  const [state, setState] = useState<{ id: number; incident: DispatchIncident | null; failed: boolean } | null>(null);

  // Depends only on the inputs: re-running on our own state change would cancel
  // the request in flight.
  useEffect(() => {
    if (id === null || inSnapshot || !snapshotLoaded) {
      return;
    }
    let cancelled = false;
    setState({ id, incident: null, failed: false });
    fetchDispatchIncident(id)
      .then((incident) => {
        if (!cancelled) {
          setState({ id, incident, failed: incident === null });
        }
      })
      .catch((err) => {
        console.error('Failed to load incident', id, err);
        if (!cancelled) {
          setState({ id, incident: null, failed: true });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [id, inSnapshot, snapshotLoaded]);

  if (id === null || state?.id !== id) {
    return { incident: null, loading: id !== null && !inSnapshot, failed: false };
  }
  return { incident: state.incident, loading: !state.incident && !state.failed, failed: state.failed };
}

/**
 * Phones: while the reader is scrolled down the list, hold back newly arrived
 * incidents instead of inserting them above their thumb; surface them as a pill.
 */
function useHeldNewIncidents(incidents: DispatchIncident[], active: boolean) {
  const knownIdsRef = useRef<Set<number>>(new Set());
  const [heldIds, setHeldIds] = useState<Set<number>>(new Set());

  useEffect(() => {
    const known = knownIdsRef.current;
    const fresh = incidents.filter((incident) => !known.has(incident.id)).map((incident) => incident.id);
    if (fresh.length === 0) {
      return;
    }
    if (active && known.size > 0 && window.scrollY > NEW_INCIDENT_HOLD_SCROLL_Y) {
      setHeldIds((current) => new Set([...current, ...fresh]));
      return;
    }
    fresh.forEach((id) => known.add(id));
  }, [active, incidents]);

  const release = useCallback(() => {
    setHeldIds((current) => {
      if (current.size === 0) {
        return current;
      }
      current.forEach((id) => knownIdsRef.current.add(id));
      return new Set();
    });
  }, []);

  useEffect(() => {
    if (!active) {
      release();
      return () => {};
    }
    const onScroll = () => {
      if (window.scrollY < NEW_INCIDENT_RELEASE_SCROLL_Y) {
        release();
      }
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, [active, release]);

  return { heldIds, release };
}

export function DispatchPage() {
  const {
    incidents,
    loading,
    error,
    refreshSnapshot,
    connectionStatus,
    isPollingFallback,
    pollIntervalMs,
  } = useDispatchIncidents();
  const [filters, setFilters] = useState<DispatchFiltersState>(DEFAULT_FILTERS);
  const [nowMs, setNowMs] = useState(Date.now());
  const [statsHidden, setStatsHidden] = useState(readStatsHidden);
  const isDesktop = useIsDesktop();
  const navigate = useNavigate();
  const location = useLocation();
  const routeIncidentId = parseIncidentId(useParams().incidentId);
  // In the URL, so Back from an incident returns to the map on phones.
  const [searchParams] = useSearchParams();
  const view: FeedView = searchParams.get('view') === 'map' ? 'map' : 'list';
  const viewSearch = view === 'map' ? '?view=map' : '';
  const listScrollYRef = useRef<number | null>(null);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 1000);

    return () => {
      window.clearInterval(timer);
    };
  }, []);

  const filteredIncidents = useMemo(
    () => incidents.filter((incident) => passesFilters(incident, filters, nowMs)),
    [filters, incidents, nowMs]
  );

  // The map shows the last 30 minutes itself, so it ignores the time filter.
  const mapView = useMemo(
    () =>
      buildMapPins(
        incidents.filter((incident) => passesFilters(incident, { ...filters, time: 'all' }, 0)),
        nowMs
      ),
    [filters, incidents, nowMs]
  );
  const mapTableIncidents = useMemo(() => mapIncidents(mapView), [mapView]);
  const mapSectionRef = useRef<HTMLDivElement>(null);

  // Every new dispatch is recent, so the time filter doesn't apply to live audio.
  const matchesLiveAudio = useCallback(
    (incident: DispatchIncident) => passesFilters(incident, { ...filters, time: 'all' }, 0),
    [filters]
  );
  const liveAudio = useLiveAudio(incidents, matchesLiveAudio);
  const liveAudioOn = liveAudio.state === 'on';
  // The URL decides the selection, even when filters hide that incident from the list.
  const routeIncidentInSnapshot = useMemo(
    () => (routeIncidentId === null ? null : incidents.find((incident) => incident.id === routeIncidentId) ?? null),
    [incidents, routeIncidentId]
  );
  const linked = useLinkedIncident(routeIncidentId, routeIncidentInSnapshot !== null, !loading);
  const routeIncident = routeIncidentInSnapshot ?? linked.incident;

  // Desktop list with nothing in the URL keeps the old behavior: show the newest match.
  // The map shows details only for an incident someone opened.
  const selectedIncident =
    routeIncidentId !== null ? routeIncident : isDesktop && view === 'list' ? filteredIncidents[0] ?? null : null;

  // On the map, phones open the incident over the map too, not on a page of its own.
  const mobileDetail = !isDesktop && routeIncidentId !== null && view === 'list';
  const mobileList = !isDesktop && routeIncidentId === null;

  const { heldIds, release } = useHeldNewIncidents(incidents, mobileList && view === 'list');
  const feedIncidents = useMemo(
    () => (mobileList && heldIds.size > 0 ? filteredIncidents.filter((incident) => !heldIds.has(incident.id)) : filteredIncidents),
    [filteredIncidents, heldIds, mobileList]
  );
  const heldMatchingCount = mobileList ? filteredIncidents.length - feedIncidents.length : 0;

  const handleSelect = (id: number) => {
    if (isDesktop) {
      // desktop: switching incidents shouldn't pile up Back-button history
      navigate(`/dispatch/${id}${viewSearch}`, { replace: true });
      return;
    }
    if (view === 'map' && routeIncidentId !== null) {
      // Another incident over the map: still one Back step to the bare map.
      navigate(`/dispatch/${id}${viewSearch}`, { replace: true, state: location.state });
      return;
    }
    listScrollYRef.current = window.scrollY;
    navigate(`/dispatch/${id}${viewSearch}`, { state: { fromList: true } satisfies LocationState });
  };

  const changeView = (next: FeedView) => {
    // Opening the map starts with no incident laid over it.
    const path = routeIncidentId !== null && isDesktop && next === 'list' ? `/dispatch/${routeIncidentId}` : '/dispatch';
    navigate(`${path}${next === 'map' ? '?view=map' : ''}`, { replace: true });
  };

  // Desktop with nothing in the URL follows the newest incident; stay on the one
  // being played so the next dispatch doesn't cut it off.
  const pinSelectedIncident = () => {
    if (routeIncidentId === null && selectedIncident) {
      handleSelect(selectedIncident.id);
    }
  };

  const handleBack = () => {
    if ((location.state as LocationState)?.fromList) {
      navigate(-1);
    } else {
      navigate(`/dispatch${viewSearch}`, { replace: true });
    }
  };

  const handleBackRef = useRef(handleBack);
  handleBackRef.current = handleBack;

  const handlePlayAudio = () => {
    liveAudio.pause();
    if (isDesktop) {
      pinSelectedIncident();
    }
  };

  const openPlayingIncident = (id: number) => {
    if (id === routeIncidentId) {
      return;
    }
    if (mobileDetail) {
      // Keep one Back step between any incident and the list.
      navigate(`/dispatch/${id}${viewSearch}`, { replace: true, state: location.state });
      return;
    }
    handleSelect(id);
  };

  const nowPlayingBar = (
    <NowPlayingBar
      state={liveAudio.state}
      current={liveAudio.current}
      waitingCount={playableQueue(liveAudio.queue, matchesLiveAudio, nowMs).length}
      onOpen={openPlayingIncident}
      onSkip={liveAudio.skip}
      onRestart={liveAudio.start}
      onStop={liveAudio.stop}
    />
  );

  const showNewIncidents = () => {
    release();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const mapOverlayOpen = view === 'map' && routeIncidentId !== null;

  // Phones: open the detail at the top, and come back to the same spot in the list.
  // On the map, bring the map into view so the incident laid over it can be seen.
  useLayoutEffect(() => {
    if (mapOverlayOpen) {
      const top = mapSectionRef.current?.getBoundingClientRect().top;
      if (top !== undefined && (top < 0 || top > window.innerHeight / 3)) {
        mapSectionRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' });
      }
      return;
    }
    if (isDesktop) {
      return;
    }
    if (routeIncidentId !== null) {
      window.scrollTo(0, 0);
    } else if (listScrollYRef.current !== null) {
      window.scrollTo(0, listScrollYRef.current);
      listScrollYRef.current = null;
    }
  }, [isDesktop, mapOverlayOpen, routeIncidentId]);

  // Esc closes the incident laid over the map.
  useEffect(() => {
    if (!mapOverlayOpen) {
      return () => {};
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        handleBackRef.current();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mapOverlayOpen]);

  if (mobileDetail) {
    return (
      <div className="space-y-4">
        <button
          type="button"
          className="inline-flex items-center gap-2 rounded-lg border border-white/20 bg-white/5 px-3 py-2 text-sm font-semibold text-white/85"
          onClick={handleBack}
        >
          <ArrowLeft className="h-4 w-4" aria-hidden />
          All incidents
        </button>
        {nowPlayingBar}
        {selectedIncident ? (
          <IncidentDetail
            incident={selectedIncident}
            nowMs={nowMs}
            onPlayAudio={handlePlayAudio}
            liveAudioOn={liveAudioOn}
          />
        ) : linked.failed ? (
          <div className="rounded-xl border border-dashed border-white/20 p-8 text-center text-sm text-white/55">
            Incident #{routeIncidentId} could not be found.
          </div>
        ) : (
          <div className="rounded-xl border border-white/10 bg-slate-900/85 p-5">
            <div className="skeleton mb-4 h-6 w-48" />
            <div className="skeleton mb-4 h-10 w-64" />
            <div className="skeleton h-48 w-full" />
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <Header
        connectionStatus={connectionStatus}
        isPollingFallback={isPollingFallback}
        pollIntervalMs={pollIntervalMs}
        statsHidden={statsHidden}
        onToggleStats={() => {
          writeStatsHidden(!statsHidden);
          setStatsHidden(!statsHidden);
        }}
        liveAudioOn={liveAudioOn}
        onToggleLiveAudio={liveAudioOn ? liveAudio.stop : liveAudio.start}
        view={view}
        onChangeView={isDesktop ? changeView : undefined}
      />

      {nowPlayingBar}

      {statsHidden ? null : <KpiStrip incidents={incidents} nowMs={nowMs} />}

      <DispatchFilters
        filters={filters}
        incidents={incidents}
        resultCount={filteredIncidents.length}
        onChange={setFilters}
        collapsible={!isDesktop}
      />

      {isDesktop ? null : <ViewToggle view={view} onChange={changeView} wide />}

      {error ? (
        <div className="alert alert-error flex items-center justify-between">
          <span>{error}</span>
          <button className="btn btn-sm" onClick={() => void refreshSnapshot()}>
            Retry
          </button>
        </div>
      ) : null}

      {heldMatchingCount > 0 ? (
        <button
          type="button"
          className="fixed left-1/2 top-28 z-30 inline-flex -translate-x-1/2 items-center gap-2 rounded-full bg-safety px-4 py-2 text-sm font-bold text-black shadow-xl"
          onClick={showNewIncidents}
        >
          <ArrowUp className="h-4 w-4" aria-hidden />
          {heldMatchingCount} new {heldMatchingCount === 1 ? 'incident' : 'incidents'}
        </button>
      ) : null}

      {loading && incidents.length === 0 ? (
        <LoadingPanels />
      ) : view === 'map' ? (
        <div className="space-y-4">
          <div ref={mapSectionRef} className="relative scroll-mt-24">
            <FeedMap
              className="h-[65vh] min-h-80 lg:h-[70vh] lg:min-h-[28rem]"
              pins={mapView.pins}
              selectedId={mapOverlayOpen ? routeIncidentId : null}
              playingId={liveAudio.current?.id ?? null}
              nowMs={nowMs}
              onSelect={handleSelect}
            />
            {mapOverlayOpen ? (
              <div
                className="absolute inset-2 z-10 overflow-y-auto overscroll-contain rounded-xl bg-slate-950 shadow-2xl shadow-black/60 lg:inset-y-3 lg:left-auto lg:right-3 lg:w-[min(42rem,calc(100%-1.5rem))]"
                role="dialog"
                aria-label="Incident details"
              >
                {selectedIncident ? (
                  <IncidentDetail
                    incident={selectedIncident}
                    nowMs={nowMs}
                    onPlayAudio={handlePlayAudio}
                    liveAudioOn={liveAudioOn}
                    onClose={handleBack}
                  />
                ) : (
                  <div className="flex items-start justify-between gap-3 rounded-xl border border-white/10 bg-slate-900/95 p-5 text-sm text-white/65">
                    {linked.failed ? `Incident #${routeIncidentId} could not be found.` : 'Loading incident…'}
                    <button
                      type="button"
                      className="rounded-lg border border-white/15 px-2 py-1 text-white/80 hover:bg-white/10"
                      aria-label="Close incident details"
                      onClick={handleBack}
                    >
                      ✕
                    </button>
                  </div>
                )}
              </div>
            ) : null}
          </div>
          <MapIncidentTable
            incidents={mapTableIncidents}
            selectedId={mapOverlayOpen ? routeIncidentId : null}
            nowMs={nowMs}
            onSelect={handleSelect}
          />
        </div>
      ) : isDesktop ? (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(22rem,28rem)_1fr]">
          <div className="lg:sticky lg:top-24 lg:h-[calc(100vh-7rem)] lg:min-h-[32rem]">
            <IncidentFeed
              incidents={feedIncidents}
              selectedId={selectedIncident?.id ?? null}
              nowMs={nowMs}
              onSelect={handleSelect}
            />
          </div>
          <div className="lg:sticky lg:top-24">
            {routeIncidentId !== null && !selectedIncident ? (
              <div className="rounded-xl border border-dashed border-white/20 p-8 text-center text-sm text-white/55">
                {linked.failed ? `Incident #${routeIncidentId} could not be found.` : 'Loading incident…'}
              </div>
            ) : (
              <IncidentDetail
                incident={selectedIncident}
                nowMs={nowMs}
                onPlayAudio={handlePlayAudio}
                liveAudioOn={liveAudioOn}
              />
            )}
          </div>
        </div>
      ) : (
        <IncidentFeed incidents={feedIncidents} selectedId={null} nowMs={nowMs} onSelect={handleSelect} />
      )}
    </div>
  );
}
