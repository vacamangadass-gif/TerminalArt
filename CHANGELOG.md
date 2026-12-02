# Changelog

## 1.0.0

- The desktop app previews frames while you adjust the render settings. Its playback window opens at the source aspect ratio and scales down to fit the screen. On Windows, resizing the window keeps the picture's aspect ratio.
- The terminal, preview, and export share a character grid. New render options include contour ASCII, an adjustable Braille threshold, and Atkinson dithering with a 216-color palette.
- Playback and export stream frames. GIF frame delays and video timestamps determine playback timing and frame sampling.
- Video export pipes RGB frames directly to FFmpeg when available. Export to MP4, AVI, PNG, TXT, or HTML from the desktop or CLI. PNG, TXT, and HTML export the first frame.
- On Windows, closing the playback terminal also stops its FFplay process. Starting a new session from the desktop waits for the previous session to exit.

[English guide](README.md) · [中文使用文档](README_CN.md)
