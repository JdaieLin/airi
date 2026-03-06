"""Benchmark per-frame timing: CDP screenshot + decode + conversion."""
import time, base64, json, sys, statistics

sys.path.insert(0, "/home/pi/.local/lib/python3.13/site-packages")

import numpy as np
import cv2
import websocket as ws_client
import http.client

conn = http.client.HTTPConnection("localhost", 9222)
conn.request("GET", "/json")
data = json.loads(conn.getresponse().read())
conn.close()

ws_url = None
for t in data:
    if t.get("type") == "page":
        ws_url = t["webSocketDebuggerUrl"]
        break

cdp = ws_client.create_connection(ws_url, timeout=10)
buf = bytearray(240 * 280 * 2)
timings = []

for i in range(20):
    t0 = time.time()
    cdp.send(json.dumps({
        "id": i + 1,
        "method": "Page.captureScreenshot",
        "params": {
            "format": "jpeg",
            "quality": 50,
            "clip": {"x": 0, "y": 0, "width": 240, "height": 280, "scale": 1},
            "captureBeyondViewport": False,
        },
    }))
    resp = cdp.recv()
    t1 = time.time()

    d = json.loads(resp)
    jpeg_bytes = base64.b64decode(d["result"]["data"])
    t2 = time.time()

    img = cv2.imdecode(np.frombuffer(jpeg_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    t3 = time.time()

    # cv2 returns BGR: index 2=R, 1=G, 0=B
    r = (img[:, :, 2] >> 3).astype(np.uint16)
    g = (img[:, :, 1] >> 2).astype(np.uint16)
    b = (img[:, :, 0] >> 3).astype(np.uint16)
    rgb565 = (r << 11) | (g << 5) | b
    rgb_bytes = rgb565.byteswap().tobytes()
    buf[:] = rgb_bytes
    t4 = time.time()

    timings.append((
        (t1 - t0) * 1000,
        (t2 - t1) * 1000,
        (t3 - t2) * 1000,
        (t4 - t3) * 1000,
        (t4 - t0) * 1000,
        len(jpeg_bytes),
    ))

cdp.close()

print("Frame | CDP_ms | b64+json | JPEG_ms | RGB565+cp | Total_ms | JPEG_B")
for i, (cdp_t, b64_t, jpg_t, rgb_t, tot_t, sz) in enumerate(timings):
    print(f"  {i:2d}  | {cdp_t:6.1f} | {b64_t:8.1f} | {jpg_t:7.1f} | {rgb_t:9.1f} | {tot_t:8.1f} | {sz}")

vals = list(zip(*timings))
names = ["CDP", "b64+json", "JPEG", "RGB565+cp", "Total"]
print("\nAverages:")
for name, v in zip(names, vals):
    print(f"  {name:9s}: mean={statistics.mean(v):6.1f}ms  stdev={statistics.stdev(v):5.1f}ms")
print(f"\n15FPS budget: 66.7ms per frame")
print(f"SPI write (estimated): ~11ms at 100MHz for 134KB")
print(f"Available processing budget: ~55ms")
