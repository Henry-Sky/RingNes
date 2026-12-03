# 测试

在项目根目录运行，使用 Python 3.10+ 标准库，无需安装测试框架：

```bash
python -m unittest discover -s tests -v
```

- `test_cpu.py`：复位向量、LDA 标志位、ADC 进位及零页索引回绕。
- `test_mapper.py`：NROM PRG 镜像和 CHR RAM/ROM 写映射。
- `test_roms.py`：可选的 nestest 卡带加载和完整 8991 条指令回归；缺少资源时跳过。
- `test_cpu_width.py`：寄存器立即回绕、ALU 进位/借位/有符号溢出、栈和地址跨界。
- `test_bus.py`：RAM 端点和镜像、总线位宽、DMA 的 256 字节传输及结束回绕。
- `test_bus_irq.py`：IRQ 指令边界、屏蔽/DMA 保持、NMI 优先、RTI 重入及中断源确认。
- `test_controller.py`：全部 256 种状态、strobe 边沿、冻结报告、尾部 1 和调试读取。
- `test_bus_controller.py`：双端口、未连接状态、CPU 数据总线锁存和实际 CPU 读取程序。
- `test_keyboard.py`：默认映射、系统重复事件、组合键、失焦、暂停和复位。
- `test_ppu.py`：15 位滚动寄存器、14 位显存总线、8 位 OAM、移位器和调色板。
- `test_cartridge.py`：用临时生成的 iNES 数据验证 CHR RAM 和卡带读写边界。
- `test_nestest_runner.py`：验证完整执行工具的通过、失败和超时判定。
- `test_main.py`：启动事件循环、分段推进、暂停/继续、复位、错误停止和关闭清理。
- `test_display.py`：图像上传、缩放、帧尺寸校验；可在无 Tk 的环境中运行。
- `test_unofficial_cpu.py`：80 个非官方操作码的长度、寻址、周期、写回和标志位。
- `test_ppu_behavior.py`：PPU 正常行为和已修复缺陷的回归；原有 15 项
  expected failure 已全部转为普通测试，涵盖精灵、NMI、镜像和帧边界。
- `test_ppu_capture.py`：无 GUI 帧缓冲 PNG 导出的尺寸、像素和校验值。

PPU 审查发现、四批修复记录、基础 ROM 验收与剩余范围见
[PPU_TEST_PLAN.md](PPU_TEST_PLAN.md)。

临时验证脚本也放在本目录，使用 `scratch_*.py` 命名；此类脚本不被自动测试发现，
并已被 Git 忽略。正式回归测试使用 `test_*.py`，不在根目录放临时测试脚本。

## 测试 ROM

