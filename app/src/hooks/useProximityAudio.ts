import { useEffect, useRef, useState } from 'react';
import type { CuePattern } from '../lib/proximity';

/**
 * Directional proximity beeps with the Web Audio API.
 * Beeps run faster and higher as the obstacle gets closer. Left and right cues are panned in stereo.
 */
export function useProximityAudio(enabled: boolean, pattern: CuePattern) {
  const supported = typeof window !== 'undefined' && typeof window.AudioContext !== 'undefined';
  const contextRef = useRef<AudioContext | null>(null);
  const wasEnabledRef = useRef(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!supported) {
      setError('This browser does not support sound cues. Use the visual and vibration cues.');
      wasEnabledRef.current = false;
      return;
    }

    if (!enabled) {
      wasEnabledRef.current = false;
      setError(null);
      if (contextRef.current && contextRef.current.state === 'running') {
        void contextRef.current.suspend().catch(() => undefined);
      }
      return;
    }

    let context = contextRef.current;
    if (!context) {
      context = new AudioContext();
      contextRef.current = context;
    }

    const firstRun = !wasEnabledRef.current;
    wasEnabledRef.current = true;
    let cancelled = false;
    let timer = 0;

    const playBeep = () => {
      if (cancelled || !context || context.state !== 'running') return;
      const now = context.currentTime;
      const duration = Math.min(0.12, Math.max(0.045, (pattern.intervalMs / 1000) * 0.6));

      const oscillator = context.createOscillator();
      const gain = context.createGain();
      oscillator.type = 'sine';
      oscillator.frequency.setValueAtTime(pattern.frequencyHz, now);

      const panner = context.createStereoPanner();
      panner.pan.setValueAtTime(pattern.pan, now);

      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(pattern.volume, now + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);

      oscillator.connect(gain);
      gain.connect(panner);
      panner.connect(context.destination);
      oscillator.start(now);
      oscillator.stop(now + duration + 0.02);
      oscillator.onended = () => {
        oscillator.disconnect();
        gain.disconnect();
        panner.disconnect();
      };
    };

    const scheduleNext = (delay: number) => {
      timer = window.setTimeout(() => {
        playBeep();
        scheduleNext(pattern.intervalMs);
      }, delay);
    };

    const start = async () => {
      try {
        await context.resume();
        if (cancelled) return;
        if (context.state !== 'running') {
          setError('Sound is paused by the browser. Turn "Sound beeps" off and on again.');
          return;
        }
        scheduleNext(firstRun ? 50 : pattern.intervalMs);
      } catch {
        if (!cancelled) setError('Sound could not start. Turn "Sound beeps" off and on again.');
      }
    };

    void start();

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [enabled, pattern.frequencyHz, pattern.intervalMs, pattern.pan, pattern.volume, supported]);

  useEffect(() => {
    return () => {
      const context = contextRef.current;
      contextRef.current = null;
      if (context && context.state !== 'closed') {
        void context.close().catch(() => undefined);
      }
    };
  }, []);

  return { supported, error, clearError: () => setError(null) };
}
