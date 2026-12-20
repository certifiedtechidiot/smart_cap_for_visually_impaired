"""Lightweight HTTP audio & live status relay for phone/laptop speaker playback."""

from __future__ import annotations

import json
import mimetypes
import threading
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Deque, Dict, Optional
from urllib.parse import parse_qs, urlparse

from smartcap.logger import log

_INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>SmartCap Audio & Live Monitor</title>
  <style>
    :root { color-scheme: dark; }
    body {
      margin: 0; font-family: system-ui, -apple-system, sans-serif;
      background: #0f172a; color: #f8fafc; padding: 20px;
      display: flex; flex-direction: column; align-items: center; gap: 16px;
    }
    .card {
      width: 100%; max-width: 560px; background: #1e293b; border-radius: 14px;
      padding: 18px; box-sizing: border-box; border: 1px solid #334155;
    }
    h1 { margin: 0 0 8px 0; font-size: 1.35rem; }
    .meta { color: #94a3b8; font-size: 0.92rem; margin-bottom: 12px; }
    button {
      width: 100%; padding: 14px; font-size: 1.05rem; font-weight: 600;
      border-radius: 10px; border: 0; cursor: pointer;
      background: #22c55e; color: #052e16;
    }
    button.enabled { background: #38bdf8; color: #082f49; }
    .badge {
      display: inline-block; padding: 4px 10px; border-radius: 999px;
      background: #334155; color: #e2e8f0; font-size: 0.85rem; margin-right: 8px;
    }
    #speechBox {
      margin-top: 12px; padding: 14px; border-radius: 10px;
      background: #0f172a; font-size: 1.1rem; line-height: 1.45; min-height: 52px;
    }
    #previewImg {
      width: 100%; border-radius: 10px; margin-top: 12px; display: none;
      border: 1px solid #334155;
    }
  </style>
</head>
<body>
  <div class="card">
    <h1>SmartCap Wireless Speaker</h1>
    <div class="meta">Keep this tab open on your phone or laptop to hear SmartCap live.</div>
    <button id="enableBtn">Tap to Enable Audio Output</button>
  </div>

  <div class="card">
    <div>
      <span class="badge" id="stateBadge">State: --</span>
      <span class="badge" id="modeBadge">Mode: --</span>
    </div>
    <div id="speechBox">Waiting for SmartCap speech...</div>
    <img id="previewImg" alt="Latest SmartCap capture" />
  </div>

  <script>
    let audioEnabled = false;
    let lastSeq = 0;
    let lastImgTs = 0;
    let playing = false;
    const queue = [];
    const btn = document.getElementById("enableBtn");
    const stateBadge = document.getElementById("stateBadge");
    const modeBadge = document.getElementById("modeBadge");
    const speechBox = document.getElementById("speechBox");
    const previewImg = document.getElementById("previewImg");

    btn.addEventListener("click", () => {
      audioEnabled = true;
      btn.textContent = "Audio Output Enabled (Playing Live)";
      btn.classList.add("enabled");
      try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        if (ctx.state === "suspended") ctx.resume();
      } catch (_) {}
      playNext();
    });

    function speakFallback(text) {
      return new Promise((resolve) => {
        if (!("speechSynthesis" in window)) { resolve(); return; }
        const u = new SpeechSynthesisUtterance(text);
        u.onend = resolve;
        u.onerror = resolve;
        window.speechSynthesis.speak(u);
      });
    }

    async function playNext() {
      if (!audioEnabled || playing || queue.length === 0) return;
      playing = true;
      const item = queue.shift();
      speechBox.textContent = item.text;
      try {
        if (item.has_audio) {
          await new Promise((resolve) => {
            const audio = new Audio("/audio/" + item.seq);
            audio.onended = resolve;
            audio.onerror = async () => { await speakFallback(item.text); resolve(); };
            audio.play().catch(async () => { await speakFallback(item.text); resolve(); });
          });
        } else {
          await speakFallback(item.text);
        }
      } finally {
        playing = false;
        playNext();
      }
    }

    async function poll() {
      try {
        const res = await fetch("/status?since=" + lastSeq, { cache: "no-store" });
        if (res.ok) {
          const data = await res.json();
          stateBadge.textContent = "State: " + (data.state || "--");
          modeBadge.textContent = "Mode: " + (data.mode || "--");
          if (data.image_ts && data.image_ts !== lastImgTs) {
            lastImgTs = data.image_ts;
            previewImg.src = "/latest.jpg?t=" + lastImgTs;
            previewImg.style.display = "block";
          }
          if (Array.isArray(data.events)) {
            for (const ev of data.events) {
              if (ev.seq > lastSeq) lastSeq = ev.seq;
              speechBox.textContent = ev.text;
              if (audioEnabled) queue.push(ev);
            }
            playNext();
          }
        }
      } catch (_) {}
      setTimeout(poll, 250);
    }
    poll();
  </script>
