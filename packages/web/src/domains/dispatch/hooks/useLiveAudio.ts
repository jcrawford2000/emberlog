import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ApiError } from '../../../core/api/client';
import { fetchIncidentAudio } from '../api';
import { playableQueue, takeUnseen } from '../liveAudio';
import type { DispatchIncident } from '../types';

/** "paused": playback was interrupted and the user has to restart it. */
export type LiveAudioState = 'off' | 'on' | 'paused';

const CLIP_RETRY_MS = 1_000;
// Give up on a clip rather than hold up the queue.
const CLIP_DEADLINE_MS = 15_000;

// A few silent samples. Browsers only let a page start sound by itself on an
// element the user has already started, so switching live audio on plays this.
const SILENCE =
  'data:audio/wav;base64,UklGRjQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YRAAAACAgICAgICAgICAgICAgICA';

/** The clip is uploaded just after the incident is stored, so a 404 can mean "not yet". */
async function fetchNewClip(incidentId: number, signal: AbortSignal): Promise<Blob> {
  for (;;) {
    try {
      return await fetchIncidentAudio(incidentId, signal);
    } catch (err) {
      if (signal.aborted || !(err instanceof ApiError && err.status === 404)) {
        throw err;
      }
    }
    await new Promise((resolve) => window.setTimeout(resolve, CLIP_RETRY_MS));
    signal.throwIfAborted();
  }
}

/** Plays dispatches as they arrive, one at a time, skipping those that don't match. */
export function useLiveAudio(incidents: DispatchIncident[], matches: (incident: DispatchIncident) => boolean) {
  const [state, setState] = useState<LiveAudioState>('off');
  const [queue, setQueue] = useState<DispatchIncident[]>([]);
  const [current, setCurrent] = useState<DispatchIncident | null>(null);
  const elementRef = useRef<HTMLAudioElement | null>(null);
  const seenIdsRef = useRef<Set<number>>(new Set());

  const finish = useCallback((next: LiveAudioState) => {
    setState(next);
    setCurrent(null);
    setQueue([]);
  }, []);

  /** Must be called from a click or tap. Starts with the next new dispatch, not a backlog. */
  const start = useCallback(() => {
    const element = (elementRef.current ??= new Audio());
    element.src = SILENCE;
    element.play().catch(() => {
      // Cut short by the first clip, or blocked; a blocked clip is handled when it plays.
    });
    setState('on');
  }, []);

  const stop = useCallback(() => finish('off'), [finish]);

  /** For when something else starts playing. Does nothing unless live audio is on. */
  const pause = useCallback(() => {
    if (state === 'on') {
      finish('paused');
    }
  }, [finish, state]);

  const skip = useCallback(() => setCurrent(null), []);

  useEffect(() => {
    const firstLoad = seenIdsRef.current.size === 0;
    const arrived = takeUnseen(incidents, seenIdsRef.current);
    if (firstLoad || state !== 'on') {
      return;
    }
    const playable = playableQueue(arrived, matches, Date.now());
    if (playable.length > 0) {
      setQueue((waiting) => [...waiting, ...playable]);
    }
  }, [incidents, matches, state]);

  // Before paint, so the status doesn't flash "waiting" between two queued clips.
  useLayoutEffect(() => {
    if (state !== 'on' || current || queue.length === 0) {
      return;
    }
    const [next, ...rest] = playableQueue(queue, matches, Date.now());
    setCurrent(next ?? null);
    setQueue(rest);
  }, [current, matches, queue, state]);

  useEffect(() => {
    const element = elementRef.current;
    if (!current || !element) {
      return;
    }
    const controller = new AbortController();
    const deadline = window.setTimeout(() => controller.abort(), CLIP_DEADLINE_MS);
    let url: string | null = null;
    let closed = false;

    const playNext = () => setCurrent(null);
    const onPause = () => {
      // Also fires at the end of a clip. Otherwise something outside the page stopped
      // it: a headset button, the lock screen, a phone call.
      if (!element.ended) {
        finish('paused');
      }
    };

    const play = async () => {
      try {
        const clip = await fetchNewClip(current.id, controller.signal);
        window.clearTimeout(deadline);
        if (closed) {
          return;
        }
        url = URL.createObjectURL(clip);
        element.src = url;
        element.addEventListener('ended', playNext);
        element.addEventListener('error', playNext);
        await element.play();
        if (!closed) {
          element.addEventListener('pause', onPause);
        }
      } catch (err) {
        if (closed) {
          return;
        }
        if (err instanceof DOMException && err.name === 'NotAllowedError') {
          finish('paused');
          return;
        }
        console.warn('Skipping live audio for incident', current.id, err);
        playNext();
      }
    };
    void play();

    return () => {
      closed = true;
      controller.abort();
      window.clearTimeout(deadline);
      element.removeEventListener('ended', playNext);
      element.removeEventListener('error', playNext);
      element.removeEventListener('pause', onPause);
      element.pause();
      if (url) {
        URL.revokeObjectURL(url);
      }
    };
  }, [current, finish]);

  return { state, current, queue, start, stop, pause, skip };
}
