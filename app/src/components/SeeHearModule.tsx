import { useCallback, useEffect, useRef, useState, type ChangeEvent } from 'react';
import { SAMPLES, type SampleId, type SampleScenario } from '../lib/samples';
import { analyzeImageFile, VisionError } from '../lib/vision';
import { useSpeech } from '../hooks/useSpeech';
import { Icon } from './Icon';
import { ReadingPanel, type ReadingResult } from './ReadingPanel';

interface SeeHearModuleProps {
  highContrast: boolean;
  largeText: boolean;
  onToggleHighContrast: () => void;
  onToggleLargeText: () => void;
}

type PreviewKind = 'sample' | 'upload' | 'camera';
type CameraState = 'idle' | 'requesting' | 'live' | 'error';

interface PreviewState {
  src: string;
  alt: string;
  kind: PreviewKind;
  label: string;
}

const INITIAL_SAMPLE: SampleScenario = SAMPLES.find((sample) => sample.id === 'warning') ?? SAMPLES[0];

export function SeeHearModule({
  highContrast,
  largeText,
  onToggleHighContrast,
  onToggleLargeText,
}: SeeHearModuleProps) {
  const [preview, setPreview] = useState<PreviewState>({
    src: INITIAL_SAMPLE.imageSrc,
    alt: INITIAL_SAMPLE.imageAlt,
    kind: 'sample',
    label: 'Synthetic sample',
  });
  const [selectedSampleId, setSelectedSampleId] = useState<SampleId | null>(INITIAL_SAMPLE.id);
  const [result, setResult] = useState<ReadingResult>({
    analysis: INITIAL_SAMPLE.analysis,
    quality: null,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const [cameraState, setCameraState] = useState<CameraState>('idle');

  const speech = useSpeech();
  const { supported: speechSupported, read: readAloud } = speech;

  const fileInputRef = useRef<HTMLInputElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const previewUrlRef = useRef<string | null>(null);
  const resultRef = useRef<HTMLDivElement>(null);
  const requestRef = useRef(0);
  const cameraRequestRef = useRef(0);

  const cameraActive = cameraState === 'live' || cameraState === 'requesting';

  const scrollToReading = useCallback(() => {
    if (!window.matchMedia('(max-width: 1023px)').matches) return;
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.setTimeout(() => {
      resultRef.current?.scrollIntoView({
        behavior: reduceMotion ? 'auto' : 'smooth',
        block: 'start',
      });
    }, 80);
  }, []);

  const releaseStream = useCallback(() => {
    cameraRequestRef.current += 1;
    const stream = streamRef.current;
    streamRef.current = null;
    if (stream) stream.getTracks().forEach((track) => track.stop());
    if (videoRef.current) videoRef.current.srcObject = null;
    setCameraState('idle');
  }, []);

  useEffect(() => {
    return () => {
      cameraRequestRef.current += 1;
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
      if (previewUrlRef.current) {
        URL.revokeObjectURL(previewUrlRef.current);
        previewUrlRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (cameraState === 'live' && videoRef.current) {
      void videoRef.current.play().catch(() => undefined);
    }
  }, [cameraState]);

  const processFile = useCallback(
    async (file: File, kind: 'upload' | 'camera') => {
      requestRef.current += 1;
      const requestId = requestRef.current;
      releaseStream();
      setError(null);
      setBusy(true);
      setAnnouncement('Checking the photo. Please wait.');

      try {
        const outcome = await analyzeImageFile(file);
        if (requestId !== requestRef.current) return;

        const nextUrl = URL.createObjectURL(file);
        if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
        previewUrlRef.current = nextUrl;
        setPreview({
          src: nextUrl,
          alt: kind === 'camera' ? 'The photo you just took with the camera.' : 'Your uploaded photo.',
          kind,
          label: kind === 'camera' ? 'Camera photo' : 'Your photo',
        });
        setSelectedSampleId(null);
        setResult({ analysis: outcome.analysis, quality: outcome.quality });
        const speechNote = speechSupported
          ? 'Reading it aloud now.'
          : 'Read aloud is not supported, so the reading is shown as text.';
        setAnnouncement(`${outcome.analysis.title} checked. ${outcome.analysis.critical.heading}. ${speechNote}`);
        if (speechSupported) readAloud(outcome.analysis.spokenText);
        scrollToReading();
      } catch (caught) {
        if (requestId !== requestRef.current) return;
        const message =
          caught instanceof VisionError
            ? caught.message
            : 'The image could not be checked. Try another photo or pick a sample.';
        setError(message);
      } finally {
        if (requestId === requestRef.current) setBusy(false);
      }
    },
    [readAloud, releaseStream, scrollToReading, speechSupported],
  );

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    void processFile(file, 'upload');
  };

  const handleSample = (sample: SampleScenario) => {
    requestRef.current += 1;
    releaseStream();
    setBusy(false);
    setError(null);
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
    setPreview({
      src: sample.imageSrc,
      alt: sample.imageAlt,
      kind: 'sample',
      label: 'Synthetic sample',
    });
    setSelectedSampleId(sample.id);
    setResult({ analysis: sample.analysis, quality: null });
    setAnnouncement(
      `${sample.label} sample loaded. ${
        speechSupported ? 'Reading it aloud.' : 'Read aloud is not supported, so the reading is shown as text.'
      }`,
    );
    if (speechSupported) readAloud(sample.analysis.spokenText);
    scrollToReading();
  };

  const startCamera = async () => {
    requestRef.current += 1;
    setBusy(false);
    setError(null);

    cameraRequestRef.current += 1;
    const cameraRequestId = cameraRequestRef.current;
    const previousStream = streamRef.current;
    streamRef.current = null;
    if (previousStream) previousStream.getTracks().forEach((track) => track.stop());
    if (videoRef.current) videoRef.current.srcObject = null;

    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraState('error');
      setError('This browser cannot open the camera here. Use "Upload photo" or pick a built-in sample.');
      return;
    }

    setCameraState('requesting');
    setAnnouncement('Waiting for camera permission. Choose Allow in your browser.');

    try {
      const media = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
        audio: false,
      });
      if (cameraRequestId !== cameraRequestRef.current) {
        media.getTracks().forEach((track) => track.stop());
        return;
      }
      streamRef.current = media;
      const video = videoRef.current;
      if (video) {
        video.srcObject = media;
        void video.play().catch(() => undefined);
      }
      setCameraState('live');
      setAnnouncement('Camera is on. Frame the text or scene, then press Take photo.');
    } catch (caught) {
      if (cameraRequestId !== cameraRequestRef.current) return;
      const name = caught instanceof DOMException ? caught.name : '';
      let message = 'The camera could not start. Use "Upload photo" or pick a built-in sample.';
      if (name === 'NotAllowedError' || name === 'SecurityError') {
        message =
          'Camera permission was denied. Allow camera access in your browser settings, or use "Upload photo" or a sample.';
      } else if (name === 'NotFoundError' || name === 'OverconstrainedError') {
        message = 'No camera was found on this device. Use "Upload photo" or pick a built-in sample.';
      } else if (name === 'NotReadableError' || name === 'AbortError') {
        message = 'The camera is busy or could not start. Close other apps that use it, or upload a photo instead.';
      }
      setCameraState('error');
      setError(message);
    }
  };

  const takePhoto = async () => {
    const video = videoRef.current;
    if (!video || video.videoWidth === 0 || video.videoHeight === 0) {
      setError('The camera picture is not ready yet. Wait a moment, then press "Take photo" again.');
      return;
    }
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const context = canvas.getContext('2d');
    if (!context) {
      setError('This browser could not capture the camera picture. Use "Upload photo" instead.');
      return;
    }
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.9));
    if (!blob) {
      setError('The camera picture could not be saved. Please try again.');
      return;
    }
    const file = new File([blob], 'camera-photo.jpg', { type: 'image/jpeg' });
    await processFile(file, 'camera');
  };

  const cancelCamera = () => {
    releaseStream();
    setAnnouncement('Camera closed. Your current preview is unchanged.');
  };

  return (
    <div aria-labelledby="see-heading">
      <header className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
        <div className="min-w-0">
          <p className="eyebrow">
            <Icon name="eye" size={16} />
            See → Hear
          </p>
          <h1 id="see-heading" className="h1">
            Hear what matters first.
          </h1>
          <p className="lede">
            Add a photo of a sign, label, or scene. LumaGuide puts the safety warning first, explains it in
            plain words, and reads it aloud.
          </p>
        </div>
        <ol className="how-strip hidden md:flex" aria-label="How LumaGuide works">
          <li className="how-step">
            <b aria-hidden="true">1</b>Add a photo
          </li>
          <li className="how-step">
            <b aria-hidden="true">2</b>Read 3 cards
          </li>
          <li className="how-step">
            <b aria-hidden="true">3</b>Hear it aloud
          </li>
        </ol>
      </header>

      <div className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,0.94fr)_minmax(0,1.06fr)] lg:items-start">
        <section className="panel min-w-0 p-5 sm:p-6 lg:col-start-1 lg:row-start-1" aria-labelledby="source-heading">
          <p className="eyebrow">Step 1 · Add a photo</p>
          <h2 id="source-heading" className="h2 mt-2">
            Give LumaGuide a photo
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-[var(--muted)]">
            Upload a photo or use your camera. No photo handy? Pick a synthetic sample below.
          </p>

          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={handleFileChange}
          />

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-bold uppercase tracking-[0.12em] text-[var(--muted)]">
              Photo preview
            </span>
            <span className="pill preview-status">
              <span className={`badge-dot ${cameraState === 'live' ? 'badge-dot-teal' : ''}`} />
              {cameraActive
                ? cameraState === 'live'
                  ? 'Camera live'
                  : 'Camera starting'
                : preview.label}
            </span>
          </div>

          <div className="preview-frame mt-2" aria-busy={busy}>
            <div className={cameraActive ? 'absolute inset-0 bg-black' : 'hidden'}>
              <video
                ref={videoRef}
                muted
                playsInline
                autoPlay
                aria-label="Live camera preview"
                className={`h-full w-full object-cover ${cameraState === 'live' ? 'opacity-100' : 'opacity-0'}`}
              />
              {cameraState === 'requesting' && (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-[#070b10] p-5 text-center">
                  <span className="spinner" aria-hidden="true" />
                  <span className="text-base font-bold">Waiting for camera permission…</span>
                  <span className="text-sm text-[var(--muted)]">
                    Choose “Allow” in your browser. Nothing is recorded.
                  </span>
                </div>
              )}
            </div>

            <img
              src={preview.src}
              alt={preview.alt}
              className={cameraActive ? 'hidden' : 'h-full w-full object-contain'}
            />

            {busy && (
              <span className="preview-busy" role="status">
                <span className="spinner spinner-sm" aria-hidden="true" />
                Checking photo…
              </span>
            )}
          </div>

          <div className="mt-4 flex flex-wrap gap-2.5" role="group" aria-label="Photo sources">
            {!cameraActive ? (
              <>
                <button
                  type="button"
                  className="btn btn-primary grow sm:grow-0"
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Icon name="upload" />
                  Upload photo
                </button>
                <button
                  type="button"
                  className="btn grow sm:grow-0"
                  onClick={() => {
                    void startCamera();
                  }}
                >
                  <Icon name="camera" />
                  Use camera
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="btn btn-teal grow sm:grow-0"
                  onClick={() => {
                    void takePhoto();
                  }}
                  disabled={cameraState !== 'live'}
                >
                  <Icon name="camera" />
                  {cameraState === 'requesting' ? 'Starting camera…' : 'Take photo'}
                </button>
                <button type="button" className="btn grow sm:grow-0" onClick={cancelCamera}>
                  <Icon name="close" />
                  Cancel
                </button>
              </>
            )}
          </div>

          {cameraState === 'live' && (
            <p className="mt-3 text-sm leading-relaxed text-[var(--muted)]">
              Camera is on. Hold the phone steady, frame the text or scene, then press{' '}
              <strong className="text-[var(--ink)]">Take photo</strong>.
            </p>
          )}
          {cameraState === 'requesting' && (
            <p className="mt-3 text-sm leading-relaxed text-[var(--muted)]" role="status">
              Waiting for camera permission. If no prompt appears, check the address bar for a blocked camera
              icon.
            </p>
          )}

          <p className="mt-4 text-xs leading-relaxed text-[var(--muted)]">
            <strong className="text-[var(--ink)]">Privacy:</strong> in this demo, photos are checked inside your
            browser. A photo leaves the browser only if an optional vision service is connected. No login and no
            personal data are saved.
          </p>
        </section>

        <div className="min-w-0 space-y-4 lg:col-start-2 lg:row-span-2 lg:row-start-1">
          <p className="sr-only" aria-live="polite">
            {announcement}
          </p>

          {error && (
            <div className="notice notice-alert flex-wrap" role="alert">
              <Icon name="alert" className="mt-0.5 shrink-0" />
              <span className="min-w-0 flex-1">{error}</span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setError(null)}
                aria-label="Dismiss error message"
              >
                <Icon name="close" size={16} />
                Dismiss
              </button>
            </div>
          )}

          {busy ? (
            <section className="panel p-5 sm:p-6" aria-busy="true" role="status" aria-live="polite">
              <div className="flex items-start gap-3">
                <span className="spinner mt-1" aria-hidden="true" />
                <div>
                  <p className="text-lg font-bold">Checking your photo…</p>
                  <p className="mt-1 text-sm leading-relaxed text-[var(--muted)]">
                    Measuring brightness and clarity. An optional vision service may also be asked. The reading
                    will appear here.
                  </p>
                </div>
              </div>
              <div className="mt-5 space-y-3" aria-hidden="true">
                <div className="skeleton h-36" />
                <div className="skeleton h-24" />
                <div className="skeleton h-24" />
              </div>
            </section>
          ) : (
            <ReadingPanel
              result={result}
              speech={speech}
              highContrast={highContrast}
              largeText={largeText}
              onToggleHighContrast={onToggleHighContrast}
              onToggleLargeText={onToggleLargeText}
              panelRef={resultRef}
            />
          )}
        </div>

        <section
          className="panel min-w-0 p-5 sm:p-6 lg:col-start-1 lg:row-start-2"
          aria-labelledby="samples-heading"
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="eyebrow">No photo handy?</p>
              <h2 id="samples-heading" className="h2 mt-2">
                Try a synthetic sample
              </h2>
            </div>
            <span className="pill">No camera needed</span>
          </div>
          <p className="mt-2 text-sm leading-relaxed text-[var(--muted)]">
            One click loads a made-up scene, shows three cards, and reads the result aloud. No real person,
            place, or medicine label is used.
          </p>

          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {SAMPLES.map((sample) => {
              const selected = selectedSampleId === sample.id && preview.kind === 'sample';
              return (
                <button
                  key={sample.id}
                  type="button"
                  className="sample-card"
                  aria-pressed={selected}
                  onClick={() => handleSample(sample)}
                >
                  <span className="sample-thumb" aria-hidden="true">
                    <img src={sample.imageSrc} alt="" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="sample-title">{sample.label}</span>
                    <span className="sample-blurb">{sample.blurb}</span>
                  </span>
                  <Icon name="arrowRight" size={18} className="sample-arrow" />
                </button>
              );
            })}
          </div>
        </section>
      </div>
    </div>
  );
}
