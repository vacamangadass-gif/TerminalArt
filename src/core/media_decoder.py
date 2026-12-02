"""Stream RGB frames and presentation times from a local media file."""

from collections.abc import Callable
from functools import cached_property
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Event
import time

import cv2
import numpy as np
from PIL import Image, ImageOps

from core.timing import TimedFrame
from core.video_probe import VideoTiming, probe_video_timing

VIDEO_EXTENSIONS = (".mp4", ".avi", ".mov", ".mkv", ".flv", ".wmv", ".webm", ".m4v")
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp")


def _to_rgb(image: Image.Image) -> np.ndarray:
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        black = Image.new("RGB", rgba.size)
        black.paste(rgba, mask=rgba.getchannel("A"))
        return np.asarray(black)
    return np.asarray(image.convert("RGB"))


class MediaDecoder:
    def __init__(self, file_path: str | Path):
        self.file_path = Path(file_path).resolve()
        if not self.file_path.is_file():
            raise FileNotFoundError(f"文件不存在 {self.file_path}")

        self._capture: cv2.VideoCapture | None = None
        self._image: Image.Image | None = None
        self._index = 0
        self._audio_path: str | None = None
        suffix = self.file_path.suffix.lower()
        if suffix in VIDEO_EXTENSIONS:
            self._type = "video"
            self._open_video()
        elif suffix in IMAGE_EXTENSIONS:
            self._image = Image.open(self.file_path)
            self._type = "gif" if getattr(self._image, "is_animated", False) else "image"
        else:
            raise ValueError(f"不支持的文件格式 {suffix}")

    def _open_video(self):
        self._capture = cv2.VideoCapture(str(self.file_path))
        if not self._capture.isOpened():
            self._capture.release()
            raise ValueError(f"无法打开视频 {self.file_path}")

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.release()

    @property
    def media_type(self) -> str:
        return self._type

    def get_fps(self) -> float:
        if self._capture is not None:
            fps = self._capture.get(cv2.CAP_PROP_FPS)
            return fps if math.isfinite(fps) and fps > 0 else 30.0
        return 10.0 if self._type == "gif" else 30.0

    def get_total_frames(self) -> int:
        if self._capture is not None:
            count = self._capture.get(cv2.CAP_PROP_FRAME_COUNT)
            return int(count) if math.isfinite(count) and count > 0 else 0
        return self._image.n_frames if self._type == "gif" else 1

    def count_frames(self, stop: Callable[[], bool]) -> int | None:
        if self._capture is None:
            return self.get_total_frames()
        count = self._video_timing.frame_count
        if count is not None:
            return count

        # Containers without a frame index can expose a duration-based estimate.
        # Grabbing frames verifies the count without retaining any pixel buffers.
        self.reset()
        count = 0
        while not stop():
            if not self._capture.grab():
                return count
            count += 1
        return None

    def output_fps(self, limit: float) -> float:
        if self._type == "gif" or self._video_timing.variable_rate:
            return limit
        return min(self.get_fps(), limit)

    @cached_property
    def _video_timing(self) -> VideoTiming:
        return probe_video_timing(self.file_path) if self._type == "video" else VideoTiming()

    @property
    def container_start(self) -> float:
        return self._video_timing.container_start

    def duration_estimate(self) -> float | None:
        if self._type == "gif":
            return None
        timing = self._video_timing
        if timing.end is not None:
            return timing.end
        count = self.get_total_frames()
        return timing.start + count / self.get_fps() if count else None

    def _read_image(self) -> tuple[np.ndarray, float] | None:
        if self._type == "image" and self._index > 0:
            return None
        try:
            self._image.seek(self._index)
        except EOFError:
            return None
        self._index += 1
        if self._type == "gif":
            pixels = _to_rgb(self._image)
            delay_ms = self._image.info.get("duration", 100) or 100
            return pixels, delay_ms / 1000
        return _to_rgb(ImageOps.exif_transpose(self._image)), 1 / self.get_fps()

    def read_frame(self) -> np.ndarray | None:
        if self._capture is not None:
            ok, bgr = self._capture.read()
            return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB) if ok else None
        frame = self._read_image()
        return frame[0] if frame is not None else None

    def iter_frames(self):
        if self._capture is not None:
            yield from self._iter_video()
            return

        timestamp = 0.0
        while (frame := self._read_image()) is not None:
            pixels, duration = frame
            yield TimedFrame(pixels, timestamp, duration)
            timestamp += duration

    def _iter_video(self):
        interval = 1 / self.get_fps()
        timing = self._video_timing
        last_time = timing.start
        last_bgr = None
        origin = None
        while True:
            ok, bgr = self._capture.read()
            if not ok:
                break
            pts = self._capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if origin is None:
                origin = pts if math.isfinite(pts) else 0.0
                if timing.start > 1e-7:
                    # The input audio may start before the first picture. Keep
                    # those seconds on the same timeline as the audio muxer.
                    yield TimedFrame(np.zeros_like(bgr), 0.0, timing.start)
            timestamp = pts - origin + timing.start
            if last_bgr is not None:
                if not math.isfinite(timestamp) or timestamp <= last_time:
                    timestamp = last_time + interval
                yield TimedFrame(cv2.cvtColor(last_bgr, cv2.COLOR_BGR2RGB),
                                 last_time, timestamp - last_time)
                last_time = timestamp
            last_bgr = bgr
        if last_bgr is not None:
            if timing.end is not None:
                remaining = timing.end - last_time
                if remaining > 1e-7:
                    interval = remaining
            yield TimedFrame(cv2.cvtColor(last_bgr, cv2.COLOR_BGR2RGB), last_time, interval)

    def seek_frame(self, index: int):
        if self._capture is not None:
            if not self._capture.set(cv2.CAP_PROP_POS_FRAMES, index):
                if index != 0:
                    raise ValueError("无法跳转到预览帧")
                self._capture.release()
                self._open_video()
        else:
            self._index = index

    def reset(self):
        self.seek_frame(0)

    def read_all_frames(self) -> list[np.ndarray]:
        self.reset()
        frames = []
        while (pixels := self.read_frame()) is not None:
            frames.append(pixels)
        return frames

    def extract_audio(self, directory: str | Path | None = None, *,
                      stop: Event | None = None) -> str | None:
        ffmpeg = shutil.which("ffmpeg")
        if self._type != "video" or not ffmpeg or (stop is not None and stop.is_set()):
            return None
        if self._audio_path and Path(self._audio_path).is_file():
            return self._audio_path

        with tempfile.NamedTemporaryFile(suffix=".wav", dir=directory, delete=False) as temp:
            path = Path(temp.name)
        try:
            with subprocess.Popen(
                [ffmpeg, "-nostdin", "-y", "-v", "error", "-i", str(self.file_path),
                 "-map", "0:a:0", "-af", "aresample=async=1:first_pts=0", "-c:a", "pcm_s16le",
                 "-ar", "44100", "-ac", "2", str(path)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process:
                deadline = time.monotonic() + 30
                try:
                    while process.poll() is None:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or (stop is not None and stop.is_set()):
                            return None
                        try:
                            process.wait(timeout=remaining if stop is None else min(remaining, 0.1))
                        except subprocess.TimeoutExpired:
                            continue
                finally:
                    if process.poll() is None:
                        process.kill()
            if process.returncode == 0 and path.stat().st_size > 0:
                self._audio_path = str(path)
                return self._audio_path
        except OSError:
            pass
        finally:
            if self._audio_path != str(path):
                path.unlink(missing_ok=True)
        return None

    def release(self):
        if self._capture is not None:
            self._capture.release()
        if self._image is not None:
            self._image.close()
