"""Desktop character-art preview, terminal launcher and export window."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from threading import Event
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from core.file_saver import DEFAULT_EXPORT_ROWS, export_media
from core.media_decoder import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from core.video_encoder import ExportCancelled
from gui.preview import PreviewRequest, PreviewWorker
from gui.render_controls import RenderControls
from gui.theme import CANVAS, MUTED, apply_theme

_SAVE_TYPES = [("MP4 视频", "*.mp4"), ("AVI 视频", "*.avi"), ("PNG 图像", "*.png"),
               ("纯文本", "*.txt"), ("HTML", "*.html")]


class _ExportJob:
    def __init__(self, executor, source, destination, settings, rows, fps):
        self.cancel = Event()
        self.progress = (0, None)
        self.future = executor.submit(export_media, source, destination, settings,
                                      rows=rows, fps_limit=fps, progress=self._report,
                                      cancel=self.cancel)

    def _report(self, current: int, total: int | None):
        self.progress = (current, total)


class TerminalArtGUI:
    def __init__(self, source: str | None = None):
        self.root = tk.Tk()
        self.root.title("TerminalArt")
        self.root.geometry("1080x740")
        self.root.minsize(790, 660)
        apply_theme(self.root)

        self.source = ""
        self.file_name = tk.StringVar(self.root, "未选择媒体")
        self.status = tk.StringVar(self.root, "")
        self.preview_info = tk.StringVar(self.root, "")
        self.preview_position = tk.DoubleVar(self.root, 0)
        self.export_rows = tk.IntVar(self.root, DEFAULT_EXPORT_ROWS)

        self._preview = PreviewWorker()
        self._preview_timer = None
        self._preview_token = 0
        self._photo = None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="terminalart-export")
        self._export_job = None
        self._play_proc = None
        self._pending_playback: tuple[list[str], bool] | None = None
        self._stopping_players = []
        self._closing = False

        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.bind("<Control-o>", lambda _event: self._choose_file())
        self.root.after(50, self._poll)
        if source:
            self._set_source(source)

    def _build(self):
        header = ttk.Frame(self.root, padding=(20, 14))
        header.pack(fill="x")
        ttk.Label(header, text="TerminalArt", style="Heading.TLabel").pack(side="left")
        ttk.Button(header, text="打开媒体", command=self._choose_file).pack(side="right")
        ttk.Label(header, textvariable=self.file_name, style="Muted.TLabel").pack(
            side="right", padx=(16, 12))

        body = ttk.Frame(self.root, padding=(20, 0, 20, 0))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, minsize=280)
        body.rowconfigure(0, weight=1)

        preview = ttk.Frame(body)
        preview.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.canvas = tk.Canvas(preview, bg=CANVAS, highlightthickness=0, width=360, height=280)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._schedule_preview)
        timeline = ttk.Frame(preview, padding=(0, 9, 0, 0))
        timeline.pack(fill="x")
        ttk.Label(timeline, text="预览位置").pack(side="left", padx=(0, 10))
        self.timeline = ttk.Scale(timeline, from_=0, to=1, variable=self.preview_position,
                                  command=self._schedule_preview, state="disabled")
        self.timeline.pack(side="left", fill="x", expand=True)
        ttk.Label(preview, textvariable=self.preview_info, style="Muted.TLabel").pack(
            anchor="w", pady=(6, 0))

        sidebar = ttk.Frame(body, style="Panel.TFrame", padding=14)
        sidebar.grid(row=0, column=1, sticky="nsew")
        self.controls = RenderControls(sidebar, self._schedule_preview)
        self.controls.pack(fill="x")
        ttk.Separator(sidebar).pack(fill="x", pady=10)
        playback = ttk.Frame(sidebar, style="Panel.TFrame")
        playback.pack(fill="x")
        self.play_button = ttk.Button(playback, text="播放", command=self._start_playback,
                                      state="disabled")
        self.play_button.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.terminal_button = ttk.Button(playback, text="终端", state="disabled",
                                          command=lambda: self._start_playback(terminal=True))
        self.terminal_button.pack(side="left", padx=(0, 6))
        self.stop_button = ttk.Button(playback, text="停止", command=self._stop_playback,
                                      state="disabled")
        self.stop_button.pack(side="right")

        options = ttk.Frame(sidebar, style="Panel.TFrame")
        options.pack(fill="x", pady=(14, 8))
        ttk.Label(options, text="导出字符行数", style="Panel.TLabel").pack(side="left")
        ttk.Spinbox(options, from_=1, to=500, width=5, textvariable=self.export_rows).pack(side="right")
        self.export_button = ttk.Button(sidebar, text="导出…", style="Primary.TButton",
                                        command=self._start_export, state="disabled")
        self.export_button.pack(fill="x")
        self.progress = ttk.Progressbar(sidebar)
        self.progress_text = ttk.Label(sidebar, style="Detail.TLabel")
        ttk.Label(self.root, textvariable=self.status, style="Muted.TLabel",
                  padding=(20, 10)).pack(fill="x")

    def _choose_file(self):
        if self._closing:
            return
        patterns = tuple(f"*{ext}" for ext in (*VIDEO_EXTENSIONS, *IMAGE_EXTENSIONS))
        path = filedialog.askopenfilename(parent=self.root, title="打开媒体",
                                          filetypes=[("媒体文件", patterns), ("所有文件", "*")])
        if path:
            self._set_source(path)

    def _set_source(self, path: str):
        self._stop_playback()
        self.source = str(Path(path).resolve())
        name = Path(path).name
        self.file_name.set(name if len(name) <= 48 else name[:32] + "…" + name[-12:])
        self.preview_position.set(0)
        self.timeline.configure(state="disabled")
        self.preview_info.set("")
        self.status.set("")
        self._photo = None
        self.play_button.configure(state="normal")
        self.terminal_button.configure(state="normal")
        if self._export_job is None:
            self.export_button.configure(state="normal")
        self._schedule_preview()

    def _schedule_preview(self, _event=None):
        if self._closing:
            return
        self._preview_token += 1
        if self._preview_timer is not None:
            self.root.after_cancel(self._preview_timer)
        self._paint_preview()
        if self.source:
            self._preview_timer = self.root.after(90, self._request_preview)

    def _request_preview(self):
        self._preview_timer = None
        viewport = (self.canvas.winfo_width(), self.canvas.winfo_height())
        self._preview.submit(PreviewRequest(self._preview_token, self.source,
                                            self.preview_position.get(), viewport,
                                            round(self.controls.columns.get()),
                                            self.controls.settings()))

    def _paint_preview(self, message: str | None = None):
        self.canvas.delete("preview")
        point = (self.canvas.winfo_width() // 2, self.canvas.winfo_height() // 2)
        if self._photo is not None and message is None:
            self.canvas.create_image(*point, image=self._photo, tags="preview")
        else:
            text = message or ("正在生成预览…" if self.source else "打开媒体以预览字符画")
            self.canvas.create_text(*point, text=text, fill=MUTED, tags="preview",
                                    width=max(180, self.canvas.winfo_width() - 40))

    def _poll(self):
        result = self._preview.take_result()
        if result and result.token == self._preview_token and not self._closing:
            if result.error:
                self._photo = None
                self.preview_info.set("")
                self._paint_preview(result.error)
            else:
                self._photo = ImageTk.PhotoImage(result.image, master=self.root)
                source_w, source_h = result.dimensions
                grid = result.grid
                position = f"  ·  第 {result.frame_index + 1}/{result.frame_count} 帧" if (
                    result.frame_count > 1) else ""
                self.preview_info.set(f"源画面 {source_w} × {source_h}  ·  "
                                      f"字符网格 {grid.terminal_columns} × {grid.rows}{position}")
                self.timeline.configure(state="normal" if result.seekable else "disabled")
                self._paint_preview()

        if self._play_proc is not None and self._play_proc.poll() is not None:
            code = self._play_proc.returncode
            self._stop_playback(update_status=False)
            self.status.set("播放结束" if code in (0, 130) else f"播放程序退出（{code}）")
        was_stopping = bool(self._stopping_players)
        self._stopping_players = [player for player in self._stopping_players if player.poll() is None]
        if self._pending_playback is not None and not self._stopping_players:
            self._launch_pending_playback()
        elif was_stopping and not self._stopping_players and self.status.get() == "正在停止播放…":
            self.status.set("已停止播放")
        if self._export_job is not None:
            self._poll_export()
        if (self._closing and self._export_job is None and not self._preview.is_alive()
                and not self._stopping_players):
            self._executor.shutdown(wait=False, cancel_futures=True)
            self.root.destroy()
        else:
            self.root.after(50, self._poll)

    def _start_playback(self, *, terminal: bool = False):
        self._stop_playback(update_status=False)
        if terminal and sys.platform != "win32" and not sys.stdout.isatty():
            messagebox.showerror("无法打开终端", "请从终端启动 TerminalArt。", parent=self.root)
            return

        options = self.controls.settings()
        command = [sys.executable]
        if not getattr(sys, "frozen", False):
            command += ["-m", "main"]
        command += [self.source, "--console-play" if terminal else "--player",
                    "--stop-on-parent-close", "--mode", options.mode,
                    "--style", options.style, "--dot-mode", str(int(options.dot_mode)),
                    "--threshold", str(options.threshold), "--palette", options.palette,
                    "--fps", str(round(self.controls.fps.get())),
                    "--loop", str(int(self.controls.loop.get()))]
        if terminal:
            command += ["--cols", str(round(self.controls.columns.get()))]
        if options.dither:
            command += ["--dither", options.dither]
        self._pending_playback = command, terminal
        if self._stopping_players:
            self.stop_button.configure(state="normal")
            self.status.set("正在停止上一次播放…")
        else:
            self._launch_pending_playback()

    def _launch_pending_playback(self):
        command, terminal = self._pending_playback
        self._pending_playback = None
        flag = "CREATE_NEW_CONSOLE" if terminal else "CREATE_NO_WINDOW"
        try:
            self._play_proc = subprocess.Popen(
                command, stdin=subprocess.PIPE,
                creationflags=getattr(subprocess, flag, 0),
            )
        except OSError as error:
            self.stop_button.configure(state="disabled")
            self.status.set("无法打开播放窗口")
            messagebox.showerror("无法打开播放窗口", str(error), parent=self.root)
            return
        self.stop_button.configure(state="normal")
        self.status.set("终端播放中" if terminal else "窗口播放中")

    def _stop_playback(self, update_status=True):
        had_playback = bool(self._pending_playback or self._play_proc or self._stopping_players)
        self._pending_playback = None
        if self._play_proc is not None:
            self._play_proc.stdin.close()
            if self._play_proc.poll() is None:
                self._stopping_players.append(self._play_proc)
            self._play_proc = None
        self.stop_button.configure(state="disabled")
        if update_status and had_playback:
            self.status.set("正在停止播放…" if self._stopping_players else "已停止播放")

    def _start_export(self):
        if self._export_job is not None:
            self._export_job.cancel.set()
            self.export_button.configure(state="disabled", text="正在取消…")
            return
        try:
            rows = self.export_rows.get()
            if not 1 <= rows <= 500:
                raise ValueError
        except (tk.TclError, ValueError):
            messagebox.showerror("导出参数", "请输入 1–500 之间的字符行数。", parent=self.root)
            return
        destination = filedialog.asksaveasfilename(
            parent=self.root, title="导出字符画", filetypes=_SAVE_TYPES, defaultextension=".mp4",
            initialfile=f"{Path(self.source).stem}-terminalart",
        )
        if not destination:
            return
        self._export_job = _ExportJob(self._executor, self.source, destination,
                                      self.controls.settings(), rows, round(self.controls.fps.get()))
        self.export_button.configure(text="取消导出")
        self.progress.configure(mode="indeterminate")
        self.progress.pack(fill="x", pady=(8, 0))
        self.progress.start(15)
        self.progress_text.configure(text="准备导出…")
        self.progress_text.pack(anchor="w", pady=(4, 0))

    def _poll_export(self):
        job = self._export_job
        if not job.future.done():
            current, total = job.progress
            if total is not None:
                if str(self.progress.cget("mode")) != "determinate":
                    self.progress.stop()
                    self.progress.configure(mode="determinate")
                self.progress.configure(maximum=total, value=current)
            if current:
                self.progress_text.configure(text=f"{current} / {total} 帧" if total else f"{current} 帧")
            return

        self._export_job = None
        self.progress.stop()
        self.progress.pack_forget()
        self.progress_text.pack_forget()
        self.export_button.configure(state="normal", text="导出…")
        try:
            destination = job.future.result()
            self.status.set(f"已导出 {Path(destination).name}")
        except ExportCancelled:
            self.status.set("已取消导出")
        except Exception as error:
            self.status.set("导出失败")
            if not self._closing:
                messagebox.showerror("导出失败", str(error), parent=self.root)

    def _close(self):
        self._closing = True
        self._stop_playback(update_status=False)
        self._preview.close()
        self.root.withdraw()
        if self._export_job is not None:
            self._export_job.cancel.set()

    def run(self):
        self.root.mainloop()
