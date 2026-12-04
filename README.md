# RingNes

NES 模拟器学习项目，命令行默认使用 Cython 加速核心，保留仅依赖标准库的 Python 后端。
要求 Python 3.10+；窗口使用 Tkinter。
当前仍处于原型阶段：CPU 已通过 nestest 的 8991 条指令状态及周期对比，
PPU 和部分 Mapper 尚未完整实现，暂不具备完整游戏兼容性。

## 运行

使用支持 Tkinter 的 Python 环境，首次先构建原生核心：

```bash
uv sync --group native
uv run --group native python native_build.py
uv run main.py Roms/nestest.nes
```

不使用原生后端时，运行 `python main.py path/to/game.nes --backend python`，
该模式的模拟核心没有第三方 Python 依赖；Tkinter 需由 Python 安装环境提供。
`display.py` 保留为兼容入口，`--scale 1` 至 `--scale 4` 调整显示倍率，默认 2 倍。
ROM 请放在本地 `Roms/`，不得提交到仓库。

默认开启声音，Cython 后端使用原生 APU，Python 后端保留参考 APU；sounddevice 随项目依赖安装：

```bash
uv sync --group native
uv run --group native python native_build.py
uv run main.py path/to/game.nes
```

默认打开音频设备播放四声道，状态栏显示 Audio；
`--no-audio` 关闭播放及 PCM 生成，保留 APU 寄存器和 IRQ 时序。
缺少依赖或设备不可用时明确报错，可用 `--no-audio` 静音运行。
默认原生核心已加速声道、混音与 PCM 采样；Python 参考后端仍可能低于实时速度，生产不足时补静音。
可先离线合成再播放，用于脱离整机性能验证音频链路：

```bash
uv run python -m tests.run_apu_audio --seconds 1 --output logs/apu-demo.wav
uv run python -m tests.run_apu_audio --seconds 1 --play
```

`--channel pulse1/pulse2/triangle/noise/mix` 选择生成的测试音，`--rom` 可离线渲染本地 ROM。
WAV 为 48 kHz、单声道 PCM16；导出与 APU 本身无需第三方依赖。

| 键盘 | 操作 |
| --- | --- |
| Z / X | A / B |
| Enter（含数字键盘） / 右 Shift | Start / Select |
| 方向键 | 移动 |
| 空格 / R / Esc | 暂停或继续 / 复位 / 退出 |

默认连接 1P，2P 未连接。支持多键组合，相反方向同时按下时取中立；
失焦、暂停、复位和退出时清除按钮，快捷键不随系统重复按键反复触发。
ROM 加载或核心运行错误显示在状态栏；R 可尝试复位，核心退出后会重新启动。
窗口初始化失败会在终端报错。关闭窗口会停止并回收核心进程。

运行日志自动写入 `logs/runtime-<时间戳>.log`，包含进程名称；
`--debug` 额外记录 CPU 指令，可能显著降低速度并产生大量日志。

## 架构与范围

窗口主进程只处理 Tkinter 显示、按键和控制命令。独立的 spawn 子进程
连续推进 CPU、PPU 和 DMA，三者仍共享同一条模拟时钟。
控制命令通过管道传递，按钮使用共享字节，最新完整 RGB 帧使用带锁的共享缓冲。
窗口读取不到锁时跳过本轮，只显示新帧，不积压画面；复位确认前不读取旧帧。
支持 Tk 文件事件的平台通过管道通知唤醒窗口，每次最多保留一个未消费的帧通知；
其他平台继续使用 8 ms 轮询。另有定时检查负责发现核心异常退出。
状态栏分别显示核心和显示 FPS，核心上限为 60 FPS，实际速度还受窗口调度影响。

| 模块 | 职责 |
| --- | --- |
| `main.py`、`display.py`、`keyboard.py` | 入口、窗口生命周期、图像上传和键盘映射 |
| `runtime.py` | 核心进程、控制通信、共享按钮及 RGB 帧 |
| `cpu.py` | 6502 指令、寻址、标志位、Reset/IRQ/NMI |
| `apu.py`、`apu_channels.py` | Python NTSC APU、四声道波形、非线性混音、采样与 IRQ |
| `audio.py` | 有界 PCM 环形缓冲、可选音频设备回调及标准库 WAV 导出 |
| `ppu.py` | PPU 寄存器、显存、背景和精灵渲染，输出 256×240 帧 |
| `bus.py`、`cartridge.py` | 地址镜像、硬件时钟、OAM DMA、iNES 校验及卡带加载 |
| `Mapper/` | Mapper 000、001、002、003、004 的实现或框架 |
| `controller.py` | 标准手柄锁存和串行读取协议 |
| `registers.py`、`mirroring.py` | 固定位宽寄存器与显存镜像模式 |
| `framebuffer.py`、`palette.py` | 像素、帧缓冲和 NES 默认调色板 |
| `native/` | Cython `.pyx` 源文件及 `.pxd` 类型声明 |
| `compiled/` | 按系统、架构和 Python ABI 隔离的本地编译产物，不提交 |
| `tests/` | 标准库 unittest 测试、ROM 下载和验证工具 |
| `Roms/`、`logs/` | 自动创建的本地资源、日志、截图和测试报告，不提交 |

