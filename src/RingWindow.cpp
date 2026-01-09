//
// Created by Henry Huang on 2026/1/9.
//

#include "RingWindow.h"
#include <iomanip>
#include <iostream>
#include <qcoreevent.h>
#include <QStatusBar>
#include <QVBoxLayout>

RingWindow::RingWindow(QWidget *parent) : QMainWindow(parent) {
    // 创建需要的组件
    m_viewLabel = new QLabel(this);
    m_stepButton = new QPushButton(this);
    m_centralWidget = new QWidget(this);
    mainLayout = new QVBoxLayout(m_centralWidget);
    // 配置各个组件
    m_viewLabel->setAlignment(Qt::AlignCenter);
    m_viewLabel->setText("Hello Qt!");
    m_stepButton->setText(QStringLiteral("Next Step"));
    // 设置布局
    m_centralWidget->setLayout(mainLayout);
    mainLayout->addWidget(m_viewLabel);
    mainLayout->addWidget(m_stepButton);
    // 定时器
    m_timer = new QTimer(this);
    connect(m_timer,SIGNAL(timeout()), this,SLOT(update()));
    m_timer->start(1000 / 60);
    // 窗口设置
    setCentralWidget(m_centralWidget);
    resize(640, 480);
    setWindowTitle("RingNES");
    std::cout << "RingWindow created" << std::endl;

#ifdef DEBUG_MODE  // 调试配置
    m_fpsCounter = new FPSCounter();
    m_fpsLabel = new QLabel(this);
    statusBar()->showMessage("Debug 模式", 3000);
    statusBar()->addPermanentWidget(m_fpsLabel);
#endif
}

RingWindow::~RingWindow() {
#ifdef DEBUG_MODE  // 调试配置
    delete m_fpsCounter;
#endif
    m_timer->stop();
    std::cout << "RingWindow deleted" << std::endl;
}

void RingWindow::update() {
#ifdef DEBUG_MODE  // 调试配置
    const double fps = m_fpsCounter->tick();
    m_fpsLabel->setText(QString::number(fps));
#endif
}
