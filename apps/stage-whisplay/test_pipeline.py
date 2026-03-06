#!/usr/bin/env python3
"""
Test script to verify the full AIRI Whisplay pipeline without physical button.
Records 3 seconds of audio, then runs STT → LLM → TTS → Playback.
"""

import os
import sys
import time
import subprocess

# User site-packages and HF cache for sudo
sys.path.insert(0, "/home/pi/.local/lib/python3.13/site-packages")
os.environ.setdefault("HF_HOME", "/home/pi/.cache/huggingface")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
sys.path.insert(0, "/home/pi/Whisplay/Driver")

from config import load_config
from display import DisplayManager, AppState
from audio import AudioRecorder, AudioPlayer
from stt import SpeechToText
from tts import TextToSpeech
from llm import LLMChat

def main():
    config = load_config()
    os.makedirs(config.temp_dir, exist_ok=True)

    print("=== AIRI Whisplay Pipeline Test ===\n")

    # Initialize hardware
    print("[1/7] Initializing Whisplay hardware...")
    from WhisPlay import WhisPlayBoard
    board = WhisPlayBoard()
    display = DisplayManager(board, brightness=60)
    display.init()
    display.update(AppState.STARTING, chat_text="Testing...")
    display.update_led(AppState.STARTING)

    # Initialize audio
    print("[2/7] Initializing audio...")
    recorder = AudioRecorder(config.whisplay, temp_dir=config.temp_dir)
    player = AudioPlayer(config.whisplay, temp_dir=config.temp_dir)
    player.set_volume("121")

    # Initialize STT
    print("[3/7] Loading STT model...")
    stt = SpeechToText(config.stt)
    stt.init()

    # Initialize TTS
    print("[4/7] Loading TTS model...")
    tts = TextToSpeech(config.tts, temp_dir=config.temp_dir)
    tts.init()

    # Initialize LLM
    print("[5/7] Connecting to LLM...")
    llm = LLMChat(config.llm)
    llm.init()

    # Test: Record 3 seconds
    print("\n[6/7] Recording 3 seconds of audio... Speak now!")
    display.update(AppState.LISTENING, chat_text="Speak now...")
    display.update_led(AppState.LISTENING)
    recorder.start_recording()
    time.sleep(3)
    audio_path = recorder.stop_recording()

    if not audio_path:
        print("ERROR: Recording failed!")
        board.cleanup()
        return

    # Test: STT
    print("\n[7/7] Processing pipeline...")
    display.update(AppState.PROCESSING, chat_text="Recognizing...")
    display.update_led(AppState.PROCESSING)
    user_text = stt.transcribe(audio_path)

    if not user_text:
        # Fallback: use a test message
        print("No speech detected, using test message")
        user_text = "Hello, who are you?"

    print(f"\n  User: {user_text}")
    display.update(AppState.PROCESSING, chat_text=f"You: {user_text}")

    # Test: LLM
    response = llm.chat(user_text)
    if not response:
        print("ERROR: LLM failed!")
        response = "Sorry, I can't answer right now."

    print(f"  AIRI: {response}")
    display.update(AppState.SPEAKING, chat_text=f"AIRI: {response}")
    display.update_led(AppState.SPEAKING)

    # Test: TTS + Playback
    wav_path = tts.synthesize(response)
    if wav_path:
        print(f"\n  Playing audio: {wav_path}")
        player.play_wav(wav_path, blocking=True)
    else:
        print("  TTS failed, no audio to play")

    # Done
    display.update(AppState.IDLE, chat_text="Test complete!")
    display.update_led(AppState.IDLE)
    time.sleep(2)

    print("\n=== Pipeline Test Complete ===")
    llm.close()
    display.cleanup()
    board.cleanup()


if __name__ == "__main__":
    main()
