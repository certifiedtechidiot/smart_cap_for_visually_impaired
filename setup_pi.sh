#!/usr/bin/env bash
set -euo pipefail

# SmartCap Raspberry Pi Setup Script
# Tested target: Raspberry Pi 4 (64-bit OS: Bookworm / Trixie)
# Installs OS dependencies, Python venv + GPIO bindings, llama.cpp + SmolVLM GGUF,
# optional offline STT, and optional systemd autostart service.

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"
LLAMA_DIR="${PROJECT_DIR}/llama.cpp"
MODEL_REF="ggml-org/SmolVLM-256M-Instruct-GGUF:Q8_0"

WITH_SERVICE="ask"
WITH_OFFLINE_STT="none"
SKIP_LLAMA="false"

for arg in "$@"; do
  case "$arg" in
    --with-service) WITH_SERVICE="yes" ;;
    --no-service) WITH_SERVICE="no" ;;
    --with-whisper) WITH_OFFLINE_STT="faster-whisper" ;;
    --with-vosk) WITH_OFFLINE_STT="vosk" ;;
    --skip-llama) SKIP_LLAMA="true" ;;
    --help|-h)
      cat <<'EOF'
Usage: ./setup_pi.sh [options]
  --with-service   Install and enable systemd autostart service without prompting
  --no-service     Skip systemd service setup without prompting
  --with-whisper   Install optional faster-whisper tiny.en offline STT
  --with-vosk      Install optional Vosk small English offline STT
  --skip-llama     Skip cloning/building llama.cpp and downloading SmolVLM GGUF
EOF
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 1
      ;;
  esac
done

echo "=== SmartCap Raspberry Pi Setup ==="
echo "Project directory: ${PROJECT_DIR}"
echo "Architecture: $(uname -m)"

echo "[1/6] Installing OS dependencies..."
sudo apt-get update
sudo apt-get install -y \
  git cmake build-essential pkg-config \
  libcurl4-openssl-dev libssl-dev \
  tesseract-ocr tesseract-ocr-eng \
  espeak-ng espeak \
  mpg123 ffmpeg alsa-utils pulseaudio-utils \
  libportaudio2 libjpeg-dev \
  python3-venv python3-pip python3-dev \
  swig liblgpio-dev

echo "[2/6] Setting up Python virtual environment..."
python3 -m venv "${VENV_DIR}"
"${VENV_DIR}/bin/pip" install --upgrade pip wheel
"${VENV_DIR}/bin/pip" install -r "${PROJECT_DIR}/requirements.txt"

# On Raspberry Pi OS Bookworm/Trixie (kernel 6.6+), rpi-lgpio provides reliable
# RPi.GPIO-compatible edge detection without sysfs RuntimeError.
if ! "${VENV_DIR}/bin/python" -c "import RPi.GPIO" >/dev/null 2>&1; then
  "${VENV_DIR}/bin/pip" install rpi-lgpio || "${VENV_DIR}/bin/pip" install RPi.GPIO || true
else
  # Prefer rpi-lgpio if running on Bookworm/Trixie when lgpio is available
  "${VENV_DIR}/bin/pip" install --upgrade rpi-lgpio >/dev/null 2>&1 || true
fi

if [[ "${WITH_OFFLINE_STT}" == "faster-whisper" ]]; then
  echo "[2b] Installing optional faster-whisper offline STT..."
  "${VENV_DIR}/bin/pip" install faster-whisper
elif [[ "${WITH_OFFLINE_STT}" == "vosk" ]]; then
  echo "[2b] Installing optional Vosk offline STT + small EN model..."
  "${VENV_DIR}/bin/pip" install vosk
  mkdir -p "${PROJECT_DIR}/models"
  if [[ ! -d "${PROJECT_DIR}/models/vosk-model-small-en-us-0.15" ]]; then
    curl -L -o /tmp/vosk-model.zip "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
    unzip -q -o /tmp/vosk-model.zip -d "${PROJECT_DIR}/models"
    rm -f /tmp/vosk-model.zip
  fi
fi

