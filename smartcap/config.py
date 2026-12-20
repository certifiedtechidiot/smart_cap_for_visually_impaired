"""Environment-driven configuration for SmartCap (online mode)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Tuple

from dotenv import load_dotenv


def env_bool(name: str, default: bool = False) -> bool:
    """Parse a boolean environment variable safely."""
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def env_int(name: str, default: int) -> int:
    """Parse an integer environment variable safely."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def env_float(name: str, default: float) -> float:
    """Parse a float environment variable safely."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def env_int_tuple(name: str) -> Optional[Tuple[int, ...]]:
    """Parse a comma-separated tuple of integers when provided."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return None
    items = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            items.append(int(part))
        except ValueError:
            continue
    return tuple(dict.fromkeys(items)) if items else None


def env_tuple(name: str, default: Tuple[str, ...]) -> Tuple[str, ...]:
    """Parse a comma-separated tuple of lowercase keywords."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    items = tuple(part.strip().lower() for part in raw.split(",") if part.strip())
    return items or default


@dataclass
class Settings:
    """Runtime settings for SmartCap loaded from environment variables."""

    project_dir: Path
    device_name: str = "SmartCap"

    # GPIO / button
    button_pin: int = 27
    button_pins: Optional[Tuple[int, ...]] = None
    button_active_low: bool = True
    gpio_mode: str = "auto"  # auto | rpi | mock
    wait_for_wake_button: bool = False
    long_hold_seconds: float = 2.0
    vq_record_hold_seconds: float = 0.8
    debounce_ms: int = 180

    # API keys
    aicredits_api_key: str = ""
    elevenlabs_api_key: str = ""
    openrouter_api_key: str = ""
    groq_api_key: str = ""
    gemini_api_key: str = ""

    # Online models
    vision_provider: str = "auto"  # auto | aicredits | gemini | openrouter
    aicredits_base_url: str = "https://api.aicredits.in/v1"
    aicredits_model: str = "google/gemini-flash-lite-latest"
    aicredits_backup_model: str = "openai/gpt-4o-mini"
    gemini_model: str = "gemini-2.5-flash-lite"
    openrouter_model: str = "qwen/qwen3-vl-30b-a3b-thinking"
    openrouter_backup_model: str = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"
    stt_provider: str = "auto"  # auto | elevenlabs | groq
    elevenlabs_stt_model: str = "scribe_v2"
    elevenlabs_stt_language: str = "eng"
    stt_model: str = "whisper-large-v3-turbo"

    # TTS & audio
    tts_provider: str = "auto"  # auto | groq | gtts | espeak
    groq_tts_model: str = "canopylabs/orpheus-v1-english"
    groq_tts_voice: str = "tara"
    tts_cache_dir: Path = Path("tts_cache")
    precache_static_prompts: bool = False
    espeak_speed: int = 155
    espeak_voice: str = "en"
    web_audio_enabled: bool = True
    web_audio_host: str = "0.0.0.0"
    web_audio_port: int = 8080
    sample_rate: int = 16000
    channels: int = 1
    microphone_enabled: str = "auto"  # auto | true | false
    hide_vq_without_mic: bool = True

    # Camera / image
    camera_index: int = 0
    camera_backend: str = "auto"  # auto | v4l2 | default | mock
    mock_image_path: str = ""
    camera_width: int = 960
    camera_height: int = 540
    camera_warmup_frames: int = 5
    camera_warmup_delay: float = 0.03
    image_max_width: int = 768
    jpeg_quality: int = 70

    # Output paths
    output_dir: Path = Path("evision_output")
    max_saved_files: int = 200
    click_sound_path: Path = Path("sound.mp3")

    # Live scenario timing & hazards
    live_gap_seconds: float = 6.0
    hazard_keywords: Tuple[str, ...] = field(
        default_factory=lambda: ("road", "vehicle", "traffic", "car", "bus", "bike")
    )

    # Connectivity & timeouts
    connectivity_check_url: str = "https://www.google.com/generate_204"
    connectivity_check_timeout: float = 1.5
    online_connect_timeout: float = 3.0
    online_http_timeout: float = 10.0
    tts_http_timeout: float = 6.0
    stt_http_timeout: float = 8.0

    @property
    def http_timeout(self) -> Tuple[float, float]:
        """Connect/read timeout tuple for online vision requests."""
        return (self.online_connect_timeout, self.online_http_timeout)

    def resolved_button_pins(self) -> Tuple[int, ...]:
        """Return all configured BCM button pins in priority order."""
        if self.button_pins:
            return tuple(dict.fromkeys(self.button_pins))
        return (self.button_pin,)

    def resolve_path(self, path: Path) -> Path:
        """Resolve relative paths against project_dir."""
        if path.is_absolute():
            return path
        return self.project_dir / path

    def ensure_dirs(self) -> None:
        """Create runtime output and TTS cache directories if missing."""
        self.resolve_path(self.tts_cache_dir).mkdir(parents=True, exist_ok=True)
        self.resolve_path(self.output_dir).mkdir(parents=True, exist_ok=True)


def load_settings(project_dir: Path | None = None, load_env_files: bool = True) -> Settings:
    """Load SmartCap settings from .env files and environment variables."""
    root = (project_dir or Path(__file__).resolve().parent.parent).resolve()

    if load_env_files:
        load_dotenv(root / ".env")
        load_dotenv()

    tts_cache_raw = Path(os.getenv("TTS_CACHE_DIR", "tts_cache"))
    output_raw = Path(os.getenv("OUTPUT_DIR", "evision_output"))
    click_raw = Path(os.getenv("CLICK_SOUND_PATH", "sound.mp3"))

    return Settings(
        project_dir=root,
        device_name=os.getenv("DEVICE_NAME", "SmartCap").strip() or "SmartCap",
        button_pin=env_int("BUTTON_PIN", 27),
        button_pins=env_int_tuple("BUTTON_PINS"),
        button_active_low=env_bool("BUTTON_ACTIVE_LOW", True),
        gpio_mode=os.getenv("GPIO_MODE", "auto").strip().lower() or "auto",
        wait_for_wake_button=env_bool("WAIT_FOR_WAKE_BUTTON", False),
        long_hold_seconds=env_float("LONG_HOLD_SECONDS", 2.0),
        vq_record_hold_seconds=env_float("VQ_RECORD_HOLD_SECONDS", 0.8),
        debounce_ms=env_int("DEBOUNCE_MS", 180),
        aicredits_api_key=os.getenv("AICREDITS_API_KEY", "").strip(),
        elevenlabs_api_key=os.getenv("ELEVENLABS_API_KEY", "").strip(),
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        vision_provider=os.getenv("VISION_PROVIDER", "auto").strip().lower() or "auto",
        aicredits_base_url=os.getenv("AICREDITS_BASE_URL", "https://api.aicredits.in/v1").strip().rstrip("/")
        or "https://api.aicredits.in/v1",
        aicredits_model=os.getenv("AICREDITS_MODEL", "google/gemini-flash-lite-latest").strip()
        or "google/gemini-flash-lite-latest",
        aicredits_backup_model=os.getenv("AICREDITS_BACKUP_MODEL", "openai/gpt-4o-mini").strip()
        or "openai/gpt-4o-mini",
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite").strip(),
        openrouter_model=os.getenv("OPENROUTER_MODEL", "qwen/qwen3-vl-30b-a3b-thinking").strip(),
        openrouter_backup_model=os.getenv(
            "OPENROUTER_BACKUP_MODEL",
            "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
        ).strip(),
        stt_provider=os.getenv("STT_PROVIDER", "auto").strip().lower() or "auto",
        elevenlabs_stt_model=os.getenv("ELEVENLABS_STT_MODEL", "scribe_v2").strip() or "scribe_v2",
        elevenlabs_stt_language=os.getenv("ELEVENLABS_STT_LANGUAGE", "eng").strip() or "eng",
        stt_model=os.getenv("STT_MODEL", "whisper-large-v3-turbo").strip(),
        tts_provider=os.getenv("TTS_PROVIDER", "auto").strip().lower() or "auto",
        groq_tts_model=os.getenv("GROQ_TTS_MODEL", "canopylabs/orpheus-v1-english").strip(),
        groq_tts_voice=os.getenv("GROQ_TTS_VOICE", "tara").strip(),
        tts_cache_dir=tts_cache_raw if tts_cache_raw.is_absolute() else root / tts_cache_raw,
        precache_static_prompts=env_bool("PRECACHE_STATIC_PROMPTS", False),
        espeak_speed=env_int("ESPEAK_SPEED", 155),
        espeak_voice=os.getenv("ESPEAK_VOICE", "en").strip() or "en",
        web_audio_enabled=env_bool("WEB_AUDIO_ENABLED", True),
        web_audio_host=os.getenv("WEB_AUDIO_HOST", "0.0.0.0").strip() or "0.0.0.0",
        web_audio_port=env_int("WEB_AUDIO_PORT", 8080),
        sample_rate=env_int("SAMPLE_RATE", 16000),
        channels=env_int("CHANNELS", 1),
        microphone_enabled=os.getenv("MICROPHONE_ENABLED", "auto").strip().lower() or "auto",
        hide_vq_without_mic=env_bool("HIDE_VQ_WITHOUT_MIC", True),
        camera_index=env_int("CAMERA_INDEX", 0),
        camera_backend=os.getenv("CAMERA_BACKEND", "auto").strip().lower() or "auto",
        mock_image_path=os.getenv("MOCK_IMAGE_PATH", "").strip(),
        camera_width=env_int("CAMERA_WIDTH", 960),
        camera_height=env_int("CAMERA_HEIGHT", 540),
        camera_warmup_frames=env_int("CAMERA_WARMUP_FRAMES", 5),
        camera_warmup_delay=env_float("CAMERA_WARMUP_DELAY", 0.03),
        image_max_width=env_int("IMAGE_MAX_WIDTH", 768),
        jpeg_quality=env_int("JPEG_QUALITY", 70),
        output_dir=output_raw if output_raw.is_absolute() else root / output_raw,
        max_saved_files=env_int("MAX_SAVED_FILES", 200),
        click_sound_path=click_raw if click_raw.is_absolute() else root / click_raw,
        live_gap_seconds=env_float("LIVE_GAP_SECONDS", 6.0),
        hazard_keywords=env_tuple(
            "HAZARD_KEYWORDS", ("road", "vehicle", "traffic", "car", "bus", "bike")
        ),
        connectivity_check_url=os.getenv(
            "CONNECTIVITY_CHECK_URL", "https://www.google.com/generate_204"
        ).strip(),
        connectivity_check_timeout=env_float("CONNECTIVITY_CHECK_TIMEOUT", 1.5),
        online_connect_timeout=env_float("ONLINE_CONNECT_TIMEOUT", 3.0),
        online_http_timeout=env_float("ONLINE_HTTP_TIMEOUT", 10.0),
        tts_http_timeout=env_float("TTS_HTTP_TIMEOUT", 6.0),
        stt_http_timeout=env_float("STT_HTTP_TIMEOUT", 8.0),
    )
