from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event, Timer
import time
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from core.char_mapper import RenderOptions
from core.media_decoder import MediaDecoder
from gui.player_viewport import PlayerViewport, render_viewport


class PlayerViewportTests(unittest.TestCase):
    def test_portrait_uses_the_available_height_and_its_pixel_ratio(self):
        pixels = np.full((160, 90, 3), 255, dtype=np.uint8)
        viewport = PlayerViewport(480, 300)
        image = render_viewport(pixels, RenderOptions("C").mapper(), viewport)

        self.assertEqual(image.size, (168, 300))

    def test_fill_crops_the_center_at_the_window_aspect_ratio(self):
        pixels = np.zeros((20, 60, 3), dtype=np.uint8)
        pixels[:, :, 0] = 255
        pixels[:, 20:40] = (0, 0, 255)
        viewport = PlayerViewport(24, 24, cell_width=4, fill=True)
        image = render_viewport(pixels, RenderOptions("C").mapper(), viewport)

        self.assertEqual(image.size, (24, 24))
        self.assertEqual(image.getextrema(), ((0, 0), (0, 0), (255, 255)))

    def test_column_and_row_spacing_add_black_pixels_between_cells(self):
        pixels = np.full((24, 40, 3), 255, dtype=np.uint8)
        viewport = PlayerViewport(40, 24, cell_width=4, column_gap=1, row_gap=2, fill=True)
        rgb = np.asarray(render_viewport(pixels, RenderOptions("B").mapper(), viewport))

        self.assertEqual(rgb.shape[:2], (24, 40))
        self.assertFalse(rgb[:, 4::5].any())
        self.assertFalse(rgb[7::8].any())
        self.assertTrue((rgb[1:7:2, 0:4] == 255).all())

    def test_source_sized_window_preserves_pixels_if_they_fit(self):
        from gui.window_geometry import fit_video_size

        self.assertEqual(fit_video_size((400, 711), (1280, 900)), (400, 711))
        self.assertEqual(fit_video_size((1080, 1920), (1280, 900)), (506, 900))
        self.assertEqual(fit_video_size((1920, 1080), (1280, 900)), (1280, 720))

    def test_window_drag_keeps_video_aspect_and_opposite_edge(self):
        from gui.window_geometry import lock_video_rect

        source = (400, 800)
        # Four pixels on each side plus a caption and toolbar.
        chrome = (8, 80)
        self.assertEqual(lock_video_rect((20, 30, 328, 710), 2, source, chrome),
                         (20, 30, 328, 710))
        proposed = (100, 30, 408, 850)
        self.assertEqual(lock_video_rect(proposed, 1, source, chrome), (100, 30, 408, 710))
        self.assertEqual(lock_video_rect(proposed, 3, source, chrome), (100, 30, 478, 850))


class PlayerAudioTests(unittest.TestCase):
    def test_closing_interrupts_audio_extraction(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.avi"
            writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*"MJPG"), 24, (32, 32))
            try:
                self.assertTrue(writer.isOpened())
                writer.write(np.zeros((32, 32, 3), dtype=np.uint8))
            finally:
                writer.release()

            popen = subprocess.Popen
            command = [sys.executable, "-c", "import time; time.sleep(5)"]
            stop = Event()
            timer = Timer(0.15, stop.set)
            with (MediaDecoder(source) as decoder,
                  patch("core.media_decoder.shutil.which", return_value=sys.executable),
                  patch("core.media_decoder.subprocess.Popen",
                        side_effect=lambda _command, **options: popen(command, **options))):
                timer.start()
                start = time.monotonic()
                try:
                    self.assertIsNone(decoder.extract_audio(directory, stop=stop))
                    self.assertLess(time.monotonic() - start, 4)
                finally:
                    timer.cancel()
            self.assertEqual(list(Path(directory).iterdir()), [source])


if __name__ == "__main__":
    unittest.main()
