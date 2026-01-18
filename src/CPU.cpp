//
// Created by Henry Huang on 2026/1/10.
//

#include "../include/CPU.h"

#include <iostream>
#include <ostream>

CPU::CPU() {
    // 临时初始化
    m_acc = 0x00;
    m_regX = 0x00;
    m_regY = 0x00;
    m_SP = 0x00;
    m_PC = 0x0000;
    m_regStatus.value = 0x00;
    m_bus = nullptr;
}

CPU::~CPU() {
    delete m_bus;
}

void CPU::connectBus(Bus *bus) {
    m_bus = bus;
}

uint8_t CPU::readBus(uint16_t address) {
    if (m_bus == nullptr) {
        return 0x00;
    }
    if (address < 0x2000) {
        return m_bus->readRam(address);
    }
}
