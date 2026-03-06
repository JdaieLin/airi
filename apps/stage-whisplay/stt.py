"""
Speech-to-Text module for AIRI Whisplay.
Uses faster-whisper for local on-device transcription.
"""

from typing import Optional

from config import STTConfig


class SpeechToText:
    """Faster-whisper based speech recognition"""

    def __init__(self, config: STTConfig):
        self.config = config
        self._model = None

    def init(self):
        """Load the whisper model (can take a few seconds on first run)"""
        from faster_whisper import WhisperModel

        print(f"[STT] Loading faster-whisper model '{self.config.model_size}' "
              f"(device={self.config.device}, compute={self.config.compute_type})...")

        self._model = WhisperModel(
            self.config.model_size,
            device=self.config.device,
            compute_type=self.config.compute_type,
        )
        print("[STT] Model loaded successfully")

    def transcribe(self, audio_path: str) -> Optional[str]:
        """
        Transcribe an audio file to text.

        Args:
            audio_path: Path to WAV audio file

        Returns:
            Transcribed text, or None if transcription failed/empty
        """
        if self._model is None:
            print("[STT] Model not initialized! Call init() first.")
            return None

        try:
            segments, info = self._model.transcribe(
                audio_path,
                language=self.config.language,
                beam_size=self.config.beam_size,
                vad_filter=True,
                vad_parameters=dict(
                    min_silence_duration_ms=500,
                    speech_pad_ms=200,
                ),
            )

            text_parts = []
            for segment in segments:
                text_parts.append(segment.text.strip())

            full_text = " ".join(text_parts).strip()

            if full_text:
                print(f"[STT] Transcribed ({info.language}, "
                      f"prob={info.language_probability:.2f}): {full_text}")
                return full_text
            else:
                print("[STT] No speech detected in audio")
                return None

        except Exception as e:
            print(f"[STT] Transcription error: {e}")
            return None
