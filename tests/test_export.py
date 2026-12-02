import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Event, Timer
import time
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from core.char_mapper import RenderOptions
from core.file_saver import export_media
from core.media_decoder import MediaDecoder
from core.video_encoder import ExportCancelled, encode_video
from gui.preview import PreviewRequest, PreviewWorker

_HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _streams(path):
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
                           check=True, capture_output=True)
    return json.loads(probe.stdout)["streams"]


class ExportTests(unittest.TestCase):
    def test_snapshot_uses_shared_half_blocks(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "frame.png"
            scene = Image.new("RGB", (40, 40), (255, 0, 0))
            scene.paste((0, 0, 255), (0, 20, 40, 40))
            scene.save(source)
            output = source.with_name("art.png")
            export_media(source, output, RenderOptions("C"), rows=12)

            with Image.open(output) as result:
                self.assertEqual(result.width, result.height)
                self.assertEqual(result.getpixel((1, 1)), (255, 0, 0))
                self.assertEqual(result.getpixel((1, result.height - 1)), (0, 0, 255))

    @unittest.skipUnless(_HAS_FFMPEG, "需要 ffmpeg 和 ffprobe")
    def test_fps_cap_preserves_video_duration_and_short_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            output = Path(directory) / "output.mp4"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=64x48:r=60:d=1",
                 "-f", "lavfi", "-i", "sine=f=440:d=0.4", "-c:v", "mpeg4", "-c:a", "aac",
                 str(source)], check=True, capture_output=True,
            )
            export_media(source, output, RenderOptions("C"), rows=12, fps_limit=24)
            video, audio = _streams(output)
            self.assertEqual((video["codec_name"], audio["codec_name"]), ("h264", "aac"))
            self.assertEqual(video["avg_frame_rate"], "24/1")
            self.assertEqual(int(video["nb_frames"]), 24)
            self.assertAlmostEqual(float(video["duration"]), 1.0, places=2)

    @unittest.skipUnless(_HAS_FFMPEG, "需要 ffmpeg 和 ffprobe")
    def test_variable_rate_preserves_last_frame_duration(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "variable.mp4"
            output = Path(directory) / "art.mp4"
            time_map = r"setpts=if(eq(N\,0)\,0\,if(eq(N\,1)\,5\,if(eq(N\,2)\,9\,25)))"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=s=64x48:r=20:d=0.2", "-vf", time_map, "-fps_mode", "vfr",
                            "-c:v", "libx264", "-bf", "0", str(source)],
                           check=True, capture_output=True)
            with MediaDecoder(source) as decoder:
                frames = list(decoder.iter_frames())
            self.assertAlmostEqual(frames[-1].duration, 0.05, places=3)
            export_media(source, output, RenderOptions("C"), rows=12, fps_limit=29)
            video, = _streams(output)
            self.assertEqual(video["avg_frame_rate"], "29/1")
            self.assertLess(abs(float(video["duration"]) - 1.3), 1 / 29)

    @unittest.skipUnless(_HAS_FFMPEG, "需要 ffmpeg 和 ffprobe")
    def test_video_export_keeps_audio_before_first_picture(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "delayed-picture.mp4"
            output = Path(directory) / "art.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-itsoffset", "0.65", "-f", "lavfi", "-i",
                            "color=c=red:s=64x48:r=20:d=1", "-f", "lavfi", "-i",
                            "sine=f=440:d=1.65", "-c:v", "mpeg4", "-c:a", "aac", str(source)],
                           check=True, capture_output=True)
            export_media(source, output, RenderOptions("C"), rows=12, fps_limit=20)
            video, audio = _streams(output)
            self.assertAlmostEqual(float(video["duration"]), 1.65, places=2)
            self.assertAlmostEqual(float(audio["duration"]), 1.65, places=1)
            with MediaDecoder(output) as decoder:
                self.assertLess(int(decoder.read_frame().max()), 5)
                decoder.seek_frame(13)
                self.assertGreater(int(decoder.read_frame()[:, :, 0].max()), 240)

    @unittest.skipUnless(_HAS_FFMPEG, "需要 ffmpeg 和 ffprobe")
    def test_video_export_holds_last_picture_for_audio_tail(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "long-audio.mp4"
            output = Path(directory) / "art.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=s=64x48:r=20:d=1", "-f", "lavfi", "-i", "sine=f=440:d=2",
                            "-c:v", "mpeg4", "-c:a", "aac", str(source)],
                           check=True, capture_output=True)
            export_media(source, output, RenderOptions("C"), rows=12, fps_limit=20)
            video, audio = _streams(output)
            self.assertAlmostEqual(float(video["duration"]), 2.0, places=2)
            self.assertAlmostEqual(float(audio["duration"]), 2.0, places=1)

    @unittest.skipUnless(_HAS_FFMPEG, "需要 ffmpeg 和 ffprobe")
    def test_preview_seeks_using_real_mkv_frame_count(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "bursts.mkv"
            time_map = r"setpts=if(lt(N\,20)\,N\,if(lt(N\,40)\,N+40\,N+80))"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=s=64x48:r=20:d=3", "-vf", time_map, "-fps_mode", "vfr",
                            "-c:v", "libx264", "-g", "10", "-bf", "0", str(source)],
                           check=True, capture_output=True)
            worker = PreviewWorker()
            try:
                worker.submit(PreviewRequest(1, str(source), 0.8, (400, 300), 60,
                                             RenderOptions("C")))
                end = time.monotonic() + 5
                while (result := worker.take_result()) is None and time.monotonic() < end:
                    time.sleep(0.02)
                self.assertIsNotNone(result)
                self.assertIsNone(result.error)
                self.assertEqual((result.frame_index, result.frame_count), (47, 60))
            finally:
                worker.close()
                end = time.monotonic() + 5
                while worker.is_alive() and time.monotonic() < end:
                    time.sleep(0.02)

    def test_cancelled_export_preserves_existing_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.png"
            Image.new("RGB", (8, 8)).save(source)
            output = Path(directory) / "existing.mp4"
            output.write_bytes(b"existing")
            cancel = Event()

            def cancel_after_frame(_done, _total):
                cancel.set()

            with self.assertRaises(ExportCancelled):
                export_media(source, output, rows=12, progress=cancel_after_frame, cancel=cancel)
            self.assertEqual(output.read_bytes(), b"existing")
            self.assertEqual(sorted(Path(directory).iterdir()), [output, source])

    def test_cancel_interrupts_a_blocked_encoder_pipe(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cancelled.mp4"
            command = [sys.executable, "-c", "import time; time.sleep(5)"]
            cancel = Event()
            timer = Timer(0.15, cancel.set)
            with (patch("core.video_encoder.shutil.which", return_value=sys.executable),
                  patch("core.video_encoder._ffmpeg_command", return_value=command)):
                timer.start()
                try:
                    start = time.monotonic()
                    with self.assertRaises(ExportCancelled):
                        encode_video([np.zeros((512, 512, 3), dtype=np.uint8)], path, 30,
                                     cancel=cancel)
                    self.assertLess(time.monotonic() - start, 4)
                finally:
                    timer.cancel()
            self.assertEqual(list(Path(directory).iterdir()), [])
