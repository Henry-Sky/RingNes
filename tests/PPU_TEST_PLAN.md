# PPU 审查、分批修复与测试结果

## 当前范围

已按四批完成寄存器、显存映射、精灵合成、状态/时序和调试图案表修复。
CPU 的 nestest 通过结果不代表 PPU 通过硬件一致性测试。

审查初始基线为 8 项正常行为通过、15 项缺陷复现预期失败；15 个标记现已全部
移除，转为普通回归断言，并补充边界条件测试。`test_ppu_behavior.py` 现有
39 项测试，包括 `PpuRegressionTests` 的 17 项回归。

## 分批验证

每批执行 PPU 位宽/行为、DMA/总线、ROM 加载和完整 nestest 回归。
下表数量是各批执行时的结果；后续批次逐步增加测试用例。

| 批次 | 修复内容 | 当批用例 | 剩余预期失败 | 日志 |
| --- | --- | --- | --- | --- |
| 1 | I/O 锁存、NMI 边沿与指令边界、OAM 属性、单屏镜像、复位 | 51 | 9 | `logs/ppu-batch-1.log` |
| 2 | 精灵使能、左侧裁剪、OAM 及背景优先级 | 54 | 6 | `logs/ppu-batch-2.log` |
| 3 | zero hit、常规 overflow、奇数帧跳点、可见像素范围 | 59 | 2 | `logs/ppu-batch-3.log` |
| 4 | 位平面解码、独立的调试帧缓冲 | 61 | 0 | `logs/ppu-batch-4.log` |

额外补测 NMI 在 DMA 期间保持待处理，直到 CPU 恢复；复位不清除 OAM、调色板、
Name Table 和 CHR 内容。最新全套结果写入 `logs/unittest.log`，汇总见
`logs/ppu-audit.json`。所有日志、截图和 ROM 都不提交。

## 已修复的问题（保留审查基线）

以下位置是修复前的行号；修复后请按对应测试名称定位，表中问题均已有回归覆盖。

| 优先级 | 位置 | 问题 | 对应测试后缀 / 修复方向 |
| --- | --- | --- | --- |
| P1 | `ppu.py:725` | 关闭精灵后仍绘制第 8 像素之后的精灵 | `disabled_sprites_do_not_appear_after_left_column`；渲染开关使用 AND 条件 |
| P1 | `ppu.py:725` | 未检查 PPUMASK 的精灵左侧 8 像素裁剪位 | `left_column_sprite_clipping`；使用 bit 2，区分 x=0..7 与 x>=8 |
| P1 | `ppu.py:727-738` | 找到非透明精灵后不停止，后面的精灵覆盖前面的精灵 | `first_opaque_sprite_has_priority`；按 OAM 顺序选第一个非透明像素 |
| P1 | `ppu.py:761` | sprite zero hit 检查 bit 7 而非背景使能 bit 3 | `sprite_zero_hit_uses_background_enable_bit`；同时检查背景/精灵使能及裁剪 |
| P1 | `ppu.py:763-766` | 未排除 x=255 的 sprite zero hit | `sprite_zero_hit_never_occurs_at_x_255`；命中范围限制到 x=254 |
| P1 | `ppu.py:628-638` | 计数最多到 8，且用 AND 清除 overflow，无法因第 9 个精灵置位 | `ninth_in_range_sprite_sets_overflow`；先覆盖常规溢出，再考虑硬件评估缺陷 |
| P1 | `ppu.py:235-237` | VBlank 期间从关闭切换到开启 NMI 不产生边沿 | `enabling_nmi_during_vblank_triggers_an_edge`；统一计算 NMI 输出与边沿 |
| P2 | `ppu.py:273-277` | OAM 属性字节读取不屏蔽未使用的 bit 2..4 | `oam_attribute_reads_clear_unused_bits`；读取时应用 `$E3` 掩码 |
| P2 | `ppu.py:375-395,429-449` | 单屏低/高镜像没有处理分支 | `one_screen_low_maps_all_nametables`、`one_screen_high_maps_all_nametables` |
| P2 | `ppu.py:331` | PPUSTATUS 低位来自 PPUDATA 缓冲而非 PPU I/O 锁存 | `status_low_bits_come_from_ppu_io_latch`；分离两个不同用途的缓冲 |
| P2 | `ppu.py:541-543` | 奇数帧少一个时钟的总长度正确，但跳过位置放在可见行起点 | `odd_frame_skips_at_end_of_prerender`；在预渲染行末处理跳点 |
| P2 | `ppu.py:211-230` | reset 没有清除 PPUCTRL/PPUMASK | `reset_clears_control_and_mask_registers`；补齐复位寄存器状态 |
| P3 | `ppu.py:190` | 调试图案表把高位平面权重也算成 1 | `pattern_preview_high_plane_has_weight_two`；高位平面应左移一位 |
| P3 | `ppu.py:119-120` | 两个调试图案表共享同一个 FrameBuffer，渲染后一张会改写前一张 | `pattern_previews_have_independent_framebuffers`；分别创建帧缓冲 |

