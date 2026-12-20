# AI & Development Log — ATLAS Hackathon 2026 (`TC3: Accessible Everything`)

*Live timestamped log maintained across workspaces and synced via `atlaslog` (all timestamps verified IST `UTC+05:30`; no personal, school, city identifiers, or credentials included for blind review).*

### [2026-12-19 14:28 IST] — Step 1: Web Companion Workspace & Toolchain Initialization (`LumaGuide`)
- **Prompt / Goal:** Start a fresh ATLAS `TC3` browser companion workspace (`atlas_tc3`) and verify local JS/TS toolchain availability before scaffolding.
- **Changes Made:** Created initial web app folder layout (`app/src/components`, `app/src/hooks`, `app/src/lib`), `AI_DEV_LOG.md`, and `PROJECT_STATE.md`.
- **Verification Check:** Confirmed clean target workspace and checked runtime executables; `node`/`npm` were unavailable on PATH while bundled `bun` `1.4.2` passed version verification.
- **Error Caught & Fix:** Windows Git Bash `TZ=Asia/Kolkata date` originally emitted UTC (`08:58`) mislabeled as IST due to Windows TZ parsing; corrected timestamps to true IST (`14:28 IST`, matching OS file creation metadata `14:29 IST`) and standardized on Python `UTC+05:30` clock generation. Keep `package.json` npm-compatible while executing locally with Bun `1.4.2`.

### [2026-12-19 14:30 IST] — Step 2: Scaffold React + Vite + Tailwind Web App & Install Dependencies
- **Prompt / Goal:** Scaffold accessible web app with React 19, Vite 7, TypeScript 5.9, Tailwind CSS 4, and Atkinson Hyperlegible font, then install packages cleanly.
- **Changes Made:** Created `app/package.json`, `app/vite.config.ts`, `app/tsconfig.json`, `app/index.html`, `app/.env.example`, and installed lockfile dependencies.
- **Verification Check:** Ran `bun install` (`84` packages installed in `10.57s`, exit `0`; Tailwind CSS `4.3.5`, React `19.3.1`, Vite `7.3.8`, TypeScript `5.9.3`, Atkinson Hyperlegible `5.3.1`).
- **Error Caught & Fix:** Verified Tailwind v4 resolves cleanly via `@tailwindcss/vite` + `@import "tailwindcss"`, avoiding legacy JS config errors.

### [2026-12-19 15:54 IST] — Step 3: Build Modules 1 & 2 (`See -> Hear` + Proximity Simulator & Bridge)
- **Prompt / Goal:** Build the safety-first photo reader (`See -> Hear` with 3 priority cards, TTS controls, high-contrast/large-text toggles, clarity gate) and live proximity simulator/WebSocket client.
- **Changes Made:** Implemented `App.tsx`, `SeeHearModule.tsx`, `ReadingPanel.tsx`, `ProximityModule.tsx`, `RadarScope.tsx`, `Icon.tsx`, `useSpeech.ts`, `useProximityAudio.ts`, `useLiveBridge.ts`, `samples.ts`, `imageQuality.ts`, `vision.ts`, `proximity.ts`, `types.ts`, and `index.css`.
- **Verification Check:** Ran `tsc --noEmit && vite build` (`43` modules transformed in `2.14s`, exit `0`); served preview (`HTTP 200`), rendered 1440px desktop screenshot in headless Chrome, verified DOM landmarks/cards and zero console/uncaught errors.
- **Error Caught & Fix:** Caught and removed a duplicated `isRecord` check inside `app/src/lib/vision.ts` response parser; noted headless `--window-size 360` needed real CDP device metrics emulation to test true mobile width.

### [2026-12-19 16:00 IST] — Initialize Cross-Device Live Logging Skill (`atlaslog`)
- **Prompt / Goal:** Create a reusable timestamped logging skill synced via GitHub so prompts, iterations, checks, and fixes are logged live across devices without interruption.
- **Changes Made:** Created `SKILL.md`, `README.md`, `AI_DEV_LOG.md`, and `PROJECT_STATE.md` in the `atlasskill` repository and installed the skill locally under `skills/atlaslog/SKILL.md`.
- **Verification Check:** Cloned empty remote repository cleanly, verified local file structure and blind-review hygiene (no names, schools, cities, or secrets), preparing initial push to `origin main`.
- **Error Caught & Fix:** None in this step.

