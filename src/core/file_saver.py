"""Export character art directly from the media and cell pipeline."""

from collections.abc import Callable, Iterable
from itertools import chain
import math
from pathlib import Path
from threading import Event
import zipfile

from PIL import Image

from core.cell_frame import CellFrame
from core.char_mapper import RenderOptions
from core.media_decoder import MediaDecoder
from core.rasterizer import FrameRasterizer
from core.timing import sample_frames
from core.video_encoder import check_cancel, encode_video, temporary_output
from utils.ansi_to_html import ansi_to_cells, strip_ansi, write_html

EXPORT_FORMATS = (".mp4", ".avi", ".png", ".txt", ".html")
DEFAULT_EXPORT_ROWS = 120


def _export_setup(shape, settings: RenderOptions, rows: int):
    height, width = shape[:2]
    limit_w, limit_h = (3840, 2160) if width >= height else (2160, 3840)
    # Reduce the pixel size of each cell for a dense export. Keep at least one
    # raster pixel per Braille dot and stay within a 4K-sized frame.
    mapper = settings.mapper(width=limit_w // 2, max_lines=rows)
    grid = mapper.grid_for(shape)
    cell_width = next(size for size in (8, 6, 4, 2)
                      if grid.terminal_columns * size <= limit_w
                      and grid.rows * size * 2 <= limit_h)
    return mapper, FrameRasterizer(grid, cell_width)


def export_media(source: str | Path, destination: str | Path,
                 settings: RenderOptions = RenderOptions(), *, rows: int = DEFAULT_EXPORT_ROWS,
                 fps_limit: float = 30, progress: Callable[[int, int | None], None] | None = None,
                 cancel: Event | None = None) -> str:
    target = Path(destination).resolve()
    suffix = target.suffix.lower()
    if suffix not in EXPORT_FORMATS:
        raise ValueError("导出支持 MP4、AVI、PNG、TXT 和 HTML")
    if rows < 1 or rows > 500:
        raise ValueError("导出字符高度必须介于 1 和 500 之间")
    if not math.isfinite(fps_limit) or fps_limit <= 0:
        raise ValueError("帧率必须是有限的正数")
    if target == Path(source).resolve():
        raise ValueError("导出路径与源文件相同，请选择其他文件名")
    check_cancel(cancel)

    with MediaDecoder(source) as decoder:
        if suffix in (".mp4", ".avi"):
            _export_video(decoder, target, settings, rows, fps_limit, progress, cancel)
        else:
            pixels = decoder.read_frame()
            if pixels is None:
                raise ValueError("无法从源文件解码任何帧")
            mapper, rasterizer = _export_setup(pixels.shape, settings, rows)
            cells = mapper.render(pixels, rasterizer.grid)
            with temporary_output(target, cancel) as temp:
                if suffix == ".png":
                    Image.fromarray(rasterizer.render(cells)).save(temp)
                elif suffix == ".txt":
                    FileSaver.save_txt([cells], temp)
                else:
                    FileSaver.save_html([cells], temp)
                if progress:
                    progress(1, 1)
    return str(target)


def _export_video(decoder: MediaDecoder, target: Path, settings: RenderOptions, rows: int,
                  fps_limit: float, progress, cancel: Event | None):
    fps = decoder.output_fps(fps_limit)
    duration = decoder.duration_estimate()
    total = max(1, math.ceil(duration * fps - 1e-7)) if duration is not None else None
    samples = sample_frames(decoder.iter_frames(), fps)
    first = next(samples, None)
    if first is None:
        raise ValueError("无法从源文件解码任何帧")
    mapper, rasterizer = _export_setup(first.frame.pixels.shape, settings, rows)
    source_audio = decoder.file_path if decoder.media_type == "video" else None

    def raster_frames():
        for sample in chain((first,), samples):
            check_cancel(cancel)
            frame = mapper.render(sample.frame.pixels, rasterizer.grid)
            rgb = rasterizer.render(frame)
            for _ in range(sample.repeat):
                yield rgb
            if progress:
                current = sample.index + sample.repeat
                progress(current, max(total, current) if total is not None else None)

    encode_video(raster_frames(), target, fps, source_audio, cancel)


def _plain(frame: CellFrame | str) -> str:
    return strip_ansi(frame) if isinstance(frame, str) else frame.to_text()


class FileSaver:
    """Export existing character frames, including legacy ANSI strings."""

    @staticmethod
    def save_txt(frames: Iterable[CellFrame | str], path: str | Path):
        with Path(path).open("w", encoding="utf-8") as stream:
            for index, frame in enumerate(frames):
                if index:
                    stream.write("\n" + "=" * 60 + "\n")
                stream.write(_plain(frame))
        return path

    @staticmethod
    def save_html(frames: Iterable[CellFrame | str], path: str | Path):
        with Path(path).open("w", encoding="utf-8") as stream:
            write_html(stream, frames)
        return path

    @staticmethod
    def save_zip(frames: list[CellFrame | str], path: str | Path):
        zip_path = str(Path(path).with_suffix(".zip"))
        digits = len(str(len(frames)))
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for index, frame in enumerate(frames):
                archive.writestr(f"frame_{index:0{digits}d}.txt", _plain(frame))
        return zip_path

    @staticmethod
    def save_video(frames: list[CellFrame | str], path: str | Path, fps: float = 30,
                   source_audio: str | None = None, progress_cb=None):
        if not frames:
            return path
        first = ansi_to_cells(frames[0]) if isinstance(frames[0], str) else frames[0]
        rasterizer = FrameRasterizer(first.grid)

        def raster_frames():
            for index, frame in enumerate(frames):
                if index == 0:
                    cells = first
                else:
                    cells = ansi_to_cells(frame, first.grid) if isinstance(frame, str) else frame
                yield rasterizer.render(cells)
                if progress_cb:
                    progress_cb(index + 1, len(frames))

        encode_video(raster_frames(), Path(path), fps, Path(source_audio) if source_audio else None)
        return path
