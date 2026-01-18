//
// Created by Henry Huang on 2026/1/6.
//

#include <QApplication>
#include "include/RingWindow.h"
#include "include/Bus.h"
#include "include/CPU.h"

// 窗口示例，如果不显示窗口检查环境变量里的QT运行库dll是否完整
int main(int argc, char *argv[]) {
    auto *cpu = new CPU();
    delete cpu;
    return 0;
}