# SmartCap — Hybrid Online/Offline Assistive Vision for Raspberry Pi

SmartCap is a wearable Raspberry Pi assistive vision system for visually impaired users, combining the hybrid online/offline architecture of `envision_v2` with the responsive button UX and road/vehicle hazard alerts from `smartcap-invention`.

---

## Key Features & Upgrades

- **Resilient Mid-Request Offline Fallback**: If internet drops mid-request during `Scene Describer` or `Object Detector`, SmartCap preserves the captured photo, downscales to `448px`, and falls back seamlessly to the local VLM instead of cancelling the capture.
- **Live Connectivity Monitor + Test Flag**: Background HTTP probe (`generate_204`) with fail/restore hysteresis plus `/tmp/evision_force_offline` toggle for instant offline testing.
- **Multi-Provider Online Vision & Clean HTTP Handling**: Supports **AICredits** (`https://api.aicredits.in/v1` with `google/gemini-flash-lite-latest` primary and `openai/gpt-4o-mini` backup), plus direct `Gemini <-> OpenRouter` failover with strict `2xx` status validation, safe error classification (`auth`, `billing`, `rate_limit`, `client`, `server`), and zero leaked API keys.
- **Warm Local VLM + Cold CLI Fallback**: Manages a warm `llama-server` (`SmolVLM-256M-Instruct-GGUF:Q8_0`) while offline for fast repeat captures, with safe `llama-mtmd-cli` fallback (`shell=False` argument lists—no `shell=True` or `os.system`).
- **Local-First Text Reader**: Runs `pytesseract` -> `tesseract` CLI locally first on the full-resolution frame before optionally falling back to online vision.
- **Consistent Offline TTS & Bluetooth Speaker Support**: Supports `OFFLINE_TTS_POLICY=consistent_local` so offline speech always uses a single consistent `espeak-ng`/`espeak` voice (or `cache_first`), plus `pw-play`/`paplay`/`mpg123`/`aplay`/`ffplay` playback for Raspberry Pi Bluetooth & PipeWire/PulseAudio speakers, and `--precache-prompts` to pre-cache static UI prompts online.
- **Live Scenario Hazard Warnings**: Automatically flags hazards (`road`, `vehicle`, `traffic`, `car`, `bus`, `bike`) with `"Warning. ... Be careful."`, and supports optional offline mode (`OFFLINE_LIVE_ENABLED=true`).
- **Optional Offline Visual Questions**: Supports Groq Whisper STT online and optional `vosk` or `faster-whisper` (`tiny.en`) offline fallback, with automatic microphone detection (`HIDE_VQ_WITHOUT_MIC=true` when no mic is connected).
- **Desktop / CI Testing Mode**: Automatically switches to keyboard/mock GPIO (`MockKeyboardButtonDriver`) and synthetic camera (`--mock-camera`) when `RPi.GPIO` is unavailable.

---

## Project Layout

```text
.
├── main.py                      # CLI & systemd entrypoint (--mock-gpio, --find-button, --offline, --check)
├── find_button.py               # Standalone GPIO pin finder helper (--save to update .env)
├── setup_pi.sh                  # Raspberry Pi OS Bookworm/Trixie setup (apt, venv, llama.cpp, SmolVLM, systemd)
├── requirements.txt             # Python dependencies
├── .env.example                 # Safe configuration template (no secrets)
├── smartcap/
│   ├── config.py                # Env-driven Settings dataclass
│   ├── logger.py                # Thread-safe timestamped logs
│   ├── http_utils.py            # Strict 2xx validation & error classification
│   ├── prompts.py               # Mode prompts & Live Scenario hazard warnings
│   ├── connectivity.py          # Live internet monitor & /tmp force-offline flag
│   ├── camera.py                # V4L2/desktop/mock capture & aspect-preserving downscaling
│   ├── ocr.py                   # pytesseract -> tesseract CLI local OCR
│   ├── audio.py                 # TTS (Groq/gTTS/espeak-ng), prompt pre-caching, PipeWire/Bluetooth playback, mic
│   ├── vision_online.py         # Gemini <-> OpenRouter vision client
│   ├── vision_offline.py        # Warm llama-server & safe cold llama-mtmd-cli VLM
│   ├── stt.py                   # Groq STT + optional Vosk / faster-whisper offline fallback
│   ├── gpio_input.py            # RPi.GPIO (edge + polling fallback) & Mock/Keyboard driver
│   └── controller.py            # State machine, task queues & mid-request fallback controller
└── tests/                       # Unit & mock integration tests
```

