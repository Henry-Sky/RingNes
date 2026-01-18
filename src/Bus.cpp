//
// Created by Henry Huang on 2026/1/9.
//

#include "../include/Bus.h"

Bus::Bus() {
    m_ram = new uint8_t[2048];
}

Bus::~Bus() {
    delete m_ram;
}

uint8_t Bus::readRam(uint16_t address) {
    return m_ram[address];
}

void Bus::writeRam(uint16_t address, uint8_t value) {
    m_ram[address] = value;
}
