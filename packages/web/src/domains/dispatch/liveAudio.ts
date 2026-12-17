// Pure queue rules for playing new dispatches as they arrive.

/** How long a dispatch may wait in the queue before it's no longer worth playing. */
export const LIVE_MAX_WAIT_MS = 5 * 60_000;

/**
 * How late a dispatch may arrive. Busy channels make one long recording, so its first
 * dispatches arrive minutes after they aired; recordings recovered after an outage are
 * much older than that.
 */
export const LIVE_MAX_DELAY_MS = 15 * 60_000;

interface Queueable {
  id: number;
  dispatched_at: string;
  /** When the API stored it, which is when it reached the feed. */
  created_at: string;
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

/** The queue without dispatches that arrived too late, waited too long or no longer match the filters. */
export function playableQueue<T extends Queueable>(queue: T[], matches: Matches<T>, nowMs: number): T[] {
  return queue.filter((incident) => {
    const arrivedMs = Date.parse(incident.created_at);
    const delayMs = arrivedMs - Date.parse(incident.dispatched_at);
    // An unreadable time gives NaN, which fails both comparisons.
    return nowMs - arrivedMs <= LIVE_MAX_WAIT_MS && delayMs <= LIVE_MAX_DELAY_MS && matches(incident);
  });
}
