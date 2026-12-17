import { Play, SkipForward, Volume2, VolumeX, X } from 'lucide-react';
import type { LiveAudioState } from '../hooks/useLiveAudio';
import type { DispatchIncident } from '../types';

interface NowPlayingBarProps {
  state: LiveAudioState;
  current: DispatchIncident | null;
  waitingCount: number;
  /** Also show the bar between dispatches, for views without the auto-play button. */
  showWhileWaiting: boolean;
  onOpen: (id: number) => void;
  onSkip: () => void;
  onRestart: () => void;
  onStop: () => void;
}

const BUTTON_CLASS =
  'inline-flex h-10 flex-none items-center gap-1.5 rounded-lg border border-white/20 bg-white/5 px-3 text-sm font-semibold text-white/85 hover:bg-white/10';

/** Live audio status, fixed to the bottom of the page. */
export function NowPlayingBar({
  state,
  current,
  waitingCount,
  showWhileWaiting,
  onOpen,
  onSkip,
  onRestart,
  onStop,
}: NowPlayingBarProps) {
  if (!current && state !== 'paused' && !(state === 'on' && showWhileWaiting)) {
    return null;
  }

  return (
    <div
      role="region"
      aria-label="Live audio"
      className="fixed inset-x-4 bottom-4 z-30 mx-auto flex max-w-xl items-center gap-2 rounded-xl border border-white/20 bg-slate-900 p-2 pl-3 shadow-2xl"
    >
      {current ? (
        <>
          <Volume2 className="h-5 w-5 flex-none text-safety" aria-hidden />
          <button
            type="button"
            className="min-w-0 flex-1 px-1 text-left"
            title="Open this incident"
            onClick={() => onOpen(current.id)}
          >
            <span className="block truncate text-sm font-bold text-white">
              {current.address || 'Address not parsed'}
            </span>
            <span className="block truncate text-xs text-white/55">
              {waitingCount > 0 ? `${waitingCount} waiting · ` : ''}
              {current.incident_type}
            </span>
          </button>
          <button type="button" className={BUTTON_CLASS} aria-label="Skip this dispatch" onClick={onSkip}>
            <SkipForward className="h-4 w-4" aria-hidden />
            <span className="hidden sm:inline">Skip</span>
          </button>
        </>
      ) : state === 'on' ? (
        <>
          <Volume2 className="h-5 w-5 flex-none text-safety" aria-hidden />
          <span className="min-w-0 flex-1 px-1 text-sm text-white/85">Waiting for new dispatches</span>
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