### [2026-12-19 16:03 IST] — Audit & Harden `atlaslog` Skill Rules
- **Prompt / Goal:** Verify `atlaslog` skill reliability across timezones, multi-device concurrent pushes, and blind-review safety.
- **Changes Made:** Updated `SKILL.md` and `README.md` with UTC-independent IST clock command, `--autostash` pull protection, prompt-sanitization guardrail, concurrent-rebase recovery note, and direct 1-command `skills/atlaslog` git-clone install path.
- **Verification Check:** Ran `git pull --rebase --autostash`, tested cross-platform IST timestamp generator, checked byte parity between repo `SKILL.md` and installed `SKILL.md`, and scanned all repo files for identity tokens (`PASS`).
- **Error Caught & Fix:** Caught 3 real issues during live testing—(1) copied `SKILL.md` wouldn't auto-update on pull vs direct clone into `skills/atlaslog`, (2) non-IST hosts could log UTC unless explicitly offset to `+05:30`, and (3) `git pull --rebase` exited `128` when local unstaged changes existed (fixed with `--autostash`).

### [2026-12-19 16:17 IST] — Step 4: True 360px CDP Verification & Interactive Test Suite
- **Prompt / Goal:** Verify both modules on true 360px mobile viewport and test interactive flows (samples, error banners, presets, slider, WebSocket live bridge & fallback, keyboard tabbing).
- **Changes Made:** Updated `SeeHearModule.tsx`, `ProximityModule.tsx`, and `index.css` so status labels sit above preview images cleanly and distance/hazard rows stack below `640px`.
- **Verification Check:** Ran Chrome DevTools Protocol (`Emulation.setDeviceMetricsOverride` `360x780`) measuring zero horizontal overflow (`scrollWidth == innerWidth == 360`) across both tabs and display toggles, followed by `36/36` passing interactive checks and production rebuild (`1.22s`, exit `0`).
- **Error Caught & Fix:** Caught two UI overlaps in 360px screenshots (preview status pill covering sample heading, narrow mobile hazard column) and corrected test selector `:disabled` check inside disabled `<fieldset>` controls.

### [2026-12-19 17:47 IST] — Step 5 & 6: Pivot Priority to Physical SmartCap Hardware Enclosure
- **Prompt / Goal:** Shift primary focus from browser-only companion to wearable 1-button SmartCap hardware enclosure (`3D-printed mount + USB webcam board + tactile button/touch sensor`), keeping the verified web app as companion/fallback.
- **Changes Made:** Logged enclosure assembly, saved 4 hardware verification WebP photos (`hardware_photos/01..04.webp`), and updated `PROJECT_STATE.md`.
- **Verification Check:** Verified all 4 WebP photos decode cleanly and visually confirmed clear lens opening, forward camera seating, and rear push-button wiring; noted pending Pi OS/software bring-up.
- **Error Caught & Fix:** Snap-fit tolerance failed on printed shell (secured permanently with adhesive/tape) and an earlier draft log header anticipated a `21:00` milestone—corrected transparently to actual photo-check verification time (`17:53 IST`).

### [2026-12-20 16:53 IST] — Raspberry Pi 4 64-Bit OS Recovery & Headless Provisioning
- **Prompt / Goal:** Diagnose post-rainbow boot black screen on Raspberry Pi 4 and cleanly provision 64-bit Raspberry Pi OS (`Trixie`) with English US layout, Wi-Fi, SSH, and VNC.
- **Changes Made:** Installed Raspberry Pi Imager v2.1.0, diagnosed SD card failure, generated SHA-512 `cloudinit-rpi` `user-data` (`hostname: smartcap`, `locale: en_US.UTF-8`, `keyboard: us`, `Asia/Kolkata`, `enable_ssh: true`, VNC setup) and `network-config`, and flashed `2026-12-18-raspios-trixie-arm64.img.xz` (`58.24 GB` USB SD target).
- **Verification Check:** Verified `rpi-imager` write+verify exit `0`, confirmed `user-data`/`network-config`/`meta-data`/`cmdline.txt` present on flashed `bootfs`, and verified live Pi boot on LAN (`smartcap.local` resolved with SSH port `22 OPEN`).
- **Error Caught & Fix:** Caught two root blockers—(1) SD card Partition 2 had been formatted `exFAT` instead of `ext4`, causing kernel root mount failure right after the GPU rainbow screen, and (2) prior Indian (`in`) keyboard layout blocked typing English passwords locally (`keyboard: us` + `en_US.UTF-8` fixed it cleanly).

