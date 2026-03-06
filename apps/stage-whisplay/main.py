#!/usr/bin/env python3
"""
AIRI Whisplay - AI Voice Assistant for PiSugar Whisplay HAT on Raspberry Pi 5.

This is the main entry point for the AIRI stage-whisplay application.
It manages the full voice interaction loop:
  1. Button press → start recording
  2. Button release → stop recording → STT
  3. STT result → LLM chat
  4. LLM response → TTS → play audio

Hardware: PiSugar Whisplay HAT (240x280 LCD, WM8960 audio, button, RGB LED)
"""

import os
import sys
import time
import threading
from pathlib import Path

# NOTICE: When running with sudo, user site-packages aren't on the path.
# Add them explicitly so faster-whisper, piper, etc. are found.
_USER_SITE = "/home/pi/.local/lib/python3.13/site-packages"
if _USER_SITE not in sys.path and os.path.isdir(_USER_SITE):
    sys.path.insert(0, _USER_SITE)

# NOTICE: When running with sudo, HuggingFace cache defaults to /root/.cache
# which doesn't have the models. Point to pi user's cache.
if "HF_HOME" not in os.environ:
    _hf_cache = "/home/pi/.cache/huggingface"
    if os.path.isdir(_hf_cache):
        os.environ["HF_HOME"] = _hf_cache

# NOTICE: Use offline mode so HF hub doesn't try to check for updates
# (which may hang without proxy). Models must be pre-downloaded.
os.environ.setdefault("HF_HUB_OFFLINE", "1")

# Add Whisplay driver to path
# NOTICE: When running with sudo, ~ expands to /root, so we use /home/pi as default
WHISPLAY_DRIVER_PATH = os.getenv(
    "WHISPLAY_DRIVER_PATH",
    "/home/pi/Whisplay/Driver",
)
sys.path.insert(0, WHISPLAY_DRIVER_PATH)

from config import load_config
from display import DisplayManager, AppState
from audio import AudioRecorder, AudioPlayer
from stt import SpeechToText
from tts import TextToSpeech
from llm import LLMChat

# Display mode: "live2d" uses Chromium + Live2D, "simple" uses PIL-based renderer
DISPLAY_MODE = os.getenv("DISPLAY_MODE", "live2d")


