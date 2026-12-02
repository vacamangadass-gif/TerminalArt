"""HTML output and a compatibility adapter for saved ANSI frames."""

from collections.abc import Iterable
from html import escape
import re
from typing import TextIO

import numpy as np

from core.cell_frame import CellFrame, GridSize, RGB

_SGR = re.compile(r"\x1b\[([\d;]*)m")
_HTML_HEAD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>TerminalArt</title>
<style>
  body { background: #000; color: #fff; }
  pre { font-family: "Cascadia Mono", Consolas, monospace; line-height: 1.2; }
  hr { border: 0; border-top: 1px solid #333; }
</style></head><body>
"""


def strip_ansi(text: str) -> str:
    return _SGR.sub("", text)


def _ansi_runs(text: str):
    foreground = background = None
    offset = 0
    for match in _SGR.finditer(text):
        if match.start() > offset:
            yield text[offset:match.start()], foreground, background
        params = [int(value or 0) for value in match[1].split(";")]
        index = 0
        while index < len(params):
            value = params[index]
            if value in (38, 48) and params[index + 1:index + 2] == [2]:
                channels = params[index + 2:index + 5]
                if len(channels) == 3 and all(0 <= channel <= 255 for channel in channels):
                    if value == 38:
                        foreground = tuple(channels)
                    else:
                        background = tuple(channels)
                index += 5
                continue
            if value in (0, 39):
                foreground = None
            if value in (0, 49):
                background = None
            index += 1
        offset = match.end()
    if offset < len(text):
        yield text[offset:], foreground, background


def ansi_to_cells(text: str, grid: GridSize | None = None) -> CellFrame:
    if grid is None:
        lines = strip_ansi(text).split("\n")
        grid = GridSize(max(1, *(len(line) for line in lines)), len(lines))
    glyphs = np.full((grid.rows, grid.columns), ord(" "), dtype=np.uint32)
    fg = np.full((*glyphs.shape, 3), 255, dtype=np.uint8)
    bg = np.zeros_like(fg)
    row = column = 0
    for run, front, back in _ansi_runs(text):
        for index, line in enumerate(run.split("\n")):
            if index:
                row += 1
                column = 0
            if row >= grid.rows:
                break
            stop = min(grid.columns, column + len(line))
            length = stop - column
            if length > 0:
                glyphs[row, column:stop] = [ord(character) for character in line[:length]]
                if front is not None:
                    fg[row, column:stop] = front
                if back is not None:
                    bg[row, column:stop] = back
            column = stop
    return CellFrame(grid, glyphs, fg, bg)


def _span(text: str, fg: RGB | None, bg: RGB | None) -> str:
    style = []
    if fg is not None:
        style.append(f"color:rgb{fg}")
    if bg is not None:
        style.append(f"background-color:rgb{bg}")
    text = escape(text)
    return f'<span style="{";".join(style)}">{text}</span>' if style else text


def write_html(stream: TextIO, frames: Iterable[CellFrame | str]):
    stream.write(_HTML_HEAD)
    for index, frame in enumerate(frames):
        if index:
            stream.write("<hr>\n")
        stream.write("<pre>")
        if isinstance(frame, str):
            stream.writelines(_span(*run) for run in _ansi_runs(frame))
        else:
            for row in range(frame.grid.rows):
                if row:
                    stream.write("\n")
                stream.writelines(_span(*run) for run in frame.color_runs(row))
        stream.write("</pre>\n")
    stream.write("</body></html>\n")


def ansi_to_html(ansi_text: str) -> str:
    from io import StringIO

    stream = StringIO()
    write_html(stream, (ansi_text,))
    return stream.getvalue()
