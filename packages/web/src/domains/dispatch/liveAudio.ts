// Pure queue rules for playing new dispatches as they arrive.

/** Too old to call live: e.g. after a burst, or recordings recovered after an outage. */
export const LIVE_MAX_AGE_MS = 5 * 60_000;

interface Queueable {
  id: number;
  dispatched_at: string;
}

type Matches<T> = (incident: T) => boolean;

/**
 * Incidents not seen before, oldest first. Marks them all as seen, so turning live
 * audio on later never replays what was already on screen.
 */
export function takeUnseen<T extends Queueable>(incidents: T[], seenIds: Set<number>): T[] {
  const unseen = incidents.filter((incident) => !seenIds.has(incident.id));
  unseen.forEach((incident) => seenIds.add(incident.id));
  return unseen.sort((left, right) => left.id - right.id);
}

/** The queue without dispatches that went stale or no longer match the filters. */
export function playableQueue<T extends Queueable>(queue: T[], matches: Matches<T>, nowMs: number): T[] {
  return queue.filter((incident) => {
    const dispatchedMs = Date.parse(incident.dispatched_at);
    return Number.isFinite(dispatchedMs) && nowMs - dispatchedMs <= LIVE_MAX_AGE_MS && matches(incident);
  });
}
