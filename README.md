# SmartCap — Online Assistive Vision for Raspberry Pi

SmartCap is a wearable Raspberry Pi assistive vision system for visually impaired users powered by multi-provider cloud VLM routing, Bluetooth speaker speech output, and single-button GPIO control.

---

## Key Features

- **Multi-Provider Online Vision & Clean HTTP Handling**: Supports **AICredits** (`https://api.aicredits.in/v1` with `google/gemini-flash-lite-latest` primary and `openai/gpt-4o-mini` backup), plus optional direct `Gemini <-> OpenRouter` failover with strict `2xx` status validation and clean error classification (`auth`, `billing`, `rate_limit`, `client`, `server`).
- **One-Button Wake & Control (`BCM 27`)**: With `WAIT_FOR_WAKE_BUTTON=true`, SmartCap boots silently into `STANDBY` and activates immediately when the button on `BCM 27` (Physical Pin `13`, `active-LOW`) is pressed.
- **GPIO Pin Finder (`--find-button`)**: Built-in hardware scanner detects both `active-HIGH` (`PUD_DOWN`) and `active-LOW` (`PUD_UP`) buttons and saves the detected pin directly to `.env`.
- **Bluetooth, Wired & Wireless Phone/Laptop Speaker**: Plays `gTTS` / `Groq` speech via `mpg123`, `ffplay`, `pw-play`, `paplay`, and `aplay`, AND includes a built-in **Web Audio Relay** (`http://<pi-ip>:8080`) so your phone or laptop browser can act as SmartCap's live wireless speaker with zero extra hardware.
- **Live Scenario Hazard Warnings**: Automatically flags hazards (`road`, `vehicle`, `traffic`, `car`, `bus`, `bike`) with `"Warning. ... Be careful."`.
- **Desktop / CI Testing Mode**: Automatically switches to keyboard/mock GPIO (`MockKeyboardButtonDriver`) and synthetic camera (`--mock-camera`) when `RPi.GPIO` is unavailable.

---

## Project Layout

```text
.
├── main.py                      # CLI & systemd entrypoint (--mock-gpio, --mock-camera, --find-button, --check)
├── find_button.py               # Standalone GPIO pin finder helper (--save to update .env)
├── setup_pi.sh                  # Raspberry Pi OS Bookworm/Trixie setup (apt, venv, rpi-lgpio, systemd)
├── requirements.txt             # Python dependencies
├── .env.example                 # Safe configuration template (no secrets)
├── smartcap/
│   ├── config.py                # Env-driven Settings dataclass
│   ├── logger.py                # Thread-safe timestamped logs
│   ├── http_utils.py            # Strict 2xx validation & error classification
│   ├── prompts.py               # Mode prompts & Live Scenario hazard warnings
│   ├── connectivity.py          # Lightweight HTTP reachability check
│   ├── camera.py                # V4L2/desktop/mock capture & aspect-preserving downscaling
│   ├── audio.py                 # Online TTS (Groq/gTTS + espeak-ng emergency voice), PipeWire/Bluetooth playback
│   ├── vision_online.py         # AICredits / Gemini / OpenRouter vision client
│   ├── stt.py                   # Online ElevenLabs Scribe / Groq Whisper STT
│   ├── gpio_finder.py           # Interactive BCM/Physical pin & polarity detector
│   ├── gpio_input.py            # RPi.GPIO (multi-pin edge + polling fallback) & Mock/Keyboard driver
│   └── controller.py            # State machine, wake-on-button & task queues
└── tests/                       # Unit & mock integration tests
```

---

## Hardware Configuration

| Component | Setup |
|---|---|
| Board / OS | Raspberry Pi 4 (64-bit Raspberry Pi OS Bookworm / Trixie) |
| Camera | USB Webcam (`/dev/video0`, `CAMERA_BACKEND=auto` -> V4L2 on Linux) |
| Speaker | Bluetooth Speaker (PipeWire/PulseAudio via `pw-play`/`paplay`/`mpg123`) |
| Microphone | Optional (`MICROPHONE_ENABLED=auto`, `HIDE_VQ_WITHOUT_MIC=true` when absent) |
| Button / Touch Sensor | `BCM 27` (Physical Pin `13`), `active-LOW` (`PUD_UP`), wakes stick on press (`WAIT_FOR_WAKE_BUTTON=true`) |

### One-Button Controls

| State | Short Tap | Hold (`>= 2s`) |
|---|---|---|
| `STANDBY` | Press wakes SmartCap into `MODE_SELECT` | Press wakes SmartCap into `MODE_SELECT` |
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

Then add `AICREDITS_API_KEY` (and `ELEVENLABS_API_KEY` if using Visual Questions with a microphone) to `.env`, verify, and start:

```bash
.venv/bin/python main.py --check
.venv/bin/python main.py
```

### Detect Which GPIO Pin Your Button Uses

```bash
sudo systemctl stop smartcap 2>/dev/null || true
.venv/bin/python main.py --find-button --save-pin
```

---

## Local Testing (Windows / macOS / Pi)

```bash
python -m unittest discover -s tests -v
python main.py --mock-gpio --mock-camera
```

Interactive keyboard commands:
- `t` or `Enter` — short tap
- `h` — long hold (enter/exit mode)
- `p` / `r` — press / release
- `q` — quit cleanly
