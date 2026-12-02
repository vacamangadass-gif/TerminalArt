from io import StringIO
import tempfile
from threading import Event, Thread
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from core.char_mapper import RenderOptions, create_mapper
from core.dithering import DITHER_MODES, binary_mask
from core.media_decoder import MediaDecoder
from core.terminal_renderer import TerminalRenderer
from core.timing import sample_frames


class RenderPipelineTests(unittest.TestCase):
    def test_braille_and_half_block_fit_the_same_physical_grid(self):
        frame = np.full((40, 80, 3), 255, dtype=np.uint8)
        half_block = create_mapper("C", 20).frame_to_str(frame)
        braille = create_mapper("D", 20).frame_to_str(frame)
        self.assertEqual(len(half_block.splitlines()), 5)
        self.assertEqual(len(braille.splitlines()), 5)

    def test_dot_mode_respects_requested_width(self):
        frame = np.full((8, 12, 3), 255, dtype=np.uint8)
        self.assertEqual(create_mapper("A", 6, style="dot").frame_to_str(frame), "******\n******")

    def test_ordered_braille_uses_the_threshold(self):
        frame = np.full((8, 8, 3), 128, dtype=np.uint8)
        low = create_mapper("D", 4, threshold=0).frame_to_str(frame)
        high = create_mapper("D", 4, threshold=255).frame_to_str(frame)
        self.assertIn("⣿", low)
        self.assertEqual(high, "    \n    ")

    def test_highest_threshold_turns_off_every_dot(self):
        white = np.full((16, 16), 255, dtype=np.uint8)
        for method in DITHER_MODES:
            with self.subTest(method=method):
                self.assertFalse(binary_mask(white, 255, method).any())

    def test_timeline_preserves_gif_delays_and_fps_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            gif = Path(directory) / "variable.gif"
            red = Image.new("RGB", (8, 8), (255, 0, 0))
            green = Image.new("RGB", (8, 8), (0, 255, 0))
            red.save(gif, save_all=True, append_images=[green], duration=[40, 160])

            with MediaDecoder(gif) as decoder:
                frames = list(decoder.iter_frames())
            self.assertEqual([round(frame.duration * 1000) for frame in frames], [40, 160])

            samples = list(sample_frames(frames, 25))
            self.assertEqual([sample.repeat for sample in samples], [1, 4])

    def test_transparent_pixels_are_composited_on_black(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "transparent.png"
            Image.new("RGBA", (1, 1), (255, 84, 16, 0)).save(path)
            with MediaDecoder(path) as decoder:
                pixels = decoder.read_frame()
            self.assertEqual(pixels[0, 0].tolist(), [0, 0, 0])

    def test_terminal_fps_limit_does_not_pad_clip_duration(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "variable.gif"
            red = Image.new("RGB", (8, 8), (255, 0, 0))
            green = Image.new("RGB", (8, 8), (0, 255, 0))
            red.save(source, save_all=True, append_images=[green], duration=[40, 160])

            output = StringIO()
            renderer = TerminalRenderer(fps=1, stream=output)
            with (MediaDecoder(source) as decoder,
                  patch("core.terminal_renderer.get_terminal_size", return_value=(80, 24)),
                  patch.object(renderer, "_wait_until", side_effect=lambda epoch, _: epoch) as wait):
                renderer.play(decoder, RenderOptions("A"), columns=6, loop=False)
            self.assertEqual(len(output.getvalue().splitlines()), 3)
            self.assertAlmostEqual(wait.call_args.args[1], 0.2)

    def test_dedicated_terminal_keeps_still_image_until_stopped(self):
        class InteractiveStream(StringIO):
            def isatty(self):
                return True

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "still.png"
            Image.new("RGB", (8, 8), (255, 255, 255)).save(source)
            stop = Event()
            output = InteractiveStream()
            renderer = TerminalRenderer(stream=output, stop_event=stop)
            with MediaDecoder(source) as decoder:
                painted = Event()
                render = renderer.render_frame

                def mark_painted(frame):
                    render(frame)
                    painted.set()

                with patch.object(renderer, "render_frame", side_effect=mark_painted):
                    player = Thread(target=renderer.play,
                                    args=(decoder, RenderOptions(), 6, False), daemon=True)
                    player.start()
                    try:
                        self.assertTrue(painted.wait(2))
                        player.join(0.2)
                        self.assertTrue(player.is_alive())
                    finally:
                        stop.set()
                        player.join(2)
            self.assertFalse(player.is_alive())
            self.assertIn("\x1b[?25h", output.getvalue())


if __name__ == "__main__":
    unittest.main()
