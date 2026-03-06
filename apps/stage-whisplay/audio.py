"""
Audio recording and playback for AIRI Whisplay.
Uses arecord/aplay with the WM8960 sound card on Whisplay HAT.
"""

import os
import subprocess
import threading
import time
import wave
from pathlib import Path
from typing import Optional

from config import WhisplayConfig


class AudioRecorder:
    """Records audio from the Whisplay WM8960 microphone using arecord"""

    def __init__(self, config: WhisplayConfig, temp_dir: str = "/tmp/airi-whisplay"):
        self.config = config
        self.temp_dir = Path(temp_dir)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self._recording_process: Optional[subprocess.Popen] = None
        self._is_recording = False
        self._record_file = self.temp_dir / "recording.wav"

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    def start_recording(self) -> bool:
        """
        Start recording audio from the microphone.
        Returns True if recording started successfully.
        """
        if self._is_recording:
            return False

        try:
            # Remove old recording
            if self._record_file.exists():
                self._record_file.unlink()

            cmd = [
                "arecord",
                "-D", self.config.capture_device,
                "-f", self.config.record_format,
                "-r", str(self.config.sample_rate),
                "-c", str(self.config.channels),
                "-t", "wav",
                str(self._record_file),
            ]

            self._recording_process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self._is_recording = True
            print(f"[Audio] Recording started -> {self._record_file}")
            return True

        except Exception as e:
            print(f"[Audio] Failed to start recording: {e}")
            self._is_recording = False
            return False

    def stop_recording(self) -> Optional[str]:
        """
        Stop recording and return the path to the recorded WAV file.
        Returns None if no recording was in progress or recording failed.
        """
        if not self._is_recording or self._recording_process is None:
            return None

        try:
            self._recording_process.terminate()
            self._recording_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._recording_process.kill()
            self._recording_process.wait()
        except Exception as e:
            print(f"[Audio] Error stopping recording: {e}")

        self._is_recording = False
        self._recording_process = None

        if self._record_file.exists() and self._record_file.stat().st_size > 44:
            print(f"[Audio] Recording saved: {self._record_file} "
                  f"({self._record_file.stat().st_size} bytes)")
            return str(self._record_file)
        else:
            print("[Audio] Recording too short or empty")
            return None


class AudioPlayer:
    """Plays audio through the Whisplay WM8960 speaker"""

    def __init__(self, config: WhisplayConfig, temp_dir: str = "/tmp/airi-whisplay"):
        self.config = config
        self.temp_dir = Path(temp_dir)
        self._playback_process: Optional[subprocess.Popen] = None
        self._is_playing = False

    @property
    def is_playing(self) -> bool:
        return self._is_playing

    def set_volume(self, volume: str = "121"):
        """Set WM8960 speaker volume via amixer"""
        try:
            subprocess.run(
                [
                    "amixer", "-D", f"hw:wm8960soundcard",
                    "sset", "Speaker", volume,
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            print(f"[Audio] Volume set to {volume}")
        except Exception as e:
            print(f"[Audio] Failed to set volume: {e}")

    def play_wav(self, filepath: str, blocking: bool = True) -> bool:
        """
        Play a WAV file through the speaker.

        Args:
            filepath: Path to the WAV file
            blocking: If True, wait for playback to finish

        Returns:
            True if playback started/completed successfully
        """
        if not os.path.exists(filepath):
            print(f"[Audio] File not found: {filepath}")
            return False

        try:
            cmd = [
                "aplay",
                "-D", self.config.playback_device,
                filepath,
            ]

            if blocking:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                return result.returncode == 0
            else:
                self._playback_process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self._is_playing = True
                # Monitor playback in background thread
                threading.Thread(
                    target=self._monitor_playback,
                    daemon=True,
                ).start()
                return True

        except Exception as e:
            print(f"[Audio] Playback error: {e}")
            return False

    def play_raw_pcm(self, pcm_data: bytes, sample_rate: int = 22050) -> bool:
        """
        Play raw PCM audio data (16-bit mono) through the speaker.

        Args:
            pcm_data: Raw 16-bit signed PCM audio bytes
            sample_rate: Sample rate of the PCM data

        Returns:
            True if playback completed successfully
        """
        # Write to temporary WAV file
        wav_path = str(self.temp_dir / "tts_output.wav")
        try:
            with wave.open(wav_path, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)  # 16-bit
                wf.setframerate(sample_rate)
                wf.writeframes(pcm_data)
            return self.play_wav(wav_path, blocking=True)
        except Exception as e:
            print(f"[Audio] PCM playback error: {e}")
            return False

    def stop(self):
        """Stop playback if in progress"""
        if self._playback_process is not None:
            try:
                self._playback_process.terminate()
                self._playback_process.wait(timeout=3)
            except Exception:
                try:
                    self._playback_process.kill()
                except Exception:
                    pass
            self._playback_process = None
        self._is_playing = False

    def _monitor_playback(self):
        """Monitor background playback process"""
        if self._playback_process:
            self._playback_process.wait()
            self._is_playing = False
