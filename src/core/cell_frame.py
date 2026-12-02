"""Character cells shared by terminal, desktop preview and file export."""

from dataclasses import dataclass
from collections.abc import Iterator
from typing import Literal

import numpy as np

RGB = tuple[int, int, int]
RESET = "\x1b[0m"


@dataclass(frozen=True, slots=True)
class GridSize:
    columns: int
    rows: int
    column_span: int = 1

    @property
    def terminal_columns(self) -> int:
        return self.columns * self.column_span

    @classmethod
    def fit(cls, shape, max_columns: int | None, max_rows: int, column_span: int,
            *, cell_aspect: float = 0.5):
        height, width = shape[:2]
        rows_per_cell = height / width * column_span * cell_aspect
        columns = max_columns // column_span if max_columns is not None else None
        if columns is not None and columns < 1:
            raise ValueError(f"该风格至少需要 {column_span} 个终端列")
        if max_rows and (columns is None or columns * rows_per_cell > max_rows):
            fitted = max(1, round(max_rows / rows_per_cell))
            return cls(min(fitted, columns) if columns is not None else fitted,
                       max_rows, column_span)
        if columns is None:
            raise ValueError("需要指定字符宽度或高度")
        return cls(columns, max(1, round(columns * rows_per_cell)), column_span)


@dataclass(slots=True, eq=False)
class CellFrame:
    grid: GridSize
    glyphs: np.ndarray
    foreground: np.ndarray | None = None
    background: np.ndarray | None = None
    layout: Literal["glyph", "full", "half"] = "glyph"

    def text_row(self, row: int) -> str:
        return self.glyphs[row].astype("<u4", copy=False).tobytes().decode("utf-32-le")

    def to_text(self) -> str:
        return "\n".join(self.text_row(row) for row in range(self.grid.rows))

    def color_runs(self, row: int) -> Iterator[tuple[str, RGB | None, RGB | None]]:
        text = self.text_row(row)
        fg = None if self.foreground is None else self.foreground[row]
        bg = None if self.background is None else self.background[row]
        if fg is None and bg is None:
            yield text, None, None
            return

        changes = np.zeros(len(text) - 1, dtype=bool)
        for colors in (fg, bg):
            if colors is not None:
                changes |= np.any(colors[1:] != colors[:-1], axis=1)
        stops = (np.flatnonzero(changes) + 1).tolist()
        stops.append(len(text))
        start = 0
        for stop in stops:
            front = tuple(fg[start].tolist()) if fg is not None else None
            back = tuple(bg[start].tolist()) if bg is not None else None
            yield text[start:stop], front, back
            start = stop

    def ansi_row(self, row: int) -> str:
        if self.foreground is None and self.background is None:
            return self.text_row(row)

        parts = []
        previous_fg = previous_bg = None
        for text, fg, bg in self.color_runs(row):
            params = []
            if fg is not None and fg != previous_fg and text.strip(" "):
                params.append(f"38;2;{fg[0]};{fg[1]};{fg[2]}")
                previous_fg = fg
            if bg is not None and bg != previous_bg:
                params.append(f"48;2;{bg[0]};{bg[1]};{bg[2]}")
                previous_bg = bg
            if params:
                parts.append(f"\x1b[{';'.join(params)}m")
            parts.append(text)
        if previous_fg is not None or previous_bg is not None:
            parts.append(RESET)
        return "".join(parts)

    def to_ansi(self) -> str:
        return "\n".join(self.ansi_row(row) for row in range(self.grid.rows))

    def changed_rows(self, previous: "CellFrame") -> list[int]:
        changed = np.any(self.glyphs != previous.glyphs, axis=1)
        for colors, previous_colors in ((self.foreground, previous.foreground),
                                         (self.background, previous.background)):
            if colors is not None and previous_colors is not None:
                changed |= np.any(colors != previous_colors, axis=(1, 2))
            elif colors is not previous_colors:
                return list(range(self.grid.rows))
        return np.flatnonzero(changed).tolist()
