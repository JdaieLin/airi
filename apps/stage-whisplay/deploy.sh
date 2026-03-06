#!/bin/bash
# Deploy AIRI Whisplay to Raspberry Pi 5
# Usage: bash deploy.sh [user@host]

set -e

TARGET="${1:-pi@192.168.100.252}"
REMOTE_DIR="/home/pi/airi-raspi"
HTTPS_PROXY="${2:-}"

echo "=== AIRI Whisplay Deployment ==="
echo "Target: $TARGET:$REMOTE_DIR"
[ -n "$HTTPS_PROXY" ] && echo "Proxy: $HTTPS_PROXY"
echo ""

# Create remote directory
ssh "$TARGET" "mkdir -p $REMOTE_DIR/models $REMOTE_DIR/web/lib $REMOTE_DIR/web/models"

# Copy application files
echo "[1/6] Copying application files..."
scp -r \
    main.py \
    config.py \
    display.py \
    display_live2d.py \
    audio.py \
    stt.py \
    tts.py \
    llm.py \
    requirements.txt \
    .env.template \
    "$TARGET:$REMOTE_DIR/"

# Copy web files (index.html only; lib/ and models/ are downloaded below)
echo "[2/6] Copying web files..."
scp web/index.html "$TARGET:$REMOTE_DIR/web/"

# Copy .env if it exists locally
if [ -f .env ]; then
    echo "[3/6] Copying .env configuration..."
    scp .env "$TARGET:$REMOTE_DIR/"
else
    echo "[3/6] No .env found, using template on remote..."
    ssh "$TARGET" "[ -f $REMOTE_DIR/.env ] || cp $REMOTE_DIR/.env.template $REMOTE_DIR/.env"
fi

# Install dependencies
echo "[4/6] Installing Python dependencies..."
ssh "$TARGET" "pip3 install --break-system-packages python-dotenv httpx 2>/dev/null || true"

# Download JavaScript libraries for Live2D web renderer
echo "[5/6] Downloading web/lib JavaScript libraries..."
ssh "$TARGET" "
    $([ -n '$HTTPS_PROXY' ] && echo "export https_proxy=$HTTPS_PROXY")
    cd $REMOTE_DIR/web/lib

    # PixiJS v6.5.10 Legacy (MIT License)
    # https://github.com/pixijs/pixijs/releases/tag/v6.5.10
    if [ ! -f pixi-legacy.min.js ]; then
        echo '  Downloading pixi-legacy.min.js...'
        wget -q --show-progress -O pixi-legacy.min.js \
            'https://cdnjs.cloudflare.com/ajax/libs/pixi.js/6.5.10/browser/pixi-legacy.min.js' || echo 'Failed'
    else
        echo '  pixi-legacy.min.js already exists.'
    fi

    # Live2D Cubism Core SDK (Live2D Open Software License)
    # https://www.live2d.com/en/sdk/download/web/
    if [ ! -f live2dcubismcore.min.js ]; then
        echo '  Downloading live2dcubismcore.min.js...'
        wget -q --show-progress -O live2dcubismcore.min.js \
            'https://airi.moeru.ai/live2d/live2dcubismcore.min.js' || echo 'Failed'
    else
        echo '  live2dcubismcore.min.js already exists.'
    fi

    # pixi-live2d-display v0.4.0 Cubism4 build (MIT License)
    # https://github.com/guansss/pixi-live2d-display/releases/tag/v0.4.0
    if [ ! -f pixi-live2d-cubism4.min.js ]; then
        echo '  Downloading pixi-live2d-cubism4.min.js...'
        wget -q --show-progress -O pixi-live2d-cubism4.min.js \
            'https://cdn.jsdelivr.net/gh/guansss/pixi-live2d-display@v0.4.0/dist/cubism4.min.js' || echo 'Failed'
    else
        echo '  pixi-live2d-cubism4.min.js already exists.'
    fi
"

# Download Live2D model and TTS model
echo "[6/6] Downloading models..."
ssh "$TARGET" "
    $([ -n '$HTTPS_PROXY' ] && echo "export https_proxy=$HTTPS_PROXY")

    # ---- Live2D Character Model (Hiyori Pro) ----
    # Source: Live2D Cubism SDK sample models
    # License: Live2D Free Material License
    # https://www.live2d.com/eula/live2d-free-material-license-agreement_en.html
    MODEL_DIR='$REMOTE_DIR/web/models/hiyori_pro_zh'
    if [ ! -f \"\$MODEL_DIR/hiyori_pro_t11.model3.json\" ]; then
        echo '  Downloading Live2D model (hiyori_pro_zh)...'
        mkdir -p \"\$MODEL_DIR/hiyori_pro_t11.2048\" \"\$MODEL_DIR/motion\"
        BASE='https://airi.moeru.ai/live2d/hiyori_pro_zh'
        wget -q -O \"\$MODEL_DIR/hiyori_pro_t11.model3.json\" \"\$BASE/hiyori_pro_t11.model3.json\" || echo 'Failed'
        wget -q -O \"\$MODEL_DIR/hiyori_pro_t11.moc3\"        \"\$BASE/hiyori_pro_t11.moc3\" || echo 'Failed'
        wget -q -O \"\$MODEL_DIR/hiyori_pro_t11.physics3.json\" \"\$BASE/hiyori_pro_t11.physics3.json\" || echo 'Failed'
        wget -q -O \"\$MODEL_DIR/hiyori_pro_t11.pose3.json\"  \"\$BASE/hiyori_pro_t11.pose3.json\" || echo 'Failed'
        wget -q -O \"\$MODEL_DIR/hiyori_pro_t11.cdi3.json\"   \"\$BASE/hiyori_pro_t11.cdi3.json\" || echo 'Failed'
        wget -q -O \"\$MODEL_DIR/hiyori_pro_t11.2048/texture_00.png\" \"\$BASE/hiyori_pro_t11.2048/texture_00.png\" || echo 'Failed'
        wget -q -O \"\$MODEL_DIR/hiyori_pro_t11.2048/texture_01.png\" \"\$BASE/hiyori_pro_t11.2048/texture_01.png\" || echo 'Failed'
        for i in 01 02 03 04 05 06 07 08 09 10; do
            wget -q -O \"\$MODEL_DIR/motion/hiyori_m\$i.motion3.json\" \"\$BASE/motion/hiyori_m\$i.motion3.json\" 2>/dev/null || true
        done
        echo '  Live2D model downloaded.'
    else
        echo '  Live2D model already exists.'
    fi

    # ---- TTS Voice Model (Piper zh_CN-huayan-medium) ----
    # Source: https://huggingface.co/rhasspy/piper-voices
    # License: MIT
    MODEL_PATH='$REMOTE_DIR/models/zh_CN-huayan-medium.onnx'
    if [ ! -f \"\$MODEL_PATH\" ] || [ ! -s \"\$MODEL_PATH\" ]; then
        echo '  Downloading TTS model...'
        cd $REMOTE_DIR/models
        wget -q --show-progress -O zh_CN-huayan-medium.onnx \
            'https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx?download=true' || echo 'Download failed'
        wget -q --show-progress -O zh_CN-huayan-medium.onnx.json \
            'https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx.json?download=true' || echo 'JSON download failed'
    else
        echo '  TTS model already exists.'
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
