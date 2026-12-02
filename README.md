<br>
<p align="center">
  <pre>
 █████╗ ███████╗ ██████╗██╗██╗    █████╗ ██████╗ ████████╗
██╔══██╗██╔════╝██╔════╝██║██║   ██╔══██╗██╔══██╗╚══██╔══╝
███████║███████╗██║     ██║██║   ███████║██████╔╝   ██║
██╔══██║╚════██║██║     ██║██║   ██╔══██║██╔══██╗   ██║
██║  ██║███████║╚██████╗██║██║   ██║  ██║██║  ██║   ██║
╚═╝  ╚═╝╚══════╝ ╚═════╝╚═╝╚═╝   ╚═╝  ╚═╝╚═╝  ╚═╝   ╚═╝
  </pre>
</p>

<p align="center">
  <b>Terminal Art Player</b>
  <br>
  Live character art in a player window or your terminal.
  <br><br>
  <a href="README_CN.md">中文文档</a>
</p>

---

<br>

<p align="center">
  <img src="demo_C.gif" width="720" alt="Mode C half-block">
  <br><sub>Mode C — half-block HD</sub>
</p>

<p align="center">
  <img src="demo_A.gif" width="720" alt="Mode A ASCII">
  <br><sub>Mode A — classic gradient style</sub>
</p>

<br>

## TerminalArt 1.0.0

Turn videos, GIFs, and images into character art. Preview a frame as you tune the render settings, play the result in a window or a terminal, or export it to a file. [What's new in 1.0.0](CHANGELOG.md#100)

### Windows download

Download `TerminalArt-v1.0.0-windows-x64.zip`, extract it, and run `TerminalArt.exe`. The package includes the Python runtime. Add FFmpeg to `PATH` for H.264 export and audio. `ffprobe` supplies timing metadata. [Download v1.0.0](https://github.com/vacamangadass-gif/TerminalArt/releases/tag/v1.0.0)

### Run from source

Use Python 3.12 or newer with uv.

```bash
git clone https://github.com/vacamangadass-gif/TerminalArt.git
cd TerminalArt
uv sync
uv run python -m main
```

Open a file, choose a render mode, and click **播放** (play) to open the built-in black playback window. **终端** (terminal) opens a separate console on Windows. Drag **预览位置** (preview position) in the main window to inspect a frame.

```bash
uv run python -m main --gui demo_A.gif
uv run python -m main --player demo_C.gif --mode A --style contour
uv run python -m main demo_A.gif --mode A --style contour --loop 0
uv run python -m main demo_C.gif --mode D --dither ordered --threshold 110
uv run python -m main demo_A.gif --mode C --export art.mp4 --rows 100 --fps 30
```

The player opens at the source dimensions and scales down to fit the monitor's work area. Dragging the window edges on Windows maintains the picture's aspect ratio. Narrow windows show a **设置** (settings) menu.

**适应** (fit) shows the whole image, and **铺满** (fill) crops it to fill the window. **字格** adjusts character size. **字距** and **行距** add space in pixels. Press `F11` or double-click the picture for fullscreen. Press `Esc` to leave fullscreen or close the window.

Use `--console-play` to play in the current terminal. `--cols` caps the terminal character width. `--loop 0` plays once, and `--no-audio` mutes playback.

On Windows, a terminal playback session owns its FFplay process. Closing the terminal ends its audio. Starting another session from the desktop app waits for the previous session to exit.

### Render modes

| Mode | Output | Options |
|:---|:---|:---|
| **A** | Monochrome ASCII | `--style classic`, `contour`, `minimal`, `matrix`, `ink`, `vintage`, or `dot` |
| **B** | A full color block per cell | `--dot-mode 1` switches to colored dots |
| **C** | Two vertical color samples per cell using `▀` | Full-color imagery with more vertical detail |
| **D** | A colored 2×4 Braille dot pattern per cell | `--threshold 0–255` adjusts dot density |

`contour` selects directional strokes at sharp edges. In A and B dot modes, `--threshold` also controls how many dots appear. D uses ordered Bayer dithering by default.

B and C default to 24-bit color. Choose `--palette 216 --dither atkinson` to dither a reduced RGB palette. Dot modes also accept `ordered`, `floyd-steinberg`, `atkinson`, and `none`. Error diffusion takes more CPU than ordered dithering.

### Export

Choose **导出…** (export) in the desktop app or provide `--export PATH` on the command line. `--rows` sets the target number of character rows from 1 to 500. The default is 120. The export fits the source aspect ratio within a landscape or portrait 4K frame.

- **MP4 and AVI** export the whole clip. The FPS cap samples the source timeline, including individual GIF frame delays. FFmpeg encodes MP4 as H.264 and includes the source audio when available. Without FFmpeg, OpenCV can export silent MP4 or AVI.
- **PNG, TXT, and HTML** export the first frame. PNG rasterizes the art, TXT stores the characters, and HTML preserves foreground and background colors.
- Canceling an export discards the incomplete file. A completed export replaces the chosen destination.

Terminal sharpness depends on the cell count and font. Use Windows Terminal for Unicode and true color on Windows. For more detail in a saved result, increase the export row count. Playback audio uses `ffplay` when available, with FFmpeg and pygame as a fallback.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the module map, tests, and build instructions.
