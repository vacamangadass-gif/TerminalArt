"""Audio playback for a media session."""

import os
import shutil
import subprocess
import tempfile
from threading import Event

from core.media_decoder import MediaDecoder

if os.name == "nt":
    from core.windows_job import JobProcess


class PlaybackAudio:
    def __init__(self, decoder: MediaDecoder | None = None, wav: str | None = None, *,
                 stop: Event | None = None):
        self._source = decoder
        self._wav = wav
        self._stop_event = stop
        self._ffplay = shutil.which("ffplay") if decoder is not None else None
        self._temporary = None
        self._process = None
        self._mixer = None

    def __enter__(self):
        if not self._ffplay:
            self._prepare_wav()
        return self

    def _prepare_wav(self):
        if self._source is None or not shutil.which("ffmpeg"):
            return
        self._temporary = tempfile.TemporaryDirectory(prefix="terminalart-audio-")
        try:
            self._wav = self._source.extract_audio(self._temporary.name, stop=self._stop_event)
        except BaseException:
            self._temporary.cleanup()
            raise

    def start(self):
        self.stop()
        if self._ffplay:
            # FFplay passes container timestamps through to filters. Align
            # them to the same zero as the picture before filling audio gaps.
            start = self._source.container_start
            filters = f"asetpts=PTS-({start:.12g})/TB,aresample=async=1:first_pts=0"
            command = [self._ffplay, "-nodisp", "-autoexit", "-loglevel", "error", "-vn",
                       "-af", filters, str(self._source.file_path)]
            try:
                if os.name == "nt":
                    self._process = JobProcess(command)
                else:
                    self._process = subprocess.Popen(
                        command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
            except OSError:
                self._ffplay = None
                if not self._wav:
                    self._prepare_wav()
            else:
                return
        if self._wav:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            try:
                from pygame import mixer

                mixer.init(frequency=44100, size=-16, channels=2)
                self._mixer = mixer
                mixer.music.load(self._wav)
                mixer.music.play()
            except (ImportError, OSError, RuntimeError):
                self.stop()

    def pause(self):
        if self._mixer is not None:
            self._mixer.music.pause()

    def resume(self):
        if self._mixer is not None:
            self._mixer.music.unpause()

    def stop(self):
        if self._process is not None:
            if os.name == "nt":
                self._process.stop()
            else:
                if self._process.poll() is None:
                    self._process.terminate()
                self._process.wait()
            self._process = None
        if self._mixer is not None:
            self._mixer.music.stop()
            self._mixer.music.unload()
            self._mixer.quit()
            self._mixer = None

    def __exit__(self, *_exc):
        try:
            self.stop()
        finally:
            if self._temporary is not None:
                self._temporary.cleanup()
