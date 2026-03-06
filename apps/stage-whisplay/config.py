"""
Configuration for AIRI Whisplay stage app.
Loads settings from .env file and environment variables.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

# Load .env file if python-dotenv is available
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass


@dataclass
class WhisplayConfig:
    """Hardware display configuration"""
    lcd_width: int = 240
    lcd_height: int = 280
    backlight_brightness: int = 60
    # ALSA device names for wm8960 sound card
    playback_device: str = "plughw:wm8960soundcard"
    capture_device: str = "plughw:wm8960soundcard"
    # Audio recording settings
    sample_rate: int = 16000
    channels: int = 1
    record_format: str = "S16_LE"


@dataclass
class STTConfig:
    """Speech-to-text configuration (faster-whisper)"""
    model_size: str = "tiny"
    language: str = "zh"
    device: str = "cpu"
    compute_type: str = "int8"
    beam_size: int = 5


@dataclass
class LLMConfig:
    """LLM configuration (OpenAI-compatible API)"""
    base_url: str = "http://localhost:11434/v1"
    api_key: str = "ollama"
    model: str = "qwen3:1.7b"
    max_tokens: int = 512
    temperature: float = 0.7
    system_prompt: str = (
        "You are AIRI, a cute and helpful AI assistant. "
        "You run on a Raspberry Pi 5 with a PiSugar Whisplay HAT for voice interaction. "
        "Answer questions in a concise and friendly way, keep responses short (max 3 sentences) as they will be spoken aloud via TTS."
    )


@dataclass
class TTSConfig:
    """Text-to-speech configuration (piper)"""
    model_path: str = ""
    speaker_id: int = 0
    length_scale: float = 1.0
    noise_scale: float = 0.667
    noise_w: float = 0.8
    sentence_silence: float = 0.2
    output_sample_rate: int = 22050


@dataclass
class AppConfig:
    """Main application configuration"""
    whisplay: WhisplayConfig = field(default_factory=WhisplayConfig)
    stt: STTConfig = field(default_factory=STTConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    # Path for temporary audio files
    temp_dir: str = "/tmp/airi-whisplay"
    # Maximum conversation history length
    max_history: int = 10
    # Debug mode
    debug: bool = False


def load_config() -> AppConfig:
    """Load configuration from environment variables"""
    config = AppConfig()

    # Whisplay hardware
    config.whisplay.backlight_brightness = int(
        os.getenv("WHISPLAY_BACKLIGHT", "60")
    )
    config.whisplay.playback_device = os.getenv(
        "WHISPLAY_PLAYBACK_DEVICE", config.whisplay.playback_device
    )
    config.whisplay.capture_device = os.getenv(
        "WHISPLAY_CAPTURE_DEVICE", config.whisplay.capture_device
    )

    # STT
    config.stt.model_size = os.getenv("STT_MODEL_SIZE", config.stt.model_size)
    config.stt.language = os.getenv("STT_LANGUAGE", config.stt.language)
    config.stt.device = os.getenv("STT_DEVICE", config.stt.device)
    config.stt.compute_type = os.getenv("STT_COMPUTE_TYPE", config.stt.compute_type)

    # LLM
    config.llm.base_url = os.getenv("LLM_BASE_URL", config.llm.base_url)
    config.llm.api_key = os.getenv("LLM_API_KEY", config.llm.api_key)
    config.llm.model = os.getenv("LLM_MODEL", config.llm.model)
    config.llm.max_tokens = int(os.getenv("LLM_MAX_TOKENS", str(config.llm.max_tokens)))
    config.llm.temperature = float(os.getenv("LLM_TEMPERATURE", str(config.llm.temperature)))
    system_prompt = os.getenv("LLM_SYSTEM_PROMPT")
    if system_prompt:
        config.llm.system_prompt = system_prompt

    # TTS
    config.tts.model_path = os.getenv(
        "TTS_MODEL_PATH",
        str(Path(__file__).parent / "models" / "zh_CN-huayan-medium.onnx"),
    )
    config.tts.length_scale = float(
        os.getenv("TTS_LENGTH_SCALE", str(config.tts.length_scale))
    )

    # App
    config.temp_dir = os.getenv("AIRI_TEMP_DIR", config.temp_dir)
    config.max_history = int(os.getenv("AIRI_MAX_HISTORY", str(config.max_history)))
    config.debug = os.getenv("AIRI_DEBUG", "").lower() in ("1", "true", "yes")

    return config
