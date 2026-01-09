//
// Created by Henry Huang on 2026/1/9.
//

#ifndef RINGNES_FPSCOUNTER_H
#define RINGNES_FPSCOUNTER_H

#include <QElapsedTimer>


class FPSCounter {
public:
    FPSCounter();

    ~FPSCounter();

    double tick();

private:
    QElapsedTimer *m_timer;
    int m_frameCount;
    double m_fps;
};


#endif //RINGNES_FPSCOUNTER_H