原生构建目录约定为 `compiled/<system>/<arch>/<python_abi>/`，系统使用
`macos`、`linux` 或 `windows`，例如 `compiled/macos/arm64/cpython-310/`。
macOS/Linux 扩展为 `.so`，Windows 为 `.pyd`；不同系统、架构或 ABI 的产物
不得混用。

### Cython 核心

原生核心包含 CPU、PPU、总线、DMA 和标准手柄协议，在一个扩展内使用 C 类型
及直接调用。APU 的帧序列器、四声道、混音和 PCM 采样也在同一扩展内使用 C 类型，
原生总线直接调用，不再逐 CPU 周期回到 Python。
Python 每次最多调用一次 `advance(1024)`，内部仍逐时钟执行，
不跳过硬件事件。仅支持标准 Mapper 000 的水平/垂直镜像，保留参考实现的
指令边界访存模型及已知限制。默认后端为 `cython`，无需额外传参。

```bash
uv run python -m tests.run_benchmark Roms/nestest.nes --frames 24 --warmup 6 --include-ppu-only
```

构建需要 C 编译器和 Python 开发头文件：macOS 使用 Xcode Command Line Tools，
Linux 使用系统开发工具，Windows 使用兼容 CPython 的 MSVC 工具链。
Cython/setuptools 仅是可选构建依赖，编译后的扩展运行不需要安装它们。
`--backend auto` 在未构建扩展或 Mapper 不支持时使用 Python；默认的 `cython`
会报告这些错误，也可用 `--backend python` 明确使用参考实现。
状态栏显示实际后端；原生对象在核心子进程内创建。
生成的 C、分析 HTML、中间文件和扩展均写入 `compiled/`，不提交仓库。
差分测试使用 `python -m unittest tests.test_native_ppu tests.test_native_apu tests.test_native_core tests.test_native_runtime -v`；
未构建对应解释器的扩展时会跳过，应先构建再进行原生验收。
接入 Python APU 前的一次 nestest 配对基准（6 帧预热、24 帧计时）中，纯 Python、仅原生 PPU、
完整原生核心分别约为 4.07、16.83、924 FPS，30 帧输出和边界状态一致。
这些是关闭窗口及限速的短样本吞吐；运行时仍限制核心为 60 FPS。
本机 Tcl/Tk 9.0.3 构建未提供线程标志，触发 `_tkinter` 默认 20 ms 等待。
窗口运行期间将此路径的等待缩短至 2 ms，关闭时恢复原值，线程化 Tcl 不作调整。
同轮窗口对比（2 倍缩放、30 帧预热、180 帧采样），原轮询约 40.48 FPS，
优化后约 59.99 FPS，平均刷新间隔由 24.70 ms 降至 16.67 ms；同为 APU 接入前的数据。
这是图像上传回调的帧率，不包含显示器扫描输出的测量；结果随平台及 Tcl/Tk 构建变化。
可重复运行窗口基准，JSON 报告保存在本地 `logs/`：

```bash
uv run python -m tests.run_window_benchmark Roms/nestest.nes
```

原生 CPU 同样匹配 nestest 全部 8991 条指令、周期总数和成功码。
`Bus(backend='cython')` 保留为仅替换 PPU 的参考桥接，实时运行使用完整原生核心。

已覆盖 CPU 位宽和标志位、总线镜像、256 字节 DMA、IRQ 指令边界与 NMI 优先、
NROM 写保护，以及 PPU 寄存器、读缓冲、镜像、精灵优先级和基本帧时序。
`UnsignedRegister` 仅截断硬件存储；ALU 中间值保留进位，ROM 偏移和软件计数不截断。

