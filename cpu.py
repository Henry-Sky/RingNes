"""
Author: Henry-Sky <https://github.com/Henry-Sky>
Date: 2024-06-23
"""

import logging
from enum import Enum

from registers import UnsignedRegister


LOGGER = logging.getLogger(__name__)


class Instruction:
    def __init__(self, opname, operate, addrmode, cycles: int):
        self.opname = opname
        self.operate = operate
        self.addrmode = addrmode
        self.cycles = cycles


class Flags(Enum):
    N = 1 << 7  # Negative Flag (1 when result is negative)
    V = 1 << 6  # Overflow Flag (1 on signed overflow)
    U = 1 << 5  # Unused (always 1)
    B = 1 << 4  # Break Flag (1 when interrupt was caused by a BRK)
    D = 1 << 3  # Decimal Mode (1 when CPU in BCD mode)
    I = 1 << 2  # IRQ Flag
    Z = 1 << 1  # Zero Flag (1 when all bits of a result are 0)
    C = 1 << 0  # Carry Flag (1 on unsigned overflow)


class Cpu6502(object):
    """The 6502 CPU Emulation:

    """

    a = UnsignedRegister(8)
    x = UnsignedRegister(8)
    y = UnsignedRegister(8)
    stkp = UnsignedRegister(8)
    status = UnsignedRegister(8)
    pc = UnsignedRegister(16)
    __addr_abs = UnsignedRegister(16)

    def __init__(self):
        """CPU Register

        A: The byte-wide register with arithmetic logic unit (ALU), supports using status register.
        X, Y: The byte-wide register for addressing modes, Also be used as loop counters easily.
        PC: The 2-byte Program Counter register, Supports 65536 direct memory locations.
        Stkp: The byte-wide Stack Pointer register.
        Status: The byte-wide Status register.

        """
        self.a = 0x00
        self.x = 0x00
        self.y = 0x00
        self.pc = 0x0000
        self.stkp = 0x00
        self.status = 0b00000000
        # Assistive variables to facilitate emulation
        self.__fetched = 0x00  # input value to ALU
        self.__temp = 0x0000  # convenience variable used everywhere
        self.__addr_abs = 0x0000  # address for memory using
        self.__addr_rel = 0x00  # absolute address
        self.__opcode = 0x00  # instruction byte
        # Clock and Cycle
        self.__cycles = 0
        self.__clock = 0
        # Instruction map
        self.__lookup = self.__InitLookup()
        # Device
        self.__bus = None

    def reset(self):
        """Resets the Interrupt

        Forces a reset of the CPU Emulation,
        The Register reset to 0x00,
        The Status register is cleared.

        """
        # Get address to set  pc
        self.__addr_abs = 0xFFFC
        lo = self.__read(self.__addr_abs + 0)
        hi = self.__read(self.__addr_abs + 1)
        # Reset Vector 2-byte from 0xFFFC and 0xFFFD
        self.pc = (hi << 8) | lo
        # Reset the Register
        self.a = 0x00
        self.x = 0x00
        self.y = 0x00
        self.stkp = 0xFD  # Stack: $0x0100 ~ $0x01FF (0x0100 + stkp)
        self.status = Flags.U.value | Flags.I.value
        # Clear helper variables
        self.__addr_rel = 0x0000
        self.__addr_abs = 0x0000
        self.__fetched = 0x00
        # Time cycles
        self.__cycles = 8

    def irq(self):
        """Interrupts Request:

        only happen if the "disable interrupt" flag is 0

        """
        # Interrupt should be allowed
        if self.__GetFlag(Flags.I) == 0:
            # Push the program counter data to the stack
            self.__write(0x0100 + self.stkp, (self.pc >> 8) & 0x00ff)
            self.stkp -= 1
            self.__write(0x0100 + self.stkp, self.pc & 0x00ff)
            self.stkp -= 1
            # Push the status data to the stack
            self.__SetFlag(Flags.B, False)
            self.__SetFlag(Flags.U, True)
            # Stack the interrupted I state so RTI restores IRQ eligibility.
            self.__write(0x0100 + self.stkp, self.status)
            self.__SetFlag(Flags.I, True)
            self.stkp -= 1
            # Get new program counter
            self.__addr_abs = 0xFFFE
            lo = self.__read(self.__addr_abs + 0)
            hi = self.__read(self.__addr_abs + 1)
            self.pc = (hi << 8) | lo
            # Time cost
            self.__cycles = 7

    def nmi(self):
        """Non-Maskable-Interrupt:

        """
        # Push program counter to stack
        self.__write(0x0100 + self.stkp, (self.pc >> 8) & 0x00FF)
        self.stkp -= 1
        self.__write(0x0100 + self.stkp, self.pc & 0x00FF)
        self.stkp -= 1
        # update flag
        self.__SetFlag(Flags.B, False)
        self.__SetFlag(Flags.U, True)
        self.__write(0x0100 + self.stkp, self.status)
        self.__SetFlag(Flags.I, True)
        self.stkp -= 1
        # Set new pc
        self.__addr_abs = 0xFFFA
        lo = self.__read(self.__addr_abs + 0)
        hi = self.__read(self.__addr_abs + 1)
        self.pc = (hi << 8) | lo
        self.__cycles = 8

    def clock(self):
        """Performs Clock Request"""
        if self.__cycles == 0:
            self.__opcode = self.__read(self.pc)
            self.__SetFlag(Flags.U, True)
            self.pc += 1
            self.__cycles = self.__lookup[self.__opcode].cycles
            additional_cycle_1 = self.__lookup[self.__opcode].addrmode()
            additional_cycle_2 = self.__lookup[self.__opcode].operate()
            self.__cycles += (additional_cycle_1 & additional_cycle_2)
            self.__SetFlag(Flags.U, True)


            LOGGER.debug("OP: %s ADDR: %s PC: %04X CYCLE: %d",
                         self.__lookup[self.__opcode].opname,
                         self.__lookup[self.__opcode].addrmode.__name__,
                         self.pc, self.__cycles)
        # Update counter per clock
        self.__clock += 1
        self.__cycles -= 1

    def complete(self) -> bool:
        """Completes the Instruction and return true"""
        return self.__cycles == 0

    def connectBus(self, n):
        self.__bus = n

    def __read(self, addr: int):
        """Read the data at an address without changing the state of the devices on bus"""
        return self.__bus.cpuRead(addr & 0xFFFF, False) & 0xFF

    def __write(self, addr: int, data: int):
        """Write a byte to the specified address"""
        return self.__bus.cpuWrite(addr & 0xFFFF, data & 0xFF)

    def __fetch(self) -> int:
        if not self.__lookup[self.__opcode].addrmode == self.__IMP:
            self.__fetched = self.__read(self.__addr_abs)
        return self.__fetched

    def __SetFlag(self, flag: Flags, v: bool):
        if v:
            self.status = self.status | flag.value
        else:
            self.status = self.status & ~flag.value

    def __GetFlag(self, flag: Flags):
        return 1 if (self.status & flag.value) > 0 else 0

    def __InitLookup(self):
        instruction_array = [
            Instruction("BRK", self.__BRK, self.__IMP, 7),  # 0x00
            Instruction("ORA", self.__ORA, self.__IZX, 6),  # 0x01
            Instruction("???", self.__XXX, self.__IMP, 2),  # 0x02
            Instruction("SLO", self.__SLO, self.__IZX, 8),  # 0x03
            Instruction("NOP", self.__NOP, self.__ZP0, 3),  # 0x04
            Instruction("ORA", self.__ORA, self.__ZP0, 3),
            Instruction("ASL", self.__ASL, self.__ZP0, 5),
            Instruction("SLO", self.__SLO, self.__ZP0, 5),  # 0x07
            Instruction("PHP", self.__PHP, self.__IMP, 3),
            Instruction("ORA", self.__ORA, self.__IMM, 2),
            Instruction("ASL", self.__ASL, self.__IMP, 2),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("NOP", self.__NOP, self.__ABS, 4),  # 0x0C
            Instruction("ORA", self.__ORA, self.__ABS, 4),
            Instruction("ASL", self.__ASL, self.__ABS, 6),
            Instruction("SLO", self.__SLO, self.__ABS, 6),  # 0x0F
            Instruction("BPL", self.__BPL, self.__REL, 2),
            Instruction("ORA", self.__ORA, self.__IZY, 5),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("SLO", self.__SLO, self.__IZY, 8),  # 0x13
            Instruction("NOP", self.__NOP, self.__ZPX, 4),  # 0x14
            Instruction("ORA", self.__ORA, self.__ZPX, 4),
            Instruction("ASL", self.__ASL, self.__ZPX, 6),
            Instruction("SLO", self.__SLO, self.__ZPX, 6),  # 0x17
            Instruction("CLC", self.__CLC, self.__IMP, 2),
            Instruction("ORA", self.__ORA, self.__ABY, 4),
            Instruction("NOP", self.__NOP, self.__IMP, 2),  # 0x1A
            Instruction("SLO", self.__SLO, self.__ABY, 7),  # 0x1B
            Instruction("NOP", self.__NOP, self.__ABX, 4),  # 0x1C
            Instruction("ORA", self.__ORA, self.__ABX, 4),
            Instruction("ASL", self.__ASL, self.__ABX, 7),
            Instruction("SLO", self.__SLO, self.__ABX, 7),  # 0x1F
            Instruction("JSR", self.__JSR, self.__ABS, 6),
            Instruction("AND", self.__AND, self.__IZX, 6),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("RLA", self.__RLA, self.__IZX, 8),  # 0x23
            Instruction("BIT", self.__BIT, self.__ZP0, 3),
            Instruction("AND", self.__AND, self.__ZP0, 3),
            Instruction("ROL", self.__ROL, self.__ZP0, 5),
            Instruction("RLA", self.__RLA, self.__ZP0, 5),  # 0x27
            Instruction("PLP", self.__PLP, self.__IMP, 4),
            Instruction("AND", self.__AND, self.__IMM, 2),
            Instruction("ROL", self.__ROL, self.__IMP, 2),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("BIT", self.__BIT, self.__ABS, 4),
            Instruction("AND", self.__AND, self.__ABS, 4),
            Instruction("ROL", self.__ROL, self.__ABS, 6),
            Instruction("RLA", self.__RLA, self.__ABS, 6),  # 0x2F
            Instruction("BMI", self.__BMI, self.__REL, 2),
            Instruction("AND", self.__AND, self.__IZY, 5),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("RLA", self.__RLA, self.__IZY, 8),  # 0x33
            Instruction("NOP", self.__NOP, self.__ZPX, 4),  # 0x34
            Instruction("AND", self.__AND, self.__ZPX, 4),
            Instruction("ROL", self.__ROL, self.__ZPX, 6),
            Instruction("RLA", self.__RLA, self.__ZPX, 6),  # 0x37
            Instruction("SEC", self.__SEC, self.__IMP, 2),
            Instruction("AND", self.__AND, self.__ABY, 4),
            Instruction("NOP", self.__NOP, self.__IMP, 2),  # 0x3A
            Instruction("RLA", self.__RLA, self.__ABY, 7),  # 0x3B
            Instruction("NOP", self.__NOP, self.__ABX, 4),  # 0x3C
            Instruction("AND", self.__AND, self.__ABX, 4),
            Instruction("ROL", self.__ROL, self.__ABX, 7),
            Instruction("RLA", self.__RLA, self.__ABX, 7),  # 0x3F
            Instruction("RTI", self.__RTI, self.__IMP, 6),
            Instruction("EOR", self.__EOR, self.__IZX, 6),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("SRE", self.__SRE, self.__IZX, 8),  # 0x43
            Instruction("NOP", self.__NOP, self.__ZP0, 3),  # 0x44
            Instruction("EOR", self.__EOR, self.__ZP0, 3),
            Instruction("LSR", self.__LSR, self.__ZP0, 5),
            Instruction("SRE", self.__SRE, self.__ZP0, 5),  # 0x47
            Instruction("PHA", self.__PHA, self.__IMP, 3),
            Instruction("EOR", self.__EOR, self.__IMM, 2),
            Instruction("LSR", self.__LSR, self.__IMP, 2),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("JMP", self.__JMP, self.__ABS, 3),
            Instruction("EOR", self.__EOR, self.__ABS, 4),
            Instruction("LSR", self.__LSR, self.__ABS, 6),
            Instruction("SRE", self.__SRE, self.__ABS, 6),  # 0x4F
            Instruction("BVC", self.__BVC, self.__REL, 2),
            Instruction("EOR", self.__EOR, self.__IZY, 5),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("SRE", self.__SRE, self.__IZY, 8),  # 0x53
            Instruction("NOP", self.__NOP, self.__ZPX, 4),  # 0x54
            Instruction("EOR", self.__EOR, self.__ZPX, 4),
            Instruction("LSR", self.__LSR, self.__ZPX, 6),
            Instruction("SRE", self.__SRE, self.__ZPX, 6),  # 0x57
            Instruction("CLI", self.__CLI, self.__IMP, 2),
            Instruction("EOR", self.__EOR, self.__ABY, 4),
            Instruction("NOP", self.__NOP, self.__IMP, 2),  # 0x5A
            Instruction("SRE", self.__SRE, self.__ABY, 7),  # 0x5B
            Instruction("NOP", self.__NOP, self.__ABX, 4),  # 0x5C
            Instruction("EOR", self.__EOR, self.__ABX, 4),
            Instruction("LSR", self.__LSR, self.__ABX, 7),
            Instruction("SRE", self.__SRE, self.__ABX, 7),  # 0x5F
            Instruction("RTS", self.__RTS, self.__IMP, 6),
            Instruction("ADC", self.__ADC, self.__IZX, 6),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("RRA", self.__RRA, self.__IZX, 8),  # 0x63
            Instruction("NOP", self.__NOP, self.__ZP0, 3),  # 0x64
            Instruction("ADC", self.__ADC, self.__ZP0, 3),
            Instruction("ROR", self.__ROR, self.__ZP0, 5),
            Instruction("RRA", self.__RRA, self.__ZP0, 5),  # 0x67
            Instruction("PLA", self.__PLA, self.__IMP, 4),
            Instruction("ADC", self.__ADC, self.__IMM, 2),
            Instruction("ROR", self.__ROR, self.__IMP, 2),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("JMP", self.__JMP, self.__IND, 5),
            Instruction("ADC", self.__ADC, self.__ABS, 4),
            Instruction("ROR", self.__ROR, self.__ABS, 6),
            Instruction("RRA", self.__RRA, self.__ABS, 6),  # 0x6F
            Instruction("BVS", self.__BVS, self.__REL, 2),
            Instruction("ADC", self.__ADC, self.__IZY, 5),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("RRA", self.__RRA, self.__IZY, 8),  # 0x73
            Instruction("NOP", self.__NOP, self.__ZPX, 4),  # 0x74
            Instruction("ADC", self.__ADC, self.__ZPX, 4),
            Instruction("ROR", self.__ROR, self.__ZPX, 6),
            Instruction("RRA", self.__RRA, self.__ZPX, 6),  # 0x77
            Instruction("SEI", self.__SEI, self.__IMP, 2),
            Instruction("ADC", self.__ADC, self.__ABY, 4),
            Instruction("NOP", self.__NOP, self.__IMP, 2),  # 0x7A
            Instruction("RRA", self.__RRA, self.__ABY, 7),  # 0x7B
            Instruction("NOP", self.__NOP, self.__ABX, 4),  # 0x7C
            Instruction("ADC", self.__ADC, self.__ABX, 4),
            Instruction("ROR", self.__ROR, self.__ABX, 7),
            Instruction("RRA", self.__RRA, self.__ABX, 7),  # 0x7F
            Instruction("NOP", self.__NOP, self.__IMM, 2),  # 0x80
            Instruction("STA", self.__STA, self.__IZX, 6),
            Instruction("NOP", self.__NOP, self.__IMM, 2),  # 0x82
            Instruction("SAX", self.__SAX, self.__IZX, 6),  # 0x83
            Instruction("STY", self.__STY, self.__ZP0, 3),
            Instruction("STA", self.__STA, self.__ZP0, 3),
            Instruction("STX", self.__STX, self.__ZP0, 3),
            Instruction("SAX", self.__SAX, self.__ZP0, 3),  # 0x87
            Instruction("DEY", self.__DEY, self.__IMP, 2),
            Instruction("NOP", self.__NOP, self.__IMM, 2),  # 0x89
            Instruction("TXA", self.__TXA, self.__IMP, 2),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("STY", self.__STY, self.__ABS, 4),
            Instruction("STA", self.__STA, self.__ABS, 4),
            Instruction("STX", self.__STX, self.__ABS, 4),
            Instruction("SAX", self.__SAX, self.__ABS, 4),  # 0x8F
            Instruction("BCC", self.__BCC, self.__REL, 2),
            Instruction("STA", self.__STA, self.__IZY, 6),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("???", self.__XXX, self.__IMP, 6),
            Instruction("STY", self.__STY, self.__ZPX, 4),
            Instruction("STA", self.__STA, self.__ZPX, 4),
            Instruction("STX", self.__STX, self.__ZPY, 4),
            Instruction("SAX", self.__SAX, self.__ZPY, 4),  # 0x97
            Instruction("TYA", self.__TYA, self.__IMP, 2),
            Instruction("STA", self.__STA, self.__ABY, 5),
            Instruction("TXS", self.__TXS, self.__IMP, 2),
            Instruction("???", self.__XXX, self.__IMP, 5),
            Instruction("???", self.__NOP, self.__IMP, 5),
            Instruction("STA", self.__STA, self.__ABX, 5),
            Instruction("???", self.__XXX, self.__IMP, 5),
            Instruction("???", self.__XXX, self.__IMP, 5),
            Instruction("LDY", self.__LDY, self.__IMM, 2),
            Instruction("LDA", self.__LDA, self.__IZX, 6),
            Instruction("LDX", self.__LDX, self.__IMM, 2),
            Instruction("LAX", self.__LAX, self.__IZX, 6),  # 0xA3
            Instruction("LDY", self.__LDY, self.__ZP0, 3),
            Instruction("LDA", self.__LDA, self.__ZP0, 3),
            Instruction("LDX", self.__LDX, self.__ZP0, 3),
            Instruction("LAX", self.__LAX, self.__ZP0, 3),  # 0xA7
            Instruction("TAY", self.__TAY, self.__IMP, 2),
            Instruction("LDA", self.__LDA, self.__IMM, 2),
            Instruction("TAX", self.__TAX, self.__IMP, 2),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("LDY", self.__LDY, self.__ABS, 4),
            Instruction("LDA", self.__LDA, self.__ABS, 4),
            Instruction("LDX", self.__LDX, self.__ABS, 4),
            Instruction("LAX", self.__LAX, self.__ABS, 4),  # 0xAF
            Instruction("BCS", self.__BCS, self.__REL, 2),
            Instruction("LDA", self.__LDA, self.__IZY, 5),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("LAX", self.__LAX, self.__IZY, 5),  # 0xB3
            Instruction("LDY", self.__LDY, self.__ZPX, 4),
            Instruction("LDA", self.__LDA, self.__ZPX, 4),
            Instruction("LDX", self.__LDX, self.__ZPY, 4),
            Instruction("LAX", self.__LAX, self.__ZPY, 4),  # 0xB7
            Instruction("CLV", self.__CLV, self.__IMP, 2),
            Instruction("LDA", self.__LDA, self.__ABY, 4),
            Instruction("TSX", self.__TSX, self.__IMP, 2),
            Instruction("???", self.__XXX, self.__IMP, 4),
            Instruction("LDY", self.__LDY, self.__ABX, 4),
            Instruction("LDA", self.__LDA, self.__ABX, 4),
            Instruction("LDX", self.__LDX, self.__ABY, 4),
            Instruction("LAX", self.__LAX, self.__ABY, 4),  # 0xBF
            Instruction("CPY", self.__CPY, self.__IMM, 2),
            Instruction("CMP", self.__CMP, self.__IZX, 6),
            Instruction("NOP", self.__NOP, self.__IMM, 2),  # 0xC2
            Instruction("DCP", self.__DCP, self.__IZX, 8),  # 0xC3
            Instruction("CPY", self.__CPY, self.__ZP0, 3),
            Instruction("CMP", self.__CMP, self.__ZP0, 3),
            Instruction("DEC", self.__DEC, self.__ZP0, 5),
            Instruction("DCP", self.__DCP, self.__ZP0, 5),  # 0xC7
            Instruction("INY", self.__INY, self.__IMP, 2),
            Instruction("CMP", self.__CMP, self.__IMM, 2),
            Instruction("DEX", self.__DEX, self.__IMP, 2),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("CPY", self.__CPY, self.__ABS, 4),
            Instruction("CMP", self.__CMP, self.__ABS, 4),
            Instruction("DEC", self.__DEC, self.__ABS, 6),
            Instruction("DCP", self.__DCP, self.__ABS, 6),  # 0xCF
            Instruction("BNE", self.__BNE, self.__REL, 2),
            Instruction("CMP", self.__CMP, self.__IZY, 5),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("DCP", self.__DCP, self.__IZY, 8),  # 0xD3
            Instruction("NOP", self.__NOP, self.__ZPX, 4),  # 0xD4
            Instruction("CMP", self.__CMP, self.__ZPX, 4),
            Instruction("DEC", self.__DEC, self.__ZPX, 6),
            Instruction("DCP", self.__DCP, self.__ZPX, 6),  # 0xD7
            Instruction("CLD", self.__CLD, self.__IMP, 2),
            Instruction("CMP", self.__CMP, self.__ABY, 4),
            Instruction("NOP", self.__NOP, self.__IMP, 2),  # 0xDA
            Instruction("DCP", self.__DCP, self.__ABY, 7),  # 0xDB
            Instruction("NOP", self.__NOP, self.__ABX, 4),  # 0xDC
            Instruction("CMP", self.__CMP, self.__ABX, 4),
            Instruction("DEC", self.__DEC, self.__ABX, 7),
            Instruction("DCP", self.__DCP, self.__ABX, 7),  # 0xDF
            Instruction("CPX", self.__CPX, self.__IMM, 2),
            Instruction("SBC", self.__SBC, self.__IZX, 6),
            Instruction("NOP", self.__NOP, self.__IMM, 2),  # 0xE2
            Instruction("ISC", self.__ISC, self.__IZX, 8),  # 0xE3
            Instruction("CPX", self.__CPX, self.__ZP0, 3),
            Instruction("SBC", self.__SBC, self.__ZP0, 3),
            Instruction("INC", self.__INC, self.__ZP0, 5),
            Instruction("ISC", self.__ISC, self.__ZP0, 5),  # 0xE7
            Instruction("INX", self.__INX, self.__IMP, 2),
            Instruction("SBC", self.__SBC, self.__IMM, 2),
            Instruction("NOP", self.__NOP, self.__IMP, 2),
            Instruction("SBC", self.__SBC, self.__IMM, 2),  # 0xEB
            Instruction("CPX", self.__CPX, self.__ABS, 4),
            Instruction("SBC", self.__SBC, self.__ABS, 4),
            Instruction("INC", self.__INC, self.__ABS, 6),
            Instruction("ISC", self.__ISC, self.__ABS, 6),  # 0xEF
            Instruction("BEQ", self.__BEQ, self.__REL, 2),
            Instruction("SBC", self.__SBC, self.__IZY, 5),
            Instruction("???", self.__XXX, self.__IMP, 2),
            Instruction("ISC", self.__ISC, self.__IZY, 8),  # 0xF3
            Instruction("NOP", self.__NOP, self.__ZPX, 4),  # 0xF4
            Instruction("SBC", self.__SBC, self.__ZPX, 4),
            Instruction("INC", self.__INC, self.__ZPX, 6),
            Instruction("ISC", self.__ISC, self.__ZPX, 6),  # 0xF7
            Instruction("SED", self.__SED, self.__IMP, 2),
            Instruction("SBC", self.__SBC, self.__ABY, 4),
            Instruction("NOP", self.__NOP, self.__IMP, 2),  # 0xFA
            Instruction("ISC", self.__ISC, self.__ABY, 7),  # 0xFB
            Instruction("NOP", self.__NOP, self.__ABX, 4),  # 0xFC
            Instruction("SBC", self.__SBC, self.__ABX, 4),
            Instruction("INC", self.__INC, self.__ABX, 7),
            Instruction("ISC", self.__ISC, self.__ABX, 7),  # 0xFF
        ]
        return instruction_array

    """Addressing Mode
    
    The 6502 has a variety of addressing modes to access data in memory,
    some are direct and some are indirect etc.
    
    """

    def __IMP(self) -> int:
        """Implicit Addressing:

        Implied directly by the function of the instruction itself
        :return: 0 cycle
        """
        self.__fetched = self.a
        return 0

    def __IMM(self) -> int:
        """Immediate Addressing:

        Directly specify an 8 bit constant within the instruction.
        :return: 0 cycle
        """
        self.__addr_abs = self.pc
        # PC already points to the operand after the opcode fetch.
        self.pc = (self.pc + 1) & 0xFFFF
        return 0

    def __ZP0(self) -> int:
        """Zero Page Addressing:

        Using only zero page addressing ($0x0000~$0x00FF, 256B per page)
        :return: 0 cycle
        """
        self.__addr_abs = self.__read(self.pc)
        self.pc += 1
        self.__addr_abs &= 0x000000FF
        return 0

    def __ZPX(self) -> int:
        """Zero Page X Addressing:

        Taking the 8 bit zero-page address from the instruction and adding the current value of the X register.
        :return: 0 cycle
        """
        self.__addr_abs = (self.__read(self.pc) + self.x)
        self.pc += 1
        self.__addr_abs &= 0x000000FF
        return 0

    def __ZPY(self) -> int:
        """Zero Page Y Addressing:

        Taking the 8 bit zero-page address from the instruction and adding the current value of the Y register.
        :return: 0 cycle
        """
        self.__addr_abs = (self.__read(self.pc) + self.y)
        self.pc += 1
        self.__addr_abs &= 0x000000FF
        return 0

    def __REL(self) -> int:
        """Relative Addressing:

        Contain a signed 8 bit relative offset which is added to program counter if the condition is true.
        :return: 0 cycle
        """
        self.__addr_rel = self.__read(self.pc)
        self.pc += 1
        if self.__addr_rel & 0x00000080:
            self.__addr_rel -= 0x100
        return 0

    def __ABS(self) -> int:
        """Absolute Addressing:

        Instructions using absolute addressing contain a full 16-bit address to identify the target location.
        :return: 0 cycle
        """
        lo = self.__read(self.pc)
        self.pc += 1
        hi = self.__read(self.pc)
        self.pc += 1
        self.__addr_abs = ((hi << 8) | lo) & 0x0000FFFF
        return 0

    def __ABX(self) -> int:
        """Absolute X Addressing:

        Taking the 16-bit address from the instruction and added the contents of the X register.
        :return: 0 or 1 cycle
        """
        lo = self.__read(self.pc)
        self.pc += 1
        hi = self.__read(self.pc)
        self.pc += 1
        self.__addr_abs = (hi << 8) | lo
        self.__addr_abs += self.x

        if (self.__addr_abs & 0x0000FF00) != (hi << 8):
            return 1
        else:
            return 0

    def __ABY(self) -> int:
        """Absolute Y Addressing:

        Taking the 16-bit address from the instruction and added the contents of the Y register.
        :return: 0 or 1 cycle
        """
        lo = self.__read(self.pc)
        self.pc += 1
        hi = self.__read(self.pc)
        self.pc += 1
        self.__addr_abs = (hi << 8) | lo
        self.__addr_abs += self.y

        if (self.__addr_abs & 0x0000FF00) != ((hi << 8) & 0x0000FFFF):
            return 1
        else:
            return 0

    # The next 3 address modes use indirection (aka Pointers!)

    def __IND(self) -> int:
        """Indirect Addressing:

        Contains a 16-bit address which identifies the location of another 16-bit memory address
        which is the real target of the instruction.
        :return: 0 cycle
        """
        ptr_lo = self.__read(self.pc)
        self.pc += 1
        ptr_hi = self.__read(self.pc)
        self.pc += 1
        ptr = ((ptr_hi << 8) | ptr_lo) & 0x0000FFFF
        # The page problem
        if ptr_lo == 0xFF:
            self.__addr_abs = ((self.__read(ptr & 0x0000FF00) << 8) & 0x0000FFFF) | self.__read(ptr + 0)
        else:
            self.__addr_abs = ((self.__read(ptr + 1) << 8) & 0x0000FFFF) | self.__read(ptr + 0)
        return 0

    def __IZX(self) -> int:
        """Indirect X Addressing:

        Taken from the instruction and the X register added to it (with zero page wrap around)
        :return: 0 cycle
        """
        tmp = self.__read(self.pc)
        self.pc += 1
        lo = self.__read((tmp + self.x) & 0x000000FF)
        hi = self.__read((tmp + self.x + 1) & 0x000000FF)
        self.__addr_abs = ((hi << 8) | lo) & 0x0000FFFF
        return 0

    def __IZY(self) -> int:
        """Indirect Y Addressing:

        Taken from the instruction and the Y register added to it (with zero page wrap around)
        :return: 0 or 1 cycle
        """
        tmp = self.__read(self.pc)
        self.pc += 1
        lo = self.__read(tmp & 0x000000FF)
        hi = self.__read((tmp + 1) & 0x000000FF)
        self.__addr_abs = ((hi << 8) | lo) & 0x0000FFFF
        self.__addr_abs += self.y

        if (self.__addr_abs & 0x0000FF00) != ((hi << 8) & 0x0000FFFF):
            return 1
        else:
            return 0

    """Opcodes
    There are 56 "legitimate" opcodes provided by the 6502 CPU.
    Thanks to https://www.oxyron.de/html/opcodes02.html
    and https://www.nesdev.org/obelisk-6502-guide/reference.html
    """

    def __ADC(self) -> int:
        """ADC - Add with Carry:

        This instruction adds the contents of a memory location to the accumulator together with the carry bit.
        If overflow occurs the carry bit is set, this enables multiple byte addition to be performed.
        :return: 1 cycle
        """
        self.__add_with_carry(self.__fetch())
        return 1

    def __add_with_carry(self, value):
        """Shared binary ALU; NES arithmetic ignores the decimal flag.

        SBC/ISC complement their operand. RRA supplies the rotated byte and
        the outgoing rotate carry, without reading its memory target twice.
        """
        self.__temp = self.a + value + self.__GetFlag(Flags.C)
        self.__SetFlag(Flags.C, self.__temp > 255)
        self.__SetFlag(Flags.Z, (self.__temp & 0x000000ff) == 0)
        self.__SetFlag(Flags.V,
                       (~(self.a ^ value) & (self.a ^ self.__temp) & 0x80) != 0)
        self.__SetFlag(Flags.N, (self.__temp & 0x00000080) > 0)
        self.a = self.__temp & 0x00ff

    def __AND(self) -> int:
        """AND - Logical AND:

        A logical AND is performed, bit by bit, on the accumulator contents using the contents of a byte of memory.
        :return: 1 cycle
        """
        self.__fetch()
        self.a = self.a & self.__fetched
        self.__SetFlag(Flags.Z, self.a == 0x00)
        self.__SetFlag(Flags.N, self.a & 0x00000080 > 0)
        return 1

    def __SBC(self) -> int:
        """

        :return:
        """
        self.__add_with_carry(self.__fetch() ^ 0xFF)
        return 1

    def __ASL(self) -> int:
        """Arithmetic Shift Left:

        This operation shifts all the bits of the accumulator or memory contents one bit left.
        Bit 0 is set to 0 and bit 7 is placed in the carry flag.
        The effect of this operation is to multiply the memory contents by 2 (ignoring 2's complement considerations),
        setting the carry if the result will not fit in 8 bits.
        :return: 0 cycle
        """
        self.__fetch()
        # Preserve bit 8 until carry has been calculated.
        self.__temp = self.__fetched << 1
        self.__SetFlag(Flags.C, self.__temp & 0xFF00 > 0)
        self.__SetFlag(Flags.Z, self.__temp & 0x00FF == 0)
        self.__SetFlag(Flags.N, (self.__temp & 0x0080) > 0)
        if self.__lookup[self.__opcode].addrmode == self.__IMP:
            self.a = self.__temp & 0x000000FF
        else:
            self.__write(self.__addr_abs, self.__temp & 0x000000FF)
        return 0

    def __BCC(self) -> int:
        """Branch if Carry Clear:

        If the carry flag is clear then add the relative displacement to the program counter to cause a branch to a new location.
        :return: 0 cycle
        """
        if self.__GetFlag(Flags.C) == 0:
            self.__cycles += 1
            self.__addr_abs = self.pc + self.__addr_rel

            if (self.__addr_abs & 0x0000FF00) != (self.pc & 0x0000FF00):
                self.__cycles += 1
            self.pc = self.__addr_abs
        return 0

    def __BCS(self) -> int:
        """Branch if Carry Set:

        If the carry flag is set then add the relative displacement to the program counter to cause a branch to a new location.
        :return: 0 cycle
        """
        if self.__GetFlag(Flags.C) == 1:
            self.__cycles += 1
            self.__addr_abs = self.pc + self.__addr_rel
            if self.__addr_abs & 0x0000FF00 != (self.pc & 0x0000FF00):
                self.__cycles += 1
            self.pc = self.__addr_abs
        return 0

    def __BEQ(self) -> int:
        """Branch if Equal:

        If the zero flag is set then add the relative displacement to the program counter to cause a branch to a new location.
        :return: 0 cycle
        """
        if self.__GetFlag(Flags.Z) == 1:
            self.__cycles += 1
            self.__addr_abs = self.pc + self.__addr_rel
            if (self.__addr_abs & 0x0000FF00) != (self.pc & 0x0000FF00):
                self.__cycles += 1
            self.pc = self.__addr_abs
        return 0

    def __BIT(self) -> int:
        """Bit Test:

        This instruction is used to test if one or more bits are set in a target memory location.
        The mask pattern in A is ANDed with the value in memory to set or clear the zero flag, but the result is not kept.
        Bits 7 and 6 of the value from memory are copied into the N and V flags.
        :return: 0 cycle
        """
        self.__fetch()
        self.__temp = self.a & self.__fetched
        self.__SetFlag(Flags.Z, self.__temp & 0x000000FF == 0)
        self.__SetFlag(Flags.N, self.__fetched & (1 << 7) > 0)
        self.__SetFlag(Flags.V, self.__fetched & (1 << 6) > 0)
        return 0

    def __BMI(self) -> int:
        """Branch if Minus:

        If the negative flag is set then add the relative displacement to the program counter to cause a branch to a new location.
        :return: 0 cycle
        """
        if self.__GetFlag(Flags.N) == 1:
            self.__cycles += 1
            self.__addr_abs = self.pc + self.__addr_rel
            if (self.__addr_abs & 0x0000FF00) != (self.pc & 0x0000FF00):
                self.__cycles += 1
            self.pc = self.__addr_abs
        return 0

    def __BNE(self) -> int:
        """Branch if Not Equal:

        If the zero flag is clear then add the relative displacement to the program counter to cause a branch to a new location.
        :return: 0 cycle
        """
        if self.__GetFlag(Flags.Z) == 0:
            self.__cycles += 1
            self.__addr_abs = self.pc + self.__addr_rel
            if (self.__addr_abs & 0x0000FF00) != (self.pc & 0x0000FF00):
                self.__cycles += 1
            self.pc = self.__addr_abs
        return 0

    def __BPL(self) -> int:
        """Branch if Positive:

        If the negative flag is clear then add the relative displacement to the program counter to cause a branch to a new location.
        :return: 0 cycle
        """
        if self.__GetFlag(Flags.N) == 0:
            self.__cycles += 1
            self.__addr_abs = (self.pc + self.__addr_rel) & 0x0000FFFF
            if (self.__addr_abs & 0x0000FF00) != (self.pc & 0x0000FF00):
                self.__cycles += 1
            self.pc = self.__addr_abs
        return 0

    def __BRK(self) -> int:
        """Force Interrupt:

        The BRK instruction forces the generation of an interrupt request.
        The program counter and processor status are pushed on the stack.
        Then the IRQ interrupt vector at $FFFE/F is loaded into the PC and the break flag in the status set to one.
        :return: 0 cycle
        """
        self.pc += 1
        self.__SetFlag(Flags.I, True)  # Set the Interrupt flag
        self.__write(0x0100 + self.stkp, (self.pc >> 8) & 0x000000FF)
        self.stkp -= 1
        self.__write(0x0100 + self.stkp, self.pc & 0x000000FF)
        self.stkp -= 1
        self.__SetFlag(Flags.B, True)
        self.__write(0x0100 + self.stkp, self.status)
        self.stkp -= 1
        self.__SetFlag(Flags.B, False)
        self.pc = self.__read(0x0000FFFE) | ((self.__read(0x0000FFFF) << 8) & 0x0000FFFF)
        return 0

    def __BVC(self) -> int:
        """Branch if Overflow Clear:

        If the overflow flag is clear then add the relative displacement to the program counter to cause a branch to a new location.
        :return: 0 cycle
        """
        if self.__GetFlag(Flags.V) == 0:
            self.__cycles += 1
            self.__addr_abs = self.pc + self.__addr_rel
            if (self.__addr_abs & 0x0000FF00) != (self.pc & 0x0000FF00):
                self.__cycles += 1
            self.pc = self.__addr_abs
        return 0

    def __BVS(self) -> int:
        """Branch if Overflow Set:

        If the overflow flag is set then add the relative displacement to the program counter to cause a branch to a new location.
        :return: 0 cycle
        """
        if self.__GetFlag(Flags.V) == 1:
            self.__cycles += 1
            self.__addr_abs = self.pc + self.__addr_rel
            if (self.__addr_abs & 0x0000FF00) != (self.pc & 0x0000FF00):
                self.__cycles += 1
            self.pc = self.__addr_abs
        return 0

    def __CLC(self) -> int:
        """Clear Carry Flag:

        Set the carry flag to zero.
        :return: 0 cycle
        """
        self.__SetFlag(Flags.C, False)
        return 0

    def __CLD(self) -> int:
        """Clear Decimal Mode:

        Sets the decimal mode flag to zero.
        :return: 0 cycle
        """
        self.__SetFlag(Flags.D, False)
        return 0

    def __CLI(self) -> int:
        """Clear Interrupt Disable:

        Clears the interrupt disable flag allowing normal interrupt requests to be serviced.
        :return: 0 cycle
        """
        self.__SetFlag(Flags.I, False)
        return 0

    def __CLV(self) -> int:
        """Clear Overflow Flag:

        Clears the overflow flag.
        :return: 0 cycle
        """
        self.__SetFlag(Flags.V, False)
        return 0

    def __CMP(self) -> int:
        """Compare:

        This instruction compares the contents of the accumulator with another memory held value
        and sets the zero and carry flags as appropriate.
        :return: 1 cycle
        """
        self.__fetch()
        self.__temp = self.a - self.__fetched
        self.__SetFlag(Flags.C, self.a >= self.__fetched)
        self.__SetFlag(Flags.Z, (self.__temp & 0x000000FF) == 0)
        self.__SetFlag(Flags.N, self.__temp & 0x00000080 > 0)
        return 1

    def __CPX(self) -> int:
        """Compare X Register:

        This instruction compares the contents of the X register with another memory held value
        and sets the zero and carry flags as appropriate.
        :return: 0 cycle
        """
        self.__fetch()
        self.__temp = self.x - self.__fetched
        self.__SetFlag(Flags.C, self.x >= self.__fetched)
        self.__SetFlag(Flags.Z, (self.__temp & 0x000000FF) == 0)
        self.__SetFlag(Flags.N, self.__temp & 0x00000080 > 0)
        return 0

    def __CPY(self) -> int:
        """Compare Y Register:

        This instruction compares the contents of the Y register with another memory held value
        and sets the zero and carry flags as appropriate.
        :return: 0 cycle
        """
        self.__fetch()
        self.__temp = self.y - self.__fetched
        self.__SetFlag(Flags.C, self.y >= self.__fetched)
        self.__SetFlag(Flags.Z, (self.__temp & 0x000000FF) == 0)
        self.__SetFlag(Flags.N, self.__temp & 0x00000080 > 0)
        return 0

    def __DEC(self) -> int:
        """Decrement Memory:

        Subtracts one from the value held at a specified memory location setting the zero and negative flags as appropriate.
        :return: 0 cycle
        """
        self.__fetch()
        self.__temp = self.__fetched - 1
        self.__write(self.__addr_abs, self.__temp & 0x00FF)
        self.__SetFlag(Flags.Z, (self.__temp & 0x00FF) == 0)
        self.__SetFlag(Flags.N, self.__temp & 0x0080 > 0)
        return 0

    def __DEX(self) -> int:
        """Decrement X Register:

        Subtracts one from the X register setting the zero and negative flags as appropriate.
        :return: 0 cycle
        """
        self.x -= 1
        self.__SetFlag(Flags.Z, self.x == 0x00)
        self.__SetFlag(Flags.N, self.x & 0x80 > 0)
        return 0

    def __DEY(self) -> int:
        """Decrement Y Register:

        Subtracts one from the Y register setting the zero and negative flags as appropriate.
        :return: 0 cycle
        """
        self.y -= 1

        self.__SetFlag(Flags.Z, self.y == 0x00)
        self.__SetFlag(Flags.N, self.y & 0x80 > 0)
        return 0

    def __EOR(self) -> int:
        """Exclusive OR:

        An exclusive OR is performed, bit by bit, on the accumulator contents using the contents of a byte of memory.
        :return: 0 cycle
        """
        self.__fetch()
        self.a ^= self.__fetched
        self.__SetFlag(Flags.Z, self.a == 0x00)
        self.__SetFlag(Flags.N, self.a & 0x80 > 0)
        return 0

    def __INC(self) -> int:
        """Increment Memory:

        Adds one to the value held at a specified memory location setting the zero and negative flags as appropriate.
        :return: 0 cycle
        """
        self.__fetch()
        self.__temp = self.__fetched + 1
        self.__write(self.__addr_abs, self.__temp & 0x00FF)
        self.__SetFlag(Flags.Z, self.__temp & 0x00FF == 0x00)
        self.__SetFlag(Flags.N, self.__temp & 0x0080 > 0)
        return 0

    def __INX(self) -> int:
        """Increment X Register:

        Adds one to the X register setting the zero and negative flags as appropriate.
        :return: 0 cycle
        """
        self.x += 1
        self.__SetFlag(Flags.Z, self.x == 0x00)
        self.__SetFlag(Flags.N, self.x & 0x80 > 0)
        return 0

    def __INY(self) -> int:
        """Increment Y Register:

        Adds one to the Y register setting the zero and negative flags as appropriate.
        :return: 0 cycle
        """
        self.y += 1
        self.__SetFlag(Flags.Z, self.y == 0x00)
        self.__SetFlag(Flags.N, self.y & 0x80 > 0)
        return 0

    def __JMP(self) -> int:
        """Jump:

        Sets the program counter to the address specified by the operand.
        :return: 0 cycle
        """
        self.pc = self.__addr_abs
        return 0

    def __JSR(self) -> int:
        """Jump to Subroutine:

        The JSR instruction pushes the address (minus one) of the return point on to the stack
        ]and then sets the program counter to the target memory address.
        :return: 0 cycle
        """
        self.pc -= 1
        self.__write(0x0100 + self.stkp, (self.pc >> 8) & 0x00FF)
        self.stkp -= 1
        self.__write(0x0100 + self.stkp, self.pc & 0x00FF)
        self.stkp -= 1
        self.pc = self.__addr_abs
        return 0

    def __LDA(self) -> int:
        """Load Accumulator:

        Loads a byte of memory into the accumulator setting the zero and negative flags as appropriate.
        :return: 0 cycle
        """
        self.__fetch()
        self.a = self.__fetched
        self.__SetFlag(Flags.Z, self.a == 0x00)
        self.__SetFlag(Flags.N, self.a & 0x80 > 0)
        return 1

    def __LDX(self) -> int:
        """Load X Register:

        Loads a byte of memory into the X register setting the zero and negative flags as appropriate.
        :return: 0 cycle
        """
        self.__fetch()
        self.x = self.__fetched
        self.__SetFlag(Flags.Z, self.x == 0x00)
        self.__SetFlag(Flags.N, self.x & 0x80 > 0)
        return 1

    def __LDY(self) -> int:
        """Load Y Register:

        Loads a byte of memory into the Y register setting the zero and negative flags as appropriate.
        :return: 0 cycle
        """
        self.__fetch()
        self.y = self.__fetched
        self.__SetFlag(Flags.Z, self.y == 0x00)
        self.__SetFlag(Flags.N, self.y & 0x80 > 0)
        return 1

    def __LSR(self) -> int:
        """Logical Shift Right:

        Each of the bits in A or M is shift one place to the right.
        The bit that was in bit 0 is shifted into the carry flag. Bit 7 is set to zero.
        :return: 0 cycle
        """
        self.__fetch()
        self.__SetFlag(Flags.C, self.__fetched & 0x0001 > 0)
        self.__temp = self.__fetched >> 1
        self.__SetFlag(Flags.Z, self.__temp & 0x00FF == 0)
        self.__SetFlag(Flags.N, self.__temp & 0x0080 > 0)
        if self.__lookup[self.__opcode].addrmode == self.__IMP:
            self.a = self.__temp & 0x00FF
        else:
            self.__write(self.__addr_abs, self.__temp & 0x00FF)
        return 0

    def __NOP(self) -> int:
        """No Operation:

        The NOP instruction causes no changes to the processor other than the normal incrementing
         of the program counter to the next instruction.
        :return: 0 or 1 cycle
        """
        # Operand-bearing NOPs still read their target. ABX variants also
        # incur a page-crossing cycle, like other indexed read instructions.
        if self.__lookup[self.__opcode].addrmode != self.__IMP:
            self.__fetch()
        return 1

    def __ORA(self) -> int:
        """Logical Inclusive OR:

        An inclusive OR is performed, bit by bit, on the accumulator contents using the contents of a byte of memory.
        :return: 1 cycle
        """
        self.__fetch()
        self.a |= self.__fetched
        self.__SetFlag(Flags.Z, self.a == 0x00)
        self.__SetFlag(Flags.N, self.a & 0x80 > 0)
        return 1

    def __PHA(self) -> int:
        """Push Accumulator:

        Pushes a copy of the accumulator on to the stack.
        :return: 0 cycle
        """
        self.__write(0x0100 + self.stkp, self.a)
        self.stkp -= 1
        return 0

    def __PHP(self) -> int:
        """Push Processor Status:

        Pushes a copy of the status flags on to the stack.
        :return: 0 cycle
        """
        self.__write(0x0100 + self.stkp, self.status | Flags.B.value | Flags.U.value)
        self.__SetFlag(Flags.B, False)
        self.__SetFlag(Flags.U, False)
        self.stkp -= 1
        return 0

    def __PLA(self) -> int:
        """Pull Accumulator:

        Pulls an 8 bit value from the stack and into the accumulator. The zero and negative flags are set as appropriate.
        :return: 0 cycle
        """
        self.stkp += 1
        self.a = self.__read(0x0100 + self.stkp)
        self.__SetFlag(Flags.Z, self.a == 0x00)
        self.__SetFlag(Flags.N, self.a & 0x80 > 0)
        return 0

    def __PLP(self) -> int:
        """Pull Processor Status:

        Pulls an 8 bit value from the stack and into the processor flags.
        The flags will take on new states as determined by the value pulled.
        :return: 0 cycle
        """
        self.stkp += 1
        self.status = self.__read(0x0100 + self.stkp)
        self.__SetFlag(Flags.B, False)
        self.__SetFlag(Flags.U, True)
        return 0

    def __ROL(self) -> int:
        """Rotate Left:

        Move each of the bits in either A or M one place to the left.
        Bit 0 is filled with the current value of the carry flag whilst the old bit 7 becomes the new carry flag value.
        :return: 0 cycle
        """
        self.__fetch()
        self.__temp = (self.__fetched << 1) & 0x0000FFFF | self.__GetFlag(Flags.C)
        self.__SetFlag(Flags.C, self.__temp & 0xFF00 > 0)
        self.__SetFlag(Flags.Z, self.__temp & 0X00FF == 0)
        self.__SetFlag(Flags.N, self.__temp & 0X0080 > 0)
        if self.__lookup[self.__opcode].addrmode == self.__IMP:
            self.a = self.__temp & 0X00FF
        else:
            self.__write(self.__addr_abs, self.__temp & 0X00FF)
        return 0

    def __ROR(self) -> int:
        """Rotate Right:

        Move each of the bits in either A or M one place to the right.
        Bit 7 is filled with the current value of the carry flag whilst the old bit 0 becomes the new carry flag value.
        :return: 0 cycle
        """
        self.__fetch()
        self.__temp = ((self.__GetFlag(Flags.C) << 7) & 0x0000FFFF) | (self.__fetched >> 1)
        self.__SetFlag(Flags.C, self.__fetched & 0x01 > 0)
        self.__SetFlag(Flags.Z, self.__temp & 0x00FF == 0)
        self.__SetFlag(Flags.N, self.__temp & 0X0080 > 0)
        if self.__lookup[self.__opcode].addrmode == self.__IMP:
            self.a = self.__temp & 0X000000FF
        else:
            self.__write(self.__addr_abs, self.__temp & 0x000000FF)
        return 0

    def __RTI(self) -> int:
        """Return from Interrupt:

        The RTI instruction is used at the end of an interrupt processing routine.
        It pulls the processor flags from the stack followed by the program counter.
        :return: 0 cycle
        """
        self.stkp += 1
        self.status = self.__read(0x0100 + self.stkp)
        self.status &= ~Flags.B.value
        self.status |= Flags.U.value
        self.stkp += 1
        self.pc = self.__read(0x0100 + self.stkp)
        self.stkp += 1
        self.pc |= (self.__read(0x0100 + self.stkp) << 8) & 0x0000FFFF
        return 0

    def __RTS(self) -> int:
        """Return from Subroutine:

        The RTS instruction is used at the end of a subroutine to return to the calling routine.
        It pulls the program counter (minus one) from the stack.
        :return: 0 cycle
        """
        self.stkp += 1
        self.pc = self.__read(0x0100 + self.stkp)
        self.stkp += 1
        self.pc |= (self.__read(0x0100 + self.stkp) << 8) & 0x0000FFFF
        self.pc += 1
        return 0

    def __SEC(self):
        self.__SetFlag(Flags.C, True)
        return 0

    def __SED(self):
        self.__SetFlag(Flags.D, True)
        return 0

    def __SEI(self):
        self.__SetFlag(Flags.I, True)
        return 0

    def __STA(self):
        self.__write(self.__addr_abs, self.a)
        return 0

    def __STX(self):
        self.__write(self.__addr_abs, self.x)
        return 0

    def __STY(self):
        self.__write(self.__addr_abs, self.y)
        return 0

    def __TAX(self):
        self.x = self.a
        self.__SetFlag(Flags.Z, self.x == 0x00)
        self.__SetFlag(Flags.N, self.x & 0x80 > 0)
        return 0

    def __TAY(self):
        self.y = self.a
        self.__SetFlag(Flags.Z, self.y == 0x00)
        self.__SetFlag(Flags.N, self.y & 0x80 > 0)
        return 0

    def __TSX(self):
        self.x = self.stkp
        self.__SetFlag(Flags.Z, self.x == 0x00)
        self.__SetFlag(Flags.N, self.x & 0x80 > 0)
        return 0

    def __TXA(self):
        self.a = self.x
        self.__SetFlag(Flags.Z, self.a == 0x00)
        self.__SetFlag(Flags.N, self.a & 0x80 > 0)
        return 0

    def __TXS(self):
        self.stkp = self.x
        return 0

    def __TYA(self):
        self.a = self.y
        self.__SetFlag(Flags.Z, self.a == 0x00)
        self.__SetFlag(Flags.N, self.a & 0x80 > 0)
        return 0

    def __set_zn(self, value):
        self.__SetFlag(Flags.Z, (value & 0xFF) == 0)
        self.__SetFlag(Flags.N, bool(value & 0x80))

    def __LAX(self):
        self.a = self.x = self.__fetch()
        self.__set_zn(self.a)
        return 1  # Indexed reads add a cycle on page crossing.

    def __SAX(self):
        self.__write(self.__addr_abs, self.a & self.x)
        return 0

    def __SLO(self):
        value = self.__fetch()
        self.__SetFlag(Flags.C, bool(value & 0x80))
        value = (value << 1) & 0xFF
        self.__write(self.__addr_abs, value)
        self.a |= value
        self.__set_zn(self.a)
        return 0  # Composite RMW instructions have fixed cycle counts.

    def __RLA(self):
        original = self.__fetch()
        value = ((original << 1) | self.__GetFlag(Flags.C)) & 0xFF
        self.__SetFlag(Flags.C, bool(original & 0x80))
        self.__write(self.__addr_abs, value)
        self.a &= value
        self.__set_zn(self.a)
        return 0

    def __SRE(self):
        value = self.__fetch()
        self.__SetFlag(Flags.C, bool(value & 1))
        value >>= 1
        self.__write(self.__addr_abs, value)
        self.a ^= value
        self.__set_zn(self.a)
        return 0

    def __RRA(self):
        original = self.__fetch()
        value = (original >> 1) | (self.__GetFlag(Flags.C) << 7)
        self.__SetFlag(Flags.C, bool(original & 1))
        self.__write(self.__addr_abs, value)
        self.__add_with_carry(value)
        return 0

    def __DCP(self):
        value = (self.__fetch() - 1) & 0xFF
        self.__write(self.__addr_abs, value)
        self.__SetFlag(Flags.C, self.a >= value)
        self.__set_zn(self.a - value)
        return 0

    def __ISC(self):
        value = (self.__fetch() + 1) & 0xFF
        self.__write(self.__addr_abs, value)
        self.__add_with_carry(value ^ 0xFF)
        return 0

    def __XXX(self):
        raise NotImplementedError(
            f"Unsupported CPU opcode ${self.__opcode:02X} "
            f"at ${(self.pc - 1) & 0xFFFF:04X}")

    """disassembly function
    
    This function turns the binary insruction code into human readable form.
    
    """

    def __disassemble(self, nstart: int, nstop: int):
        pass
