//
// Created by Henry Huang on 2026/1/10.
//

#ifndef RINGNES_CPU_H
#define RINGNES_CPU_H
#include "Bus.h"


class CPU {
public:
    CPU();

    ~CPU();

    void connectBus(Bus *bus);

    void clock();

protected:
    uint8_t readBus(uint16_t address);

    void writeBus(uint16_t address, uint8_t data);

private:
    union StatusRegister {
        uint8_t value; // 状态寄存器，共8个标志位

        struct {
            uint8_t
                    C: 1, // C: 进位标志
                    Z: 1, // Z: 零标志
                    I: 1, // I: 中断模式
                    D: 1, // D: 十进制模式
                    B: 1, // B: 断点指令
                    U: 1, // U: 未使用（保持 1）
                    V: 1, // V: 溢出标志（Overflow）
                    N: 1; // N: 负标志（Negative）
        };
    };

    Bus *m_bus; // 系统总线
    uint8_t m_acc; // 累加器
    uint8_t m_regX; // 寄存器 X
    uint8_t m_regY; // 寄存器 Y
    uint8_t m_SP; // 堆栈指针
    uint16_t m_PC; // 程序计数器
    StatusRegister m_regStatus; // 状态寄存器
};


#endif //RINGNES_CPU_H