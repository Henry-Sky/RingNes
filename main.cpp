//
// Created by Henry Huang on 2026/1/6.
//

#include <QApplication>
#include <QLabel>
#include <QVBoxLayout>

// 窗口示例，如果不显示窗口检查环境变量里的QT运行库dll是否完整
int main(int argc, char *argv[]) {
    QApplication app(argc, argv);
    auto *window = new QWidget;   // 堆对象，exec() 返回时才销毁
    window->setWindowTitle("RingNes");
    window->resize(400, 300);
    auto layout = new QVBoxLayout;
    auto lab = new QLabel(window);
    lab->setAlignment(Qt::AlignCenter);
    lab->setText("Hello World");
    layout->addWidget(lab);
    window->setLayout(layout);
    window->show();
    return app.exec();            // 事件循环一直跑，窗口保持显示
}