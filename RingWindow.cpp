//
// Created by Henry Huang on 2026/1/9.
//

#include "RingWindow.h"
#include <iostream>
#include <QVBoxLayout>

RingWindow::RingWindow(QWidget *parent) : QMainWindow(parent) {

    mainView = new QLabel(this);
    stepBtn = new QPushButton(this);
    auto *centralWidget = new QWidget(this);
    auto *mainLayout = new QVBoxLayout(centralWidget);

    mainView->setAlignment(Qt::AlignCenter);
    mainView->setText("Hello Qt!");
    stepBtn->setText(QStringLiteral("Next Step"));

    centralWidget->setLayout(mainLayout);
    mainLayout->addWidget(mainView);
    mainLayout->addWidget(stepBtn);

    setCentralWidget(centralWidget);
    resize(640, 480);
    setWindowTitle("RingNES");
    std::cout << "RingWindow created" << std::endl;
}

RingWindow::~RingWindow() {
    std::cout << "RingWindow deleted" << std::endl;
}
