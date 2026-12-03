# 测试

在项目根目录运行，使用 Python 3.10+ 标准库，无需安装测试框架：

```bash
python -m unittest discover -s tests -v
```

- `test_cpu.py`：复位向量、LDA 标志位、ADC 进位及零页索引回绕。
- `test_mapper.py`：NROM PRG 镜像和 CHR RAM/ROM 写映射。
- `test_roms.py`：可选的 nestest 卡带加载测试；缺少 ROM 时跳过。
- `test_cpu_width.py`：寄存器立即回绕、ALU 进位/借位/有符号溢出、栈和地址跨界。
- `test_bus.py`：RAM 端点和镜像、总线位宽、DMA 的 256 字节传输及结束回绕。
- `test_ppu.py`：15 位滚动寄存器、14 位显存总线、8 位 OAM、移位器和调色板。
- `test_cartridge.py`：用临时生成的 iNES 数据验证 CHR RAM 和卡带读写边界。
- `test_nestest_runner.py`：验证完整执行工具的通过、失败和超时判定。

根目录的 `test.py` 是本地调试脚本，不属于本测试套件。

## 测试 ROM

根据 [Nesdev Wiki](https://www.nesdev.org/wiki/Nesdev_Wiki) 的
[Emulator tests](https://www.nesdev.org/wiki/Emulator_tests) 目录，先使用
kevtris 的 nestest 验证 CPU。下载 ROM、原始说明及 Nintendulator 参考日志：

```bash
python -m tests.download_roms
```

资源保存到 `Roms/tests/nestest/`，整个 `Roms/` 已被 Git 忽略。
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
单元测试和完整 ROM 验证独立运行；单元测试通过不代表 nestest 验证通过。

## 位宽约定与审查结果

寄存器通过 `utils.UnsignedRegister` 在每次赋值时截断，读出值仍是普通 `int`。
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

完整 nestest 的连续匹配已从 103 条提高到 5004 条；第 5005 条首次差异源于
`$C6BD` 的非官方 NOP `$04` 被指令表按隐含寻址执行，未读取操作数字节。
非官方操作码仍有占位实现，完整 ROM 尚未通过。PPU 完整渲染、APU、未完成的
Mapper 功能和其他时序兼容性不由本轮位宽审查保证。
