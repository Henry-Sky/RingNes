//
// Created by Henry Huang on 2026/1/9.
//

#ifndef RINGNES_RINGWINDOW_H
#define RINGNES_RINGWINDOW_H

#include <QMainWindow>
#include <QTimer>
#include <QLabel>
#include <QPushButton>
#include <QVBoxLayout>
#include "utils/FPSCounter.h"

class RingWindow : public QMainWindow {
    Q_OBJECT

public:
    explicit RingWindow(QWidget *parent = nullptr);

    ~RingWindow() override;

private:
    QTimer *m_timer;
    QLabel *m_viewLabel;
    QWidget *m_centralWidget;
    QVBoxLayout *mainLayout;
    QPushButton *m_stepButton;
#ifdef DEBUG_MODE
    QLabel *m_fpsLabel;
    FPSCounter *m_fpsCounter;
#endif

private slots:
    void update();
};


#endif //RINGNES_RINGWINDOW_H
