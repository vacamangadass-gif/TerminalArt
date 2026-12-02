"""Rendering controls shared by GUI preview, terminal playback and export."""

import tkinter as tk
from tkinter import ttk

from core.char_mapper import CHAR_SETS, RenderOptions

_MODES = {
    "A": "A  ASCII 字符",
    "B": "B  全块彩色",
    "C": "C  半块彩色",
    "D": "D  盲文点阵",
}
_DITHER = {
    "auto": "默认",
    "none": "关闭",
    "ordered": "Bayer 有序",
    "floyd-steinberg": "Floyd–Steinberg",
    "atkinson": "Atkinson",
}
_PALETTES = {"truecolor": "24 位真彩色", "216": "216 色"}


class RenderControls(ttk.Frame):
    def __init__(self, parent, on_change):
        super().__init__(parent, style="Panel.TFrame")
        self._on_change = on_change
        self.mode = tk.StringVar(self, _MODES["C"])
        self.style = tk.StringVar(self, CHAR_SETS["contour"]["name"])
        self.dot = tk.BooleanVar(self, False)
        self.threshold = tk.DoubleVar(self, 128)
        self.dither = tk.StringVar(self, _DITHER["auto"])
        self.palette = tk.StringVar(self, _PALETTES["truecolor"])
        self.columns = tk.DoubleVar(self, 120)
        self.fps = tk.DoubleVar(self, 30)
        self.loop = tk.BooleanVar(self, True)

        self.columnconfigure(0, weight=1)
        self._choice(0, "渲染方式", self.mode, _MODES.values())
        self._style = self._choice(1, "ASCII 风格", self.style,
                                   [style["name"] for style in CHAR_SETS.values()])
        self._palette = self._choice(2, "调色板", self.palette, _PALETTES.values())
        self._dot = ttk.Checkbutton(self, text="彩色点阵", variable=self.dot,
                                    command=self._changed, style="Panel.TCheckbutton")
        self._dot.grid(row=3, column=0, sticky="w", pady=(0, 8))
        self._dither = self._choice(4, "抖动", self.dither, _DITHER.values())
        self._threshold = self._slider(5, "亮度阈值", self.threshold, 0, 255)
        self._slider(6, "终端列数", self.columns, 20, 400)
        self._slider(7, "帧率上限", self.fps, 1, 60, " FPS")
        ttk.Checkbutton(self, text="循环播放", variable=self.loop,
                        style="Panel.TCheckbutton").grid(row=8, column=0, sticky="w")
        self._update_visibility()

    def _choice(self, row: int, label: str, variable, values):
        frame = ttk.Frame(self, style="Panel.TFrame")
        frame.grid(row=row, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(frame, text=label, style="Panel.TLabel").pack(anchor="w", pady=(0, 3))
        combo = ttk.Combobox(frame, textvariable=variable, values=tuple(values), state="readonly")
        combo.pack(fill="x")
        combo.bind("<<ComboboxSelected>>", self._changed)
        return frame

    def _slider(self, row: int, label: str, variable, low: int, high: int, suffix=""):
        frame = ttk.Frame(self, style="Panel.TFrame")
        frame.grid(row=row, column=0, sticky="ew", pady=(0, 8))
        title = ttk.Frame(frame, style="Panel.TFrame")
        title.pack(fill="x")
        ttk.Label(title, text=label, style="Panel.TLabel").pack(side="left")
        value = ttk.Label(title, text=f"{round(variable.get())}{suffix}", style="Detail.TLabel")
        value.pack(side="right")

        def change(number):
            value.configure(text=f"{round(float(number))}{suffix}")
            if variable is not self.fps:
                self._on_change()

        ttk.Scale(frame, from_=low, to=high, variable=variable, command=change).pack(fill="x")
        return frame

    def settings(self) -> RenderOptions:
        mode = next(key for key, label in _MODES.items() if self.mode.get() == label)
        style = next(key for key, label in CHAR_SETS.items() if self.style.get() == label["name"])
        algorithm = next(key for key, label in _DITHER.items() if self.dither.get() == label)
        palette = next(key for key, label in _PALETTES.items() if self.palette.get() == label)
        return RenderOptions(mode, style, self.dot.get(), round(self.threshold.get()),
                             None if algorithm == "auto" else algorithm, palette)

    def _changed(self, _event=None):
        self._update_visibility()
        self._on_change()

    def _update_visibility(self):
        options = self.settings()
        dots = (options.mode == "D" or (options.mode == "A" and options.style == "dot")
                or (options.mode == "B" and options.dot_mode))
        color = options.mode in ("B", "C")
        for widget, visible in ((self._style, options.mode == "A"), (self._palette, color),
                                (self._dot, options.mode == "B"), (self._threshold, dots),
                                (self._dither, dots or (color and options.palette == "216"))):
            if visible:
                widget.grid()
            else:
                widget.grid_remove()
