import type { RefObject } from 'react';
import type { ImageQuality, SafetyAnalysis } from '../types';
import type { useSpeech } from '../hooks/useSpeech';
import { Icon, type IconName } from './Icon';

export interface ReadingResult {
  analysis: SafetyAnalysis;
  quality: ImageQuality | null;
}

interface ReadingPanelProps {
  result: ReadingResult;
  speech: ReturnType<typeof useSpeech>;
  highContrast: boolean;
  largeText: boolean;
  onToggleHighContrast: () => void;
  onToggleLargeText: () => void;
  panelRef?: RefObject<HTMLDivElement | null>;
}

function getSeverityCopy(level: SafetyAnalysis['critical']['level']): { label: string; icon: IconName } {
  if (level === 'critical') return { label: 'Critical · Safety first', icon: 'alert' };
  if (level === 'caution') return { label: 'Caution · Safety first', icon: 'shield' };
  return { label: 'Clear · Safety check', icon: 'check' };
}

export function ReadingPanel({
  result,
  speech,
  highContrast,
  largeText,
  onToggleHighContrast,
  onToggleLargeText,
  panelRef,
}: ReadingPanelProps) {
  const { analysis, quality } = result;
  const severity = analysis.critical.level;
  const severityCopy = getSeverityCopy(severity);
  const isSpeaking = speech.state === 'speaking';
  const isPaused = speech.state === 'paused';
  const primaryLabel = isSpeaking ? 'Pause' : isPaused ? 'Resume' : 'Read aloud';
  const primaryIcon: IconName = isSpeaking ? 'pause' : isPaused ? 'play' : 'speaker';
  const readAloudNotice = !speech.supported
    ? 'Read aloud is not supported in this browser. The full reading is shown below as text.'
    : speech.error;

  const handlePrimary = () => {
    if (isSpeaking || isPaused) {
      speech.togglePause();
    } else {
      speech.read(analysis.spokenText);
    }
  };

  const speechStatus = !speech.supported
    ? 'Read aloud is not supported in this browser.'
    : isSpeaking
      ? 'Reading aloud.'
      : isPaused
        ? 'Reading paused.'
        : 'Read aloud is stopped.';

  return (
    <div ref={panelRef} className="scroll-mt-24 space-y-4">
      <section className="panel p-5 sm:p-6" aria-labelledby="reading-heading">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="eyebrow">Step 2 · Your reading</p>
            <h2 id="reading-heading" className="h2 mt-2">
              What matters most
            </h2>
          </div>
          <span className="pill pill-source">{analysis.sourceLabel}</span>
        </div>

        <p className="mt-2 text-sm text-[var(--muted)]">
          Read the top card first. It holds the safety warning.
        </p>

        <div className="reading-controls mt-5">
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              className="btn btn-primary"
              onClick={handlePrimary}
              disabled={!speech.supported}
            >
              <Icon name={primaryIcon} />
              {primaryLabel}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => speech.read(analysis.spokenText)}
              disabled={!speech.supported}
            >
              <Icon name="repeat" />
              Repeat
            </button>
            <button
              type="button"
              className="btn btn-danger"
              onClick={speech.stop}
              disabled={!speech.supported || speech.state === 'idle'}
            >
              <Icon name="stop" />
              Stop
            </button>
          </div>

          <div className="mt-4 grid gap-x-5 gap-y-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
            <div className="min-w-0">
              <div className="flex items-center justify-between gap-3">
                <label htmlFor="speech-rate" className="text-sm font-bold">
                  Speech speed
                </label>
                <output
                  id="speech-rate-value"
                  htmlFor="speech-rate"
                  className="text-sm font-bold text-[var(--accent)] tabular-nums"
                >
                  {speech.rate.toFixed(1)}×
                </output>
              </div>
              <input
                id="speech-rate"
                type="range"
                min={0.8}
                max={1.6}
                step={0.1}
                value={speech.rate}
                disabled={!speech.supported}
                onChange={(event) => speech.setRate(Number(event.target.value))}
                aria-valuetext={`${speech.rate.toFixed(1)} times speed`}
                aria-describedby="speech-rate-value speech-rate-range"
                className="range mt-1"
              />
              <div
                id="speech-rate-range"
                className="flex justify-between text-xs text-[var(--muted)]"
              >
                <span>0.8× slower</span>
                <span>1.6× faster</span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Reading display options">
              <button
                type="button"
                className="toggle-chip"
                aria-pressed={highContrast}
                onClick={onToggleHighContrast}
              >
                <Icon name="contrast" size={18} />
                High contrast
                <span className="state">{highContrast ? 'On' : 'Off'}</span>
              </button>
              <button
                type="button"
                className="toggle-chip"
                aria-pressed={largeText}
                onClick={onToggleLargeText}
              >
                <Icon name="text" size={18} />
                Large text
                <span className="state">{largeText ? 'On' : 'Off'}</span>
              </button>
            </div>
          </div>

          <p className="sr-only" aria-live="polite">
            {speechStatus}
          </p>

          {readAloudNotice && (
            <p className="notice notice-warn mt-4" role="status">
              <Icon name="info" />
              <span>{readAloudNotice}</span>
            </p>
          )}
        </div>

        {analysis.notice && (
          <p className="notice notice-info mt-4" role="status">
            <Icon name="info" />
            <span>{analysis.notice}</span>
          </p>
        )}

        {quality && (
          <p className="mt-3 text-sm leading-relaxed text-[var(--muted)]">
            <strong className="text-[var(--ink)]">On-device clarity check:</strong> {quality.label}{' '}
            ({quality.width} × {quality.height} px). This checks photo clarity only. It does not identify
            what is in the photo.
          </p>
        )}
      </section>

      <div className="space-y-4">
        <article className={`priority-card priority-${severity}`} aria-labelledby="priority-heading">
          <div className="relative z-[1] flex flex-wrap items-center justify-between gap-2">
            <span className="priority-ribbon">
              <Icon name={severityCopy.icon} size={16} />
              {severityCopy.label}
            </span>
            <span className="priority-step" aria-hidden="true">
              01
            </span>
          </div>
          <h3 id="priority-heading" className="priority-heading">
            {analysis.critical.heading}
          </h3>
          <p className="priority-detail">{analysis.critical.detail}</p>
        </article>

        <article className="reading-card" aria-labelledby="summary-heading">
          <div className="reading-label">
            <span className="reading-step" aria-hidden="true">
              02
            </span>
            <h3 id="summary-heading">Summary in plain words</h3>
          </div>
          <p className="reading-copy">{analysis.summary}</p>
        </article>

        <article className="reading-card reading-card-next" aria-labelledby="next-step-heading">
          <div className="reading-label">
            <span className="reading-step" aria-hidden="true">
              03
            </span>
            <h3 id="next-step-heading">Your next step</h3>
          </div>
          <p className="reading-copy">{analysis.nextStep}</p>
        </article>
      </div>
    </div>
  );
}
