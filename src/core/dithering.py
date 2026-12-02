"""Ordered and error diffusion dithering for dots and reduced RGB palettes."""

import numpy as np

DITHER_MODES = ("none", "ordered", "floyd-steinberg", "atkinson")
PALETTES = ("truecolor", "216")

_BAYER = (np.array([
    [0, 8, 2, 10],
    [12, 4, 14, 6],
    [3, 11, 1, 9],
    [15, 7, 13, 5],
], dtype=np.float32) + 0.5) / 16 - 0.5

_KERNELS = {
    "floyd-steinberg": ((0, 1, 7 / 16), (1, -1, 3 / 16), (1, 0, 5 / 16), (1, 1, 1 / 16)),
    "atkinson": ((0, 1, 1 / 8), (0, 2, 1 / 8), (1, -1, 1 / 8), (1, 0, 1 / 8),
                 (1, 1, 1 / 8), (2, 0, 1 / 8)),
}


def _ordered_offsets(shape: tuple[int, int]) -> np.ndarray:
    rows, columns = shape
    return _BAYER[np.arange(rows)[:, None] % 4, np.arange(columns) % 4]


def _diffuse(values: np.ndarray, method: str, quantize) -> np.ndarray:
    height, width = values.shape
    kernel = _KERNELS[method]
    # Only this row and the next two can receive error. Padding clips the edges.
    def padded_row(index):
        return [0, *values[index].tolist(), 0, 0] if index < height else [0] * (width + 3)

    work = [padded_row(index) for index in range(3)]
    output = np.empty((height, width), dtype=np.uint8)
    for y in range(height):
        current = work[0]
        row = []
        for x in range(1, width + 1):
            original = current[x]
            value = quantize(original)
            row.append(value)
            error = original - value
            for dy, dx, weight in kernel:
                work[dy][x + dx] += error * weight
        output[y] = row
        work.pop(0)
        work.append(padded_row(y + 3))
    return output


def binary_mask(gray: np.ndarray, threshold: int, method: str) -> np.ndarray:
    if threshold in (0, 255):
        return gray > threshold
    if method == "ordered":
        spread = 2 * min(threshold, 255 - threshold)
        return gray > threshold + spread * _ordered_offsets(gray.shape)
    if method in _KERNELS:
        dots = _diffuse(gray, method, lambda value: 255 if value > threshold else 0)
        return dots.astype(bool)
    return gray > threshold


def reduce_colors(rgb: np.ndarray, palette: str, method: str) -> np.ndarray:
    if palette == "truecolor":
        return rgb
    step = 51
    if method in _KERNELS:
        def quantize(value):
            return step * max(0, min(5, int(value / step + 0.5)))

        return np.stack([_diffuse(rgb[:, :, c], method, quantize) for c in range(3)], axis=-1)

    scaled = rgb.astype(np.float32) / step
    if method == "ordered":
        scaled += _ordered_offsets(rgb.shape[:2])[:, :, None]
    return (step * np.clip(np.floor(scaled + 0.5), 0, 5)).astype(np.uint8)
