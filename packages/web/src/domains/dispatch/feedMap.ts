// Pure rules for the Dispatch feed map: which incidents get a pin, and how they group.

/** How long a pin stays after the last dispatch to its address. */
export const MAP_WINDOW_MS = 30 * 60_000;
/** Opacity of a pin about to expire; a new one is fully opaque. */
export const OLDEST_PIN_OPACITY = 0.35;

interface Mappable {
  id: number;
  dispatched_at: string;
  address: string;
  lat: number | null;
  lon: number | null;
  inferred_address: string | null;
}

export interface MapPin<T extends Mappable> {
  /** The address, normalized; stable while the pin exists. */
  key: string;
  lat: number;
  lon: number;
  /** The newest dispatch to the address: its type colors the pin, and a click opens it. */
  latest: T;
  /** Every dispatch to the address in this pin, newest first. */
  incidents: T[];
  latestMs: number;
}

const WORDS: Record<string, string> = {
  north: 'n', south: 's', east: 'e', west: 'w',
  street: 'st', avenue: 'ave', road: 'rd', drive: 'dr', boulevard: 'blvd', lane: 'ln',
  place: 'pl', court: 'ct', circle: 'cir', parkway: 'pkwy', trail: 'trl', highway: 'hwy',
  and: '&', at: '&',
};

/** "1110 North Dysart Road" and "1110 N Dysart Rd" are the same address. */
export function addressKey(address: string): string {
  return address
    .toLowerCase()
    .replace(/[^a-z0-9& ]+/g, ' ')
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => WORDS[word] ?? word)
    .join(' ');
}

function dispatchedMs(incident: Mappable): number {
  return Date.parse(incident.dispatched_at);
}

/**
 * One pin per address for incidents dispatched in the last 30 minutes. Another dispatch to
 * the address restarts its 30 minutes, so a pin holds every dispatch in an unbroken run that
 * reaches into the window. Returns pins (newest first) and the recent incidents without a
 * location, newest first.
 */
export function buildMapPins<T extends Mappable>(
  incidents: T[],
  nowMs: number
): { pins: MapPin<T>[]; unlocated: T[] } {
  const byAddress = new Map<string, T[]>();
  const unlocated: T[] = [];

  for (const incident of incidents) {
    const ms = dispatchedMs(incident);
    if (!Number.isFinite(ms)) {
      continue;
    }
    if (incident.lat === null || incident.lon === null) {
      if (nowMs - ms <= MAP_WINDOW_MS) {
        unlocated.push(incident);
      }
      continue;
    }
    const key = addressKey(incident.inferred_address ?? incident.address);
    const group = byAddress.get(key) ?? [];
    group.push(incident);
    byAddress.set(key, group);
  }

  const pins: MapPin<T>[] = [];
  for (const [key, group] of byAddress) {
    group.sort((left, right) => dispatchedMs(right) - dispatchedMs(left) || right.id - left.id);
    const latest = group[0];
    const latestMs = dispatchedMs(latest);
    if (nowMs - latestMs > MAP_WINDOW_MS) {
      continue;
    }
    // Walk back while each earlier dispatch is within 30 minutes of the next one.
    const run = [latest];
    for (let index = 1; index < group.length; index += 1) {
      if (dispatchedMs(group[index - 1]) - dispatchedMs(group[index]) > MAP_WINDOW_MS) {
        break;
      }
      run.push(group[index]);
    }
    pins.push({ key, lat: latest.lat as number, lon: latest.lon as number, latest, incidents: run, latestMs });
  }

  pins.sort((left, right) => right.latestMs - left.latestMs || right.latest.id - left.latest.id);
  unlocated.sort((left, right) => dispatchedMs(right) - dispatchedMs(left) || right.id - left.id);
  return { pins, unlocated };
}

/** Pins fade as their 30 minutes run out. */
export function pinOpacity(latestMs: number, nowMs: number): number {
  const age = Math.min(Math.max((nowMs - latestMs) / MAP_WINDOW_MS, 0), 1);
  return Math.round((1 - age * (1 - OLDEST_PIN_OPACITY)) * 100) / 100;
}

/** Every incident the map stands for (its pins' and the unlocated ones), newest first. */
export function mapIncidents<T extends Mappable>(view: { pins: MapPin<T>[]; unlocated: T[] }): T[] {
  return [...view.pins.flatMap((pin) => pin.incidents), ...view.unlocated].sort(
    (left, right) => dispatchedMs(right) - dispatchedMs(left) || right.id - left.id
  );
}
