# Repository Guidelines

## 项目结构与模块组织

RingNes 是一个默认使用 Python 标准库、可选 Cython 核心后端的 NES 模拟器原型。

- `cpu.py`：6502 CPU 指令、寄存器、寻址模式和中断。
- `apu.py`、`apu_channels.py`：Python NTSC APU 参考模型、四声道、混音、PCM 采样及 IRQ。
- `audio.py`：有界 PCM 队列、声卡输出及标准库 WAV 导出。
- `ppu.py`：PPU 2C02 寄存器、VRAM、调色板及背景/精灵渲染。
- `bus.py`：CPU、PPU、卡带之间的地址映射、时钟和 OAM DMA。
- `cartridge.py`：iNES ROM 加载和 Mapper 选择。
- `Mapper/`：各 Mapper 实现，如 `mapper_000.py`。
- `display.py`：主进程的 Tkinter 显示；`main.py`：入口和窗口生命周期。
- `runtime.py`：spawn 核心进程、控制管道、共享按钮状态和 RGB 帧缓冲。
- `registers.py`：共享的固定位宽硬件寄存器；`mirroring.py`：显存镜像模式。
- `framebuffer.py`：像素类型和帧缓冲；`palette.py`：NES 默认 64 色调色板。
- `native/`：CPU/PPU/总线与 `apu.pyx` APU 内核的 Cython 源码；`compiled/<system>/<arch>/<python_abi>/`：本地编译产物，不提交。
- `README.md`：运行、架构、范围、测试及开发路线的统一说明；测试放在 `tests/`。

ROM 应放在本地 `Rom/` 或 `roms/` 目录中，不得提交到仓库。

## 构建、测试与开发命令

项目要求 Python 3.10+，命令行默认使用 Cython 核心。Python 模拟核心和 WAV 导出没有第三方依赖，声音播放使用 sounddevice；
默认开启声音，`--no-audio` 可关闭。Python 参考后端
用 `--backend python` 选择。Cython 后端使用
`uv sync --group native` 安装构建工具，`uv run --group native python native_build.py`
编译；原生行为变化须运行 Python/原生差分测试及基准，不能只检查 FPS。

```bash
python -m venv .venv                 # 创建虚拟环境
python -m pip install -r requirements.txt
python -m compileall -q .            # 检查 Python 语法
python display.py path/to/game.nes   # 启动 Tkinter 显示原型
python main.py path/to/game.nes      # 启动主入口原型
```

测试使用标准库 `unittest`，运行 `python -m unittest discover -s tests -v`。新增测试请放入 `tests/`；临时验证脚本使用 `tests/scratch_*.py`，不提交仓库。

## 编码风格与命名约定

使用 4 个空格缩进和 UTF-8 编码。函数与变量使用 `snake_case`，类使用 `PascalCase`，常量使用大写命名。模拟器核心逻辑应与 Tkinter 解耦。CPU 和内存边界必须明确保留 8 位/16 位截断；涉及硬件时序或地址映射时补充注释。项目未配置格式化工具或 Linter，请遵循 PEP 8，并运行 `git diff --check`。

## 测试规范

优先为 CPU 标志位、寻址模式、Mapper 银行映射、总线镜像、PPU 寄存器和 DMA 编写确定性单元测试。测试文件命名为 `test_<module>.py`，测试函数命名为 `test_<behavior>`。每修复一个模拟器缺陷，都应增加对应回归测试。测试 ROM 必须合法使用，且不得提交二进制 ROM。

## Commit 与 Pull Request 规范

现有提交信息较短，多使用祈使句，但格式并不统一。新提交应使用简洁明确的祈使句，例如：`Fix Mapper 000 address bounds`。每个提交保持单一目的。PR 应说明修改的硬件行为、列出执行过的验证命令及结果、说明使用的 ROM 或测试夹具；涉及画面变化时附截图或短视频，并注明已知兼容性限制。

## 安全与配置提示

不得提交版权 ROM、存档、模拟器状态、虚拟环境、日志或凭据。通过命令行显式传入 ROM 路径，并在处理不受信任的输入前检查文件加载逻辑。