if [[ "${SKIP_LLAMA}" != "true" ]]; then
  echo "[3/6] Building llama.cpp (llama-server + llama-mtmd-cli)..."
  if [[ ! -d "${LLAMA_DIR}" ]]; then
    git clone --depth 1 https://github.com/ggml-org/llama.cpp.git "${LLAMA_DIR}"
  else
    git -C "${LLAMA_DIR}" pull --ff-only || true
  fi

  cmake -S "${LLAMA_DIR}" -B "${LLAMA_DIR}/build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DLLAMA_CURL=ON

  JOBS="$(nproc || echo 4)"
  cmake --build "${LLAMA_DIR}/build" -j "${JOBS}" --target llama-server llama-mtmd-cli

  echo "[4/6] Pre-caching SmolVLM-256M-Instruct GGUF (${MODEL_REF})..."
  # Download model into local HF/llama.cpp cache while online so --offline works immediately.
  if [[ -x "${LLAMA_DIR}/build/bin/llama-mtmd-cli" ]]; then
    timeout 180 "${LLAMA_DIR}/build/bin/llama-mtmd-cli" -hf "${MODEL_REF}" -p "hi" -n 1 --no-warmup >/dev/null 2>&1 || true
  fi
else
  echo "[3/6] Skipping llama.cpp build (--skip-llama)."
  echo "[4/6] Skipping SmolVLM download (--skip-llama)."
fi

echo "[5/6] Configuring .env..."
if [[ ! -f "${PROJECT_DIR}/.env" ]]; then
  cp "${PROJECT_DIR}/.env.example" "${PROJECT_DIR}/.env"
  sed -i "s|^OFFLINE_VLM_CMD=.*|OFFLINE_VLM_CMD=${LLAMA_DIR}/build/bin/llama-mtmd-cli -hf ${MODEL_REF} --offline --image {image} -p {prompt} -t 4 -c 2048 -n 45 --no-mmproj-offload --no-warmup --log-disable|" "${PROJECT_DIR}/.env"
  if [[ "${WITH_OFFLINE_STT}" == "vosk" ]]; then
    sed -i "s|^OFFLINE_STT_PROVIDER=.*|OFFLINE_STT_PROVIDER=vosk|" "${PROJECT_DIR}/.env"
    sed -i "s|^VOSK_MODEL_PATH=.*|VOSK_MODEL_PATH=${PROJECT_DIR}/models/vosk-model-small-en-us-0.15|" "${PROJECT_DIR}/.env"
  elif [[ "${WITH_OFFLINE_STT}" == "faster-whisper" ]]; then
    sed -i "s|^OFFLINE_STT_PROVIDER=.*|OFFLINE_STT_PROVIDER=faster-whisper|" "${PROJECT_DIR}/.env"
  fi
  echo "Created ${PROJECT_DIR}/.env from .env.example."
else
  echo "Keeping existing ${PROJECT_DIR}/.env untouched."
fi

echo "[6/6] Optional systemd autostart service..."
if [[ "${WITH_SERVICE}" == "ask" && -t 0 ]]; then
  read -r -p "Install and enable systemd autostart service (smartcap.service)? [y/N]: " reply
  if [[ "${reply}" =~ ^[Yy]$ ]]; then
    WITH_SERVICE="yes"
  else
    WITH_SERVICE="no"
  fi
fi

if [[ "${WITH_SERVICE}" == "yes" ]]; then
  RUN_USER="$(whoami)"
  RUN_UID="$(id -u)"
  SERVICE_FILE="/etc/systemd/system/smartcap.service"
  sudo tee "${SERVICE_FILE}" >/dev/null <<EOF
[Unit]
Description=SmartCap Hybrid Online/Offline Assistive Vision Service
After=network-online.target sound.target bluetooth.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
WorkingDirectory=${PROJECT_DIR}
Environment=PYTHONUNBUFFERED=1
Environment=XDG_RUNTIME_DIR=/run/user/${RUN_UID}
ExecStart=${VENV_DIR}/bin/python ${PROJECT_DIR}/main.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
  sudo systemctl daemon-reload
  sudo systemctl enable smartcap.service
  echo "Systemd service installed and enabled (start with: sudo systemctl start smartcap)."
fi

echo ""
echo "=== Setup Complete ==="
echo "1. Add your API keys to: ${PROJECT_DIR}/.env"
echo "2. Check config: ${VENV_DIR}/bin/python ${PROJECT_DIR}/main.py --check"
echo "3. Run SmartCap: ${VENV_DIR}/bin/python ${PROJECT_DIR}/main.py"
echo "4. Run unit tests: ${VENV_DIR}/bin/python -m unittest discover -s ${PROJECT_DIR}/tests -v"
