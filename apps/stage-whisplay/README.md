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
├── main.py              # Entry point, orchestrates all components
├── config.py            # Configuration loading from .env
├── display.py           # LCD UI renderer (PIL → RGB565, simple mode)
├── display_live2d.py    # Live2D display bridge (Chromium CDP → SPI LCD)
├── audio.py             # Audio recording/playback (arecord/aplay)
├── stt.py               # Speech-to-text (faster-whisper)
├── tts.py               # Text-to-speech (piper)
├── llm.py               # LLM chat (OpenAI-compatible API)
├── models/              # TTS voice models (downloaded at deploy time)
├── web/                 # Live2D web renderer (served by built-in HTTP server)
│   ├── index.html       # Live2D character page (pixi.js + Cubism SDK)
│   ├── lib/             # JavaScript libraries (NOT in git, see below)
│   └── models/          # Live2D model files (NOT in git, see below)
├── .env.template        # Environment configuration template
├── requirements.txt     # Python dependencies
├── deploy.sh            # Deployment script
└── README.md            # This file
```

### web/lib/ — JavaScript Libraries

These files are **not checked into git** (large binaries). They are downloaded
by `deploy.sh` automatically during deployment.

| File | Source | License |
|------|--------|---------|
| `pixi-legacy.min.js` | [PixiJS v6.5.10](https://github.com/pixijs/pixijs/releases/tag/v6.5.10) — Legacy build with Canvas2D fallback | MIT |
| `live2dcubismcore.min.js` | [Live2D Cubism SDK for Web](https://www.live2d.com/en/sdk/download/web/) — Core runtime | [Live2D Open Software License](https://www.live2d.com/eula/live2d-open-software-license-agreement_en.html) |
| `pixi-live2d-cubism4.min.js` | [pixi-live2d-display v0.4.0](https://github.com/guansss/pixi-live2d-display/releases/tag/v0.4.0) — PixiJS plugin for Live2D | MIT |

### web/models/ — Live2D Character Model

These files are **not checked into git** (binary assets). They are downloaded
by `deploy.sh` from the AIRI CDN.

| Directory | Source | License |
|-----------|--------|---------|
| `hiyori_pro_zh/` | Hiyori Pro model from [Live2D Cubism SDK samples](https://www.live2d.com/en/sdk/sample-models/) | [Live2D Free Material License](https://www.live2d.com/eula/live2d-free-material-license-agreement_en.html) |

The model includes: `.model3.json`, `.moc3`, physics, pose, textures (2048px),
and motion files.
