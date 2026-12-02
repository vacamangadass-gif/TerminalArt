"""TerminalArt command-line and desktop entry point."""

import argparse
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import math
import os
import sys
from threading import Event, Thread

from core.char_mapper import CHAR_SETS, RenderOptions
from core.dithering import DITHER_MODES, PALETTES
from core.file_saver import DEFAULT_EXPORT_ROWS, export_media
from core.media_decoder import MediaDecoder
from core.terminal_renderer import TerminalRenderer


def _play(file_path: str, settings: RenderOptions, fps_limit: float, loop: bool | None,
          columns: int, audio: bool, stop_event: Event | None = None):
    with MediaDecoder(file_path) as decoder:
        renderer = TerminalRenderer(decoder.output_fps(fps_limit), stop_event=stop_event)
        renderer.play(decoder, settings, columns,
                      renderer.interactive if loop is None else loop,
                      audio_enabled=audio and renderer.interactive)


def quick_play(file_path: str, mode: str = "A", width: int = 120):
    _play(file_path, RenderOptions(mode), 30.0, None, width, True)


def console_play(file_path: str, mode: str = "A", style: str = "classic",
                 dot_mode: bool = False, threshold: int = 128, fps_limit: float = 30.0,
                 loop: bool = True, cols: int | None = None, dither: str | None = None):
    options = RenderOptions(mode, style, dot_mode, threshold, dither)
    _play(file_path, options, fps_limit, loop, cols if cols is not None else 120, True)


def _positive_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("必须是有限的正数")
    return number


def _positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("必须是正整数")
    return number


def _watch_parent() -> Event:
    stopped = Event()
    descriptor = sys.stdin.fileno()

    def watch():
        try:
            os.read(descriptor, 1)
        except OSError:
            pass
        finally:
            stopped.set()

    Thread(target=watch, daemon=True, name="terminalart-parent").start()
    return stopped


@contextmanager
def _console_output(reopen: bool):
    if reopen and sys.platform == "win32":
        try:
            console = open("CONOUT$", "w", encoding="utf-8", buffering=1)
        except OSError:
            pass
        else:
            # A parent launched from an IDE can give the child redirected
            # standard handles even when Windows creates a new console.
            with console, redirect_stdout(console), redirect_stderr(console):
                yield
            return
    yield


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TerminalArt 终端字符画播放器")
    parser.add_argument("file_path", nargs="?", help="视频、图片或 GIF 文件")
    parser.add_argument("--gui", action="store_true", help="打开桌面界面")
    parser.add_argument("--player", action="store_true", help="在内置黑底窗口中播放")
    parser.add_argument("--console-play", action="store_true", help="在当前终端中适配尺寸播放")
    parser.add_argument("--mode", choices=("A", "B", "C", "D"), default="A",
                        help="A ASCII，B 全块彩色，C 半块彩色，D 盲文点阵")
    parser.add_argument("--style", choices=tuple(CHAR_SETS), default="classic", help="ASCII 风格")
    parser.add_argument("--dot-mode", type=int, choices=(0, 1), default=0, help="B 模式用彩色点阵")
    parser.add_argument("--threshold", type=int, default=128, help="点阵亮度阈值 0–255")
    parser.add_argument("--dither", choices=DITHER_MODES, help="点阵或 216 色调色板的抖动算法")
    parser.add_argument("--palette", choices=PALETTES, default="truecolor", help="B/C 色彩模式")
    parser.add_argument("--fps", type=_positive_float, default=30.0, help="播放与导出的帧率上限")
    parser.add_argument("--loop", type=int, choices=(0, 1), help="是否循环，窗口和交互终端默认循环")
    parser.add_argument("--cols", type=_positive_int, default=120, help="终端播放字符列数上限")
    parser.add_argument("--no-audio", action="store_true", help="播放时静音")
    parser.add_argument("--export", metavar="PATH", help="导出 MP4、AVI、PNG、TXT 或 HTML")
    parser.add_argument("--rows", type=_positive_int, default=DEFAULT_EXPORT_ROWS, help="导出字符行数")
    parser.add_argument("--stop-on-parent-close", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if (args.console_play or args.player or args.export) and not args.file_path:
        parser.error("请指定源文件")
    if args.player and (args.gui or args.console_play or args.export):
        parser.error("--player 请单独使用，可搭配渲染和播放参数")
    if args.export and args.gui:
        parser.error("--export 和 --gui 请选择其一")
    if not 0 <= args.threshold <= 255:
        parser.error("--threshold 必须介于 0 和 255 之间")
    if args.rows > 500:
        parser.error("--rows 必须介于 1 和 500 之间")

    options = RenderOptions(args.mode, args.style, bool(args.dot_mode), args.threshold,
                            args.dither, args.palette)
    if args.player:
        from gui.player_window import PlayerWindow

        stopped = _watch_parent() if args.stop_on_parent_close else None
        return PlayerWindow(args.file_path, options, fps_limit=args.fps, loop=args.loop != 0,
                            audio_enabled=not args.no_audio, parent_stop=stopped).run()
    if args.gui or not args.file_path:
        from gui.main_window import TerminalArtGUI

        TerminalArtGUI(args.file_path).run()
        return 0

    with _console_output(args.stop_on_parent_close):
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        try:
            if args.export:
                path = export_media(args.file_path, args.export, options, rows=args.rows,
                                    fps_limit=args.fps)
                print(path)
            else:
                stopped = _watch_parent() if args.stop_on_parent_close else None
                _play(args.file_path, options, args.fps, args.loop, args.cols, not args.no_audio,
                      stopped)
        except KeyboardInterrupt:
            return 130
        except (OSError, ValueError, RuntimeError) as error:
            print(f"TerminalArt: {error}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
