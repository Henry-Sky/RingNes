# 本地日志

此目录用于保存测试和模拟器运行日志。除本说明外，目录内容均被 Git 忽略。

完整 CPU 测试：

```bash
python -m tests.run_nestest
```

生成 `nestest-<时间戳>.trace.log`（逐指令状态）、`.runtime.log`（原型调试输出）
和 `.json`（通过状态、执行数量、首次差异及 ROM 结果码）。

其他测试或程序运行时也可将标准输出和错误输出重定向到此目录：

`main.py` 和 `display.py` 会自动写入 `runtime-<时间戳>.log`。
默认记录启动、复位、退出及错误，`--debug` 可记录逐指令 CPU 调试信息。

```bash
python -m unittest discover -s tests -v > logs/unittest.log 2>&1
python main.py path/to/game.nes > logs/runtime.log 2>&1
```