---

## Hardware Configuration

| Component | Default Setup |
|---|---|
| Board / OS | Raspberry Pi 4 (64-bit Raspberry Pi OS Bookworm / Trixie) |
| Camera | USB Webcam (`/dev/video0`, `CAMERA_BACKEND=auto` -> V4L2 on Linux) |
| Speaker | Bluetooth Speaker (PipeWire/PulseAudio via `pw-play`/`paplay`/`mpg123`/`espeak-ng`) |
| Microphone | Optional (`MICROPHONE_ENABLED=auto`, `HIDE_VQ_WITHOUT_MIC=true` when absent) |
| Button / Touch Sensor | `BCM 27` (Physical Pin 13), active-LOW (`PUD_UP`), wakes stick on press (`WAIT_FOR_WAKE_BUTTON=true`) |

### One-Button Controls

| State | Short Tap | Hold (`>= 2s`) |
|---|---|---|
| `MODE_SELECT` | Cycle available modes | Enter selected mode |
| `READY` (Scene / Object / Text) | Capture & analyze | Exit back to `MODE_SELECT` |
| `LIVE` (Live Scenario Teller) | — | Exit back to `MODE_SELECT` |
| `VQ_READY` (Visual Questions) | Capture image | Exit back to `MODE_SELECT` |
| `VQ_WAIT_QUESTION` | Cancel captured image | Hold `>= 0.8s` to record question; release to submit |

---

## Quick Start on Raspberry Pi

```bash
git clone https://github.com/certifiedtechidiot/smart_cap_for_visually_impaired.git
cd smart_cap_for_visually_impaired
chmod +x setup_pi.sh
./setup_pi.sh
```

Then edit `.env` to add your API key (`AICREDITS_API_KEY` — or optional `GEMINI_API_KEY` / `OPENROUTER_API_KEY` / `GROQ_API_KEY`) and start SmartCap:

```bash
.venv/bin/python main.py --check
.venv/bin/python main.py
```

Optional flags for `setup_pi.sh`:
- `--with-service` — install and enable `smartcap.service` systemd autostart
- `--with-whisper` — install `faster-whisper` (`tiny.en`) for offline Visual Questions STT
- `--with-vosk` — install `vosk` + small English model for offline Visual Questions STT
- `--skip-llama` — skip compiling `llama.cpp` if binaries already exist

---

## Testing & Offline Simulation

### Run unit tests locally (Windows, macOS, or Raspberry Pi)

```bash
python -m unittest discover -s tests -v
```

### Detect Which GPIO Pin Your Button Uses

If you aren't sure whether your button/touch sensor is wired to BCM `26`, `27`, `17`, or another header pin:

```bash
sudo systemctl stop smartcap   # stop background service if running
.venv/bin/python main.py --find-button --save-pin
```

Press/tap your button when prompted—it prints both the **BCM** and **Physical Pin** number, detects `active-HIGH` vs `active-LOW`, and writes `BUTTON_PIN`/`BUTTON_PINS`/`BUTTON_ACTIVE_LOW` directly to `.env`. You can also set `WAIT_FOR_WAKE_BUTTON=true` in `.env` if you want SmartCap to wait silently in `STANDBY` on boot until that button is pressed.

### Run interactive desktop simulation without Pi hardware

```bash
python main.py --mock-gpio --mock-camera
```

Interactive keyboard commands:
- `t` or `Enter` — short tap
- `h` — long hold (enter/exit mode)
- `p` / `r` — press / release
- `o` — toggle simulated offline mode
- `q` — quit cleanly

### Force offline mode on Raspberry Pi

```bash
touch /tmp/evision_force_offline   # force offline (starts warm llama-server)
rm -f /tmp/evision_force_offline   # restore online mode
```
