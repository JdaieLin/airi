"""Flicker diagnostic test for Whisplay LCD.

Tests different rendering patterns to isolate where flicker comes from:
1. Solid color fill at max speed - tests SPI/hardware baseline
2. Static image draw_image at 15fps - tests draw_image overhead
3. Alternating frames at 15fps - tests frame swap visibility
4. Actual CDP pipeline snapshot - tests full pipeline
"""
import sys
import time

sys.path.insert(0, "/home/pi/.local/lib/python3.13/site-packages")
sys.path.insert(0, "/home/pi/Whisplay/Driver")

from WhisPlay import WhisPlayBoard
import numpy as np

board = WhisPlayBoard()
board.set_backlight(100)  # Full brightness, no PWM modulation

W, H = 240, 280
FRAME_SIZE = W * H * 2

def make_solid_frame(r, g, b):
    """Create a solid-color RGB565 BE frame."""
    r16 = np.uint16(r)
    g16 = np.uint16(g)
    b16 = np.uint16(b)
    val = ((r16 & 0xF8) << 8) | ((g16 & 0xFC) << 3) | (b16 >> 3)
    arr = np.full((H, W), val, dtype=np.uint16)
    return bytearray(arr.astype(">u2").tobytes())

def make_gradient_frame(offset):
    """Create a gradient frame with vertical color bands."""
    x = np.arange(W, dtype=np.uint16)
    y = np.arange(H, dtype=np.uint16)
    xx, yy = np.meshgrid(x, y)
    r = ((xx + offset) * 255 // W).astype(np.uint16) & 0xFF
    g = ((yy + offset) * 255 // H).astype(np.uint16) & 0xFF
    b = np.full_like(r, 128)
    rgb565 = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return bytearray(rgb565.astype(">u2").tobytes())


print("=" * 50)
print("Whisplay LCD Flicker Diagnostic")
print("=" * 50)
print(f"SPI bufsiz: {open('/sys/module/spidev/parameters/bufsiz').read().strip()}")
print(f"Frame size: {FRAME_SIZE} bytes ({FRAME_SIZE/1024:.1f}KB)")
print()

# Test 1: Solid color at max speed
print("TEST 1: Solid blue fill at max speed (3 seconds)")
print("  Expected: NO flicker (single color, no content change)")
print("  Watch the screen...")
blue = make_solid_frame(0, 0, 255)
t0 = time.time()
frames = 0
while time.time() - t0 < 3:
    board.draw_image(0, 0, W, H, blue)
    frames += 1
elapsed = time.time() - t0
print(f"  Result: {frames} frames in {elapsed:.1f}s = {frames/elapsed:.1f} FPS")
print(f"  SPI write time per frame: {elapsed/frames*1000:.1f}ms")
input("  Press Enter for next test... ")

# Test 2: Static image at 15fps with sleep
print("\nTEST 2: Static red screen at 15fps with sleep (3 seconds)")
print("  Expected: NO flicker (same content every frame)")
print("  Watch the screen...")
red = make_solid_frame(255, 0, 0)
t0 = time.time()
frames = 0
while time.time() - t0 < 3:
    ft = time.time()
    board.draw_image(0, 0, W, H, red)
    frames += 1
    elapsed_frame = time.time() - ft
    sleep_time = 1/15 - elapsed_frame
    if sleep_time > 0:
        time.sleep(sleep_time)
elapsed = time.time() - t0
print(f"  Result: {frames} frames in {elapsed:.1f}s = {frames/elapsed:.1f} FPS")
input("  Press Enter for next test... ")

# Test 3: Alternating colors at 15fps
print("\nTEST 3: Alternating RED/GREEN at 15fps (3 seconds)")
print("  Expected: Smooth alternation, NO flash/blank between colors")
print("  Watch the screen...")
green = make_solid_frame(0, 255, 0)
t0 = time.time()
frames = 0
while time.time() - t0 < 3:
    ft = time.time()
    buf = red if frames % 2 == 0 else green
    board.draw_image(0, 0, W, H, buf)
    frames += 1
    elapsed_frame = time.time() - ft
    sleep_time = 1/15 - elapsed_frame
    if sleep_time > 0:
        time.sleep(sleep_time)
elapsed = time.time() - t0
print(f"  Result: {frames} frames in {elapsed:.1f}s = {frames/elapsed:.1f} FPS")
input("  Press Enter for next test... ")

# Test 4: Animated gradient at 15fps
print("\nTEST 4: Animated gradient at 15fps (5 seconds)")
print("  Expected: Smooth gradient movement, no flicker")
print("  Watch the screen...")
t0 = time.time()
frames = 0
while time.time() - t0 < 5:
    ft = time.time()
    buf = make_gradient_frame(frames * 4)
    board.draw_image(0, 0, W, H, buf)
    frames += 1
    elapsed_frame = time.time() - ft
    sleep_time = 1/15 - elapsed_frame
    if sleep_time > 0:
        time.sleep(sleep_time)
elapsed = time.time() - t0
print(f"  Result: {frames} frames in {elapsed:.1f}s = {frames/elapsed:.1f} FPS")
input("  Press Enter for next test... ")

# Test 5: Animated gradient at max speed (no sleep)
print("\nTEST 5: Animated gradient at MAX speed (3 seconds)")
print("  Expected: Fast smooth movement, should match play_mp4.py quality")
print("  Watch the screen...")
t0 = time.time()
frames = 0
while time.time() - t0 < 3:
    buf = make_gradient_frame(frames * 4)
    board.draw_image(0, 0, W, H, buf)
    frames += 1
elapsed = time.time() - t0
print(f"  Result: {frames} frames in {elapsed:.1f}s = {frames/elapsed:.1f} FPS")

# Test 6: Measure draw_image timing precisely
print("\nTEST 6: Timing 20 draw_image calls")
timings = []
buf = make_gradient_frame(0)
for i in range(20):
    t_start = time.time()
    board.draw_image(0, 0, W, H, buf)
    t_end = time.time()
    timings.append((t_end - t_start) * 1000)

import statistics
print(f"  draw_image timing: mean={statistics.mean(timings):.2f}ms "
      f"stdev={statistics.stdev(timings):.2f}ms "
      f"min={min(timings):.2f}ms max={max(timings):.2f}ms")

print("\n" + "=" * 50)
print("Diagnostic complete. Please report:")
print("  - Which tests flickered?")
print("  - Was the flicker the same as the Live2D display?")
print("=" * 50)

board.cleanup()
