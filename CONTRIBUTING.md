# Contributing

Got an idea or a fix? PRs welcome.

> [中文版](CONTRIBUTING_CN.md)

## Getting set up

```bash
git clone https://github.com/Atnagnohil/TerminalArt.git && cd TerminalArt
uv sync
```

## Run the checks

```bash
uv run python -m unittest discover -s tests -v
uv run python -m main --gui demo_A.gif
uv run python -m main demo_C.gif --mode C --fps 24 --export smoke.mp4
```

The FFmpeg integration test runs when `ffmpeg` and `ffprobe` are on `PATH`. Use a real video with audio to check timing and muxing. Run `build.bat` on Windows to create the PyInstaller executable.

## Code map

| File | Responsibility |
|:---|:---|
| `src/main.py` | CLI arguments and desktop startup |
| `src/core/media_decoder.py`, `src/core/timing.py` | Stream RGB frames and sample the source timeline |
| `src/core/char_mapper.py`, `src/core/dithering.py` | Fit the character grid, select glyphs, and dither colors |
| `src/core/cell_frame.py` | Share glyph and RGB grids across outputs and write ANSI rows |
| `src/core/playback.py`, `src/core/audio.py` | Schedule video frames and audio |
| `src/core/terminal_renderer.py` | Update changed terminal rows |
| `src/core/rasterizer.py` | Draw the cell grid for the desktop and pixel exports |
| `src/core/file_saver.py`, `src/core/video_encoder.py` | Export snapshots or stream frames into the encoder |
| `src/gui/` | Desktop controls, black playback window, preview, and export progress |

Playback and export decode frames as needed. Keep ANSI formatting at the terminal boundary. Use the cell grid for new rendering and export features.

## Areas to explore

- Measure ANSI throughput on large, full-color terminal grids and compare native terminal graphics protocols.
- Benchmark NVENC, AMF, and QSV against the software encoder on a representative set of videos.
- Improve temporal consistency for error-diffusion dithering in moving scenes.

## Conventions

- Add type hints where they clarify the interface.
- Use four spaces and aim for lines under 100 characters.
- Explain decisions in comments and use NumPy for pixel-level work.

Include the OS, terminal, Python version, input media type, and expected result in bug reports.
