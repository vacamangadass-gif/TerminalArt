"""Schedule source frames for terminal and desktop playback."""

import time
from threading import Event

from core.audio import PlaybackAudio
from core.media_decoder import MediaDecoder


def media_timeline(decoder: MediaDecoder):
    first_pass = True

    def frames():
        nonlocal first_pass
        if not first_pass:
            decoder.reset()
        first_pass = False
        for frame in decoder.iter_frames():
            yield frame.timestamp, frame.end, frame.pixels

    return frames


def play_timeline(frames, *, fps: float, loop: bool, stop: Event, audio: PlaybackAudio,
                  present, prepare=None, wait_until=None):
    if wait_until is None:
        def wait_until(epoch, timestamp):
            delay = epoch + timestamp - time.perf_counter()
            if delay > 0:
                stop.wait(delay)
            return epoch

    while not stop.is_set():
        epoch = None
        end = 0.0
        next_draw = 0.0
        for timestamp, end, payload in frames():
            if stop.is_set():
                break
            scheduled = max(timestamp, next_draw)
            if epoch is not None:
                if scheduled >= end - 1e-7:
                    continue
                epoch = wait_until(epoch, 0)
                if time.perf_counter() >= epoch + end:
                    continue
            visual = prepare(payload) if prepare is not None else payload
            if epoch is None:
                audio.start()
                epoch = time.perf_counter()
            epoch = wait_until(epoch, scheduled)
            if not stop.is_set():
                present(visual)
                next_draw = scheduled + 1 / fps
        if epoch is None:
            if stop.is_set():
                return
            raise ValueError("无法从源文件解码任何帧")
        wait_until(epoch, end)
        audio.stop()
        if not loop:
            return
