//
// Created by Henry Huang on 2026/1/9.
//

#ifndef RINGNES_RINGWINDOW_H
#define RINGNES_RINGWINDOW_H

#include <QMainWindow>
#include <QLabel>
#include <QPushButton>

class RingWindow : public QMainWindow {
    Q_OBJECT

public:
    RingWindow(QWidget *parent = nullptr);

    ~RingWindow() override;

private:
    QLabel *mainView;
    QPushButton *stepBtn;
};


#endif //RINGNES_RINGWINDOW_H