import { useCallback, useEffect, useRef, useState } from 'react';

export type SpeechState = 'idle' | 'speaking' | 'paused';

function speechSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    'speechSynthesis' in window &&
    typeof SpeechSynthesisUtterance !== 'undefined'
  );
}

function pickEnglishVoice(): SpeechSynthesisVoice | null {
  if (!speechSupported()) return null;
  const voices = window.speechSynthesis.getVoices();
  const preferred = ['en-IN', 'en-GB', 'en-US', 'en-AU', 'en'];
  for (const language of preferred) {
    const exact = voices.find((voice) => voice.lang.toLowerCase() === language.toLowerCase());
    if (exact) return exact;
    if (language.length === 2) {
      const starts = voices.find((voice) => voice.lang.toLowerCase().startsWith(`${language.toLowerCase()}-`));
      if (starts) return starts;
    }
  }
  return voices.find((voice) => voice.lang.toLowerCase().startsWith('en')) ?? voices[0] ?? null;
}

/**
 * Shared read-aloud controller. One utterance plays at a time.
 * A new read cancels the old one, so vision and proximity alerts never talk over each other.
 */
export function useSpeech() {
  const supported = speechSupported();
  const [state, setState] = useState<SpeechState>('idle');
  const [rate, setRateState] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const rateRef = useRef(1);
  const lastTextRef = useRef('');
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null);
  const voiceRef = useRef<SpeechSynthesisVoice | null>(null);

  useEffect(() => {
    if (!supported) return;
    const synth = window.speechSynthesis;
    const loadVoice = () => {
      voiceRef.current = pickEnglishVoice();
    };
    loadVoice();
    synth.addEventListener('voiceschanged', loadVoice);
    return () => {
      synth.removeEventListener('voiceschanged', loadVoice);
      utteranceRef.current = null;
      synth.cancel();
    };
  }, [supported]);

  const start = useCallback(
    (text: string, speed: number) => {
      const clean = text.trim();
      if (!supported) {
        setError('Read aloud is not supported in this browser. The full reading is shown as text.');
        return;
      }
      if (!clean) return;

      const synth = window.speechSynthesis;
      synth.cancel();

      const utterance = new SpeechSynthesisUtterance(clean);
      utterance.rate = Math.min(1.6, Math.max(0.8, speed));
      utterance.pitch = 1;
      utterance.volume = 1;
      const voice = voiceRef.current ?? pickEnglishVoice();
      if (voice) {
        utterance.voice = voice;
        utterance.lang = voice.lang;
      } else {
        utterance.lang = 'en-IN';
      }

      utterance.onstart = () => {
        if (utteranceRef.current === utterance) {
          setState('speaking');
          setError(null);
        }
      };
      utterance.onend = () => {
        if (utteranceRef.current === utterance) {
          utteranceRef.current = null;
          setState('idle');
        }
      };
      utterance.onerror = (event) => {
        if (utteranceRef.current !== utterance) return;
        if (event.error === 'interrupted' || event.error === 'canceled') return;
        utteranceRef.current = null;
        setState('idle');
        if (event.error === 'not-allowed') {
          setError('The browser blocked audio until you tap. Press "Read aloud" to hear the reading.');
        } else if (event.error === 'language-unavailable' || event.error === 'voice-unavailable') {
          setError('This browser has no English voice available. All reading text is shown below.');
        } else {
          setError('Read aloud stopped unexpectedly. Press "Read aloud" to try again.');
        }
      };

      utteranceRef.current = utterance;
      setState('speaking');
      setError(null);

      // A short delay after cancel() avoids a known Chrome bug where the next utterance is dropped.
      window.setTimeout(() => {
        if (utteranceRef.current === utterance) synth.speak(utterance);
      }, 40);
    },
    [supported],
  );

  const read = useCallback(
    (text: string) => {
      lastTextRef.current = text;
      start(text, rateRef.current);
    },
    [start],
  );

  const repeat = useCallback(() => {
    if (!lastTextRef.current) return;
    start(lastTextRef.current, rateRef.current);
  }, [start]);

  const stop = useCallback(() => {
    if (!supported) return;
    utteranceRef.current = null;
    window.speechSynthesis.cancel();
    setState('idle');
  }, [supported]);

  const togglePause = useCallback(() => {
    if (!supported) return;
    const synth = window.speechSynthesis;
    if (state === 'speaking') {
      synth.pause();
      setState('paused');
    } else if (state === 'paused') {
      synth.resume();
      setState('speaking');
    } else if (lastTextRef.current) {
      start(lastTextRef.current, rateRef.current);
    }
  }, [start, state, supported]);

  const setRate = useCallback(
    (next: number) => {
      const clamped = Math.min(1.6, Math.max(0.8, Math.round(next * 10) / 10));
      rateRef.current = clamped;
      setRateState(clamped);
      if (utteranceRef.current && lastTextRef.current) {
        start(lastTextRef.current, clamped);
      }
    },
    [start],
  );

  const clearError = useCallback(() => setError(null), []);

  return { supported, state, rate, error, read, repeat, togglePause, stop, setRate, clearError };
}
