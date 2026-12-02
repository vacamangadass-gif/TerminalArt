"""Fit character art to a playback window in pixel coordinates."""

from dataclasses import dataclass

import numpy as np
from PIL import Image

from core.cell_frame import GridSize
from core.char_mapper import CharMapper
from core.rasterizer import FrameRasterizer


@dataclass(frozen=True, slots=True)
class PlayerViewport:
    width: int
    height: int
    cell_width: int = 6
    column_gap: int = 0
    row_gap: int = 0
    fill: bool = False


def _center_crop(pixels: np.ndarray, width: int, height: int) -> np.ndarray:
    source_h, source_w = pixels.shape[:2]
    crop_w = max(1, min(source_w, round(source_h * width / height)))
    crop_h = max(1, min(source_h, round(source_w * height / width)))
    x, y = (source_w - crop_w) // 2, (source_h - crop_h) // 2
    return pixels[y:y + crop_h, x:x + crop_w]


def render_viewport(pixels: np.ndarray, mapper: CharMapper, viewport: PlayerViewport) -> Image.Image:
    span = mapper.column_span
    # An even height keeps the two halves of a block equally tall.
    cell_height = 2 * ((3 * viewport.cell_width + 3) // 4)
    pitch_x = viewport.cell_width + viewport.column_gap
    pitch_y = cell_height + viewport.row_gap
    columns, rows = viewport.width // pitch_x, viewport.height // pitch_y
    if columns < span or rows < 1:
        return Image.new("RGB", (1, 1))

    if viewport.fill:
        grid = GridSize(columns // span, rows, span)
        pixels = _center_crop(pixels, grid.terminal_columns * pitch_x, grid.rows * pitch_y)
    else:
        grid = GridSize.fit(pixels.shape, columns, rows, span, cell_aspect=pitch_x / pitch_y)

    rasterizer = FrameRasterizer(grid, viewport.cell_width, cell_height=cell_height, font_scale=1.0)
    rgb = rasterizer.render(mapper.render(pixels, grid))
    if viewport.column_gap or viewport.row_gap:
        gap_x = viewport.column_gap * span
        gap_y = viewport.row_gap
        tiles = rgb.reshape(grid.rows, cell_height, grid.columns, rasterizer.cell_width, 3)
        padded = np.pad(tiles, ((0, 0), (gap_y // 2, gap_y - gap_y // 2), (0, 0),
                                (gap_x // 2, gap_x - gap_x // 2), (0, 0)))
        rgb = padded.reshape(grid.rows * pitch_y, grid.terminal_columns * pitch_x, 3)
    return Image.fromarray(rgb)