### [2026-12-20 20:15 IST] — Modular Pi SmartCap Runtime, Pin Finder & Web Audio Relay (`smart_cap_for_visually_impaired`)
- **Prompt / Goal:** Build modular Python SmartCap software with 1-button UX (`Scene Describer`, `Object Detector`, `Text Reader`, `Live Scenario Teller`, mic-conditional `Visual Questions`), multi-provider VLM gateway, auto GPIO pin detection, and audio relay fallback for pitch recording.
- **Changes Made:** Reconciled live GitHub commits (`94a33f9` -> `c98f555` -> `5a7a623` -> `274702b` -> `240047e` -> `de69548` -> `4d655ec`): modularized `smartcap/` package (`main.py`, `find_button.py`, `setup_pi.sh`), added AICredits VLM gateway (`gemini-flash-lite-latest` + `gpt-4o-mini` backup), added `--find-button` pinning `BCM 27` active-LOW, streamlined online runtime (`de69548`), and added built-in HTTP Web Audio Relay (`smartcap/web_audio.py`, `4d655ec`).
- **Verification Check:** Ran `python -m unittest discover -s tests -v` (`21/21` tests passing in `1.696s` covering controller state machine, multi-pin wake button, HTTP `401`/`429`/`500` fallbacks, timeouts, and Web Audio relay); confirmed zero `.env` secrets or API keys committed in git.
- **Error Caught & Fix:** Caught GPIO polling baseline race on startup (`274702b` synced baseline read before returning), refused insecure raw API key commit cleanly, and solved missing physical Bluetooth speaker blocker via wireless phone/laptop Web Audio relay (`4d655ec`).

### [2026-12-20 20:28 IST] — Opening Pitch Video Pipeline & Cross-Device GitHub Handoff
- **Prompt / Goal:** Trim raw opening pitch recording under strict `60-90s` total budget, add burned subtitles styled per `video editing skill` light-grid rules, keep project editable/portable for switching to laptop, remove cluttered cap photo pending cleaner shots, and sync all logs/code to GitHub.
- **Changes Made:** Built modular `1080p@60fps` edit pipeline (`timeline.json`, `subtitles.json`, `scripts/build_motion_assets.py`, `render_video.py`, `export_fcp7_xml.py`, 3 Playwright HTML scenes `2.2B+` / `Accessible Everything.` / `SmartCap.` vector hardware card); trimmed `33.22s` raw video to `18.75s`, denoised/leveled audio to `-14 LUFS`, made source assets relative/self-contained, and updated unified `AI_DEV_LOG.md` + `PROJECT_STATE.md`.
- **Verification Check:** Verified `Envision_Opening_Pitch_1080p60.mp4` (`18.75s`, `1920x1080`, `60fps`, `48kHz` AAC) via `ffprobe`, Whisper word alignment, and visual frame inspection across all 5 cuts; ran blind-review regex scan across `AI_DEV_LOG.md` and `PROJECT_STATE.md` (`PASS`).
- **Error Caught & Fix:** Caught mismatch between spoken audio (`"we have built"`) vs caption and trimmed `14.47s` of dead setup/breath silence; removed cluttered desk hardware photo from `scene_03_smartcap_reveal.html` pending clean retake photos and eliminated machine-specific paths for laptop handoff.

