import ctypes
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from core.audio import PlaybackAudio
from core.media_decoder import MediaDecoder


def make_clip(directory):
    path = Path(directory) / "带 音频.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=black:s=32x32:r=12:d=8", "-f", "lavfi", "-i",
                    "sine=f=440:d=8", "-c:v", "mpeg4", "-c:a", "aac", str(path)],
                   check=True, capture_output=True)
    return path


@unittest.skipUnless(sys.platform == "win32" and shutil.which("ffmpeg"), "需要 Windows 和 FFmpeg")
class AudioLifetimeTests(unittest.TestCase):
    @unittest.skipUnless(
        sys.platform == "win32" and sys.getwindowsversion().major >= 10 and shutil.which("ffplay"),
        "需要 Windows 10 或更新版本以及 FFplay",
    )
    def test_forced_playback_exit_stops_its_ffplay(self):
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)

        with tempfile.TemporaryDirectory() as directory:
            clip = make_clip(directory)
            ready = Path(directory) / "ready.txt"
            worker = """
from pathlib import Path
import os
import sys
import time

from core.audio import PlaybackAudio
from core.media_decoder import MediaDecoder

with MediaDecoder(sys.argv[1]) as source, PlaybackAudio(source) as audio:
    audio.start()
    ready = Path(sys.argv[2])
    temporary = ready.with_suffix('.tmp')
    temporary.write_text(f'{os.getpid()} {audio._process.pid}', encoding='ascii')
    temporary.replace(ready)
    time.sleep(12)
"""
            with subprocess.Popen([sys.executable, "-c", worker, str(clip), str(ready)],
                                  env={**os.environ, "SDL_AUDIODRIVER": "dummy"},
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as player:
                owner_pid = audio_pid = None
                audio_handle = None
                try:
                    deadline = time.monotonic() + 5
                    while not ready.exists() and player.poll() is None and time.monotonic() < deadline:
                        time.sleep(0.025)
                    self.assertTrue(ready.exists(), "播放器未启动音频")
                    owner_pid, audio_pid = map(int, ready.read_text(encoding="ascii").split())
                    audio_handle = kernel.OpenProcess(0x00100000, False, audio_pid)
                    self.assertTrue(audio_handle)
                    self.assertEqual(kernel.WaitForSingleObject(audio_handle, 100), 0x102)
                    os.kill(owner_pid, signal.SIGTERM)
                    owner_pid = None
                    player.wait(5)
                    self.assertEqual(kernel.WaitForSingleObject(audio_handle, 1500), 0,
                                     "播放进程结束后 FFplay 仍在运行")
                finally:
                    if owner_pid is not None:
                        os.kill(owner_pid, signal.SIGTERM)
                    elif player.poll() is None:
                        player.kill()
                    if audio_handle:
                        if kernel.WaitForSingleObject(audio_handle, 0) == 0x102:
                            os.kill(audio_pid, signal.SIGTERM)
                            kernel.WaitForSingleObject(audio_handle, 1500)
                        kernel.CloseHandle(audio_handle)

    def test_failed_ffplay_launch_plays_extracted_wav(self):
        with tempfile.TemporaryDirectory() as directory:
            clip = make_clip(directory)
            invalid_player = Path(directory) / "ffplay.exe"
            invalid_player.write_text("invalid executable", encoding="ascii")
            path = directory + os.pathsep + os.environ["PATH"]
            with (
                patch.dict(os.environ, {"PATH": path, "SDL_AUDIODRIVER": "dummy"}),
                MediaDecoder(clip) as source,
                PlaybackAudio(source) as audio,
            ):
                audio.start()
                self.assertIsNotNone(audio._mixer)
                self.assertTrue(audio._mixer.music.get_busy())
