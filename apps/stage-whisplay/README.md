# AIRI Stage Whisplay

Raspberry Pi 5 + PiSugar Whisplay HAT voice assistant powered by AIRI.

## Hardware

- Raspberry Pi 5 (8GB recommended)
- PiSugar Whisplay HAT (240×280 LCD, WM8960 audio codec, button, RGB LED)

## Features

- **Push-to-talk**: Hold the button to record, release to process
- **Animated face**: Kawaii-style face with state-based animations on 240×280 LCD
- **Local STT**: faster-whisper for on-device speech recognition
- **Local TTS**: piper-tts for on-device speech synthesis
- **LLM Chat**: OpenAI-compatible API (Ollama, OpenAI, etc.)

## Prerequisites

1. Install Whisplay driver:
   ```bash
   git clone https://github.com/PiSugar/Whisplay.git --depth 1
   cd Whisplay/Driver
   sudo bash install_wm8960_drive.sh
   sudo reboot
   ```

2. Install CJK fonts (for Chinese display):
   ```bash
   sudo apt install fonts-wqy-zenhei
   ```

3. Install Ollama (for local LLM):
   ```bash
   curl -fsSL https://ollama.com/install.sh | sh
   ollama pull qwen3:1.7b
   ```

## Quick Start

```bash
# Deploy from development machine
bash deploy.sh pi@192.168.100.252

# Or manually on RPi5:
cd /home/pi/airi-raspi
cp .env.template .env
# Edit .env with your settings
sudo python3 main.py
```

## Configuration

Copy `.env.template` to `.env` and configure:

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_BASE_URL` | `http://localhost:11434/v1` | LLM API endpoint |
| `LLM_MODEL` | `qwen3:1.7b` | Model name |
| `STT_MODEL_SIZE` | `base` | Whisper model size |
| `STT_LANGUAGE` | `zh` | Recognition language |
| `TTS_MODEL_PATH` | `./models/zh_CN-huayan-medium.onnx` | Piper voice model |

## Architecture

```
Button Press → Audio Recording (arecord/WM8960)
     ↓
Button Release → Stop Recording
     ↓
STT (faster-whisper, local) → Text
     ↓
LLM (Ollama/OpenAI API) → Response
     ↓
TTS (piper, local) → WAV audio
     ↓
Audio Playback (aplay/WM8960) + LCD Animation
```

## File Structure

```
apps/stage-whisplay/
├── main.py          # Entry point, orchestrates all components
├── config.py        # Configuration loading from .env
├── display.py       # LCD UI renderer (PIL → RGB565)
├── audio.py         # Audio recording/playback (arecord/aplay)
├── stt.py           # Speech-to-text (faster-whisper)
├── tts.py           # Text-to-speech (piper)
├── llm.py           # LLM chat (OpenAI-compatible API)
├── models/          # TTS voice models
├── .env.template    # Environment configuration template
├── requirements.txt # Python dependencies
├── deploy.sh        # Deployment script
└── README.md        # This file
```