根据 [Nesdev Wiki](https://www.nesdev.org/wiki/Nesdev_Wiki) 的
[Emulator tests](https://www.nesdev.org/wiki/Emulator_tests) 目录，先使用
kevtris 的 nestest 验证 CPU。下载 ROM、原始说明及 Nintendulator 参考日志：

```bash
python -m tests.download_roms
python -m tests.download_roms --suite ppu  # 基础 PPU ROM 及原作者说明
```

资源直接保存到 `Roms/`：`nestest.nes`、`nestest.txt` 和 `nestest.log`。
PPU 资源使用 `ppu-` 前缀，保留原有扁平目录；`--suite all` 下载两组资源。
整个 `Roms/` 已被 Git 忽略。
下载器固定镜像版本并验证 SHA-256；已有文件校验通过时不重复联网。
来源为 Nesdev 列出的
[测试 ROM 镜像](https://github.com/christopherpow/nes-test-roms/tree/95d8f621ae55cee0d09b91519a8989ae0e64753b/other)。
原作者及使用说明保留在下载的 `nestest.txt` 中；这些第三方资源不适用本项目的
许可证声明，也不随源码提交或重新分发。

nestest 的自动测试入口是 `$C000`，测试结果写入 `$0002/$0003`，
错误码参见 `nestest.txt`；CPU 状态可逐指令与 `nestest.log` 比较。

## 完整 CPU 验证

```bash
python -m tests.run_nestest
```

使用实际 CPU、卡带和 CPU 总线映射，从 `$C000` 运行自动测试，按参考日志
初态设置寄存器，逐指令比较 PC、A、X、Y、状态、栈指针和 CPU 周期。
本测试直接驱动 CPU，不验证 PPU/APU 时序，也不验证复位初态。

发现差异后继续执行，直到最外层 RTS 返回 `$0001` 或达到 100000 条指令上限；
每条指令也有 32 CPU 时钟上限，防止测试挂起。
只有正常返回、全部参考指令匹配、指令总数一致且 `$0002/$0003` 都为零时才通过。
通过退出 0，验证失败退出 1，输入错误退出 2。

`logs/` 下按时间戳生成逐指令 `.trace.log`、原型输出 `.runtime.log` 和结果 `.json`。
报告记录首个差异、匹配前缀长度、实际执行数量、停止原因和 ROM 结果码。
可用 `--max-instructions` 调整上限，或通过 `--log-directory` 指定输出位置。
资源齐全时，单元测试也会执行完整 ROM 回归；通过不包含被跳过的 ROM 测试。

## 位宽约定与审查结果

寄存器通过 `registers.UnsignedRegister` 在每次赋值时截断，读出值仍是普通 `int`。
硬件位宽依据 [CPU registers](https://www.nesdev.org/wiki/CPU_registers)、
[PPU scrolling](https://www.nesdev.org/wiki/PPU_scrolling) 和
[PPU registers](https://www.nesdev.org/wiki/PPU_registers)。
CPU 的 A/X/Y/P/SP 为 8 位，PC 和有效地址为 16 位；PPU 的 v/t 为 15 位，
对外显存地址为 14 位，背景移位器为 16 位、精灵移位器为 8 位。
DMA 的页面、偏移和数据为 8 位，MMC1 串行/控制寄存器为 5 位，MMC3 IRQ 为 8 位。
内存写入先限制字节宽度，再写入字节存储。

ALU 临时值不使用寄存器描述符，保留第九位或负值以计算进位、借位和溢出。
相对位移转换为有符号整数，形成目标地址时才截断；ROM 银行偏移、扫描线、
周期计数等软件状态保持普通整数，不套用 CPU 地址或数据宽度。

修复包括：INX/INY/DEX/DEY 的标志位时机、ASL 进位、栈和 PC 跨界、
PLP/RTI 状态恢复、BRK 返回地址、RAM/Mapper 端点、DMA 回绕、PPU 位域移位和
调色板镜像、OAM 字节寻址及 CHR RAM 写入。生成的测试夹具均为临时数据，
不向仓库加入二进制 ROM。

完整 nestest 已通过：8991 条指令边界的 PC、A、X、Y、P、SP、CPU 周期
全部一致，最外层 RTS 正常返回 `$0001`，`$0002/$0003` 均为零。

## 非官方指令兼容性

依据 [NESdev 非官方指令表](https://www.nesdev.org/wiki/CPU_unofficial_opcodes)
补齐 nestest 覆盖的 80 个编码：27 个非官方 NOP、6 个 LAX、4 个 SAX、
SLO/RLA/SRE/RRA/DCP/ISC 各 7 个，以及 `$EB` 的立即数 SBC 别名。
`ISC` 在参考日志中写作 `ISB`。

NOP 按实际寻址模式读取操作数，绝对 X 索引跨页时增加周期；LAX 的索引读取
同样处理跨页周期。六组读改写组合指令使用固定总周期，写回修改值后直接进行
ALU 运算，避免再次读取内存映射寄存器。RRA 将旋转产生的进位传入 ADC；
ADC、SBC、RRA、ISC 共用保留完整中间结果的二进制加法逻辑。

未实现的操作码现在会报告操作码及其地址，不再静默作为空操作继续执行。
其他未覆盖的非官方指令及 JAM/KIL 仍未实现；当前验证针对指令边界的状态和
周期总数，不验证逐周期总线访问、dummy read/write、PPU/APU 时序或完整游戏兼容性。

## IRQ 与 NROM 写保护

IRQ 按 [NESdev IRQ 说明](https://www.nesdev.org/wiki/IRQ) 作为电平输入：
总线仅在非 DMA 的 CPU 指令边界检查 Mapper IRQ，NMI 优先。
CPU 屏蔽 IRQ 时继续执行指令，中断源保持其请求；总线不会调用 `irqClear()`，
也不会在 CPU 接受 IRQ 时自动清除来源。中断处理程序需写入中断源的确认寄存器。
来源撤销后不会留下人为锁存的 IRQ，未确认且保持有效的 IRQ 可在 RTI 后再次进入。
IRQ/NMI 入栈保存修改前的 I 位，再置位 CPU 的 I 位，以便 RTI 正确恢复屏蔽状态。
CPU 复位也置位 I，避免在初始化完成前响应已保持的 IRQ。

测试使用临时生成的 NROM 数据和一个测试专用 IRQ Mapper：实际执行 CPU 指令，
通过 `$8000` 写入模拟来源确认，不依赖商业 ROM。MMC3 的 IRQ 状态接口现在返回
其 active 字段，`$E000` 写入仍由 Mapper 自身撤销请求；其完整 A12/计数器逻辑
仍不在此项修复范围内。CLI/SEI/PLP 的硬件采样延迟等精细行为需后续逐周期验证。

NROM `$8000-$FFFF` 的写入由 Mapper 000 消费并忽略，返回既有的 `$FFFFFFFF`
内部处理标记，让 Cartridge 不改写 PRG 存储。测试覆盖 NROM-128 镜像和
NROM-256 两银行、区域端点、总线 16 位地址截断，以及 CHR RAM 仍可写。

## 手柄输入

`controller.py` 模拟 NES 标准手柄，`keyboard.py` 将 Tk 键盘事件映射成按钮。
游戏通过 Bus 的 `$4016/$4017` 读取手柄，与 Tkinter 解耦。协议依据
[Standard controller](https://www.nesdev.org/wiki/Standard_controller) 和
[Controller reading](https://www.nesdev.org/wiki/Controller_reading)。

目标输入硬件为 NES-001：端口 D0 为串行数据，未接外围设备的 D1-D4 返回 0，
D5-D7 保留 CPU 数据总线锁存。真实 CPU 执行 `LDA $4016` 时，操作数的高字节
`$40` 会先进入总线锁存，因此通常得到 `$40/$41`；未硬编码此常量。
普通 CPU 读写更新锁存，调试读取不更新，也不推进手柄报告。
`$4017` 写入不控制 2P strobe，该写端口保留给后续 APU 实现。

默认 1P 已连接、2P 未连接；核心支持为 `bus.controllers[1]` 安装第二个
`StandardController`，当前没有 2P 键盘映射或 USB 设备支持。
复位初始化串行接口，保留核心的实时物理状态；窗口复位会先清除键盘状态。
锁存后的报告在下一次 strobe 前保持稳定，不随键盘释放事件被改写。

键盘层记录物理键，兼容 Shift 导致释放时 keysym 改变；释放延迟到 idle，
以便取消系统自动重复生成的释放/按下对。游戏状态清理保留仍按住的窗口快捷键，
防止按住 Space/R 时反复暂停或复位。失焦仅在焦点离开顶层窗口后清空，
窗口内部控件间焦点切换不会清空手柄状态。

```bash
uv run python -m unittest tests.test_controller tests.test_bus_controller tests.test_keyboard tests.test_main -v
```

CPU 集成测试在临时目录生成合法的 NROM iNES 数据，经复位向量执行 strobe 和
八位读取程序，将结果写入 RAM 校验；不提交二进制 ROM。
真实 macOS Tkinter 窗口的八个默认键及端口序列也已验证，记录保存在
`logs/controller-tk-smoke.json`。当前不模拟 NES-101/Famicom 的额外线路差异、
DMC 读取冲突、连发和扩展控制器。