</body>
</html>
"""


class WebAudioServer:
    """Thread-safe HTTP relay serving live TTS clips, state updates, and latest camera frame."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8080) -> None:
        self.host = host
        self.port = int(port)
        self._lock = threading.Lock()
        self._seq = 0
        self._events: Deque[Dict[str, Any]] = deque(maxlen=40)
        self._audio_files: Dict[int, Path] = {}
        self._state = "STANDBY"
        self._mode = "Scene Describer"
        self._latest_image: Optional[Path] = None
        self._image_ts = 0
        self._httpd: Optional[ThreadingHTTPServer] = None

    def set_status(self, state: str, mode: str) -> None:
        with self._lock:
            self._state = state
            self._mode = mode

    def set_latest_image(self, image_path: Path) -> None:
        with self._lock:
            self._latest_image = Path(image_path)
            self._image_ts += 1

    def publish_speech(self, text: str, audio_path: Optional[Path] = None) -> int:
        with self._lock:
            self._seq += 1
            seq = self._seq
            has_audio = bool(audio_path and Path(audio_path).exists())
            if has_audio and audio_path is not None:
                self._audio_files[seq] = Path(audio_path)
                # Keep memory bounded to last 40 audio pointers
                stale = [k for k in self._audio_files if k <= seq - 40]
                for k in stale:
                    self._audio_files.pop(k, None)
            self._events.append({"seq": seq, "text": text, "has_audio": has_audio})
            return seq

    def snapshot_since(self, since_seq: int) -> Dict[str, Any]:
        with self._lock:
            events = [ev for ev in self._events if ev["seq"] > since_seq]
            return {
                "state": self._state,
                "mode": self._mode,
                "image_ts": self._image_ts,
                "latest_seq": self._seq,
                "events": events,
            }

    def get_audio_path(self, seq: int) -> Optional[Path]:
        with self._lock:
            path = self._audio_files.get(seq)
        if path and path.exists():
            return path
        return None

    def get_latest_image(self) -> Optional[Path]:
        with self._lock:
            path = self._latest_image
        if path and path.exists():
            return path
        return None

    def _make_handler(self):
        server_ref = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_bytes(self, status: int, content_type: str, payload: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(payload)

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path == "/":
                    self._send_bytes(
                        HTTPStatus.OK, "text/html; charset=utf-8", _INDEX_HTML.encode("utf-8")
                    )
                    return

                if parsed.path == "/status":
                    qs = parse_qs(parsed.query)
                    try:
                        since = int((qs.get("since") or ["0"])[0])
                    except ValueError:
                        since = 0
                    body = json.dumps(server_ref.snapshot_since(since)).encode("utf-8")
                    self._send_bytes(HTTPStatus.OK, "application/json", body)
                    return

                if parsed.path == "/latest.jpg":
                    img = server_ref.get_latest_image()
                    if img is None:
                        self.send_error(HTTPStatus.NOT_FOUND, "No image captured yet")
                        return
                    self._send_bytes(HTTPStatus.OK, "image/jpeg", img.read_bytes())
                    return

                if parsed.path.startswith("/audio/"):
                    try:
                        seq = int(parsed.path.rsplit("/", 1)[-1])
                    except ValueError:
                        self.send_error(HTTPStatus.BAD_REQUEST, "Invalid audio id")
                        return
                    audio_path = server_ref.get_audio_path(seq)
                    if audio_path is None:
                        self.send_error(HTTPStatus.NOT_FOUND, "Audio clip not found")
                        return
                    mime, _ = mimetypes.guess_type(str(audio_path))
                    ctype = mime or ("audio/mpeg" if audio_path.suffix.lower() == ".mp3" else "audio/wav")
                    self._send_bytes(HTTPStatus.OK, ctype, audio_path.read_bytes())
                    return

                self.send_error(HTTPStatus.NOT_FOUND, "Not found")

        return _Handler

    def start(self) -> bool:
        try:
            ThreadingHTTPServer.allow_reuse_address = True
            self._httpd = ThreadingHTTPServer((self.host, self.port), self._make_handler())
            self.port = int(self._httpd.server_address[1])
            threading.Thread(target=self._httpd.serve_forever, daemon=True).start()
            log(f"Web audio relay active at http://<pi-ip>:{self.port} (or http://smartcap.local:{self.port})")
            return True
        except Exception as error:
            log(f"Web audio relay failed to bind {self.host}:{self.port}: {error}")
            self._httpd = None
            return False

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
