"""
Live2D Display Bridge for AIRI Whisplay.

Renders the Live2D character in a headless Chromium browser at 240x280,
captures screenshots via Chrome DevTools Protocol (CDP),
and pushes them as RGB565 data to the Whisplay SPI LCD.

Architecture (multiprocessing, modeled after official play_mp4.py):
  [Child Process]  CDP screenshot → JPEG decode → RGB565 → pipe
  [Main Process]   pipe.recv → draw_image (tight loop, low CPU)

  This separation is critical: play_mp4.py works flicker-free because
  ffmpeg (heavy decode) runs in a separate process, while the Python
  main process only does readinto() + draw_image() with minimal CPU.
  By replicating this pattern, the main process stays lightweight so
  GPIO software-PWM threads (for RGB LED) are never starved.

  HTTP/WebSocket servers run as daemon threads in the main process
  (I/O-bound, negligible CPU impact).
"""

import base64
import gc
import json
import multiprocessing
import multiprocessing.connection
import os
import subprocess
import threading
import time
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from typing import Optional

from display import AppState


# NOTICE: Frame size constant shared between processes.
# 240×280 LCD, RGB565 = 2 bytes/pixel = 134,400 bytes.
_LCD_W = 240
_LCD_H = 280
_FRAME_SIZE = _LCD_W * _LCD_H * 2


def _capture_worker(cdp_ws_url: str, width: int, height: int,
                    pipe_w: multiprocessing.connection.Connection,
                    stop_event: multiprocessing.Event):
    """Capture process: CDP screenshots → JPEG decode → RGB565 → pipe.

    Runs in a SEPARATE PROCESS to keep the main process CPU-light.
    This is the key architectural difference from the previous threading
    approach. Heavy CPU work (PIL decode, numpy conversion) happens here,
    isolated from GPIO PWM threads in the main process.

    NOTICE: All imports that are only needed here are imported locally
    to avoid loading heavy libraries in the main process.
    """
    import sys
    sys.path.insert(0, "/home/pi/.local/lib/python3.13/site-packages")

    import numpy as np
    import cv2
    import websocket as ws_client

    prev_rgb565 = None

    try:
        cdp_ws = ws_client.create_connection(cdp_ws_url, timeout=10)
        print("[Capture] CDP WebSocket connected", flush=True)

        msg_id = 0
        screenshot_request_template = json.dumps({
            "id": 0,
            "method": "Page.captureScreenshot",
            "params": {
                "format": "jpeg",
                "quality": 80,
                "clip": {
                    "x": 0, "y": 0,
                    "width": width, "height": height,
                    "scale": 1,
                },
                "captureBeyondViewport": False,
            },
        })

        gc.collect()
        gc.disable()

        frame_count = 0

        while not stop_event.is_set():
            try:
                msg_id += 1
                request = screenshot_request_template.replace(
                    '"id": 0', f'"id": {msg_id}', 1
                )
                cdp_ws.send(request)
                response = cdp_ws.recv()
                data = json.loads(response)

                if "result" not in data or "data" not in data["result"]:
                    continue

                jpeg_bytes = base64.b64decode(data["result"]["data"])

                # Decode JPEG → RGB565 via OpenCV (faster than PIL)
                # NOTICE: cv2.imdecode returns BGR numpy array directly,
                # no extra tobytes→frombuffer round-trip needed.
                frame = cv2.imdecode(
                    np.frombuffer(jpeg_bytes, dtype=np.uint8),
                    cv2.IMREAD_COLOR,
                )
                if frame is None:
                    continue

                if frame.shape[:2] != (height, width):
                    frame = cv2.resize(
                        frame, (width, height),
                        interpolation=cv2.INTER_NEAREST,
                    )

                # RGB565 conversion (reference: PiSugar whisplay-ai-chatbot)
                # cv2 is BGR order: index 2=R, 1=G, 0=B
                r = (frame[:, :, 2] >> 3).astype(np.uint16)
                g = (frame[:, :, 1] >> 2).astype(np.uint16)
                b = (frame[:, :, 0] >> 3).astype(np.uint16)
                rgb565 = (r << 11) | (g << 5) | b

                # Temporal pixel clamping: suppress sub-threshold noise
                # to minimize visible tearing on the TE-less ST7789 LCD.
                if prev_rgb565 is not None:
                    old = prev_rgb565
                    dr = np.abs(
                        ((rgb565 >> 11) & 0x1F).astype(np.int16)
                        - ((old >> 11) & 0x1F).astype(np.int16)
                    )
                    dg = np.abs(
                        ((rgb565 >> 5) & 0x3F).astype(np.int16)
                        - ((old >> 5) & 0x3F).astype(np.int16)
                    )
                    db = np.abs(
                        (rgb565 & 0x1F).astype(np.int16)
                        - (old & 0x1F).astype(np.int16)
                    )
                    changed = (dr > 2) | (dg > 3) | (db > 2)
                    rgb565 = np.where(changed, rgb565, old)

                prev_rgb565 = rgb565.copy()
                rgb565_bytes = rgb565.byteswap().tobytes()

                # Send raw RGB565 bytes to main process via pipe
                pipe_w.send_bytes(rgb565_bytes)

            except BrokenPipeError:
                break
            except Exception as e:
                if not stop_event.is_set():
                    print(f"[Capture] Error: {e}", flush=True)
                    time.sleep(0.5)
                continue

            # Periodic GC
            frame_count += 1
            if frame_count % 200 == 0:
                gc.enable()
                gc.collect()
                gc.disable()

    except Exception as e:
        print(f"[Capture] Fatal: {e}", flush=True)
    finally:
        gc.enable()
        try:
            cdp_ws.close()
        except Exception:
            pass
        try:
            pipe_w.close()
        except Exception:
            pass
        print("[Capture] Worker exited", flush=True)


