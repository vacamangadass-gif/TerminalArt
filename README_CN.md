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
  <b>终端字符画播放器</b>
  <br>
  将视频转为字符画，在播放窗或终端里实时观看。
  <br><br>
  <a href="README.md">English</a>
</p>

---

<br>

<p align="center">
  <img src="demo_C.gif" width="720" alt="Mode C half-block">
  <br><sub>方案 C — 半块高清</sub>
</p>

<p align="center">
  <img src="demo_A.gif" width="720" alt="Mode A ASCII">
  <br><sub>方案 A — 经典密度风格</sub>
</p>

<br>

## TerminalArt 1.0.0

把视频、GIF 和图片转换成字符画。可以拖动预览位置调试效果，在窗口或终端播放，也可以导出文件。 [1.0.0 更新记录](CHANGELOG.md#100)

### Windows 下载

下载 `TerminalArt-v1.0.0-windows-x64.zip`，解压后运行 `TerminalArt.exe`。压缩包已包含 Python 运行环境。如需 H.264 导出和音频，把 FFmpeg 加入 `PATH`。`ffprobe` 用于读取音视频的时间信息。 [下载 v1.0.0](https://github.com/vacamangadass-gif/TerminalArt/releases/tag/v1.0.0)

### 从源码启动

需要 Python 3.12 或更新版本和 uv。

```bash
git clone https://github.com/vacamangadass-gif/TerminalArt.git
cd TerminalArt
uv sync
uv run python -m main
```

打开文件并选择渲染方式。点**播放**打开黑底播放窗。Windows 上点**终端**可在独立终端播放。在主界面拖动**预览位置**可以查看不同帧。

```bash
uv run python -m main --gui demo_A.gif
uv run python -m main --player demo_C.gif --mode A --style contour
uv run python -m main demo_A.gif --mode A --style contour --loop 0
uv run python -m main demo_C.gif --mode D --dither ordered --threshold 110
uv run python -m main demo_A.gif --mode C --export art.mp4 --rows 100 --fps 30
```

播放窗按源画面尺寸打开。超出屏幕可用区域时等比缩小。在 Windows 上拖动边框会保持画面比例，窗口较窄时通过**设置**菜单调整参数。

**适应**保留整帧，**铺满**等比裁边。用**字格**调整字符大小，用**字距**和**行距**添加像素间隔。按 `F11` 或双击画面进入全屏，按 `Esc` 退出全屏或关闭窗口。

`--console-play` 在当前终端播放，`--cols` 限制终端字符列数。`--loop 0` 播放一次，`--no-audio` 静音。

在 Windows 上关闭终端会同时结束该次播放的 FFplay 音轨。从主界面再次播放时，会等上一次播放退出再启动。

### 四种渲染方式

| 方案 | 显示效果 | 参数 |
|:---|:---|:---|
| **A** | 用 ASCII 字符密度表现明暗 | `--style classic`、`contour`、`minimal`、`matrix`、`ink`、`vintage` 或 `dot` |
| **B** | 每格一个彩色整块 `█` | `--dot-mode 1` 切换为彩色点阵 |
| **C** | 用 `▀` 在每格放两个上下排列的色块 | 适合保留全彩画面的纵向细节 |
| **D** | 每格一个 2×4 的彩色盲文点阵 | `--threshold 0–255` 调节点的疏密 |

`contour` 在边缘选用有方向的笔画。A 和 B 的点阵也能用 `--threshold` 调整密度。D 默认使用 Bayer 有序抖动。

B 和 C 默认使用 24 位真彩色。用 `--palette 216 --dither atkinson` 可以生成 216 色的抖动效果。点阵也支持 `ordered`、`floyd-steinberg`、`atkinson` 和 `none`。误差扩散比有序抖动更耗 CPU。

### 导出

在桌面界面点击**导出**，或在命令行指定 `--export PATH`。`--rows` 设置目标字符行数，可选 1–500，默认 120。导出保持源画面的比例，尺寸控制在横向或竖向的 4K 范围内。

- **MP4 和 AVI** 导出完整视频。帧率上限按源时间轴采样，GIF 逐帧使用原始延时。FFmpeg 用 H.264 编码 MP4，并合入可用的源音轨。缺少 FFmpeg 时，可由 OpenCV 导出静音 MP4 或 AVI。
- **PNG、TXT 和 HTML** 导出首帧。PNG 保存字符画图像，TXT 保存纯字符，HTML 保留前景和背景颜色。
- 取消导出会清理未完成的文件。导出成功后才替换目标文件。

终端效果取决于可用的字符格和字体。Windows 上建议使用 Windows Terminal 显示 Unicode 和真彩色。需要更多细节时，可以提高导出的字符行数。播放音频优先使用 `ffplay`，缺少时可通过 FFmpeg 和 pygame 播放。

模块分工、测试和打包步骤见 [贡献指南](CONTRIBUTING_CN.md)。