### [2026-12-20 21:21 IST] — Full 87.20s 1080p60 Pitch Video & Detachable Snap/Unsnap Edit (`pitch-video-edit`)
- **Prompt / Goal:** Replace placeholder hardware graphics with clean cap photos, edit and silence-trim the explanation clip, live SmartCap hardware demo, and detachable Raspberry Pi feature with a synchronized back-and-forth snap/unsnap visual and tactile audio effect, staying strictly inside the `60-90s` ATLAS window.
- **Changes Made:** Updated [scene_03_smartcap_reveal.html](scenes/scene_03_smartcap_reveal.html) to showcase clean hardware photography (`cap_front.jpg`, `cap_side.jpg`); added 4 modular Playwright scenes (`scene_04_single_button.html`, `scene_05_modes_overview.html`, `scene_06_live_scenario.html`, `scene_07_detachable_snap.html` with rapid Attached/Detached mechanical transitions); upgraded `render_video.py` and `export_fcp7_xml.py` for per-segment `head_crop_1080p`, `gain_db` speech leveling, and timed `extra_sfx` triggers (`sfx_snap.wav`, `sfx_unsnap.wav`, `sfx_shutter.wav`, `sfx_success.wav`); configured `30`-segment `timeline.json` and `subtitles.json` and built `output/Envision_Full_Pitch_1080p60.mp4`, `output/subtitles.srt`, and `Envision_Full_Pitch_1080p60_Edit.xml` (mirrored to Downloads pitch folder).
- **Verification Check:** Ran `ffprobe` on `output/Envision_Full_Pitch_1080p60.mp4` (`87.200s`, `5232` frames @ `60fps`, `1920x1080` H.264, `48kHz` stereo AAC, `42.02 MB`), verified `-13.1 LUFS` / `LRA 3.2 LU` loudness before final SFX gain polish, visually verified 10 cross-act stills (`cap_front`, `cap_side`, 1-button UI, 4 modes, Live Scenario card, live demo detection, Attached/Detached snap frames, zero PiP/subtitle collisions), and audited mixed audio MP3s (`final_mix_qc.mp3` + re-rendered `final_detach_tail.mp3`) confirming balanced TTS loudness and distinct snap/unsnap tactile clicks. (Web companion deployment and final submission PDF packaging still pending.)
- **Error Caught & Fix:** Prevented `>90s` disqualification (initial un-trimmed cut totaled `~91.7s`; trimmed chair setup, dead pauses, Hindi outtake, false starts, and redundant capture waits down to `87.20s`), corrected Whisper silence drift against 50ms RMS energy windows, re-centered PiP `head_crop_1080p` per source (`explain_raw` `x=800`, `detach_raw` `x=600`), matched `+12 dB` hotter raw room-demo speaker audio via `-10.5 dB` segment `gain_db`, and raised snap/unsnap/shutter SFX gains (`-10.5 dB` / `-12.0 dB`) after the initial mix sounded too subtle.

### [2026-12-20 21:40 IST] — Single Button UI Image Swap (`2.jpeg`) & VLC Subtitle Overlap Fix (`pitch-video-edit`)
- **Prompt / Goal:** Swap the Single Button UI card image to `2.jpeg` (`cap_detached.jpg`) and prevent external `.srt` auto-loading over burned captions in desktop media players.
- **Changes Made:** Updated `scenes/scene_04_single_button.html` to display `assets/images/cap_detached.jpg` in a `16:9` card matching the source aspect ratio, rebuilt `assets/generated/04_single_button.mp4`, updated `render_video.py` and `README_EDITING.md` so the Downloads SRT exports as `Envision_Full_Pitch_Subtitles.srt` (removing stale `Envision_Full_Pitch_1080p60.srt`), and re-rendered `output/Envision_Full_Pitch_1080p60.mp4`.
- **Verification Check:** Verified `ffprobe` on re-rendered MP4 (`87.200s`, `43,215,062` bytes = `41.21 MB`, `60fps`, `1920x1080`), verified `Downloads` directory contains `Envision_Full_Pitch_1080p60.mp4` + `Envision_Full_Pitch_Subtitles.srt` (no same-stem `.srt`), and visually inspected extracted frames `04_btn_21_2s.jpg` and `04_btn_23_5s.jpg` confirming clean `2.jpeg` framing and single burned subtitles.
- **Error Caught & Fix:** VLC screenshot revealed auto-loaded `Envision_Full_Pitch_1080p60.srt` double-rendering on top of burned ASS subtitles because both files shared the same filename stem—renamed Downloads copy to `Envision_Full_Pitch_Subtitles.srt` to stop automatic player overlay.