Python 与原生后端实现相同的 NTSC APU 模型：`$4000–$4013/$4015/$4017` 写入、
长度计数器、四步/五步帧序列、`$4017` 延迟复位、帧 IRQ 与 Mapper IRQ 合并。
`$4015` 支持只读调试及正常读取副作用；`$4017` 读取仍为第二手柄。
APU 在 OAM DMA 期间继续计时，暖复位保留序列模式并采用确定性的复位相位。
已实现双脉冲的占空比/包络/扫频、三角波线性计数器、噪声 LFSR，
以及精确公式查表的非线性混音。采样使用 NTSC CPU 有理频率累计相位，
对采样区间内的 DAC 输出作面积平均，再进行简化的 90 Hz 高通和 14 kHz 低通滤波。
该滤波/降采样尚不是完整带限合成或精确模拟电路模型。
支持 `$4011` 的直接 DAC 电平；DMC 取样、解码和 DMA 尚未实现，不报告虚构的播放活动。
CPU 指令级访存仍限制精确时序。

播放回调只消费核心进程内的 PCM 环形缓冲，不运行模拟或操作 Tk。
队列容量为 4096 样本，目标预缓冲 960 样本（20 ms），设备每块请求 480 样本。
声音开启时由音频消费速度控制核心推进，不叠加固定 60 FPS 限速；
CPU 太慢时补静音并重新预缓冲，队列偏满时核心等待且继续响应控制命令。
暂停、复位和退出清理旧声音，采样相位跨视频帧和普通取缓冲操作保留。
导出、播放基准及欠载统计写入本地 `logs/`。
同机四声道配对基准（6 帧预热、24 帧计时、48 kHz PCM 开启、不限速、无窗口和设备 I/O）中，
同一套原生 CPU/PPU 搭配 Python APU 约 11.23 FPS，搭配原生 APU 约 157.55 FPS，
提升约 14.0 倍，30 帧 PCM 字节、画面及边界状态一致。
真实声卡加 Tk 窗口复测（2 倍缩放、60 帧预热、240 帧采样）约 60.19 显示 FPS，
核心报告约 59.97 FPS，当前短样本音频欠载为 0；不代表所有 ROM 或设备均无欠载。
同时将共享 RGB 写入从 ctypes 逐字节赋值改为缓冲区复制，以减少音频生产被画面发布延迟。
浮点编译禁用乘加收缩，采样使用与 Python 相同的偶数舍入；保留 Python 参考模型作精确差分。
原生 APU 的单元测试复用参考模型契约，额外覆盖多采样率、随机带时间戳写入、IRQ 和逐字节 PCM。
基准可复现（默认生成四声道测试 ROM，也可传入本地 NROM）：

```bash
uv run python -m tests.run_apu_benchmark --frames 24 --warmup 6
uv run python -m tests.run_apu_benchmark --rom Roms/nestest.nes
uv run python -m tests.run_window_benchmark path/to/game.nes --mode optimized --audio
```

`NativeBus(cart, apu_backend='python')` 仅保留为旧桥接路径，供同机配对基准使用。
实时运行默认使用原生 APU；扩展更新后需重新运行 `native_build.py`。

尚不支持 DMC 样本播放、PAL APU、扩展音源、NES 2.0、磁盘系统、USB 手柄、2P 键盘映射、连发和扩展设备。
Mapper 001–004 的部分映射及 IRQ 行为未完成，Mapper 066 未实现；
其余非官方操作码和 JAM/KIL、逐周期 CPU 总线访问、中断采样延迟、精灵溢出硬件缺陷、
VBlank/NMI 边界抑制、色彩强调和部分渲染期寄存器行为仍需完善。

## 性能瓶颈

当前逐时钟的纯 Python 实现尚不能实时运行。以下为 `0bdeee7` 版本在
macOS ARM64、CPython 3.10.20 下的无窗口核心基准：每种场景运行 10 帧，
前 2 帧预热，后 8 帧计时，不开启指令日志；FPS 不包含窗口显示和 RGB 传递开销。

| 场景 | 核心 FPS | 平均每帧耗时 |
| --- | ---: | ---: |
| nestest 窗口场景的 CPU/PPU/Bus 推进 | 2.23 | 449 ms |
| 基础调色板 ROM 初始化场景 | 2.76 | 363 ms |
| 临时生成的 8×16 精灵场景 | 1.44 | 693 ms |

这是短样本对比，不代表所有游戏或 ROM 验收结果。nestest 的 CPU 自动验证通过也不
代表模拟器达到实时速度；以 2.23 FPS 计算，达到 60 FPS 仍需约 27 倍吞吐提升。

主要成本来自每帧约 8.9 万个 PPU 时钟中的 Python 分支、函数调用、属性访问和位运算。
两帧 nestest 场景的独立剖析中，PPU 累计耗时约占 73%，CPU 约占 20%；
寄存器描述符读写自身约占 23%，已包含在前两者中，不能相加。
双进程已消除窗口调度对核心的频繁等待，剩余瓶颈主要在核心计算。

