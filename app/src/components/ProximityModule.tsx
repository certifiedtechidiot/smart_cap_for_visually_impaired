import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import {
  HAZARD_PRESETS,
  MAX_DISTANCE_CM,
  MIN_DISTANCE_CM,
  deriveLiveTelemetry,
  deriveSimulatedTelemetry,
  directionShortLabel,
  getCuePattern,
  getHapticPattern,
  parseBridgeUrl,
  type HazardPreset,
  type LiveReading,
  type PresetId,
  type ProximityLevel,
} from '../lib/proximity';
import { useLiveBridge } from '../hooks/useLiveBridge';
import { useProximityAudio } from '../hooks/useProximityAudio';
import { useSpeech } from '../hooks/useSpeech';
import { Icon, type IconName } from './Icon';
import { RadarScope } from './RadarScope';

const PRESET_ICONS: Record<PresetId, IconName> = {
  clear: 'clearPath',
  stairs: 'stairs',
  overhead: 'overhead',
  wall: 'wall',
  curb: 'curb',
};

const LEVEL_COPY: Record<ProximityLevel, { badge: string; action: string }> = {
  critical: { badge: 'Stop · Critical', action: 'Stop now. Check the path before you move.' },
  caution: { badge: 'Caution', action: 'Go slowly. Check the path before you move.' },
  clear: { badge: 'Path clear', action: 'Keep walking. The path is open.' },
};