以上 15 项测试由 14 行问题组成，其中单屏镜像有两个独立用例。
调试 Name Table 的共享对象问题也已一起修复并增加独立帧缓冲测试。

## 已覆盖且通过的基础行为

- 水平/垂直 Name Table 镜像，以及 `$3000-$3EFF` 的镜像访问。
- PPUDATA 延迟读取、写入不改读缓冲、调色板即时读取及底层显存回填。
- PPUSTATUS 读取清除 VBlank 并复位共用写锁存。
- scanline 241、dot 1 置位 VBlank，并在已使能 NMI 时产生请求。
- 从明确的预渲染起点计数：关闭渲染时每帧 89342 dots；开启渲染时
  偶数帧 89342、奇数帧 89341 dots。首次上电的部分帧不用于该断言。
- 恰好 8 个精灵时不产生常规 overflow。
- 8x16 精灵的图案 bank、上下 tile 和垂直翻转地址。
- 原有位宽、滚动位域、调色板、OAM/DMA 等测试继续作为回归基线。

测试通过阶段注入隔离事件，断言可观察的寄存器、显存、像素或取数地址；
不以运行整个游戏作为单元测试前提。

## 执行命令

```bash
uv run python -m unittest tests.test_ppu tests.test_ppu_behavior tests.test_bus -v
uv run python -m unittest tests.test_ppu_behavior.PpuRegressionTests -v
uv run python -m unittest discover -s tests -v
uv run python -m tests.run_ppu_rom Roms/ppu-palette_ram.nes --frames 60
```

`run_ppu_rom` 直接运行实际 Bus/CPU/PPU，输出 PNG 和 JSON，不需要 Tkinter。
退出码 0 仅表示完成指定帧数，JSON 的初始 conformance 为 not_evaluated；
画面仍需按原作者说明验收。不能把产生帧当作硬件测试通过。

## 基础测试 ROM

```bash
uv run python -m tests.download_roms --suite ppu
uv run main.py Roms/ppu-palette_ram.nes
uv run main.py Roms/ppu-sprite_ram.nes
uv run main.py Roms/ppu-vram_access.nes
```

资源直接放在 `Roms/`，保持扁平目录；下载器固定版本并验证 SHA-256。
使用 blargg `blargg_ppu_tests_2005.09.15b` 中的三个基础测试，均为
Mapper 0、16 KiB PRG 和 CHR RAM；原作者说明保存在 `Roms/ppu-tests-readme.txt`。

| ROM | 覆盖 | 当前准备情况 |
| --- | --- | --- |
| `ppu-palette_ram.nes` | 调色板读写、镜像、非缓冲读取 | 实际运行后画面显示 `$01`，通过 |
| `ppu-sprite_ram.nes` | OAM 读写、属性掩码、DMA 起点及回绕 | 实际运行后画面显示 `$01`，通过 |
| `ppu-vram_access.nes` | VRAM 读写、读缓冲、调色板底层显存回填 | 实际运行后画面显示 `$01`，通过 |

**这套旧 ROM 的成功结果码是画面上的 `1`，不是 nestest 的零值。**
根据原作者说明，它通过画面和蜂鸣报告，不能套用 `$6000` 状态协议。
本轮各运行 60 帧并保存 256x240 PNG；检查结果画面的 `$01`，确认三项通过。
Sprite RAM 和 VRAM access 另在 36 帧复核，图像 SHA-256 与 60 帧结果一致。
前 12 帧仍处于初始化，不作为验收画面。具体快照路径、ROM 校验值和人工画面
验收记录见 `logs/ppu-audit.json`。

下一阶段再准备 `sprite_hit_tests`、`sprite_overflow_tests` 和 `ppu_vbl_nmi`
时序套件。总线现在锁存 NMI 并推迟到 CPU 指令边界/DMA 结束后处理，
CPU 仍以整条指令处理访存；还需额外验证中断采样、VBlank 抑制和逐周期访问时机。
精灵溢出硬件缺陷、上电写屏蔽、色彩强调、渲染中 `$2007` 访问、OAM 渲染期行为
也应单独扩展，不能由上述测试推断兼容。

## 依据

- [PPU registers](https://www.nesdev.org/wiki/PPU_registers)
- [PPU sprite priority](https://www.nesdev.org/wiki/PPU_sprite_priority)
- [PPU sprite evaluation](https://www.nesdev.org/wiki/PPU_sprite_evaluation)
- [PPU frame timing](https://www.nesdev.org/wiki/PPU_frame_timing)
- [NMI](https://www.nesdev.org/wiki/NMI)
- [Emulator tests](https://www.nesdev.org/wiki/Emulator_tests)
- [固定版本原作者说明](https://github.com/christopherpow/nes-test-roms/blob/95d8f621ae55cee0d09b91519a8989ae0e64753b/blargg_ppu_tests_2005.09.15b/readme.txt)
