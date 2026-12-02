"""Render only the newest requested preview on a dedicated worker."""

from dataclasses import dataclass
from threading import Condition, Thread

from PIL import Image

from core.cell_frame import GridSize
from core.char_mapper import RenderOptions
from core.media_decoder import MediaDecoder
from core.rasterizer import FrameRasterizer


def _read_at(decoder: MediaDecoder, index: int):
    try:
        decoder.seek_frame(index)
    except ValueError:
        return None
    return decoder.read_frame()


@dataclass(frozen=True, slots=True)
class PreviewRequest:
    token: int
    path: str
    position: float
    viewport: tuple[int, int]
    columns: int
    settings: RenderOptions


@dataclass(slots=True)
class PreviewResult:
    token: int
    image: Image.Image | None = None
    grid: GridSize | None = None
    frame_index: int = 0
    frame_count: int = 0
    dimensions: tuple[int, int] = (0, 0)
    seekable: bool = False
    error: str | None = None


class PreviewWorker:
    def __init__(self):
        self._condition = Condition()
        self._pending = None
        self._result = None
        self._closed = False
        self._thread = Thread(target=self._work, daemon=True, name="terminalart-preview")
        self._thread.start()

    def submit(self, request: PreviewRequest):
        with self._condition:
            self._pending = request
            self._condition.notify()

    def take_result(self) -> PreviewResult | None:
        with self._condition:
            result = self._result
            self._result = None
            return result

    def close(self):
        with self._condition:
            self._closed = True
            self._condition.notify()

    def is_alive(self) -> bool:
        return self._thread.is_alive()

    def _source_changed(self, path: str) -> bool:
        with self._condition:
            return self._closed or (self._pending is not None and self._pending.path != path)

    def _work(self):
        decoder = None
        source = None
        pixels = None
        try:
            while True:
                with self._condition:
                    self._condition.wait_for(lambda: self._closed or self._pending is not None)
                    if self._closed:
                        return
                    request, self._pending = self._pending, None

                try:
                    if request.path != source:
                        if decoder is not None:
                            decoder.release()
                            decoder = None
                        source, pixels = None, None
                        decoder = MediaDecoder(request.path)
                        count = decoder.get_total_frames()
                        check_count = decoder.media_type == "video"
                        source = request.path

                    def source_changed():
                        return self._source_changed(request.path)

                    if check_count and request.position > 0:
                        exact = decoder.count_frames(source_changed)
                        if exact is None:
                            continue
                        count = exact
                        check_count = False
                    index = round(request.position * max(0, count - 1))
                    if pixels is None or index != previous_index:
                        pixels = _read_at(decoder, index)
                        if pixels is None:
                            raise ValueError("无法解码所选预览帧")
                        previous_index = index

                    width, height = request.viewport
                    max_columns = min(request.columns, max(2, width // 6))
                    mapper = request.settings.mapper(max_columns, max(1, height // 12))
                    cells = mapper.render(pixels)
                    grid = cells.grid
                    raster_width = max(1, min(width // grid.terminal_columns,
                                              height // (2 * grid.rows), 16))
                    image = Image.fromarray(FrameRasterizer(grid, raster_width).render(cells))
                    seekable = count > 1 or (count == 0 and check_count)
                    result = PreviewResult(request.token, image, grid, index, count,
                                           (pixels.shape[1], pixels.shape[0]), seekable)
                except Exception as error:
                    result = PreviewResult(request.token, error=str(error))

                with self._condition:
                    self._result = result
        finally:
            if decoder is not None:
                decoder.release()
