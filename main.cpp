//
// Created by Henry Huang on 2026/1/6.
//

#include <QApplication>
#include "src/RingWindow.h"
#include "src/Bus.h"

// 窗口示例，如果不显示窗口检查环境变量里的QT运行库dll是否完整
int main(int argc, char *argv[]) {
    QApplication app(argc, argv);
    auto *window = new RingWindow();
    window->show();
    auto *bus = new Bus;
    return QApplication::exec();
}