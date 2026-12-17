import { LoaderCircle, Pause, Play, RotateCw, VolumeX } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { formatPlaybackTime, missingAudioMessage } from '../audio';
import { CATEGORY_BG_CLASS, type DispatchCategory } from '../categories';
import { useIncidentAudio, WAVEFORM_BARS } from '../hooks/useIncidentAudio';

interface AudioPlayerProps {
  incidentId: number;
  createdAt: string;
  category: DispatchCategory;
  onPlay?: () => void;
  /** Live audio is on: stop this clip so the two don't overlap. */
  liveAudioOn: boolean;
}

const ARROW_SEEK_SECONDS = 1;
const ARROW_DIRECTION: Record<string, number> = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 };
const FLAT_WAVEFORM: number[] = Array.from({ length: WAVEFORM_BARS }, () => 0);

function ReadyPlayer({
  url,
  levels,
  decodedDuration,
  category,
  onPlay,
  liveAudioOn,
}: {
  url: string;
  levels: number[] | null;
  decodedDuration: number | null;
  category: DispatchCategory;
  onPlay?: () => void;
  liveAudioOn: boolean;
}) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [position, setPosition] = useState(0);
  const [duration, setDuration] = useState(decodedDuration ?? 0);
  const [failed, setFailed] = useState(false);

  // `timeupdate` fires about 4 times a second, which looks jerky on a 10 s clip.
  useEffect(() => {
    if (!playing) {
      return;
    }
    let frame = 0;
    const tick = () => {
      if (audioRef.current) {
        setPosition(audioRef.current.currentTime);
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  useEffect(() => {
    if (liveAudioOn) {
      audioRef.current?.pause();
    }
  }, [liveAudioOn]);

  const togglePlay = () => {
    const element = audioRef.current;
    if (!element) {
      return;
    }
    if (!element.paused) {
      element.pause();
      return;
    }
    onPlay?.();
    element.play().catch((err: unknown) => {
      // AbortError: paused or closed before playback began. Not a failure.
      if (!(err instanceof DOMException && err.name === 'AbortError')) {
        console.error('Could not play dispatch audio', err);
        setFailed(true);
      }
    });
  };

  const seek = (seconds: number) => {
    if (audioRef.current) {
      audioRef.current.currentTime = seconds;
    }
    setPosition(seconds);
  };

  const progress = duration > 0 ? Math.min(position / duration, 1) : 0;
  const bars = levels ?? FLAT_WAVEFORM;

  return (
    <div className="flex items-center gap-4">
      <audio
        ref={audioRef}
        src={url}
        preload="auto"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => {
          setPlaying(false);
          setPosition(0);
        }}
        onLoadedMetadata={(event) => {
          if (decodedDuration === null && Number.isFinite(event.currentTarget.duration)) {
            setDuration(event.currentTarget.duration);
          }
        }}
        onError={() => setFailed(true)}
      />
      <button
        type="button"
        className={`grid h-12 w-12 flex-none place-items-center rounded-full text-white disabled:opacity-40 ${CATEGORY_BG_CLASS[category]}`}
        aria-label={playing ? 'Pause dispatch audio' : 'Play dispatch audio'}
        disabled={failed}
        onClick={togglePlay}
      >
        {playing ? <Pause className="h-5 w-5" aria-hidden /> : <Play className="ml-0.5 h-5 w-5" aria-hidden />}
      </button>
      <div className="min-w-0 flex-1">
        <div className="relative rounded-sm has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-white/60">
          <div className="flex h-12 items-center gap-px sm:gap-0.5" aria-hidden>
            {bars.map((level, index) => (
              <span
                key={index}
                className={`min-h-0.5 flex-1 rounded-sm ${(index + 0.5) / bars.length <= progress ? CATEGORY_BG_CLASS[category] : 'bg-white/25'}`}
                style={{ height: `${Math.round(level * 100)}%` }}
              />
            ))}
          </div>
          {/* The real control: an invisible slider over the waveform, so tap, drag and arrow keys all seek. */}
          <input
            type="range"
            className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
            aria-label="Playback position"
            aria-valuetext={`${formatPlaybackTime(position)} of ${formatPlaybackTime(duration)}`}
            min={0}
            max={duration}
            step={0.1}
            value={Math.min(position, duration)}
            disabled={failed || duration === 0}
            onChange={(event) => seek(Number(event.target.value))}
            onKeyDown={(event) => {
              const direction = ARROW_DIRECTION[event.key];
              if (direction) {
                event.preventDefault(); // the native step is too small to be useful
                seek(Math.min(Math.max(position + direction * ARROW_SEEK_SECONDS, 0), duration));
              }
            }}
          />
        </div>
        <div className="mt-2 flex justify-between gap-3 font-mono text-xs text-white/55">
          <span>{formatPlaybackTime(position)}</span>
          {failed ? <span className="font-sans text-rose-300">This browser can’t play the clip</span> : null}
          <span>{formatPlaybackTime(duration)}</span>
        </div>
      </div>
    </div>
  );
}

/** Plays one incident's dispatch audio. Give it `key={incident.id}` so switching incidents stops playback. */
export function AudioPlayer({ incidentId, createdAt, category, onPlay, liveAudioOn }: AudioPlayerProps) {
  const { audio, retry } = useIncidentAudio(incidentId, createdAt);

  if (audio.status === 'ready') {
    return (
      <ReadyPlayer
        url={audio.url}
        levels={audio.levels}
        decodedDuration={audio.duration}
        category={category}
        onPlay={onPlay}
        liveAudioOn={liveAudioOn}
      />
    );
  }

  return (
    <div className="flex min-h-12 items-center gap-3 text-sm text-white/55" role="status">
      {audio.status === 'loading' || audio.status === 'pending' ? (
        <>
          <LoaderCircle className="h-5 w-5 animate-spin" aria-hidden />
          {audio.status === 'loading' ? 'Loading audio…' : 'Waiting for audio…'}
        </>
      ) : audio.status === 'missing' ? (
        <>
          <VolumeX className="h-5 w-5" aria-hidden />
          {missingAudioMessage(createdAt, Date.now())}
        </>
      ) : (
        <>
          <VolumeX className="h-5 w-5" aria-hidden />
          Couldn’t load the audio
          <button
            type="button"
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/20 bg-white/5 px-3 py-1.5 font-semibold text-white/85 hover:bg-white/10"
            onClick={retry}
          >
            <RotateCw className="h-4 w-4" aria-hidden />
            Retry
          </button>
        </>
      )}
    </div>
  );
}
