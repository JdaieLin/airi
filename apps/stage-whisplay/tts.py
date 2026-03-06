"""
Text-to-Speech module for AIRI Whisplay.
Uses piper-tts for local on-device speech synthesis.
"""

import io
import wave
from pathlib import Path
from typing import Optional

from config import TTSConfig


class TextToSpeech:
    """Piper-based text-to-speech synthesis"""

    def __init__(self, config: TTSConfig, temp_dir: str = "/tmp/airi-whisplay"):
        self.config = config
        self.temp_dir = Path(temp_dir)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self._voice = None

    def init(self):
        """Load the piper voice model"""
        from piper import PiperVoice

        model_path = self.config.model_path
        if not Path(model_path).exists():
            print(f"[TTS] Model file not found: {model_path}")
            print("[TTS] Please download a piper model first.")
            print("[TTS] Example: download zh_CN-huayan-medium from HuggingFace")
            raise FileNotFoundError(f"TTS model not found: {model_path}")

        print(f"[TTS] Loading piper model: {model_path}")
        self._voice = PiperVoice.load(model_path)
        print("[TTS] Model loaded successfully")

    def synthesize(self, text: str) -> Optional[str]:
        """
        Synthesize text to speech and save as WAV file.

        Args:
            text: Text to synthesize

        Returns:
            Path to generated WAV file, or None if synthesis failed
        """
        if self._voice is None:
            print("[TTS] Voice not initialized! Call init() first.")
            return None

        if not text or not text.strip():
            return None

        try:
            from piper.config import SynthesisConfig

            output_path = str(self.temp_dir / "tts_output.wav")

            # Remove stale file to avoid permission errors when ownership
            # differs between sudo runs (e.g. root vs pi user).
            Path(output_path).unlink(missing_ok=True)

            # NOTICE: piper 1.3+ API returns an iterable of AudioChunk objects.
            # SynthesisConfig uses noise_w_scale (not noise_w).
            syn_config = SynthesisConfig(
                length_scale=self.config.length_scale,
                noise_scale=self.config.noise_scale,
                noise_w_scale=self.config.noise_w,
            )

            # Collect all audio chunks
            audio_chunks = list(self._voice.synthesize(text, syn_config))
            if not audio_chunks:
                print("[TTS] No audio chunks generated")
                return None

            # Write concatenated PCM to WAV file
            first = audio_chunks[0]
            with wave.open(output_path, "wb") as wav_file:
                wav_file.setnchannels(first.sample_channels)
                wav_file.setsampwidth(first.sample_width)
                wav_file.setframerate(first.sample_rate)
                for chunk in audio_chunks:
                    wav_file.writeframes(chunk.audio_int16_bytes)

            print(f"[TTS] Synthesized: '{text[:50]}...' -> {output_path}")
            return output_path

        except Exception as e:
            print(f"[TTS] Synthesis error: {e}")
            return None

    def get_sample_rate(self) -> int:
        """Get the output sample rate of the current voice model"""
        if self._voice and hasattr(self._voice, "config"):
            return self._voice.config.sample_rate
        return self.config.output_sample_rate