function formatReadingTime(timestamp: string): string {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return timestamp;
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

const INITIAL_PRESET: HazardPreset = HAZARD_PRESETS.find((preset) => preset.id === 'stairs') ?? HAZARD_PRESETS[0];

export function ProximityModule() {
  const [presetId, setPresetId] = useState<PresetId>(INITIAL_PRESET.id);
  const [distanceCm, setDistanceCm] = useState(INITIAL_PRESET.distanceCm);
  const [soundOn, setSoundOn] = useState(false);
  const [hapticsOn, setHapticsOn] = useState(true);
  const [spokenOn, setSpokenOn] = useState(true);

  const [sourceMode, setSourceMode] = useState<'simulator' | 'live'>('simulator');
  const [bridgeInput, setBridgeInput] = useState('ws://192.168.1.50:8765');
  const [bridgeTarget, setBridgeTarget] = useState('');
  const [liveReading, setLiveReading] = useState<LiveReading | null>(null);
  const [bridgeNotice, setBridgeNotice] = useState<string | null>(null);

  const [announcement, setAnnouncement] = useState('');
  const [criticalAnnouncement, setCriticalAnnouncement] = useState('');

  const hapticsSupported = typeof navigator !== 'undefined' && 'vibrate' in navigator;

  const speech = useSpeech();
  const { supported: speechSupported, read: readAloud } = speech;

  const handleBridgeReading = useCallback((reading: LiveReading) => {
    setLiveReading(reading);
    setBridgeNotice(null);
  }, []);

  const handleBridgeDisconnected = useCallback((reason: string) => {
    setSourceMode('simulator');
    setLiveReading(null);
    setBridgeTarget('');
    setBridgeNotice(reason);
    setAnnouncement(reason);
  }, []);

  const handleBridgeNotice = useCallback((message: string) => {
    setBridgeNotice(message);
  }, []);

  const bridgeStatus = useLiveBridge({
    active: sourceMode === 'live',
    url: bridgeTarget,
    onReading: handleBridgeReading,
    onDisconnected: handleBridgeDisconnected,
    onNotice: handleBridgeNotice,
  });

  const activePreset = HAZARD_PRESETS.find((preset) => preset.id === presetId) ?? INITIAL_PRESET;
  const simulated = deriveSimulatedTelemetry(activePreset, distanceCm);
  const liveTelemetry = liveReading ? deriveLiveTelemetry(liveReading) : null;
  const usingLiveData = sourceMode === 'live' && liveTelemetry !== null;
  const telemetry = usingLiveData && liveTelemetry ? liveTelemetry : simulated;
  const levelCopy = LEVEL_COPY[telemetry.level];
  const simulatorLocked = sourceMode === 'live';

  const pattern = getCuePattern(telemetry.level, telemetry.distanceCm, telemetry.direction);
  const audio = useProximityAudio(soundOn, pattern);

  const hapticKeyRef = useRef('');
  const hapticReadyRef = useRef(false);

  useEffect(() => {
    const key = `${telemetry.level}|${telemetry.direction}|${telemetry.hazardLabel}`;
    if (!hapticsSupported || !hapticsOn) {
      hapticKeyRef.current = '';
      return;
    }
    if (!hapticReadyRef.current) {
      hapticReadyRef.current = true;
      hapticKeyRef.current = key;
      return;
    }
    if (key === hapticKeyRef.current) return;
    hapticKeyRef.current = key;
    try {
      navigator.vibrate(getHapticPattern(telemetry.level));
    } catch {
      // Some browsers block vibration unless it comes from a direct tap.
    }
  }, [telemetry.level, telemetry.direction, telemetry.hazardLabel, hapticsOn, hapticsSupported]);

  const spokenKeyRef = useRef('');
  const spokenReadyRef = useRef(false);

  useEffect(() => {
    if (telemetry.level !== 'critical') {
      spokenKeyRef.current = '';
      spokenReadyRef.current = true;
      return;
    }
    if (!spokenOn || !speechSupported) return;
    const key = `${telemetry.direction}|${telemetry.hazardLabel}`;
    if (!spokenReadyRef.current) {
      spokenReadyRef.current = true;
      spokenKeyRef.current = key;
      return;
    }
    if (key === spokenKeyRef.current) return;
    spokenKeyRef.current = key;
    readAloud(`Warning. ${telemetry.hazardLabel}. ${telemetry.distanceCm} centimetres. Stop and check your path.`);
  }, [
    telemetry.level,
    telemetry.hazardLabel,
    telemetry.direction,
    telemetry.distanceCm,
    spokenOn,
    speechSupported,
    readAloud,
  ]);

  const criticalKeyRef = useRef('');

  useEffect(() => {
    if (telemetry.level !== 'critical') {
      if (criticalKeyRef.current) {
        criticalKeyRef.current = '';
        setCriticalAnnouncement('');
      }
      return;
    }
    const key = `${telemetry.direction}|${telemetry.hazardLabel}`;
    if (criticalKeyRef.current === key) return;
    criticalKeyRef.current = key;
    setCriticalAnnouncement(
      `Critical. ${telemetry.hazardLabel}. ${telemetry.distanceCm} centimetres. Stop and check your path.`,
    );
  }, [telemetry.level, telemetry.hazardLabel, telemetry.direction, telemetry.distanceCm]);

  const handlePreset = (preset: HazardPreset) => {
    if (simulatorLocked) return;
    setPresetId(preset.id);
    setDistanceCm(preset.distanceCm);
    const next = deriveSimulatedTelemetry(preset, preset.distanceCm);
    setAnnouncement(`${preset.label} selected. ${next.spokenAlert}`);
  };

  const toggleSound = () => {
    if (!audio.supported) return;
    const next = !soundOn;
    setSoundOn(next);
    setAnnouncement(next ? 'Sound beeps are on.' : 'Sound beeps are off.');
  };

  const toggleHaptics = () => {
    if (!hapticsSupported) return;
    const next = !hapticsOn;
    setHapticsOn(next);
    setAnnouncement(next ? 'Vibration is on.' : 'Vibration is off.');
  };

  const toggleSpoken = () => {
    if (!speechSupported) return;
    const next = !spokenOn;
    setSpokenOn(next);
    setAnnouncement(next ? 'Spoken critical alerts are on.' : 'Spoken critical alerts are off.');
  };

  const disconnectBridge = (message: string) => {
    setSourceMode('simulator');
    setLiveReading(null);
    setBridgeTarget('');
    setBridgeNotice(message);
    setAnnouncement(message);
  };

  const handleBridgeSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (sourceMode === 'live') {
      disconnectBridge('Live bridge disconnected. Simulator is active again.');
      return;
    }

    const parsed = parseBridgeUrl(bridgeInput);
    if (!parsed.ok) {
      setBridgeNotice(parsed.error);
      return;
    }

    let target: URL;
    try {
      target = new URL(parsed.url);
    } catch {
      setBridgeNotice('Enter a full bridge address, for example ws://192.168.1.50:8765.');
      return;
    }

    const pageIsHttps = window.location.protocol === 'https:';
    const pageIsLocal = ['localhost', '127.0.0.1', '::1'].includes(window.location.hostname);
    const targetIsInsecure = target.protocol === 'ws:' || target.protocol === 'http:';
    if (pageIsHttps && !pageIsLocal && targetIsInsecure) {
      setBridgeNotice(
        'This page uses HTTPS. Browsers may block a ws:// or http:// bridge from here. Open the app on localhost, or use a secure wss:// or https:// address.',
      );
      return;
    }

    setBridgeNotice(null);
    setLiveReading(null);
    setBridgeInput(parsed.url);
    setBridgeTarget(parsed.url);
    setSourceMode('live');
    setAnnouncement('Connecting to the live smart stick. Simulator controls are paused.');
  };

  let bridgeStatusText = 'Simulator mode. No hardware is needed.';
  if (sourceMode === 'live' && bridgeStatus === 'live' && liveReading) {
    bridgeStatusText = `Live readings are active from ${bridgeTarget}`;
  } else if (sourceMode === 'live') {
    bridgeStatusText = 'Connecting to the live bridge. Waiting for the first reading…';
  }

  const panReadout = pattern.pan < 0 ? 'left side' : pattern.pan > 0 ? 'right side' : 'center';

  return (
    <div aria-labelledby="stick-heading">
      <p className="sr-only" aria-live="assertive">
        {criticalAnnouncement}
      </p>
      <p className="sr-only" aria-live="polite">
        {announcement}
      </p>

      <header className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
        <div className="min-w-0">
          <p className="eyebrow">
            <Icon name="stick" size={16} />
            Smart Stick · Proximity
          </p>
          <h1 id="stick-heading" className="h1">
            Feel what is near.
          </h1>
          <p className="lede">
            Test smart-stick feedback with no hardware. Move the distance or pick an obstacle. Beeps, pulses, and
            spoken warnings change with the danger.
          </p>
        </div>
        <ol className="how-strip hidden md:flex" aria-label="How the simulator works">
          <li className="how-step">
            <b aria-hidden="true">1</b>Pick a scene
          </li>
          <li className="how-step">
            <b aria-hidden="true">2</b>Hear and feel cues
          </li>
          <li className="how-step">
            <b aria-hidden="true">3</b>Try the live bridge
          </li>
        </ol>
      </header>

      <div className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)] lg:items-start">
        <section className="panel min-w-0 p-5 sm:p-6" aria-labelledby="dashboard-heading">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="eyebrow">Stick dashboard</p>
              <h2 id="dashboard-heading" className="h2 mt-2">
                What the stick senses
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {usingLiveData ? (
                <span className="pill pill-teal">
                  <span className="badge-dot badge-dot-teal" />
                  Live bridge
                </span>
              ) : sourceMode === 'live' ? (
                <span className="pill pill-accent">
                  <span className="badge-dot" />
                  Connecting
                </span>
              ) : (
                <span className="pill">
                  <span className="badge-dot" />
                  Simulator
                </span>
              )}
            </div>
          </div>

          {sourceMode === 'live' && !usingLiveData && (
            <p className="notice notice-info mt-4" role="status">
              <Icon name="info" className="shrink-0" />
              <span>Connecting to the live bridge. Showing simulator data until the first reading arrives.</span>
            </p>
          )}

          <div className={`proximity-status proximity-${telemetry.level} mt-4`} aria-hidden="true">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="proximity-level">
                <Icon name={telemetry.level === 'clear' ? 'check' : 'alert'} size={16} />
                {levelCopy.badge}
              </span>
              <span className="proximity-direction">Direction · {directionShortLabel(telemetry.direction)}</span>
            </div>
            <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-end sm:gap-4">
              <p className="proximity-distance">
                {telemetry.distanceCm}
                <span className="proximity-unit">cm</span>
              </p>
              <div className="min-w-0 flex-1">
                <p className="proximity-hazard">{telemetry.hazardLabel}</p>
                <p className="proximity-action">{levelCopy.action}</p>
              </div>
            </div>
            {usingLiveData && liveReading && (
              <p className="proximity-timestamp">Last reading at {formatReadingTime(liveReading.timestamp)}.</p>
            )}
          </div>

          <p className="sr-only" aria-live="off">
            {telemetry.distanceCm} centimetres. {telemetry.hazardLabel}. {levelCopy.badge}.{' '}
            {levelCopy.action}
          </p>

          <div className="mt-4">
            <RadarScope
              direction={telemetry.direction}
              distanceCm={telemetry.distanceCm}
              level={telemetry.level}
            />
          </div>

          <p className="mt-3 text-sm leading-relaxed text-[var(--muted)]">
            A closer dot means a closer obstacle. Stereo beeps move to the left or right with the direction. The
            beep rate and pitch rise as the distance falls.
          </p>
        </section>

        <div className="min-w-0 space-y-5">
          <section className="panel min-w-0 p-5 sm:p-6" aria-labelledby="controls-heading">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="eyebrow">Try it now</p>
                <h2 id="controls-heading" className="h2 mt-2">
                  Stick simulator
                </h2>
              </div>
              <span className="pill">No hardware needed</span>
            </div>

            {simulatorLocked && (
              <p className="notice notice-warn mt-4" role="status">
                <Icon name="info" className="shrink-0" />
                <span>Live bridge mode is on. Simulator controls are paused until you disconnect.</span>
              </p>
            )}

            <div className="mt-5">
              <div className="flex flex-wrap items-end justify-between gap-2">
                <label htmlFor="distance-slider" className="text-base font-bold">
                  Obstacle distance
                </label>
                <span className="text-sm font-bold text-[var(--accent)] tabular-nums" aria-hidden="true">
                  {distanceCm} cm
                </span>
              </div>
              <input
                id="distance-slider"
                type="range"
                min={MIN_DISTANCE_CM}
                max={MAX_DISTANCE_CM}
                step={5}
                value={distanceCm}
                disabled={simulatorLocked}
                onChange={(event) => setDistanceCm(Number(event.target.value))}
                aria-valuetext={`${distanceCm} centimetres, ${levelCopy.badge.toLowerCase()}`}
                className="range range-proximity mt-2"
              />
              <div className="flex justify-between text-xs text-[var(--muted)]">
                <span>20 cm · closer</span>
                <span>300 cm · farther</span>
              </div>
            </div>

            <fieldset className="mt-5 min-w-0 border-0 p-0" disabled={simulatorLocked}>
              <legend className="p-0 text-base font-bold">Obstacle preset</legend>
              <p className="mt-1 text-sm leading-relaxed text-[var(--muted)]">
                Pick a scene. Then drag the slider to test how the cues change. Below 80 cm, the alert becomes
                critical.
              </p>
              <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
                {HAZARD_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    className="preset-btn"
                    aria-pressed={presetId === preset.id}
                    onClick={() => handlePreset(preset)}
                  >
                    <span className="preset-top">
                      <span className="preset-icon" aria-hidden="true">
                        <Icon name={PRESET_ICONS[preset.id]} size={18} />
                      </span>
                      {preset.label}
                    </span>
                    <span className="preset-meta">{preset.hint}</span>
                    <span className="preset-meta">
                      <span>{preset.distanceCm} cm</span>
                      <span aria-hidden="true">·</span>
                      <span>{directionShortLabel(preset.direction)}</span>
                    </span>
                  </button>
                ))}
              </div>
            </fieldset>

            <div className="mt-5">
              <h3 className="text-base font-bold">Cues</h3>
              <p className="mt-1 text-sm leading-relaxed text-[var(--muted)]">
                Turn cues on or off. Sound needs one tap first, because browsers block audio until you interact
                with the page.
              </p>
              <div className="mt-3 grid gap-2.5 sm:grid-cols-3">
                <button
                  type="button"
                  className="cue-toggle"
                  aria-pressed={soundOn}
                  onClick={toggleSound}
                  disabled={!audio.supported}
                >
                  <span className="cue-toggle-icon" aria-hidden="true">
                    <Icon name="speaker" size={18} />
                  </span>
                  <span className="min-w-0">
                    <span className="cue-toggle-title">Sound beeps</span>
                    <span className="cue-toggle-state">
                      {!audio.supported ? 'Not supported here' : soundOn ? 'On · tap to stop' : 'Off · tap to start'}
                    </span>
                  </span>
                </button>
                <button
                  type="button"
                  className="cue-toggle"
                  aria-pressed={hapticsOn}
                  onClick={toggleHaptics}
                  disabled={!hapticsSupported}
                >
                  <span className="cue-toggle-icon" aria-hidden="true">
                    <Icon name="vibrate" size={18} />
                  </span>
                  <span className="min-w-0">
                    <span className="cue-toggle-title">Vibrate</span>
                    <span className="cue-toggle-state">
                      {!hapticsSupported ? 'Not supported here' : hapticsOn ? 'On · pulses on danger' : 'Off'}
                    </span>
                  </span>
                </button>
                <button
                  type="button"
                  className="cue-toggle"
                  aria-pressed={spokenOn}
                  onClick={toggleSpoken}
                  disabled={!speechSupported}
                >
                  <span className="cue-toggle-icon" aria-hidden="true">
                    <Icon name="speaker" size={18} />
                  </span>
                  <span className="min-w-0">
                    <span className="cue-toggle-title">Spoken alerts</span>
                    <span className="cue-toggle-state">
                      {!speechSupported ? 'Not supported here' : spokenOn ? 'On · under 80 cm' : 'Off'}
                    </span>
                  </span>
                </button>
              </div>

              {audio.error && (
                <p className="notice notice-warn mt-3" role="status">
                  <Icon name="info" className="shrink-0" />
                  <span>{audio.error}</span>
                </p>
              )}

              {audio.supported && soundOn && (
                <p className="cue-readout mt-3">
                  Beep cue: every {(pattern.intervalMs / 1000).toFixed(2)} s ·{' '}
                  {telemetry.level === 'critical' ? 'urgent pitch' : 'higher pitch when closer'} · {panReadout}
                </p>
              )}

              {!hapticsSupported && (
                <p className="mt-3 text-sm leading-relaxed text-[var(--muted)]">
                  Vibration is not available in this browser. On a phone that supports it, the stick pulses in
                  your hand: long–short–long for critical, one short pulse for caution.
                </p>
              )}
              {!speechSupported && (
                <p className="mt-2 text-sm leading-relaxed text-[var(--muted)]">
                  Spoken alerts are not available in this browser. Use the beeps, vibration, and on-screen cues.
                </p>
              )}
            </div>

            <details className="bridge-box mt-5">
              <summary className="bridge-summary">
                <span className="flex min-w-0 items-center gap-2.5">
                  <Icon name="link" className="shrink-0" />
                  <span>
                    Connect a live smart stick{' '}
                    <span className="pill ml-1 hidden sm:inline-flex">Optional</span>
                  </span>
                </span>
                <Icon name="chevronDown" className="bridge-chevron shrink-0" />
              </summary>
              <div className="border-t border-[var(--line)] p-4 sm:p-5">
                <p className="text-sm leading-relaxed text-[var(--muted)]">
                  Have a smart stick bridge on the same Wi-Fi? Enter its address to replace simulator readings
                  with live ones. If the link drops, the simulator takes over again.
                </p>

                <form className="mt-4 space-y-3" onSubmit={handleBridgeSubmit} noValidate>
                  <div>
                    <label htmlFor="bridge-url" className="text-sm font-bold">
                      Bridge address
                    </label>
                    <input
                      id="bridge-url"
                      type="url"
                      inputMode="url"
                      className="field mt-1.5"
                      value={bridgeInput}
                      onChange={(event) => setBridgeInput(event.target.value)}
                      placeholder="ws://192.168.1.50:8765"
                      disabled={sourceMode === 'live'}
                      autoCapitalize="off"
                      autoCorrect="off"
                      spellCheck={false}
                      aria-describedby="bridge-help"
                    />
                    <p id="bridge-help" className="mt-1.5 text-xs leading-relaxed text-[var(--muted)]">
                      Use a ws:// address for WebSocket or an http:// address for JSON polling. A bridge on another
                      device needs CORS enabled.
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2.5">
                    <button
                      type="submit"
                      className={`btn grow sm:grow-0 ${sourceMode === 'live' ? '' : 'btn-primary'}`}
                    >
                      <Icon name={sourceMode === 'live' ? 'stop' : 'link'} />
                      {sourceMode === 'live'
                        ? bridgeStatus === 'connecting'
                          ? 'Cancel connection'
                          : 'Disconnect'
                        : 'Connect live bridge'}
                    </button>
                  </div>
                </form>

                <p className="mt-3 text-sm leading-relaxed text-[var(--muted)]" role="status">
                  {bridgeStatusText}
                </p>
                {usingLiveData && liveReading && (
                  <p className="mt-1 text-sm font-bold text-[var(--teal)]">
                    Last reading at {formatReadingTime(liveReading.timestamp)}.
                  </p>
                )}
                {bridgeNotice && (
                  <p className="notice notice-warn mt-3" role="alert">
                    <Icon name="info" className="shrink-0" />
                    <span>{bridgeNotice}</span>
                  </p>
                )}
              </div>
            </details>
          </section>

          <section className="panel min-w-0 p-5 sm:p-6" aria-labelledby="levels-heading">
            <h2 id="levels-heading" className="h2">
              How the three levels feel
            </h2>
            <ul className="mt-4 space-y-3">
              <li className="level-row">
                <span className="level-dot" style={{ background: '#48e0c0' }} aria-hidden="true" />
                <span>
                  <strong>Clear · 150 cm and above.</strong> Slow, low beeps. The path looks open.
                </span>
              </li>
              <li className="level-row">
                <span className="level-dot" style={{ background: '#ffc83d' }} aria-hidden="true" />
                <span>
                  <strong>Caution · under 150 cm, or a named hazard.</strong> Faster beeps, one short pulse, and
                  the hazard is named on screen.
                </span>
              </li>
              <li className="level-row">
                <span className="level-dot" style={{ background: '#ff5a5f' }} aria-hidden="true" />
                <span>
                  <strong>Critical · under 80 cm.</strong> Fast, high beeps, a long–short–long pulse, and a spoken
                  warning.
                </span>
              </li>
            </ul>
            <p className="mt-4 text-xs leading-relaxed text-[var(--muted)]">
              This simulator is for learning and demonstration. It is not a medical device or a replacement for
              a cane, a guide dog, or careful navigation.
            </p>
          </section>
        </div>
      </div>
    </div>
  );
}