class AiriWhisplay:
    """Main application class for AIRI Whisplay"""

    def __init__(self):
        self.config = load_config()
        self.board = None
        self.display = None
        self.recorder = None
        self.player = None
        self.stt = None
        self.tts = None
        self.llm = None
        self._running = False
        self._processing_lock = threading.Lock()
        self._is_processing = False

    def init(self):
        """Initialize all components"""
        print("=" * 50)
        print("  AIRI Whisplay - Starting up...")
        print("=" * 50)

        # Create temp directory
        os.makedirs(self.config.temp_dir, exist_ok=True)

        # Initialize Whisplay hardware
        print("\n[Init] Initializing Whisplay hardware...")
        try:
            from WhisPlay import WhisPlayBoard
            self.board = WhisPlayBoard()
        except ImportError as e:
            print(f"[Init] ERROR: Cannot import WhisPlay driver from {WHISPLAY_DRIVER_PATH}")
            print(f"[Init] Make sure the Whisplay driver is installed: {e}")
            sys.exit(1)

        # Initialize display
        if DISPLAY_MODE == "live2d":
            print("[Init] Using Live2D display mode (Chromium + Web)")
            from display_live2d import Live2DDisplayBridge
            self.display = Live2DDisplayBridge(
                self.board,
                brightness=self.config.whisplay.backlight_brightness,
            )
        else:
            print("[Init] Using simple display mode (PIL)")
            self.display = DisplayManager(
                self.board,
                brightness=self.config.whisplay.backlight_brightness,
            )
        self.display.init()
        self.display.update(AppState.STARTING, chat_text="Initializing...")
        self.display.update_led(AppState.STARTING)

        # Initialize audio
        print("[Init] Initializing audio...")
        self.recorder = AudioRecorder(
            self.config.whisplay,
            temp_dir=self.config.temp_dir,
        )
        self.player = AudioPlayer(
            self.config.whisplay,
            temp_dir=self.config.temp_dir,
        )
        self.player.set_volume("121")

        # Initialize STT
        print("[Init] Loading speech recognition model...")
        self.display.update(chat_text="Loading STT model...")
        self.stt = SpeechToText(self.config.stt)
        try:
            self.stt.init()
        except Exception as e:
            print(f"[Init] STT init error: {e}")
            self.display.update(AppState.ERROR, error_text=f"STT init failed: {e}")
            self.display.update_led(AppState.ERROR)
            time.sleep(3)

        # Initialize TTS
        print("[Init] Loading text-to-speech model...")
        self.display.update(AppState.STARTING, chat_text="Loading TTS model...")
        self.tts = TextToSpeech(
            self.config.tts,
            temp_dir=self.config.temp_dir,
        )
        try:
            self.tts.init()
        except FileNotFoundError as e:
            print(f"[Init] TTS model not found: {e}")
            self.display.update(
                AppState.ERROR,
                error_text="TTS model not found, download piper model",
            )
            self.display.update_led(AppState.ERROR)
            time.sleep(3)
        except Exception as e:
            print(f"[Init] TTS init error: {e}")

        # Initialize LLM
        print("[Init] Connecting to LLM...")
        self.display.update(AppState.STARTING, chat_text="Connecting to LLM...")
        self.llm = LLMChat(self.config.llm)
        self.llm.init()

        # Register button callbacks
        self.board.on_button_press(self._on_button_press)
        self.board.on_button_release(self._on_button_release)

        # Ready!
        self.display.update(AppState.IDLE, chat_text="Hello! Hold the button to talk~")
        self.display.update_led(AppState.IDLE)
        print("\n[Init] AIRI Whisplay ready! Press the button to talk.")
        print("[Init] Press Ctrl+C to exit.\n")

    def _on_button_press(self):
        """Called when the Whisplay button is pressed"""
        if self._is_processing:
            print("[Button] Still processing, ignoring press")
            return

        # Stop any ongoing playback
        self.player.stop()

        # Start recording
        print("[Button] Pressed - starting recording")
        self.display.update(AppState.LISTENING, chat_text="Listening...")
        self.display.update_led(AppState.LISTENING)
        self.recorder.start_recording()

    def _on_button_release(self):
        """Called when the Whisplay button is released"""
        if not self.recorder.is_recording:
            return

        print("[Button] Released - stopping recording")

        # Stop recording
        audio_path = self.recorder.stop_recording()

        if audio_path is None:
            print("[Button] Recording too short")
            self.display.update(AppState.IDLE, chat_text="Too short, hold to speak~")
            self.display.update_led(AppState.IDLE)
            return

        # Process in background thread to not block GPIO callbacks
        threading.Thread(
            target=self._process_voice_input,
            args=(audio_path,),
            daemon=True,
        ).start()

    def _process_voice_input(self, audio_path: str):
        """Process recorded voice: STT → LLM → TTS → Playback"""
        with self._processing_lock:
            self._is_processing = True
            try:
                self._do_process(audio_path)
            except Exception as e:
                print(f"[Process] Unexpected error: {e}")
                self.display.update(
                    AppState.ERROR,
                    error_text=f"Error: {str(e)[:40]}",
                )
                self.display.update_led(AppState.ERROR)
                time.sleep(2)
            finally:
                self._is_processing = False
                self.display.update(AppState.IDLE)
                self.display.update_led(AppState.IDLE)

    def _do_process(self, audio_path: str):
        """Core voice processing pipeline"""
        # Step 1: Speech-to-Text
        self.display.update(AppState.PROCESSING, chat_text="Recognizing speech...")
        self.display.update_led(AppState.PROCESSING)

        user_text = self.stt.transcribe(audio_path)
        if not user_text:
            self.display.update(AppState.IDLE, chat_text="Didn't catch that, try again~")
            self.display.update_led(AppState.IDLE)
            time.sleep(1)
            return

        # Show what the user said
        self.display.update(
            AppState.PROCESSING,
            chat_text=f"You: {user_text}",
        )

        # Step 2: LLM Chat
        print(f"[Process] User said: {user_text}")
        self.display.update(chat_text=f"You: {user_text}\nThinking...")

        response = self.llm.chat(user_text)
        if not response:
            self.display.update(
                AppState.ERROR,
                error_text="AI no response, check LLM connection",
            )
            self.display.update_led(AppState.ERROR)
            time.sleep(2)
            return

        # Show the response
        display_text = f"You: {user_text}\nAIRI: {response}"
        self.display.update(AppState.SPEAKING, chat_text=display_text)
        self.display.update_led(AppState.SPEAKING)
        print(f"[Process] AIRI says: {response}")

        # Step 3: TTS → Playback
        wav_path = self.tts.synthesize(response)
        if wav_path:
            print(f"[Process] Playing audio: {wav_path}")
            # Animate display during playback
            self._animate_speaking(wav_path, display_text)
            print("[Process] Audio playback finished")
        else:
            print("[Process] TTS failed, showing text only")
            time.sleep(2)

    def _animate_speaking(self, wav_path: str, display_text: str):
        """Play audio while animating the speaking face"""
        # Start playback in background
        self.player.play_wav(wav_path, blocking=False)

        # Animate while playing
        while self.player.is_playing:
            self.display.update(AppState.SPEAKING, chat_text=display_text)
            time.sleep(0.15)

        # Brief pause after speaking
        time.sleep(0.3)

    def run(self):
        """Main run loop"""
        self._running = True
        idle_counter = 0
        try:
            while self._running:
                # Only update idle animation every ~2 seconds to save CPU
                if not self._is_processing and not self.recorder.is_recording:
                    idle_counter += 1
                    if idle_counter >= 10:  # 10 * 0.2s = 2s
                        self.display.update()
                        idle_counter = 0
                else:
                    idle_counter = 0
                time.sleep(0.2)
        except KeyboardInterrupt:
            print("\n[Main] Shutting down...")
        finally:
            self.shutdown()

    def shutdown(self):
        """Clean shutdown"""
        self._running = False
        print("[Shutdown] Stopping audio...")
        if self.recorder and self.recorder.is_recording:
            self.recorder.stop_recording()
        if self.player:
            self.player.stop()

        print("[Shutdown] Closing LLM connection...")
        if self.llm:
            self.llm.close()

        print("[Shutdown] Cleaning up display...")
        if self.display:
            self.display.update(AppState.IDLE, chat_text="Goodbye!")
            time.sleep(0.5)
            self.display.cleanup()

        print("[Shutdown] Cleaning up hardware...")
        if self.board:
            self.board.cleanup()

        print("[Shutdown] Done. Goodbye!")


def main():
    app = AiriWhisplay()
    app.init()
    app.run()


if __name__ == "__main__":
    main()
