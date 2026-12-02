"""Read timing metadata that is unavailable from some OpenCV backends."""

from dataclasses import dataclass
from fractions import Fraction
import json
import math
from pathlib import Path
import shutil
import subprocess


@dataclass(frozen=True, slots=True)
class VideoTiming:
    start: float = 0.0
    end: float | None = None
    variable_rate: bool = False
    frame_count: int | None = None
    container_start: float = 0.0


def _time(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _rate(value) -> float:
    try:
        return float(Fraction(value))
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def _interval(stream, origin: float | None) -> tuple[float, float | None]:
    start = _time(stream.get("start_time"))
    offset = max(0.0, start - origin) if start is not None and origin is not None else 0.0
    duration = _time(stream.get("duration"))
    return offset, offset + duration if duration is not None and duration > 0 else None


def probe_video_timing(path: Path) -> VideoTiming:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return VideoTiming()
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-of", "json", "-show_entries",
             "stream=codec_type,start_time,duration,avg_frame_rate,r_frame_rate,nb_frames:"
             "stream_disposition=attached_pic:format=start_time,duration", str(path)],
            capture_output=True, check=True, timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        info = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return VideoTiming()

    streams = info.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"
                  and not stream.get("disposition", {}).get("attached_pic")), None)
    if video is None:
        return VideoTiming()

    container = info.get("format", {})
    origin = _time(container.get("start_time"))
    container_duration = _time(container.get("duration"))
    start, video_end = _interval(video, origin)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    audio_end = _interval(audio, origin)[1] if audio is not None else 0.0
    endpoints = [video_end, audio_end]
    if None in endpoints:
        endpoints.append(container_duration)
    end = max((value for value in endpoints if value is not None and value > start), default=None)
    average, nominal = _rate(video.get("avg_frame_rate")), _rate(video.get("r_frame_rate"))
    variable = average > 0 and nominal > 0 and not math.isclose(average, nominal, rel_tol=0.01)
    count = _time(video.get("nb_frames"))
    return VideoTiming(start, end, variable, int(count) if count and count >= 1 else None,
                       origin if origin is not None else 0.0)
