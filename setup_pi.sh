#!/usr/bin/env bash
set -euo pipefail

# SmartCap Raspberry Pi Setup Script (Online Mode)
# Tested target: Raspberry Pi 4 (64-bit OS: Bookworm / Trixie)
# Installs OS dependencies, Python venv + GPIO bindings, and optional systemd autostart service.

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"

WITH_SERVICE="ask"

for arg in "$@"; do
  case "$arg" in
    --with-service) WITH_SERVICE="yes" ;;
    --no-service) WITH_SERVICE="no" ;;
    --help|-h)
      cat <<'EOF'
Usage: ./setup_pi.sh [options]
  --with-service   Install and enable systemd autostart service without prompting
  --no-service     Skip systemd service setup without prompting
EOF
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 1
      ;;
  esac
done

echo "=== SmartCap Raspberry Pi Setup (Online Mode) ==="
echo "Project directory: ${PROJECT_DIR}"
echo "Architecture: $(uname -m)"

echo "[1/4] Installing OS dependencies..."
sudo apt-get update
sudo apt-get install -y \
  git espeak-ng espeak \
  mpg123 ffmpeg alsa-utils pulseaudio-utils \
  libportaudio2 libjpeg-dev \
  python3-venv python3-pip python3-dev \
  swig liblgpio-dev

echo "[2/4] Setting up Python virtual environment..."
python3 -m venv "${VENV_DIR}"
"${VENV_DIR}/bin/pip" install --upgrade pip wheel
"${VENV_DIR}/bin/pip" install -r "${PROJECT_DIR}/requirements.txt"

# On Raspberry Pi OS Bookworm/Trixie (kernel 6.6+), rpi-lgpio provides reliable
# RPi.GPIO-compatible edge detection without sysfs RuntimeError.
if ! "${VENV_DIR}/bin/python" -c "import RPi.GPIO" >/dev/null 2>&1; then
  "${VENV_DIR}/bin/pip" install rpi-lgpio || "${VENV_DIR}/bin/pip" install RPi.GPIO || true
else
  "${VENV_DIR}/bin/pip" install --upgrade rpi-lgpio >/dev/null 2>&1 || true
fi

echo "[3/4] Configuring .env..."
if [[ ! -f "${PROJECT_DIR}/.env" ]]; then
  cp "${PROJECT_DIR}/.env.example" "${PROJECT_DIR}/.env"
  echo "Created ${PROJECT_DIR}/.env from .env.example."
else
  echo "Keeping existing ${PROJECT_DIR}/.env untouched."
fi

echo "[4/4] Optional systemd autostart service..."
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
Description=SmartCap Assistive Vision Service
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
echo "1. Add your AICREDITS_API_KEY to: ${PROJECT_DIR}/.env"
echo "2. Check config: ${VENV_DIR}/bin/python ${PROJECT_DIR}/main.py --check"
echo "3. Run SmartCap: ${VENV_DIR}/bin/python ${PROJECT_DIR}/main.py"
echo "4. Run unit tests: ${VENV_DIR}/bin/python -m unittest discover -s ${PROJECT_DIR}/tests -v"
