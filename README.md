# RingNes

基于 Python 标准库实现的 NES 模拟器学习项目。

## 项目状态

当前处于原型和调试阶段。主入口已接入 Tkinter 窗口及单线程时钟循环，
CPU、PPU、系统总线、卡带解析和 Mapper 框架已经建立。CPU 已通过 nestest
全部 8991 条指令的状态与周期对比。PPU 渲染时序、其他非官方 CPU 指令及
部分 Mapper 仍在完善中，尚不具备完整游戏兼容性。

详细目标和验收标准见 [REQUIREMENTS.md](REQUIREMENTS.md)。

## 特性范围

- 6502 CPU 基础指令、寄存器和中断逻辑
- PPU 2C02 基础寄存器、VRAM、调色板、Name Table、Pattern Table 和 OAM 逻辑
- CPU/PPU/卡带之间的系统总线及 OAM DMA 基础逻辑
- iNES 卡带头、PRG/CHR 数据读取
- Mapper 000、001、002、003、004、066 的实现或代码框架
- Tkinter 调试显示原型
- 标准 NES 手柄串行接口和 1P 键盘映射

暂不支持 APU、USB 手柄与扩展输入设备、NES 2.0 和所有 Mapper 的完整兼容性。

## 环境要求

- Python 3.10+
- Tkinter（部分 Linux 发行版需要单独安装系统包）
- 无第三方 Python 依赖，依赖说明见 [requirements.txt](requirements.txt)

## 快速开始

```bash
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\\Scripts\\activate
python -m pip install -r requirements.txt
```

准备一个自己拥有使用权的 iNES ROM。ROM 文件和 `Roms/` 目录已被 `.gitignore` 排除，不应提交到仓库。

启动窗口并自动运行 ROM：

```bash
uv run main.py ./Roms/nestest.nes
```

也可使用已激活、支持 Tkinter 的 Python 环境：

```bash
python main.py path/to/your-game.nes
```

`display.py` 是同一启动流程的兼容入口。默认按 2 倍显示，`--scale 1` 至
`--scale 4` 可调整大小。空格暂停/继续，R 复位，Esc 或关闭窗口退出。

默认连接 1P 标准手柄，窗口获得焦点后使用以下映射：

| 键盘 | NES 按钮 |
| --- | --- |
| Z / X | A / B |
| Enter（含数字键盘 Enter） | Start |
| 右 Shift | Select |
| 方向键 | 上 / 下 / 左 / 右 |

支持斜向和多键组合；上下或左右同时按下时对应方向取中立。窗口失焦、暂停、
复位或退出时会释放游戏按钮，防止粘键。暂停时仍处理释放事件，窗口快捷键
只在首次按下时触发，系统重复按键不会连续暂停或复位。

模拟器和 Tkinter 在同一线程内运行，每次事件回调只推进有限时钟，
一帧完成后再刷新图像；性能不足时会降低实际帧率。
启动及运行日志写入 `logs/runtime-<时间戳>.log`；`--debug` 可额外记录 CPU 指令，
默认不逐指令刷屏。无效 ROM、文件缺失或无法初始化 Tkinter 时会给出错误并退出。
运行错误会停止时钟推进，在状态栏提示原因，详细信息见日志；R 可尝试复位。

窗口模式从 ROM 的复位向量启动；nestest 的 `$C000` 自动验证仍使用
`python -m tests.run_nestest`。2P 默认未连接；窗口启动不代表已通过 ROM 验证。

## 目录结构

```text
RingNes/
├── main.py              # 命令行入口和单线程事件循环
├── bus.py               # CPU/PPU/卡带总线
├── cpu.py               # 6502 CPU
├── ppu.py               # PPU 2C02
├── cartridge.py         # iNES 卡带加载
├── display.py           # Tkinter 帧缓冲显示
├── controller.py        # NES 手柄按钮、锁存及串行协议
├── keyboard.py          # 键盘事件映射、重复事件和焦点处理
├── framebuffer.py       # Pixel 像素与 FrameBuffer 帧缓冲
├── palette.py           # NES 默认 64 色调色板
├── registers.py         # 固定位宽硬件寄存器
├── mirroring.py         # 显存镜像模式
├── Mapper/              # Mapper 实现
├── tests/               # unittest 测试、ROM 下载器和测试说明
├── Roms/                # 本地 ROM（不提交）
├── logs/                # 本地测试和运行日志（内容不提交）
├── REQUIREMENTS.md      # 项目需求与路线图
└── requirements.txt     # Python 依赖声明
```

## 测试

```bash
python -m tests.download_roms              # 下载并校验本地 nestest 资源
python -m tests.download_roms --suite ppu  # 准备基础 PPU ROM
python -m unittest discover -s tests -v    # 运行测试
python -m tests.run_nestest                # 完整执行 CPU 测试并输出日志
```

测试使用标准库 `unittest`，详细覆盖范围和 ROM 来源见 [tests/README.md](tests/README.md)。
临时脚本统一放在 `tests/scratch_*.py`，不纳入自动回归或 Git。
ROM 或参考日志缺失时跳过对应的 ROM 测试；资源齐全时，单元测试会自动执行
完整 nestest 回归。也可独立运行完整 CPU 验证，将结果和日志写入 `logs/`；
发现差异后继续执行至 ROM 返回或达到安全上限，通过时退出码为 0，失败为 1。

PPU 审查中的 15 项缺陷复现已全部转为通过的普通测试；三个基础 blargg PPU ROM
已通过画面验收。分批修复、测试结果和剩余兼容性范围见
[PPU 测试计划](tests/PPU_TEST_PLAN.md)。可通过以下命令运行并导出结果截图：

```bash
python -m tests.run_ppu_rom Roms/ppu-palette_ram.nes --frames 60
```

## 参考资料

- [olcNES](https://github.com/OneLoneCoder/olcNES)
- [NESdev Wiki](https://www.nesdev.org/wiki/Nesdev_Wiki)

## 许可证与 ROM 版权

本项目当前未声明正式开源许可证，使用、修改和分发前请先确认项目所有者的授权意图。NES ROM 不属于本项目内容；请仅使用自己拥有或获授权使用的 ROM。
