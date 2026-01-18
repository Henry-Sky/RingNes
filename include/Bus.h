//
// Created by Henry Huang on 2026/1/9.
//

#ifndef RINGNES_BUS_H
#define RINGNES_BUS_H
#include <cstdint>


class Bus {
public:
    Bus();

    ~Bus();

    uint8_t readRam(uint16_t address);

    void writeRam(uint16_t address, uint8_t value);

private:
    uint8_t *m_ram;
};


#endif //RINGNES_BUS_H