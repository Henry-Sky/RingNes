//
// Created by Henry Huang on 2026/1/9.
//

#include "../include/FPSCounter.h"

FPSCounter::FPSCounter() {
    m_fps = 0.0;
    m_frameCount = 0;
    m_timer = new QElapsedTimer();
    m_timer->start();
}

FPSCounter::~FPSCounter() {
    delete m_timer;
}

double FPSCounter::tick() {
    m_frameCount++;
    double elapsed = m_timer->elapsed() / 1000.0;

    if (elapsed > 1.0) {
        m_fps = m_frameCount / elapsed;
        m_frameCount = 0;
        m_timer->restart();
    }
    return m_fps;
}
