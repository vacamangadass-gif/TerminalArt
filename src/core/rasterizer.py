"""Rasterize character cells for playback, preview, and encoding."""

from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from core.cell_frame import CellFrame, GridSize

_BRAILLE_DOTS = ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (0, 3), (1, 3))
_WHITE = np.full(3, 255, dtype=np.uint8)
_INK_STROKES = {
    "丶": ((0.32, 0.30), (0.62, 0.57), (0.67, 0.70)),
    "丿": ((0.69, 0.17), (0.59, 0.52), (0.38, 0.77), (0.23, 0.85)),
    "丨": ((0.51, 0.15), (0.48, 0.54), (0.49, 0.87)),
    "乀": ((0.31, 0.24), (0.49, 0.50), (0.64, 0.68), (0.81, 0.76)),
}


@lru_cache(maxsize=16)
def _monospace_font(size: int):
    for name in ("consola.ttf", "DejaVuSansMono.ttf", "Menlo.ttc", "cour.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


@lru_cache(maxsize=2048)
def _glyph_mask(codepoint: int, width: int, height: int, font_scale: float) -> np.ndarray:
    character = chr(codepoint)
    if character in (" ", "\u00a0"):
        return np.zeros((height, width), dtype=np.uint8)
    if character in ("█", "▀", "▄"):
        mask = np.zeros((height, width), dtype=np.uint8)
        if character == "█":
            mask.fill(255)
        elif character == "▀":
            mask[:height // 2] = 255
        else:
            mask[height // 2:] = 255
        return mask

    # Draw oversampled masks so that small export cells retain soft glyph edges.
    w, h = width * 4, height * 4
    canvas = Image.new("L", (w, h))
    draw = ImageDraw.Draw(canvas)
    if 0x2800 <= codepoint <= 0x28ff:
        bits = codepoint - 0x2800
        radius = min(w / 2, h / 4) * 0.33
        for bit, (column, row) in enumerate(_BRAILLE_DOTS):
            if bits & (1 << bit):
                x, y = (column + 0.5) * w / 2, (row + 0.5) * h / 4
                draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
    elif character in _INK_STROKES:
        points = [(x * w, y * h) for x, y in _INK_STROKES[character]]
        draw.line(points, fill=255, width=max(1, w // 9), joint="curve")
    else:
        font = _monospace_font(round(h * font_scale))
        left, _, right, _ = font.getbbox(character, anchor="ls")
        ascent, descent = font.getmetrics()
        draw.text(((w - right - left) / 2, (h - ascent - descent) / 2 + ascent),
                  character, fill=255, font=font, anchor="ls")
    return np.asarray(canvas.resize((width, height), Image.Resampling.LANCZOS))


class FrameRasterizer:
    def __init__(self, grid: GridSize, cell_width: int = 8, *, cell_height: int | None = None,
                 font_scale: float = 0.85):
        self.grid = grid
        self.cell_width = cell_width * grid.column_span
        self.cell_height = cell_width * 2 if cell_height is None else cell_height
        self.width = grid.columns * self.cell_width
        self.height = grid.rows * self.cell_height
        self._font_scale = font_scale

    def render(self, frame: CellFrame) -> np.ndarray:
        if frame.grid != self.grid:
            raise ValueError("字符帧尺寸发生变化")
        if frame.layout == "full":
            return cv2.resize(frame.foreground, (self.width, self.height),
                              interpolation=cv2.INTER_NEAREST)
        if frame.layout == "half":
            colors = np.empty((self.grid.rows * 2, self.grid.columns, 3), dtype=np.uint8)
            colors[0::2], colors[1::2] = frame.foreground, frame.background
            return cv2.resize(colors, (self.width, self.height), interpolation=cv2.INTER_NEAREST)
        return self._rasterize_glyphs(frame)

    def _rasterize_glyphs(self, frame: CellFrame) -> np.ndarray:
        codes, indices = np.unique(frame.glyphs, return_inverse=True)
        indices = indices.reshape(frame.glyphs.shape)
        atlas = np.stack([_glyph_mask(int(code), self.cell_width, self.cell_height, self._font_scale)
                          for code in codes])
        if frame.foreground is None and frame.background is None:
            gray = atlas[indices].transpose(0, 2, 1, 3).reshape(self.height, self.width)
            return cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)

        rgb = np.empty((self.height, self.width, 3), dtype=np.uint8)
        # Blend a few rows at a time to bound the higher precision scratch buffers.
        for start in range(0, self.grid.rows, 8):
            stop = min(start + 8, self.grid.rows)
            alpha = atlas[indices[start:stop]][..., None].astype(np.uint16)
            fg = (_WHITE if frame.foreground is None else
                  frame.foreground[start:stop, :, None, None, :])
            tiles = alpha * fg
            if frame.background is not None:
                tiles += (255 - alpha) * frame.background[start:stop, :, None, None, :]
            band = ((tiles + 127) // 255).astype(np.uint8)
            rgb[start * self.cell_height:stop * self.cell_height] = (
                band.transpose(0, 2, 1, 3, 4).reshape(-1, self.width, tiles.shape[-1])
            )
        return rgb
