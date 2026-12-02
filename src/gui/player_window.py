"""Play character art in a resizable black window."""

from concurrent.futures import Future, ThreadPoolExecutor
from itertools import chain
from pathlib import Path
import sys
from threading import Event, Thread
import tkinter as tk
from tkinter import ttk

import numpy as np
from PIL import Image, ImageTk

from core.audio import PlaybackAudio
from core.char_mapper import RenderOptions
from core.media_decoder import MediaDecoder
from core.playback import media_timeline, play_timeline
from gui.player_viewport import PlayerViewport, render_viewport
from gui.theme import MUTED, apply_theme
from gui.window_geometry import fit_video_size

if sys.platform == "win32":
    from gui import windows_window
else:
    windows_window = None


class PlayerWindow:
    def __init__(self, source: str, options: RenderOptions, *, fps_limit: float = 30.0,
                 loop: bool = True, audio_enabled: bool = True, parent_stop: Event | None = None):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(f"TerminalArt · {Path(source).name}")
        self.root.configure(background="black")
        apply_theme(self.root)

        self.fit = tk.StringVar(self.root, "适应")
        self.cell_width = tk.IntVar(self.root, 6)
        self.column_gap = tk.IntVar(self.root, 0)
        self.row_gap = tk.IntVar(self.root, 0)

        self._fullscreen = False
        self._opened = False
        self._closing = False
        self._aspect_lock = None
        self._compact_toolbar = False
        self._stop = Event()
        self._parent_stop = parent_stop
        self._error: str | None = None
        self._source_size: tuple[int, int] | None = None
        self._latest: np.ndarray | None = None
        self._requested_frame: np.ndarray | None = None
        self._requested_viewport: PlayerViewport | None = None
        self._photo = None

        self._mapper = options.mapper()
        self._renderer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="terminalart-draw")
        self._drawing: Future[Image.Image] | None = None
        self._decoder = Thread(target=self._play, name="terminalart-playback",
                               args=(source, fps_limit, loop, audio_enabled))
        self._build()
        self._decoder.start()
        self.root.after(0, self._poll)

    def _build(self):
        self._toolbar = ttk.Frame(self.root, style="Panel.TFrame", padding=(12, 8))
        self._toolbar.pack(side="bottom", fill="x")
        self._full_controls = ttk.Frame(self._toolbar, style="Panel.TFrame")
        self._full_controls.pack(fill="x")
        ttk.Combobox(self._full_controls, values=("适应", "铺满"), textvariable=self.fit,
                     state="readonly", width=6).pack(side="left", padx=(0, 10))
        controls = (("字格", self.cell_width, 4, 16), ("字距", self.column_gap, 0, 6),
                    ("行距", self.row_gap, 0, 6))
        for text, variable, minimum, maximum in controls:
            ttk.Label(self._full_controls, style="Panel.TLabel", text=text).pack(side="left")
            ttk.Spinbox(self._full_controls, from_=minimum, to=maximum, width=3, state="readonly",
                        textvariable=variable).pack(side="left", padx=(4, 10))
        ttk.Button(self._full_controls, text="全屏", command=self.toggle_fullscreen).pack(side="right")
        self._settings_button = ttk.Menubutton(self._toolbar, text="设置")
        settings = tk.Menu(self._settings_button, tearoff=False)
        self._settings_button.configure(menu=settings)
        menu_controls = [("画面", self.fit, ("适应", "铺满"))]
        menu_controls.extend((label, variable, range(low, high + 1))
                             for label, variable, low, high in controls)
        for label, variable, values in menu_controls:
            choices = tk.Menu(settings, tearoff=False)
            for value in values:
                choices.add_radiobutton(label=str(value), value=value, variable=variable)
            settings.add_cascade(label=label, menu=choices)
        settings.add_command(label="全屏", command=self.toggle_fullscreen)

        self.canvas = tk.Canvas(self.root, bg="black", highlightthickness=0, borderwidth=0)
        self.canvas.pack(fill="both", expand=True)
        self._picture = self.canvas.create_image(0, 0)
        self._caption = self.canvas.create_text(0, 0, text="正在读取媒体…", fill=MUTED)
        self.canvas.bind("<Configure>", self._center)
        self.canvas.bind("<Double-Button-1>", self._toggle_from_event)
        self.root.bind("<F11>", self._toggle_from_event)
        self.root.bind("<Escape>", self._escape)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def _play(self, source: str, fps_limit: float, loop: bool, audio_enabled: bool):
        try:
            with MediaDecoder(source) as decoder:
                read_track = media_timeline(decoder)
                first_pass = read_track()
                first = next(first_pass, None)
                if first is None:
                    raise ValueError("无法从源文件解码任何帧")
                pixels = first[2]
                self._source_size = pixels.shape[1], pixels.shape[0]
                self._publish_frame(pixels)
                initial = chain((first,), first_pass)

                def frames():
                    nonlocal initial
                    if initial is None:
                        return read_track()
                    track, initial = initial, None
                    return track

                fps = decoder.output_fps(fps_limit)
                kind = decoder.media_type
                audio_source = decoder if audio_enabled and kind == "video" else None
                if not self._stop.is_set():
                    with PlaybackAudio(audio_source, stop=self._stop) as audio:
                        play_timeline(frames, fps=fps, loop=loop and kind != "image",
                                      stop=self._stop, audio=audio, present=self._publish_frame)
        except Exception as error:
            self._error = str(error)

    def _publish_frame(self, pixels: np.ndarray):
        self._latest = pixels

    def _open_window(self):
        self.root.update_idletasks()
        self._full_toolbar_width = self._toolbar.winfo_reqwidth()
        self._toolbar_height = max(self._toolbar.winfo_reqheight(),
                                   self._settings_button.winfo_reqheight() + 16)
        self._toolbar.configure(height=self._toolbar_height)
        self._toolbar.pack_propagate(False)
        self.root.minsize(1, self._toolbar_height + 1)

        source = self._source_size or (480, 250)
        work = (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        frame_w, frame_h = 16, 48
        if windows_window is not None:
            handle = int(self.root.wm_frame(), 0)
            work = windows_window.monitor_work_area(handle) or work
            frame_w, frame_h = windows_window.window_frame_size(handle)
            if self._source_size is not None:
                self._aspect_lock = windows_window.WindowsAspectLock(source, self._toolbar_height)

        left, top, right, bottom = work
        total_height = frame_h + self._toolbar_height
        width, height = fit_video_size(source, (right - left - frame_w, bottom - top - total_height))
        x = left + max(0, (right - left - width - frame_w) // 2)
        y = top + max(0, (bottom - top - height - total_height) // 2)
        size = f"{width}x{height + self._toolbar_height}"
        self._layout_toolbar(width)
        if windows_window is not None:
            self.root.geometry(size)
            self.root.update_idletasks()
            windows_window.move_window(int(self.root.wm_frame(), 0), x, y)
        else:
            self.root.geometry(f"{size}+{x}+{y}")
        self._opened = True
        self.root.deiconify()
        self.root.update_idletasks()
        self.root.after_idle(self._attach_aspect_lock)

    def _layout_toolbar(self, width: int):
        compact = width < self._full_toolbar_width
        if compact != self._compact_toolbar:
            self._compact_toolbar = compact
            if compact:
                self._full_controls.pack_forget()
                self._settings_button.pack(side="left")
            else:
                self._settings_button.pack_forget()
                self._full_controls.pack(fill="x")

    def _attach_aspect_lock(self):
        if self._aspect_lock is not None and not self._closing and not self._fullscreen:
            self._aspect_lock.attach(int(self.root.wm_frame(), 0))

    def _center(self, _event=None):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if self._opened and not self._fullscreen:
            self._layout_toolbar(width)
        self.canvas.coords(self._picture, width // 2, height // 2)
        self.canvas.coords(self._caption, width // 2, height // 2)
        self.canvas.itemconfigure(self._caption, width=max(160, width - 40))

    def _poll(self):
        if self._parent_stop is not None and self._parent_stop.is_set():
            self.close()
        if self._closing:
            if not self._decoder.is_alive() and (self._drawing is None or self._drawing.done()):
                self._renderer.shutdown(cancel_futures=True)
                if self._aspect_lock is not None:
                    self._aspect_lock.detach()
                self.root.destroy()
                return
        else:
            if not self._opened and (self._latest is not None or self._error is not None):
                self._open_window()
            if self._opened:
                self._update_image()
            if self._error is not None:
                self._stop.set()
                self.canvas.itemconfigure(self._caption, text=self._error, state="normal")
        self.root.after(15, self._poll)

    def _update_image(self):
        viewport = PlayerViewport(self.canvas.winfo_width(), self.canvas.winfo_height(),
                                  self.cell_width.get(), self.column_gap.get(), self.row_gap.get(),
                                  self.fit.get() == "铺满")
        if self._drawing is not None and self._drawing.done():
            try:
                image = self._drawing.result()
            except Exception as error:
                self._error = str(error)
            else:
                # Wait for the initial window layout before showing the first frame.
                # During later resizes, keep presenting frames while redrawing.
                visible = self._photo is not None or self._requested_viewport == viewport
                if visible:
                    self._photo = ImageTk.PhotoImage(image, master=self.root)
                    self.canvas.itemconfigure(self._picture, image=self._photo)
                    self.canvas.itemconfigure(self._caption, state="hidden")
            self._drawing = None

        # Keep one draw in flight. The decoder can replace the pending frame while
        # drawing, and resizing the window can redraw the last or only frame.
        pixels = self._latest
        if (self._drawing is None and self._error is None and pixels is not None
                and (pixels is not self._requested_frame or viewport != self._requested_viewport)):
            self._requested_frame = pixels
            self._requested_viewport = viewport
            self._drawing = self._renderer.submit(render_viewport, pixels, self._mapper, viewport)

    def _toggle_from_event(self, _event):
        self.toggle_fullscreen()

    def toggle_fullscreen(self):
        if self._aspect_lock is not None:
            self._aspect_lock.detach()
        self._fullscreen = not self._fullscreen
        if self._fullscreen:
            self._toolbar.pack_forget()
        else:
            self._toolbar.pack(side="bottom", fill="x", before=self.canvas)
        self.root.attributes("-fullscreen", self._fullscreen)
        if not self._fullscreen:
            self.root.after_idle(self._attach_aspect_lock)

    def _escape(self, _event):
        if self._fullscreen:
            self.toggle_fullscreen()
        else:
            self.close()

    def close(self):
        if not self._closing:
            self._closing = True
            self._stop.set()
            self.root.withdraw()

    def run(self) -> int:
        self.root.mainloop()
        return int(self._error is not None)
