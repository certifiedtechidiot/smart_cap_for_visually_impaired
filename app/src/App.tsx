import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { Icon, type IconName } from './components/Icon';
import { ProximityModule } from './components/ProximityModule';
import { SeeHearModule } from './components/SeeHearModule';

type ModeId = 'see' | 'stick';

interface ModeTab {
  id: ModeId;
  label: string;
  hint: string;
  icon: IconName;
}

const MODES: ModeTab[] = [
  { id: 'see', label: 'See → Hear', hint: 'Safety-first photo reader', icon: 'eye' },
  { id: 'stick', label: 'Smart Stick', hint: 'Proximity cues, no hardware', icon: 'stick' },
];

function BrandMark() {
  return (
    <span className="brand-mark" aria-hidden="true">
      <svg viewBox="0 0 32 32" className="h-7 w-7" fill="none">
        <path
          d="M3.5 16c3.8-6.5 8-9.5 12.5-9.5S24.7 9.5 28.5 16c-3.8 6.5-8 9.5-12.5 9.5S7.3 22.5 3.5 16Z"
          stroke="currentColor"
          strokeWidth="2.6"
          strokeLinejoin="round"
        />
        <circle cx="16" cy="16" r="4.2" fill="currentColor" />
        <path d="M25.5 5.5c2 1.2 3.4 3.1 4.4 5.4" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
      </svg>
    </span>
  );
}

export default function App() {
  const [activeMode, setActiveMode] = useState<ModeId>('see');
  const [highContrast, setHighContrast] = useState(false);
  const [largeText, setLargeText] = useState(false);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle('hc', highContrast);
    root.classList.toggle('large-text', largeText);
  }, [highContrast, largeText]);

  useEffect(() => {
    return () => {
      document.documentElement.classList.remove('hc', 'large-text');
    };
  }, []);

  const handleTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    const currentIndex = MODES.findIndex((mode) => mode.id === activeMode);
    let nextIndex = currentIndex;

    if (event.key === 'ArrowRight') nextIndex = (currentIndex + 1) % MODES.length;
    else if (event.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + MODES.length) % MODES.length;
    else if (event.key === 'Home') nextIndex = 0;
    else if (event.key === 'End') nextIndex = MODES.length - 1;
    else return;

    event.preventDefault();
    const nextMode = MODES[nextIndex];
    setActiveMode(nextMode.id);
    tabRefs.current[nextIndex]?.focus();
  };

  return (
    <div className="min-h-screen">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>

      <header className="topbar">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3.5 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <BrandMark />
            <div className="min-w-0">
              <p className="brand-name">LumaGuide</p>
              <p className="brand-tag">See with sound. Move with confidence.</p>
            </div>
          </div>
          <span className="pill pill-teal hidden sm:inline-flex">
            <Icon name="shield" size={14} />
            No login · No hardware needed
          </span>
        </div>
      </header>

      <main
        id="main-content"
        tabIndex={-1}
        className="mx-auto w-full max-w-6xl px-4 pb-14 pt-5 sm:px-6 sm:pt-8 lg:px-8"
      >
        <div className="mode-tabs" role="tablist" aria-label="Companion modes">
          {MODES.map((mode, index) => {
            const selected = activeMode === mode.id;
            return (
              <button
                key={mode.id}
                ref={(node) => {
                  tabRefs.current[index] = node;
                }}
                type="button"
                role="tab"
                id={`tab-${mode.id}`}
                aria-selected={selected}
                aria-controls={`panel-${mode.id}`}
                tabIndex={selected ? 0 : -1}
                className="mode-tab"
                onClick={() => setActiveMode(mode.id)}
                onKeyDown={handleTabKeyDown}
              >
                <span className="mode-tab-icon" aria-hidden="true">
                  <Icon name={mode.icon} size={22} />
                </span>
                <span className="min-w-0">
                  <span className="mode-tab-label">{mode.label}</span>
                  <span className="mode-tab-hint">{mode.hint}</span>
                </span>
              </button>
            );
          })}
        </div>

        <div
          id={`panel-${activeMode}`}
          role="tabpanel"
          aria-labelledby={`tab-${activeMode}`}
          tabIndex={0}
          className="tabpanel mt-6"
        >
          {activeMode === 'see' ? (
            <SeeHearModule
              highContrast={highContrast}
              largeText={largeText}
              onToggleHighContrast={() => setHighContrast((value) => !value)}
              onToggleLargeText={() => setLargeText((value) => !value)}
            />
          ) : (
            <ProximityModule />
          )}
        </div>
      </main>

      <footer className="footer">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-6 text-sm leading-relaxed sm:px-6 lg:px-8">
          <p>
            <strong className="text-[var(--ink)]">LumaGuide is a demo companion.</strong> It does not replace a
            cane, a guide dog, or professional medical or mobility advice.
          </p>
          <p className="text-[var(--muted)]">
            All sample scenes are synthetic. No login. No personal data is saved.
          </p>
        </div>
      </footer>
    </div>
  );
}
