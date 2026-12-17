import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../../../core/api/client';
import { fetchIncidentAudio } from '../api';
import { waveformLevels } from '../audio';

export const WAVEFORM_BARS = 64;

// The transcriber uploads the clip just after creating the incident, so a brand
// new incident can show up here first. Keep asking for a short while.
const UPLOAD_GRACE_MS = 60_000;
const UPLOAD_RETRY_MS = 2_000;
const DECODE_SAMPLE_RATE = 48_000;

export type IncidentAudio =
  | { status: 'loading' | 'pending' | 'missing' | 'error' }
  | {
      status: 'ready';
      url: string;
      /** Null when the browser can't decode the clip for drawing. */
      levels: number[] | null;
      /** Seconds; null until the audio element reports it. */
      duration: number | null;
    };

async function decode(data: ArrayBuffer): Promise<{ levels: number[]; duration: number } | null> {
  try {
    // Offline context: unlike AudioContext it needs no user gesture.
    const context = new OfflineAudioContext(1, 1, DECODE_SAMPLE_RATE);
    const buffer = await context.decodeAudioData(data);
    return { levels: waveformLevels(buffer.getChannelData(0), WAVEFORM_BARS), duration: buffer.duration };
  } catch (err) {
    console.warn('Could not decode dispatch audio for the waveform', err);
    return null;
  }
}

/** Downloads an incident's clip (about 30 KB) once, for both playback and the waveform. */
export function useIncidentAudio(incidentId: number, createdAt: string) {
  const [audio, setAudio] = useState<IncidentAudio>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  // Only read when a clip is missing; a reformatted timestamp must not reload the audio.
  const createdAtRef = useRef(createdAt);
  createdAtRef.current = createdAt;

  useEffect(() => {
    const controller = new AbortController();
    let retryTimer: number | undefined;
    let url: string | null = null;

    const load = async () => {
      try {
        const blob = await fetchIncidentAudio(incidentId, controller.signal);
        const decoded = await decode(await blob.arrayBuffer());
        if (controller.signal.aborted) {
          return;
        }
        url = URL.createObjectURL(blob);
        setAudio({
          status: 'ready',
          url,
          levels: decoded?.levels ?? null,
          duration: decoded?.duration ?? null,
        });
      } catch (err) {
        if (controller.signal.aborted) {
          return;
        }
        if (!(err instanceof ApiError && err.status === 404)) {
          console.error('Failed to load audio for incident', incidentId, err);
          setAudio({ status: 'error' });
          return;
        }
        if (Date.now() - Date.parse(createdAtRef.current) < UPLOAD_GRACE_MS) {
          setAudio({ status: 'pending' });
          retryTimer = window.setTimeout(() => void load(), UPLOAD_RETRY_MS);
        } else {
          setAudio({ status: 'missing' });
        }
      }
    };

    setAudio({ status: 'loading' });
    void load();

    return () => {
      controller.abort();
      window.clearTimeout(retryTimer);
      if (url) {
        URL.revokeObjectURL(url);
      }
    };
  }, [incidentId, attempt]);

  const retry = useCallback(() => setAttempt((current) => current + 1), []);
  return { audio, retry };
}
