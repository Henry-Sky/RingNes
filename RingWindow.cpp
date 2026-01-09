//
// Created by Henry Huang on 2026/1/9.
//

#include "RingWindow.h"
#include <iostream>
#include <qcoreevent.h>
#include <QVBoxLayout>

RingWindow::RingWindow(QWidget *parent) : QMainWindow(parent) {
    // 创建需要的组件
    mainView = new QLabel(this);
    stepBtn = new QPushButton(this);
    auto *centralWidget = new QWidget(this);
    auto *mainLayout = new QVBoxLayout(centralWidget);
    // 配置各个组件
    mainView->setAlignment(Qt::AlignCenter);
    mainView->setText("Hello Qt!");
    stepBtn->setText(QStringLiteral("Next Step"));
    // 设置布局
    centralWidget->setLayout(mainLayout);
    mainLayout->addWidget(mainView);
    mainLayout->addWidget(stepBtn);
    // 定时器
    timer = new QTimer(this);
    connect(timer,SIGNAL(timeout()),this,SLOT(update()));
    timer->start(16);
    // 窗口设置
    setCentralWidget(centralWidget);
    resize(640, 480);
    setWindowTitle("RingNES");
    std::cout << "RingWindow created" << std::endl;
}

RingWindow::~RingWindow() {
    timer->stop();
    std::cout << "RingWindow deleted" << std::endl;
}

void RingWindow::update() {
    std::cout << "RingWindow updated" << std::endl;
}
