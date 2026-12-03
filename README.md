# RingNes

基于 Python 标准库实现的 NES 模拟器学习项目。

## 项目状态

当前处于原型和调试阶段。CPU、PPU、系统总线、卡带解析和 Mapper 框架已经建立，但启动入口、PPU 渲染时序、线程模型和测试体系仍在完善中。项目目前不能视为可运行商业游戏的完整模拟器。

详细目标和验收标准见 [REQUIREMENTS.md](REQUIREMENTS.md)。

## 特性范围

- 6502 CPU 基础指令、寄存器和中断逻辑
- PPU 2C02 基础寄存器、VRAM、调色板、Name Table、Pattern Table 和 OAM 逻辑
- CPU/PPU/卡带之间的系统总线及 OAM DMA 基础逻辑
- iNES 卡带头、PRG/CHR 数据读取
- Mapper 000、001、002、003、004、066 的实现或代码框架
- Tkinter 调试显示原型

暂不支持 APU、完整手柄输入、NES 2.0 和所有 Mapper 的完整兼容性。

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

准备一个自己拥有使用权的 iNES ROM。ROM 文件和 `Rom/` 目录已被 `.gitignore` 排除，不应提交到仓库。

项目入口仍在开发中；启动调试显示时通过命令行传入 ROM 路径：

```bash
python display.py path/to/your-game.nes
```

也可以运行无 GUI 的入口原型：

```bash
python main.py path/to/your-game.nes
```

运行前请确保 ROM 已准备就绪，并且当前工作目录为项目根目录。

## 目录结构

```text
RingNes/
├── main.py              # 模拟器入口原型
├── bus.py               # CPU/PPU/卡带总线
├── cpu.py               # 6502 CPU
├── ppu.py               # PPU 2C02
├── cartridge.py         # iNES 卡带加载
├── display.py           # Tkinter 调试显示
├── sprite.py            # 画布像素数据
├── utils.py             # 枚举、像素和辅助类型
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
python -m unittest discover -s tests -v    # 运行测试
python -m tests.run_nestest                # 完整执行 CPU 测试并输出日志
```

测试使用标准库 `unittest`，详细覆盖范围和 ROM 来源见 [tests/README.md](tests/README.md)。
ROM 缺失时跳过卡带加载测试。完整 CPU 验证独立运行，结果和日志写入 `logs/`；
发现差异后继续执行至 ROM 返回或达到安全上限，通过时退出码为 0，失败为 1。

## 参考资料

- [olcNES](https://github.com/OneLoneCoder/olcNES)
- [NESdev Wiki](https://www.nesdev.org/wiki/Nesdev_Wiki)

## 许可证与 ROM 版权

本项目当前未声明正式开源许可证，使用、修改和分发前请先确认项目所有者的授权意图。NES ROM 不属于本项目内容；请仅使用自己拥有或获授权使用的 ROM。
