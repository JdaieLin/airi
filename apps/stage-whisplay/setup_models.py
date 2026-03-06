#!/usr/bin/env python3
"""Download required models for AIRI Whisplay."""
import sys
import os

# Add user site-packages
sys.path.insert(0, "/home/pi/.local/lib/python3.13/site-packages")

print("=== AIRI Whisplay Model Setup ===")

# 1. Download faster-whisper model
print("\n[1/2] Loading faster-whisper 'base' model...")
try:
    from faster_whisper import WhisperModel
    model = WhisperModel("base", device="cpu", compute_type="int8")
    print("  -> faster-whisper model loaded OK!")
    del model
except Exception as e:
    print(f"  -> ERROR: {e}")

# 2. Test piper model
print("\n[2/2] Testing piper TTS model...")
try:
    from piper import PiperVoice
    model_path = "/home/pi/airi-raspi/models/zh_CN-huayan-medium.onnx"
    if os.path.exists(model_path) and os.path.getsize(model_path) > 0:
        voice = PiperVoice.load(model_path)
        print(f"  -> piper model loaded OK! (sample_rate={voice.config.sample_rate})")
        del voice
    else:
        print(f"  -> Model file not found or empty: {model_path}")
except Exception as e:
    print(f"  -> ERROR: {e}")

print("\n=== Setup Complete ===")
