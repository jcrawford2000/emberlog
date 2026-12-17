// Pure helpers for the dispatch audio player.

/** How long the API keeps clips (INCIDENT_AUDIO_RETENTION_DAYS); only decides which message to show. */
const AUDIO_RETENTION_DAYS = 30;
const DAY_MS = 24 * 60 * 60 * 1000;

/**
 * Loudness of `samples` in `bucketCount` equal slices, scaled so the loudest is 1.
 * Uses RMS rather than peaks: radio audio is heavily compressed, so peaks look flat.
 */
export function waveformLevels(samples: Float32Array, bucketCount: number): number[] {
  const levels: number[] = [];
  for (let bucket = 0; bucket < bucketCount; bucket += 1) {
    const start = Math.floor((bucket * samples.length) / bucketCount);
    const end = Math.floor(((bucket + 1) * samples.length) / bucketCount);
    let sum = 0;
    for (let index = start; index < end; index += 1) {
      sum += samples[index] * samples[index];
    }
    levels.push(end > start ? Math.sqrt(sum / (end - start)) : 0);
  }
  const loudest = Math.max(...levels, 0);
  return loudest > 0 ? levels.map((level) => level / loudest) : levels;
}

/** "0:07", "1:05". */
export function formatPlaybackTime(seconds: number): string {
  const whole = Number.isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : 0;
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

/** Why there's no clip: it expired, or none was ever saved. */
export function missingAudioMessage(createdAt: string, nowMs: number): string {
  const createdMs = Date.parse(createdAt);
  if (Number.isFinite(createdMs) && nowMs - createdMs > AUDIO_RETENTION_DAYS * DAY_MS) {
    return 'Audio no longer available';
  }
  return 'No audio saved for this dispatch';
}