寄存器存储和紧凑缓冲仍可优化，但仅消除当前描述符开销的粗略理论上限约为 1.3 倍，
实际收益更低；这些局部重构不足以直接达到 60 FPS。更大的提升需要减少逐时钟
解释执行，例如按安全的硬件事件边界批量推进，或引入原生核心；收益尚需原型实测。
批量推进必须保留 CPU 寄存器访问、DMA、Mapper IRQ、VBlank/NMI 和扫描中改色的顺序。

当前 CPython 3.10 受 GIL 限制，多线程不能让核心 Python 计算有效跨核并行，
CPU/PPU 的时序依赖也使拆线程需要频繁同步，参见
[Python 线程说明](https://docs.python.org/3.10/library/threading.html)。
本地测量与剖析保存在被 Git 忽略的 `logs/ppu-second-batch-comparison.json` 和
`logs/ppu-batch2-after-*-profile.txt`，不会随源码分发。

## 测试

在项目根目录运行：

```bash
python -m unittest discover -s tests -v
python -m tests.download_roms --suite all
python -m tests.run_nestest
python -m tests.run_ppu_rom Roms/ppu-palette_ram.nes --frames 60
```

下载资源固定于 [nes-test-roms 版本 95d8f62](https://github.com/christopherpow/nes-test-roms/tree/95d8f621ae55cee0d09b91519a8989ae0e64753b)，
校验 SHA-256 后保存到扁平的 `Roms/`。`--suite cpu` 或 `--suite ppu` 可单独下载。
保留原作者说明 `nestest.txt` 和 `ppu-tests-readme.txt`，不随源码分发第三方 ROM。
缺少 nestest 资源时，对应测试会跳过；资源齐全后自动执行完整 CPU 回归。

| 验证 | 判定与边界 |
| --- | --- |
| CPU / nestest | 从 `$C000` 比对 8991 条指令的 PC、A/X/Y/P/SP 和周期，返回 `$0001` 且 `$0002/$0003` 为零；不验证 PPU/APU 时序 |
| PPU 单元测试 | 寄存器、VRAM、OAM、精灵合成、NMI 与奇偶帧时序；已有缺陷由回归测试覆盖 |
| APU 与音频测试 | 帧事件/长度/IRQ、包络/扫频、波形频率/LFSR、混音、跨块采样一致性、FIFO/欠载/暂停及设备失败；原生/参考核心比较 PCM；不代表 DMC 或全部时序 ROM 验收 |
| 基础 PPU ROM | `ppu-palette_ram.nes`、`ppu-sprite_ram.nes`、`ppu-vram_access.nes` 已运行并按原作者说明确认画面 `$01` 通过 |
| 进程及窗口 | 真实子进程执行生成的 NROM，验证按键改变画面、暂停、复位、异常恢复、管道断开和子进程回收；窗口逻辑另用 mock 测试 |

`run_nestest` 输出逐指令 trace、运行输出及 JSON 报告；退出码 0 表示通过，
1 表示验证失败，2 表示输入错误。`--max-instructions` 可限制执行数量。
`run_ppu_rom` 输出 PNG 和 JSON，退出码 0 **仅表示完成指定帧数**，仍需按原作者说明
检查画面；旧 blargg PPU ROM 的成功码为画面上的 `1`，不使用 `$6000` 状态协议。
日志和截图默认写入 `logs/`，两种验证工具均支持 `--log-directory`。

正式测试使用 `tests/test_*.py`；临时脚本使用被 Git 忽略的 `tests/scratch_*.py`。
提交前检查语法并运行 `git diff --check`；修复缺陷时补充对应回归测试。

## 后续计划

1. 扩大原生核心的回归场景，验证更多平台的窗口刷新与输入延迟。
2. 补充 sprite hit、sprite overflow、ppu_vbl_nmi 等时序 ROM，完善逐周期行为。
3. 完善现有 Mapper 的 CHR/PRG 映射和 MMC3 IRQ，再扩展 Mapper 066。
4. 扩大原生 APU 及声音设备回归，补齐 DMC，再增加单步调试和更多输入设备。

## 参考与版权

参考 [NESdev Wiki](https://www.nesdev.org/wiki/Nesdev_Wiki)、
[Emulator tests](https://www.nesdev.org/wiki/Emulator_tests) 和
[olcNES](https://github.com/OneLoneCoder/olcNES)。
项目尚未声明正式开源许可证，使用和分发前请确认所有者授权。
仅使用自己拥有或获授权使用的 ROM；仓库不得提交 ROM、存档、日志、虚拟环境或凭据。
