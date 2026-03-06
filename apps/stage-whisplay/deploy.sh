#!/bin/bash
# Deploy AIRI Whisplay to Raspberry Pi 5
# Usage: bash deploy.sh [user@host]

set -e

TARGET="${1:-pi@192.168.100.252}"
REMOTE_DIR="/home/pi/airi-raspi"

echo "=== AIRI Whisplay Deployment ==="
echo "Target: $TARGET:$REMOTE_DIR"
echo ""

# Create remote directory
ssh "$TARGET" "mkdir -p $REMOTE_DIR/models"

# Copy application files
echo "[1/4] Copying application files..."
scp -r \
    main.py \
    config.py \
    display.py \
    audio.py \
    stt.py \
    tts.py \
    llm.py \
    requirements.txt \
    .env.template \
    "$TARGET:$REMOTE_DIR/"

# Copy .env if it exists locally
if [ -f .env ]; then
    echo "[2/4] Copying .env configuration..."
    scp .env "$TARGET:$REMOTE_DIR/"
else
    echo "[2/4] No .env found, using template on remote..."
    ssh "$TARGET" "[ -f $REMOTE_DIR/.env ] || cp $REMOTE_DIR/.env.template $REMOTE_DIR/.env"
fi

# Install dependencies
echo "[3/4] Installing Python dependencies..."
ssh "$TARGET" "pip3 install --break-system-packages python-dotenv httpx 2>/dev/null || true"

# Check if TTS model exists
echo "[4/4] Checking TTS model..."
ssh "$TARGET" "
    MODEL_PATH='$REMOTE_DIR/models/zh_CN-huayan-medium.onnx'
    if [ ! -f \"\$MODEL_PATH\" ] || [ ! -s \"\$MODEL_PATH\" ]; then
        echo 'TTS model not found or empty. Downloading...'
        export https_proxy=http://192.168.100.41:52909
        cd $REMOTE_DIR/models
        wget -q --show-progress -O zh_CN-huayan-medium.onnx \
            'https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx?download=true' || echo 'Download failed'
        wget -q --show-progress -O zh_CN-huayan-medium.onnx.json \
            'https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx.json?download=true' || echo 'JSON download failed'
    else
        echo 'TTS model already exists.'
    fi
"

echo ""
echo "=== Deployment Complete ==="
echo ""
echo "To run on RPi5:"
echo "  ssh $TARGET"
echo "  cd $REMOTE_DIR"
echo "  sudo python3 main.py"
echo ""
echo "To run as systemd service:"
echo "  sudo cp airi-whisplay.service /etc/systemd/system/"
echo "  sudo systemctl enable --now airi-whisplay"
