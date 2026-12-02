"""Map RGB media to a reusable grid of character cells."""

from dataclasses import dataclass

import cv2
import numpy as np

from core.cell_frame import CellFrame, GridSize
from core.dithering import DITHER_MODES, PALETTES, binary_mask, reduce_colors

CHAR_SETS = {
    "classic": {"name": "经典密度风", "chars": " .:-=+*#%@"},
    "contour": {"name": "轮廓增强", "chars": " .:-=+*#%@|/\\"},
    "minimal": {"name": "极简线条风", "chars": "./\\|*"},
    "matrix": {"name": "数字矩阵风", "chars": "01"},
    "ink": {"name": "书法笔触风", "chars": "丶丿丨乀"},
    "vintage": {"name": "复古打印风", "chars": "@%#*+=-:. "},
    "dot": {"name": "点阵风格", "chars": " *"},
}

_BRAILLE_BITS = np.array([[1, 8], [2, 16], [4, 32], [64, 128]], dtype=np.uint8)


@dataclass(frozen=True, slots=True)
class RenderOptions:
    mode: str = "A"
    style: str = "classic"
    dot_mode: bool = False
    threshold: int = 128
    dither: str | None = None
    palette: str = "truecolor"

    def __post_init__(self):
        if self.mode not in ("A", "B", "C", "D"):
            raise ValueError(f"未知模式 {self.mode}")
        if self.style not in CHAR_SETS:
            raise ValueError(f"未知风格 {self.style}")
        if not 0 <= self.threshold <= 255:
            raise ValueError("阈值必须介于 0 和 255 之间")
        if self.dither is not None and self.dither not in DITHER_MODES:
            raise ValueError(f"未知抖动算法 {self.dither}")
        if self.palette not in PALETTES:
            raise ValueError(f"未知调色板 {self.palette}")

    def mapper(self, width: int | None = 120, max_lines: int = 0) -> "CharMapper":
        if self.mode == "A":
            return ModeA_ASCII(width, max_lines, self.style, self.threshold, self.dither or "none")
        if self.mode == "B":
            return ModeB_Color(width, max_lines, self.dot_mode, self.threshold,
                               self.dither or "none", self.palette)
        if self.mode == "C":
            return ModeC_HalfBlock(width, max_lines, self.dither or "none", self.palette)
        return ModeD_Braille(width, max_lines, self.threshold, self.dither or "ordered")


def _resize(frame: np.ndarray, width: int, height: int) -> np.ndarray:
    source_h, source_w = frame.shape[:2]
    method = cv2.INTER_AREA if width <= source_w and height <= source_h else cv2.INTER_LINEAR
    return cv2.resize(frame, (width, height), interpolation=method)


def _tone(frame: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)


def _codepoints(characters: str) -> np.ndarray:
    return np.array([ord(character) for character in characters], dtype=np.uint32)


class CharMapper:
    column_span = 1

    def __init__(self, width: int | None = 120, max_lines: int = 0):
        self.width = width
        self.max_lines = max_lines

    def grid_for(self, shape) -> GridSize:
        return GridSize.fit(shape, self.width, self.max_lines, self.column_span)

    def frame_to_str(self, frame: np.ndarray) -> str:
        return self.render(frame).to_ansi()

    def render(self, frame: np.ndarray, grid: GridSize | None = None) -> CellFrame:
        raise NotImplementedError


