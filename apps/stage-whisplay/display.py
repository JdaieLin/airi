"""
LCD Display renderer for AIRI Whisplay.
Renders UI frames using PIL and sends RGB565 data to the Whisplay LCD.

The Whisplay LCD is 240x280 pixels, RGB565 color format.
UI layout:
  - Top 28px: Status bar (state + indicator)
  - Middle ~182px: Animated face
  - Bottom 70px: Chat text (last message)
"""

import math
import time
from enum import Enum
from typing import Optional

from PIL import Image, ImageDraw, ImageFont


class AppState(Enum):
    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    ERROR = "error"
    STARTING = "starting"


# Color palette (RGB tuples)
COLORS = {
    AppState.IDLE: {
        "bg": (30, 30, 40),
        "face": (255, 220, 180),
        "accent": (100, 200, 255),
        "text": (200, 200, 210),
        "status_bg": (40, 40, 55),
    },
    AppState.LISTENING: {
        "bg": (20, 35, 50),
        "face": (255, 220, 180),
        "accent": (255, 100, 100),
        "text": (220, 220, 230),
        "status_bg": (40, 20, 20),
    },
    AppState.PROCESSING: {
        "bg": (25, 25, 45),
        "face": (255, 220, 180),
        "accent": (255, 200, 50),
        "text": (200, 200, 210),
        "status_bg": (45, 40, 20),
    },
    AppState.SPEAKING: {
        "bg": (20, 40, 30),
        "face": (255, 220, 180),
        "accent": (100, 255, 150),
        "text": (200, 220, 200),
        "status_bg": (20, 45, 25),
    },
    AppState.ERROR: {
        "bg": (50, 20, 20),
        "face": (255, 200, 180),
        "accent": (255, 80, 80),
        "text": (255, 200, 200),
        "status_bg": (60, 20, 20),
    },
    AppState.STARTING: {
        "bg": (25, 25, 35),
        "face": (255, 220, 180),
        "accent": (150, 150, 255),
        "text": (180, 180, 200),
        "status_bg": (35, 35, 50),
    },
}

STATUS_TEXT = {
    AppState.IDLE: "Ready",
    AppState.LISTENING: "● Recording...",
    AppState.PROCESSING: "Thinking...",
    AppState.SPEAKING: "♪ Speaking...",
    AppState.ERROR: "Error",
    AppState.STARTING: "Starting...",
}


