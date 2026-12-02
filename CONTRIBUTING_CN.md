# 贡献指南

有想法或修了个 bug？直接提 PR。

> [English version](CONTRIBUTING.md)

## 环境

```bash
git clone https://github.com/vacamangadass-gif/TerminalArt.git && cd TerminalArt
uv sync
```

## 运行检查

```bash
uv run python -m unittest discover -s tests -v
uv run python -m main --gui demo_A.gif
uv run python -m main demo_C.gif --mode C --fps 24 --export smoke.mp4
```

导出集成测试使用 `PATH` 中的 `ffmpeg` 和 `ffprobe`。在 Windows 上安装 `ffplay` 后也可运行音频进程清理测试。运行 `build.bat` 会用 PyInstaller 生成 `dist/TerminalArt.exe`。

## 代码结构

| 文件 | 职责 |
|:---|:---|
| `src/main.py` | 命令行参数和桌面应用入口 |
| `src/core/media_decoder.py`、`src/core/timing.py` | 逐帧读取 RGB 数据，按源时间轴采样 |
| `src/core/char_mapper.py`、`src/core/dithering.py` | 适配字符网格、选择字形、处理抖动 |
| `src/core/cell_frame.py` | 共用字形和 RGB 网格，生成 ANSI 文本行 |
| `src/core/playback.py`、`src/core/audio.py` | 调度播放帧和音频 |
| `src/core/windows_job.py` | 将 Windows 上的 FFplay 进程绑定到对应的播放会话 |
| `src/core/terminal_renderer.py` | 更新有变化的终端行 |
| `src/core/rasterizer.py` | 绘制桌面和导出图像使用的字符网格 |
| `src/core/file_saver.py`、`src/core/video_encoder.py` | 导出快照或逐帧写入视频编码器 |
| `src/gui/main_window.py`、`src/gui/preview.py` | 桌面控件、画面预览和导出进度 |
| `src/gui/player_window.py`、`src/gui/player_viewport.py` | 在桌面窗口播放和缩放字符画 |
| `src/gui/window_geometry.py`、`src/gui/windows_window.py` | 适配屏幕可用区域，在 Windows 上拖拽缩放时保持画面比例 |

播放和导出按需解码。新增渲染和导出功能时使用字符网格，由终端输出层生成 ANSI。

## 可以继续做的方向

- 测量大尺寸真彩色网格的 ANSI 输出吞吐量，对比原生终端图形协议的表现。
- 用有代表性的视频比较 NVENC、AMF、QSV 和软件编码的速度及画质。
- 改善误差扩散在连续运动画面中的稳定性。

## 代码风格

- 在能说明接口含义的地方加类型标注。
- 使用 4 空格缩进，尽量把行宽控制在 100 字符以内。
- 注释解释实现选择。像素级计算优先用 NumPy。

报告问题时，请附上系统和终端名称、Python 版本、输入文件类型和预期效果。
