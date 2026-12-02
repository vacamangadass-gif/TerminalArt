"""Stream raster frames into an encoder and publish completed files atomically."""

from collections.abc import Iterable
from contextlib import contextmanager
from itertools import chain
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Event, Thread

import cv2
import numpy as np


class ExportCancelled(RuntimeError):
    pass


def check_cancel(cancel: Event | None):
    if cancel is not None and cancel.is_set():
        raise ExportCancelled("已取消导出")


@contextmanager
def temporary_output(destination: Path, cancel: Event | None = None):
    check_cancel(cancel)
    with tempfile.NamedTemporaryFile(prefix=".terminalart-", suffix=destination.suffix,
                                     dir=destination.parent, delete=False) as file:
        path = Path(file.name)
    try:
        yield path
        check_cancel(cancel)
        if path.stat().st_size == 0:
            raise RuntimeError("编码器未生成有效文件")
        os.replace(path, destination)
    finally:
        path.unlink(missing_ok=True)


def _ffmpeg_command(executable: str, path: Path, size: tuple[int, int], fps: float,
                    source_audio: Path | None) -> list[str]:
    width, height = size
    command = [executable, "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
               "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{width}x{height}",
               "-framerate", f"{fps:.12g}", "-i", "pipe:0"]
    if source_audio is not None:
        command += ["-i", str(source_audio)]
    command += ["-map", "0:v:0", "-pix_fmt", "yuv420p"]
    is_avi = path.suffix.lower() == ".avi"
    if is_avi:
        command += ["-c:v", "mpeg4", "-q:v", "3", "-vtag", "XVID"]
    else:
        command += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                    "-movflags", "+faststart"]
    if source_audio is not None:
        command += ["-map", "1:a:0?", "-c:a", "pcm_s16le" if is_avi else "aac",
                    "-apad", "", "-shortest"]
    return [*command, str(path)]


def _encode_ffmpeg(executable: str, frames: Iterable[np.ndarray], path: Path,
                   size: tuple[int, int], fps: float, source_audio: Path | None,
                   cancel: Event | None):
    # A file keeps diagnostics available without a pipe that can block the encoder.
    with tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(
            _ffmpeg_command(executable, path, size, fps, source_audio),
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=stderr,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        finished = Event()
        watcher = None

        def interrupt_write():
            while not finished.wait(0.05):
                if cancel.is_set():
                    try:
                        process.kill()
                    except OSError:
                        pass
                    return

        if cancel is not None:
            # stdin.write can wait inside the OS while an encoder is busy.
            watcher = Thread(target=interrupt_write, name="terminalart-encoder-cancel", daemon=True)
            watcher.start()
        try:
            pipe_closed = False
            try:
                for rgb in frames:
                    check_cancel(cancel)
                    process.stdin.write(memoryview(rgb).cast("B"))
                process.stdin.close()
            except BrokenPipeError:
                pipe_closed = True

            while True:
                check_cancel(cancel)
                try:
                    code = process.wait(timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    continue
            if code or pipe_closed:
                stderr.seek(0, os.SEEK_END)
                stderr.seek(max(0, stderr.tell() - 4096))
                detail = stderr.read().decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"FFmpeg 编码失败 ({code})\n{detail}")
        finally:
            finished.set()
            if watcher is not None:
                watcher.join()
            if process.poll() is None:
                process.kill()
                process.wait()
            try:
                process.stdin.close()
            except BrokenPipeError:
                pass


def _encode_opencv(frames: Iterable[np.ndarray], path: Path, size: tuple[int, int],
                   fps: float, cancel: Event | None):
    codec = "MJPG" if path.suffix.lower() == ".avi" else "mp4v"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*codec), fps, size)
    try:
        if not writer.isOpened():
            raise RuntimeError("无法启动视频编码器，请检查目标位置或安装 FFmpeg")
        for rgb in frames:
            check_cancel(cancel)
            writer.write(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    finally:
        writer.release()
    reader = cv2.VideoCapture(str(path))
    try:
        if not reader.grab():
            raise RuntimeError("OpenCV 未生成可读的视频帧")
    finally:
        reader.release()


def encode_video(frames: Iterable[np.ndarray], path: Path, fps: float,
                 source_audio: Path | None = None, cancel: Event | None = None):
    if path.suffix.lower() not in (".mp4", ".avi"):
        raise ValueError("视频导出支持 MP4 和 AVI")
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("帧率必须是有限的正数")
    check_cancel(cancel)
    stream = iter(frames)
    first = next(stream, None)
    if first is None:
        raise ValueError("无法从源文件解码任何帧")
    height, width = first.shape[:2]
    size = (width, height)

    def checked_frames():
        for rgb in chain((first,), stream):
            if rgb.shape != (height, width, 3) or rgb.dtype != np.uint8:
                raise ValueError("编码帧必须是尺寸一致的 RGB 8 位图像")
            yield np.ascontiguousarray(rgb)

    with temporary_output(path, cancel) as temp:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            _encode_ffmpeg(ffmpeg, checked_frames(), temp, size, fps, source_audio, cancel)
        else:
            _encode_opencv(checked_frames(), temp, size, fps, cancel)