class Live2DDisplayBridge:
    """
    Bridges Live2D web rendering to the Whisplay SPI LCD.

    Uses multiprocessing to isolate heavy CPU work (CDP + JPEG decode +
    numpy RGB565 conversion) from the main process. The main process
    only reads RGB565 bytes from a pipe and calls draw_image() — keeping
    CPU load minimal so GPIO software-PWM (RGB LED) threads aren't starved.
    """

    def __init__(self, board, width: int = 240, height: int = 280,
                 http_port: int = 8765, ws_port: int = 8766,
                 fps: int = 15, brightness: int = 60):
        self.board = board
        self.width = width
        self.height = height
        self.http_port = http_port
        self.ws_port = ws_port
        self.target_fps = fps
        self.brightness = brightness

        self._chromium_process: Optional[subprocess.Popen] = None
        self._http_server: Optional[HTTPServer] = None
        self._http_thread: Optional[threading.Thread] = None
        self._ws_clients: list = []
        self._ws_server = None
        self._capture_running = False
        self._current_state = AppState.STARTING
        self._chat_text = ""
        self._cdp_ws_url: Optional[str] = None

        # Multiprocessing pipe for frame data
        self._pipe_r: Optional[multiprocessing.connection.Connection] = None
        self._pipe_w: Optional[multiprocessing.connection.Connection] = None
        self._capture_process: Optional[multiprocessing.Process] = None
        self._stop_event: Optional[multiprocessing.Event] = None

        # Pre-allocated frame buffer for SPI writes (reused every frame)
        self._frame_buffer = bytearray(_FRAME_SIZE)

        # Paths
        self._web_dir = Path(__file__).parent / "web"
        self._model_dir = self._web_dir / "models"

    def init(self):
        """Initialize the display bridge"""
        self.board.set_backlight(self.brightness)
        self._start_http_server()
        self._start_ws_server()
        self._start_chromium()
        # Give browser time to load (3s initial + 2s after viewport reload)
        time.sleep(5)
        self._start_frame_capture()

    def _start_http_server(self):
        """Start a simple HTTP server to serve the web page and model files"""
        web_dir = str(self._web_dir)

        class Handler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=web_dir, **kwargs)

            def log_message(self, format, *args):
                pass  # Suppress access logs

        self._http_server = HTTPServer(("0.0.0.0", self.http_port), Handler)
        self._http_thread = threading.Thread(
            target=self._http_server.serve_forever,
            daemon=True,
        )
        self._http_thread.start()
        print(f"[Live2D] HTTP server started on port {self.http_port}")

    def _start_ws_server(self):
        """Start a WebSocket server for state communication with the browser"""
        try:
            import websockets
            import websockets.sync.server

            def ws_handler(websocket):
                self._ws_clients.append(websocket)
                print("[Live2D] WebSocket client connected")
                try:
                    # Send current state immediately
                    msg = json.dumps({
                        "type": "state",
                        "state": self._current_state.value,
                        "chatText": self._chat_text,
                    })
                    websocket.send(msg)
                    # Keep connection alive
                    for message in websocket:
                        pass  # We don't expect messages from the browser
                except Exception:
                    pass
                finally:
                    if websocket in self._ws_clients:
                        self._ws_clients.remove(websocket)

            self._ws_thread = threading.Thread(
                target=lambda: websockets.sync.server.serve(
                    ws_handler, "0.0.0.0", self.ws_port
                ),
                daemon=True,
            )
            self._ws_thread.start()
            print(f"[Live2D] WebSocket server started on port {self.ws_port}")

        except ImportError:
            print("[Live2D] WARNING: websockets not installed, state sync disabled")
            print("[Live2D] Install with: pip3 install websockets")

    def _start_chromium(self):
        """Launch Chromium in headless mode with CDP enabled"""
        cdp_port = 9222
        url = f"http://localhost:{self.http_port}/index.html"

        cmd = [
            "chromium",
            "--headless=new",
            f"--remote-debugging-port={cdp_port}",
            f"--window-size={self.width},{self.height}",
            "--remote-allow-origins=*",
            "--no-sandbox",
            "--disable-gpu-sandbox",
            # Enable software WebGL via SwiftShader/ANGLE for Live2D Cubism SDK
            "--use-gl=angle",
            "--use-angle=swiftshader-webgl",
            "--enable-webgl",
            "--disable-dev-shm-usage",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-sync",
            "--no-first-run",
            "--no-default-browser-check",
            "--mute-audio",
            "--hide-scrollbars",
            url,
        ]

        try:
            self._chromium_process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            print(f"[Live2D] Chromium started (PID {self._chromium_process.pid})")
            # Wait for CDP to be ready
            time.sleep(2)
            self._connect_cdp(cdp_port)
        except FileNotFoundError:
            print("[Live2D] ERROR: Chromium not found!")
            raise

    def _connect_cdp(self, cdp_port: int):
        """Connect to Chrome DevTools Protocol and configure viewport"""
        import http.client

        max_retries = 10
        for attempt in range(max_retries):
            try:
                conn = http.client.HTTPConnection("localhost", cdp_port)
                conn.request("GET", "/json")
                response = conn.getresponse()
                data = json.loads(response.read())
                conn.close()

                # Find the page target
                for target in data:
                    if target.get("type") == "page":
                        self._cdp_ws_url = target["webSocketDebuggerUrl"]
                        print(f"[Live2D] CDP connected to page: {target.get('title', 'unknown')}")

                        # NOTICE: --window-size doesn't reliably set viewport in
                        # headless Chromium. Use Emulation.setDeviceMetricsOverride
                        # via CDP to guarantee 240x280 viewport.
                        self._set_viewport()
                        return

                print(f"[Live2D] CDP: no page target found (attempt {attempt + 1})")
            except Exception as e:
                print(f"[Live2D] CDP connection attempt {attempt + 1}: {e}")

            time.sleep(1)

        print("[Live2D] ERROR: Could not connect to CDP")

    def _set_viewport(self):
        """Set the browser viewport to exact LCD dimensions via CDP"""
        import websocket as ws_client

        try:
            cdp_ws = ws_client.create_connection(self._cdp_ws_url, timeout=10)
            msg_id = 1

            # Set viewport to exactly 240x280
            cdp_ws.send(json.dumps({
                "id": msg_id,
                "method": "Emulation.setDeviceMetricsOverride",
                "params": {
                    "width": self.width,
                    "height": self.height,
                    "deviceScaleFactor": 1,
                    "mobile": False,
                },
            }))
            response = json.loads(cdp_ws.recv())
            print(f"[Live2D] Viewport set to {self.width}x{self.height}")

            # Wait a moment for the page to reflow, then reload to re-init PIXI
            time.sleep(1)
            msg_id += 1
            cdp_ws.send(json.dumps({
                "id": msg_id,
                "method": "Page.reload",
            }))
            cdp_ws.recv()
            print("[Live2D] Page reloaded with correct viewport")

            cdp_ws.close()
        except Exception as e:
            print(f"[Live2D] Viewport setup error: {e}")

    def _start_frame_capture(self):
        """Start the capture subprocess and render thread.

        The capture subprocess handles all heavy CPU work (CDP + decode).
        The render thread in the main process is a tight recv→draw loop,
        mirroring play_mp4.py's readinto→draw_image pattern.
        """
        self._capture_running = True
        self._stop_event = multiprocessing.Event()
        self._pipe_r, self._pipe_w = multiprocessing.Pipe(duplex=False)

        # Start capture in a SEPARATE PROCESS (not thread!)
        self._capture_process = multiprocessing.Process(
            target=_capture_worker,
            args=(
                self._cdp_ws_url,
                self.width,
                self.height,
                self._pipe_w,
                self._stop_event,
            ),
            daemon=True,
        )
        self._capture_process.start()
        # Close write end in parent (only child writes)
        self._pipe_w.close()
        self._pipe_w = None

        # Render thread: tight loop reading from pipe → draw_image
        self._render_thread = threading.Thread(
            target=self._render_loop,
            daemon=True,
        )
        self._render_thread.start()
        print("[Live2D] Frame pipeline started (capture subprocess + render thread)")

    def _render_loop(self):
        """Read RGB565 frames from pipe and push to LCD.

        NOTICE: This is intentionally a tight loop like play_mp4.py's
        readinto→draw_image pattern. The pipe.recv_bytes() blocks until
        the capture subprocess sends a frame, naturally pacing the loop
        at ~12fps (CDP round-trip limited). No explicit sleep needed.

        CPU load in this thread is near-zero: just memcpy from pipe
        buffer into frame_buffer + one SPI draw_image call.
        """
        gc.collect()
        gc.disable()

        try:
            while self._capture_running:
                try:
                    # Block until next frame arrives from capture subprocess
                    rgb565_bytes = self._pipe_r.recv_bytes()

                    if len(rgb565_bytes) != _FRAME_SIZE:
                        continue

                    # Copy into pre-allocated buffer
                    self._frame_buffer[:] = rgb565_bytes

                    # Single draw_image — matches play_mp4.py pattern
                    self.board.draw_image(
                        0, 0, self.width, self.height, self._frame_buffer
                    )

                except EOFError:
                    # Pipe closed (capture process exited)
                    break
                except Exception as e:
                    if self._capture_running:
                        print(f"[Live2D] Render error: {e}")
                    break
        finally:
            gc.enable()

    def update(self, state: Optional[AppState] = None,
               chat_text: Optional[str] = None, **kwargs):
        """Update the display state"""
        if state is not None:
            self._current_state = state
        if chat_text is not None:
            self._chat_text = chat_text

        # Send state update to browser via WebSocket
        msg = json.dumps({
            "type": "state",
            "state": self._current_state.value,
            "chatText": self._chat_text,
        })

        for client in self._ws_clients[:]:
            try:
                client.send(msg)
            except Exception:
                if client in self._ws_clients:
                    self._ws_clients.remove(client)

    def update_led(self, state: AppState):
        """Update RGB LED color based on state.

        NOTICE: Uses only full-on (255) or full-off (0) values for each
        channel. Intermediate PWM duty cycles cause visible LED flicker
        because GPIO.PWM is software-based threading that gets disrupted
        by CPU load. With 0 or 255, duty cycle is 0% or 100% —
        the PWM thread holds the pin steady (no toggling needed).
        """
        led_colors = {
            AppState.IDLE: (0, 0, 255),
            AppState.LISTENING: (255, 0, 0),
            AppState.PROCESSING: (255, 255, 0),
            AppState.SPEAKING: (0, 255, 0),
            AppState.ERROR: (255, 0, 0),
            AppState.STARTING: (0, 0, 255),
        }
        r, g, b = led_colors.get(state, (0, 0, 0))
        self.board.set_rgb(r, g, b)

    def cleanup(self):
        """Shut down all components"""
        self._capture_running = False

        # Signal capture process to stop
        if self._stop_event:
            self._stop_event.set()

        # Close pipe (unblocks recv_bytes in render thread)
        if self._pipe_r:
            try:
                self._pipe_r.close()
            except Exception:
                pass

        # Wait for capture process
        if self._capture_process and self._capture_process.is_alive():
            self._capture_process.join(timeout=3)
            if self._capture_process.is_alive():
                self._capture_process.kill()

        # Stop Chromium
        if self._chromium_process:
            try:
                self._chromium_process.terminate()
                self._chromium_process.wait(timeout=5)
            except Exception:
                try:
                    self._chromium_process.kill()
                except Exception:
                    pass
            print("[Live2D] Chromium stopped")

        # Stop HTTP server
        if self._http_server:
            self._http_server.shutdown()

        # Turn off LED and backlight
        self.board.set_rgb(0, 0, 0)
        self.board.set_backlight(0)

        print("[Live2D] Display bridge cleaned up")
