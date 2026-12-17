import { Play, SkipForward, Volume2, VolumeX, X } from 'lucide-react';
import type { LiveAudioState } from '../hooks/useLiveAudio';
import type { DispatchIncident } from '../types';

interface NowPlayingBarProps {
  state: LiveAudioState;
  current: DispatchIncident | null;
  waitingCount: number;
  onOpen: (id: number) => void;
  onSkip: () => void;
  onRestart: () => void;
  onStop: () => void;
}

const BUTTON_CLASS =
  'inline-flex h-10 flex-none items-center gap-1.5 rounded-lg border border-white/20 bg-white/5 px-3 text-sm font-semibold text-white/85 hover:bg-white/10';

/**
 * Live audio status. Stays up between dispatches, at the same height, so the feed below
 * doesn't jump whenever a clip starts or ends.
 */
export function NowPlayingBar({
  state,
  current,
  waitingCount,
  onOpen,
  onSkip,
  onRestart,
  onStop,
}: NowPlayingBarProps) {
  if (state === 'off') {
    return null;
  }

  return (
    <div
      role="region"
      aria-label="Live audio"
      className="flex items-center gap-2 rounded-xl border border-white/10 bg-slate-900/85 p-2 pl-4"
    >
      {current ? (
        <>
          <Volume2 className="h-5 w-5 flex-none text-safety" aria-hidden />
          <button
            type="button"
            className="h-10 min-w-0 flex-1 truncate px-1 text-left text-sm font-bold text-white"
            title="Open this incident"
            onClick={() => onOpen(current.id)}
          >
            {current.incident_type || 'Unknown type'}
          </button>
          {waitingCount > 0 ? (
            <span className="flex-none text-xs text-white/55" title={`${waitingCount} waiting`}>
              {/* phones: leave the room to the incident type */}
              <span className="sm:hidden">+{waitingCount}</span>
              <span className="hidden sm:inline">{waitingCount} waiting</span>
            </span>
          ) : null}
          <button type="button" className={BUTTON_CLASS} aria-label="Skip this dispatch" onClick={onSkip}>
            <SkipForward className="h-4 w-4" aria-hidden />
            <span className="hidden sm:inline">Skip</span>
          </button>
        </>
      ) : state === 'on' ? (
        <>
          <Volume2 className="h-5 w-5 flex-none text-white/55" aria-hidden />
          <span className="min-w-0 flex-1 px-1 text-sm text-white/55">Waiting for new dispatches</span>
        </>
      ) : (
        <>
          <VolumeX className="h-5 w-5 flex-none text-white/55" aria-hidden />
          <span className="min-w-0 flex-1 px-1 text-sm text-white/85">Live audio paused</span>
          <button type="button" className={BUTTON_CLASS} onClick={onRestart}>
            <Play className="h-4 w-4" aria-hidden />
            Restart
          </button>
        </>
      )}
      <button
        type="button"
        className="grid h-10 w-10 flex-none place-items-center rounded-lg text-white/70 hover:bg-white/10"
        aria-label="Turn off live audio"
        title="Turn off live audio"
        onClick={onStop}
      >
        <X className="h-4 w-4" aria-hidden />
      </button>
    </div>
  );
}
