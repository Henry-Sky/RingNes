//
// Created by Henry Huang on 2026/1/9.
//

#include "Bus.h"

Bus::Bus() {
    m_ram = new uint8_t[2048];
}

Bus::~Bus() {
    delete m_ram;
}
