"""Stream character frames to a terminal at the source presentation rate."""

from contextlib import contextmanager
import math
import sys
from threading import Event
import time

import colorama

from core.audio import PlaybackAudio
from core.cell_frame import CellFrame, RESET
from core.char_mapper import RenderOptions
from core.media_decoder import MediaDecoder
from core.playback import media_timeline, play_timeline
from utils.terminal_utils import get_terminal_size

_CANVAS_COLORS = "\x1b[38;2;255;255;255;48;2;0;0;0m"


class TerminalRenderer:
    def __init__(self, fps: float = 30.0, audio_path: str | None = None, *, stream=None,
                 stop_event: Event | None = None):
        if stream is None:
            colorama.just_fix_windows_console()
            stream = sys.stdout
        self.stream = stream
        self.interactive = stream.isatty()
        self.fps = fps if math.isfinite(fps) and fps > 0 else 30.0
        self.audio_path = audio_path
        self._external_stop = stop_event is not None
        self._stop_event = stop_event if stop_event is not None else Event()
        self._paused = Event()
        self._previous: CellFrame | None = None
        self._painted_rows = 0
        self._audio = None

    def render_frame(self, frame: CellFrame | str):
        if not self.interactive:
            self.stream.write((frame if isinstance(frame, str) else frame.to_ansi()) + "\n")
            self.stream.flush()
            return
        if isinstance(frame, str):
            self._previous = None
            self._painted_rows = frame.count("\n") + 1
            self.stream.write(_CANVAS_COLORS + "\x1b[H" + frame)
            self.stream.flush()
            return

        previous = self._previous
        if previous is None or frame.grid != previous.grid:
            rows = range(frame.grid.rows)
            parts = [_CANVAS_COLORS, "\x1b[2J"]
        else:
            rows = frame.changed_rows(previous)
            parts = []
        for row in rows:
            parts.extend((f"\x1b[{row + 1};1H", _CANVAS_COLORS, frame.ansi_row(row)))
        if parts:
            self.stream.write("".join(parts))
            self.stream.flush()
        self._previous = frame
        self._painted_rows = frame.grid.rows

    @contextmanager
    def _screen(self):
        if self.interactive:
            self.stream.write("\x1b[?25l")
            self.stream.flush()
        try:
            yield
        finally:
            if self.interactive:
                self.stream.write(f"{RESET}\x1b[?25h\x1b[{self._painted_rows + 1};1H")
                self.stream.flush()
            self._previous = None
            self._painted_rows = 0

    def _wait_until(self, epoch: float, timestamp: float) -> float:
        while not self._stop_event.is_set():
            if self._paused.is_set():
                started = time.perf_counter()
                while self._paused.is_set() and not self._stop_event.wait(0.02):
                    pass
                epoch += time.perf_counter() - started
            remaining = epoch + timestamp - time.perf_counter()
            if remaining <= 0 or self._stop_event.wait(min(remaining, 0.02)):
                break
        return epoch

    def _run(self, frames, render, loop: bool, audio: PlaybackAudio, hold: bool = False):
        if not self._external_stop:
            self._stop_event.clear()
        self._paused.clear()
        with audio, self._screen():
            self._audio = audio
            try:
                play_timeline(frames, fps=self.fps, loop=loop, stop=self._stop_event, audio=audio,
                              present=self.render_frame, prepare=render, wait_until=self._wait_until)
                if hold:
                    while not self._stop_event.wait(0.1):
                        pass
            finally:
                self._audio = None
                self._stop_event.set()

    def play(self, decoder: MediaDecoder, settings: RenderOptions, columns: int, loop: bool,
             audio_enabled: bool = True):
        previous_bounds = None
        mapper = None

        def render(pixels):
            nonlocal previous_bounds, mapper
            available_cols, available_rows = get_terminal_size(self.stream if self.interactive else None)
            bounds = (min(columns, max(1, available_cols - 1)), max(1, available_rows - 1))
            if bounds != previous_bounds:
                mapper = settings.mapper(*bounds)
                previous_bounds = bounds
            return mapper.render(pixels)

        audio_source = decoder if audio_enabled and decoder.media_type == "video" else None
        is_image = decoder.media_type == "image"
        hold = is_image and self.interactive and (loop or self._external_stop)
        self._run(media_timeline(decoder), render, loop and not is_image,
                  PlaybackAudio(audio_source, stop=self._stop_event), hold)

    def render_loop(self, frames: list[CellFrame | str], loop: bool = True):
        if not frames:
            return

        def timed():
            for index, frame in enumerate(frames):
                yield index / self.fps, (index + 1) / self.fps, frame

        self._run(timed, lambda frame: frame, loop, PlaybackAudio(wav=self.audio_path))

    def stop(self):
        self._stop_event.set()
        self._paused.clear()

    def pause(self):
        self._paused.set()
        if self._audio is not None:
            self._audio.pause()

    def resume(self):
        if self._audio is not None:
            self._audio.resume()
        self._paused.clear()

    @property
    def is_playing(self) -> bool:
        return not self._stop_event.is_set()