class DisplayRenderer:
    """Renders UI frames for the Whisplay LCD"""

    def __init__(self, width: int = 240, height: int = 280):
        self.width = width
        self.height = height
        self.frame_count = 0
        self._font = None
        self._font_small = None
        self._load_fonts()

    def _load_fonts(self):
        """Load fonts with CJK support fallback"""
        font_paths = [
            # Common CJK fonts on Debian/RPi
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
        for path in font_paths:
            try:
                self._font = ImageFont.truetype(path, 18)
                self._font_small = ImageFont.truetype(path, 14)
                return
            except (IOError, OSError):
                continue
        # Fallback to default
        self._font = ImageFont.load_default()
        self._font_small = ImageFont.load_default()

    def render_frame(
        self,
        state: AppState,
        chat_text: str = "",
        error_text: str = "",
    ) -> list[int]:
        """
        Render a full UI frame and return RGB565 pixel data.

        Args:
            state: Current application state
            chat_text: Text to display in the chat area
            error_text: Error message to display (only when state is ERROR)

        Returns:
            List of RGB565 pixel data bytes (high byte, low byte per pixel)
        """
        self.frame_count += 1
        colors = COLORS[state]
        img = Image.new("RGB", (self.width, self.height), colors["bg"])
        draw = ImageDraw.Draw(img)

        # Draw status bar
        self._draw_status_bar(draw, state, colors)

        # Draw face
        self._draw_face(draw, state, colors)

        # Draw chat/error text
        if state == AppState.ERROR and error_text:
            self._draw_text_area(draw, error_text, colors)
        elif chat_text:
            self._draw_text_area(draw, chat_text, colors)

        return self._image_to_rgb565(img)

    def _draw_status_bar(self, draw: ImageDraw.Draw, state: AppState, colors: dict):
        """Draw the top status bar"""
        bar_height = 28
        draw.rectangle(
            [0, 0, self.width - 1, bar_height - 1],
            fill=colors["status_bg"],
        )

        status = STATUS_TEXT[state]
        draw.text(
            (8, 5),
            status,
            fill=colors["accent"],
            font=self._font,
        )

        # Draw AIRI label on right
        draw.text(
            (self.width - 50, 5),
            "AIRI",
            fill=colors["text"],
            font=self._font,
        )

    def _draw_face(self, draw: ImageDraw.Draw, state: AppState, colors: dict):
        """Draw the animated face in the middle area"""
        # Face area: y=28 to y=210 (182px high), centered horizontally
        face_cy = 130  # Center Y of face
        face_cx = self.width // 2  # Center X

        t = self.frame_count * 0.15  # Animation time

        # Draw face background circle
        face_r = 65
        draw.ellipse(
            [face_cx - face_r, face_cy - face_r,
             face_cx + face_r, face_cy + face_r],
            fill=colors["face"],
            outline=colors["accent"],
            width=2,
        )

        # Draw blush (small pink circles on cheeks)
        blush_color = (255, 180, 180)
        blush_r = 12
        draw.ellipse(
            [face_cx - 45 - blush_r, face_cy + 8 - blush_r,
             face_cx - 45 + blush_r, face_cy + 8 + blush_r],
            fill=blush_color,
        )
        draw.ellipse(
            [face_cx + 45 - blush_r, face_cy + 8 - blush_r,
             face_cx + 45 + blush_r, face_cy + 8 + blush_r],
            fill=blush_color,
        )

        # Draw eyes based on state
        eye_y = face_cy - 12
        eye_left_x = face_cx - 22
        eye_right_x = face_cx + 22
        eye_color = (40, 40, 50)

        if state == AppState.IDLE:
            # Happy eyes (slightly squinted, gentle arc)
            blink = math.sin(t * 0.5) > 0.95  # Occasional blink
            if blink:
                # Closed eyes (horizontal lines)
                draw.line(
                    [eye_left_x - 8, eye_y, eye_left_x + 8, eye_y],
                    fill=eye_color, width=3,
                )
                draw.line(
                    [eye_right_x - 8, eye_y, eye_right_x + 8, eye_y],
                    fill=eye_color, width=3,
                )
            else:
                # Open eyes
                self._draw_eye(draw, eye_left_x, eye_y, eye_color)
                self._draw_eye(draw, eye_right_x, eye_y, eye_color)

        elif state == AppState.LISTENING:
            # Wide open eyes (alert)
            self._draw_eye(draw, eye_left_x, eye_y, eye_color, size=10)
            self._draw_eye(draw, eye_right_x, eye_y, eye_color, size=10)
            # Draw recording indicator (pulsing red dot)
            pulse = (math.sin(t * 2) + 1) / 2
            indicator_r = int(4 + pulse * 3)
            indicator_color = (255, int(50 + pulse * 50), int(50 + pulse * 50))
            draw.ellipse(
                [face_cx - indicator_r, face_cy - face_r - 15 - indicator_r,
                 face_cx + indicator_r, face_cy - face_r - 15 + indicator_r],
                fill=indicator_color,
            )

        elif state == AppState.PROCESSING:
            # Eyes looking up-right (thinking)
            offset_y = -4
            self._draw_eye(draw, eye_left_x + 3, eye_y + offset_y, eye_color)
            self._draw_eye(draw, eye_right_x + 3, eye_y + offset_y, eye_color)
            # Draw spinning dots around face
            for i in range(3):
                angle = t * 2 + i * (2 * math.pi / 3)
                dot_x = face_cx + int(face_r * 1.2 * math.cos(angle))
                dot_y = face_cy + int(face_r * 1.2 * math.sin(angle))
                dot_r = 4
                draw.ellipse(
                    [dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r],
                    fill=colors["accent"],
                )

        elif state == AppState.SPEAKING:
            # Happy squinted eyes
            draw.arc(
                [eye_left_x - 8, eye_y - 4, eye_left_x + 8, eye_y + 8],
                200, 340, fill=eye_color, width=3,
            )
            draw.arc(
                [eye_right_x - 8, eye_y - 4, eye_right_x + 8, eye_y + 8],
                200, 340, fill=eye_color, width=3,
            )

        elif state == AppState.ERROR:
            # X eyes
            for ex in [eye_left_x, eye_right_x]:
                draw.line(
                    [ex - 6, eye_y - 6, ex + 6, eye_y + 6],
                    fill=(200, 50, 50), width=3,
                )
                draw.line(
                    [ex + 6, eye_y - 6, ex - 6, eye_y + 6],
                    fill=(200, 50, 50), width=3,
                )

        elif state == AppState.STARTING:
            # Sleepy eyes (half closed)
            draw.arc(
                [eye_left_x - 8, eye_y - 2, eye_left_x + 8, eye_y + 6],
                200, 340, fill=eye_color, width=2,
            )
            draw.arc(
                [eye_right_x - 8, eye_y - 2, eye_right_x + 8, eye_y + 6],
                200, 340, fill=eye_color, width=2,
            )

        # Draw mouth based on state
        mouth_y = face_cy + 18
        mouth_color = (200, 80, 80)

        if state == AppState.IDLE:
            # Small happy smile
            draw.arc(
                [face_cx - 18, mouth_y - 8, face_cx + 18, mouth_y + 12],
                10, 170, fill=mouth_color, width=3,
            )

        elif state == AppState.LISTENING:
            # Small open circle (surprised)
            o_size = 8
            draw.ellipse(
                [face_cx - o_size, mouth_y - o_size,
                 face_cx + o_size, mouth_y + o_size],
                fill=mouth_color,
            )

        elif state == AppState.PROCESSING:
            # Wavy line (thinking)
            wave_offset = math.sin(t * 3) * 3
            draw.arc(
                [face_cx - 15, mouth_y - 4 + int(wave_offset),
                 face_cx + 15, mouth_y + 8 + int(wave_offset)],
                0, 180, fill=mouth_color, width=2,
            )

        elif state == AppState.SPEAKING:
            # Animated open mouth (changes size with speech)
            mouth_open = abs(math.sin(t * 4)) * 12 + 4
            draw.ellipse(
                [face_cx - 14, mouth_y - int(mouth_open / 2),
                 face_cx + 14, mouth_y + int(mouth_open / 2)],
                fill=mouth_color,
                outline=(150, 50, 50),
                width=2,
            )

        elif state == AppState.ERROR:
            # Frown
            draw.arc(
                [face_cx - 18, mouth_y, face_cx + 18, mouth_y + 20],
                190, 350, fill=mouth_color, width=3,
            )

        elif state == AppState.STARTING:
            # Neutral line
            draw.line(
                [face_cx - 12, mouth_y, face_cx + 12, mouth_y],
                fill=mouth_color, width=2,
            )

    def _draw_eye(
        self, draw: ImageDraw.Draw, cx: int, cy: int,
        color: tuple, size: int = 8,
    ):
        """Draw a single eye (filled circle with highlight)"""
        draw.ellipse(
            [cx - size, cy - size, cx + size, cy + size],
            fill=color,
        )
        # Eye highlight
        hl_size = max(2, size // 3)
        draw.ellipse(
            [cx - size + 2, cy - size + 2,
             cx - size + 2 + hl_size, cy - size + 2 + hl_size],
            fill=(255, 255, 255),
        )

    def _draw_text_area(self, draw: ImageDraw.Draw, text: str, colors: dict):
        """Draw text in the bottom area"""
        text_area_y = 210
        text_area_height = 70
        padding = 8

        # Semi-transparent background for text area
        draw.rectangle(
            [0, text_area_y, self.width - 1, text_area_y + text_area_height - 1],
            fill=colors["status_bg"],
        )

        # Word-wrap text to fit screen width
        wrapped = self._wrap_text(text, self.width - padding * 2)

        # Show last few lines that fit
        max_lines = 3
        lines = wrapped[-max_lines:] if len(wrapped) > max_lines else wrapped

        y = text_area_y + 4
        for line in lines:
            draw.text(
                (padding, y),
                line,
                fill=colors["text"],
                font=self._font_small,
            )
            y += 20

    def _wrap_text(self, text: str, max_width: int) -> list[str]:
        """Simple word wrapping for CJK and ASCII text"""
        lines = []
        current_line = ""

        for char in text:
            test_line = current_line + char
            # Estimate width: CJK chars ~14px, ASCII ~8px with font size 14
            width = sum(14 if ord(c) > 127 else 8 for c in test_line)
            if width > max_width and current_line:
                lines.append(current_line)
                current_line = char
            else:
                current_line = test_line
            if char == "\n":
                lines.append(current_line.rstrip("\n"))
                current_line = ""

        if current_line:
            lines.append(current_line)

        return lines if lines else [""]

    def _image_to_rgb565(self, img: Image.Image) -> list[int]:
        """Convert PIL Image to RGB565 byte list for LCD using fast numpy conversion"""
        try:
            import numpy as np
            arr = np.array(img, dtype=np.uint16)
            r = arr[:, :, 0]
            g = arr[:, :, 1]
            b = arr[:, :, 2]
            rgb565 = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
            # Interleave high and low bytes
            high = ((rgb565 >> 8) & 0xFF).astype(np.uint8)
            low = (rgb565 & 0xFF).astype(np.uint8)
            result = np.empty((self.height, self.width, 2), dtype=np.uint8)
            result[:, :, 0] = high
            result[:, :, 1] = low
            return result.flatten().tolist()
        except ImportError:
            # Fallback: slow per-pixel conversion
            pixel_data = []
            for y in range(self.height):
                for x in range(self.width):
                    r, g, b = img.getpixel((x, y))
                    rgb565 = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
                    pixel_data.extend([(rgb565 >> 8) & 0xFF, rgb565 & 0xFF])
            return pixel_data


class DisplayManager:
    """
    Manages the Whisplay LCD display.
    Wraps the WhisPlayBoard driver with high-level UI rendering.
    """

    def __init__(self, board, brightness: int = 60):
        self.board = board
        self.renderer = DisplayRenderer(board.LCD_WIDTH, board.LCD_HEIGHT)
        self.brightness = brightness
        self._current_state = AppState.STARTING
        self._chat_text = ""
        self._error_text = ""

    def init(self):
        """Initialize display"""
        self.board.set_backlight(self.brightness)
        self.update(AppState.STARTING)

    def update(
        self,
        state: Optional[AppState] = None,
        chat_text: Optional[str] = None,
        error_text: Optional[str] = None,
    ):
        """Update the display with new state/text"""
        if state is not None:
            self._current_state = state
        if chat_text is not None:
            self._chat_text = chat_text
        if error_text is not None:
            self._error_text = error_text

        frame_data = self.renderer.render_frame(
            self._current_state,
            self._chat_text,
            self._error_text,
        )
        self.board.draw_image(
            0, 0,
            self.board.LCD_WIDTH, self.board.LCD_HEIGHT,
            frame_data,
        )

    def update_led(self, state: AppState):
        """Update RGB LED color based on state"""
        led_colors = {
            AppState.IDLE: (0, 50, 100),
            AppState.LISTENING: (200, 0, 0),
            AppState.PROCESSING: (200, 150, 0),
            AppState.SPEAKING: (0, 200, 50),
            AppState.ERROR: (255, 0, 0),
            AppState.STARTING: (50, 50, 100),
        }
        r, g, b = led_colors.get(state, (0, 0, 0))
        self.board.set_rgb(r, g, b)

    def cleanup(self):
        """Turn off display and LED"""
        self.board.set_rgb(0, 0, 0)
        self.board.set_backlight(0)