class ModeA_ASCII(CharMapper):
    def __init__(self, width: int | None = 120, max_lines: int = 0,
                 style: str = "classic", threshold: int = 128, dither: str = "none"):
        super().__init__(width, max_lines)
        if style not in CHAR_SETS:
            raise ValueError(f"未知风格 {style}")
        self.style = style
        self.threshold = threshold
        self.dither = dither
        self.column_span = 2 if style == "ink" else 1
        ramp = CHAR_SETS["classic" if style == "contour" else style]["chars"]
        self._ramp = _codepoints(ramp)

    @property
    def style_name(self) -> str:
        return CHAR_SETS[self.style]["name"]

    @staticmethod
    def available_styles() -> list[dict]:
        return [{"key": key, **style} for key, style in CHAR_SETS.items()]

    def _density(self, gray: np.ndarray) -> np.ndarray:
        ramp_index = (gray.astype(np.uint16) * (len(self._ramp) - 1) + 127) // 255
        return self._ramp[ramp_index]

    def _contours(self, frame: np.ndarray, grid: GridSize) -> np.ndarray:
        gray = _tone(_resize(frame, grid.columns * 2, grid.rows * 2)).astype(np.int16)
        tl, tr = gray[0::2, 0::2], gray[0::2, 1::2]
        bl, br = gray[1::2, 0::2], gray[1::2, 1::2]
        mean = ((tl + tr + bl + br + 2) // 4).astype(np.uint8)
        dx, dy = tr + br - tl - bl, bl + br - tl - tr
        horizontal, vertical = np.abs(dx), np.abs(dy)
        edges = (np.maximum(horizontal, vertical) >= 112) & (mean > 25) & (mean < 232)
        diagonal = np.where((dx >= 0) == (dy >= 0), ord("/"), ord("\\"))
        strokes = np.where(horizontal > 2 * vertical, ord("|"),
                           np.where(vertical > 2 * horizontal, ord("-"), diagonal))
        return np.where(edges, strokes, self._density(mean)).astype(np.uint32)

    def render(self, frame: np.ndarray, grid: GridSize | None = None) -> CellFrame:
        grid = grid or self.grid_for(frame.shape)
        if self.style == "contour":
            return CellFrame(grid, self._contours(frame, grid))

        gray = _tone(_resize(frame, grid.columns, grid.rows))
        if self.style == "dot":
            mask = binary_mask(gray, self.threshold, self.dither)
            return CellFrame(grid, np.where(mask, self._ramp[1], self._ramp[0]))
        return CellFrame(grid, self._density(gray))


class ModeB_Color(CharMapper):
    def __init__(self, width: int | None = 120, max_lines: int = 0,
                 dot_mode: bool = False, threshold: int = 128, dither: str = "none",
                 palette: str = "truecolor"):
        super().__init__(width, max_lines)
        self.dot_mode = dot_mode
        self.threshold = threshold
        self.dither = dither
        self.palette = palette

    def render(self, frame: np.ndarray, grid: GridSize | None = None) -> CellFrame:
        grid = grid or self.grid_for(frame.shape)
        small = _resize(frame, grid.columns, grid.rows)
        colors = reduce_colors(small, self.palette, self.dither)
        if self.dot_mode:
            mask = binary_mask(_tone(small), self.threshold, self.dither)
            glyphs = np.where(mask, ord("*"), ord(" ")).astype(np.uint32)
            return CellFrame(grid, glyphs, np.where(mask[:, :, None], colors, 0))
        glyphs = np.full((grid.rows, grid.columns), ord("█"), dtype=np.uint32)
        return CellFrame(grid, glyphs, colors, layout="full")


class ModeC_HalfBlock(CharMapper):
    def __init__(self, width: int | None = 120, max_lines: int = 0,
                 dither: str = "none", palette: str = "truecolor"):
        super().__init__(width, max_lines)
        self.dither = dither
        self.palette = palette

    def render(self, frame: np.ndarray, grid: GridSize | None = None) -> CellFrame:
        grid = grid or self.grid_for(frame.shape)
        small = _resize(frame, grid.columns, grid.rows * 2)
        colors = reduce_colors(small, self.palette, self.dither)
        glyphs = np.full((grid.rows, grid.columns), ord("▀"), dtype=np.uint32)
        return CellFrame(grid, glyphs, colors[0::2], colors[1::2], layout="half")


class ModeD_Braille(CharMapper):
    def __init__(self, width: int | None = 120, max_lines: int = 0,
                 threshold: int = 128, dither: str | bool = "ordered"):
        super().__init__(width, max_lines)
        self.threshold = threshold
        self.dither = ("ordered" if dither else "none") if isinstance(dither, bool) else dither

    def render(self, frame: np.ndarray, grid: GridSize | None = None) -> CellFrame:
        grid = grid or self.grid_for(frame.shape)
        small = _resize(frame, grid.columns * 2, grid.rows * 4)
        mask = binary_mask(_tone(small), self.threshold, self.dither)
        blocks = mask.reshape(grid.rows, 4, grid.columns, 2).transpose(0, 2, 1, 3)

        offsets = np.sum(blocks * _BRAILLE_BITS, axis=(2, 3), dtype=np.uint32)
        glyphs = np.where(offsets == 0, ord(" "), 0x2800 + offsets)
        samples = small.reshape(grid.rows, 4, grid.columns, 2, 3).transpose(0, 2, 1, 3, 4)
        sums = np.sum(samples * blocks[..., None], axis=(2, 3), dtype=np.uint16)
        counts = np.sum(blocks, axis=(2, 3), dtype=np.uint8)[..., None]
        colors = ((sums + counts // 2) // np.maximum(1, counts)).astype(np.uint8)
        return CellFrame(grid, glyphs, colors)


def create_mapper(mode: str, width: int | None, max_lines: int = 0,
                  style: str = "classic", dot_mode: bool = False, threshold: int = 128,
                  dither: str | None = None, palette: str = "truecolor") -> CharMapper:
    return RenderOptions(mode, style, dot_mode, threshold, dither, palette).mapper(width, max_lines)
