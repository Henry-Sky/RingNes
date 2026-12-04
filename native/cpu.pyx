"""Typed CPU matching cpu.py's instruction-boundary execution model."""

cdef class NativeCpu:
    cdef NativeBus _bus
    cdef uint8_t _a, _x, _y, _stkp, _status, _opcode, _fetched
    cdef uint16_t _pc, _addr_abs
    # Carry/borrow and signed branches need wider, signed intermediates.
    cdef int _temp, _addr_rel, _cycles
    cdef uint8_t _operations[256]
    cdef uint8_t _modes[256]
    cdef uint8_t _base_cycles[256]

    def __cinit__(self, NativeBus bus):
        cdef int index
        self._bus = bus
        operations = (
            0, 1, 2, 3, 4, 1, 5, 3, 6, 1, 5, 2, 4, 1, 5, 3,
            7, 1, 2, 3, 4, 1, 5, 3, 8, 1, 4, 3, 4, 1, 5, 3,
            9, 10, 2, 11, 12, 10, 13, 11, 14, 10, 13, 2, 12, 10, 13, 11,
            15, 10, 2, 11, 4, 10, 13, 11, 16, 10, 4, 11, 4, 10, 13, 11,
            17, 18, 2, 19, 4, 18, 20, 19, 21, 18, 20, 2, 22, 18, 20, 19,
            23, 18, 2, 19, 4, 18, 20, 19, 24, 18, 4, 19, 4, 18, 20, 19,
            25, 26, 2, 27, 4, 26, 28, 27, 29, 26, 28, 2, 22, 26, 28, 27,
            30, 26, 2, 27, 4, 26, 28, 27, 31, 26, 4, 27, 4, 26, 28, 27,
            4, 32, 4, 33, 34, 32, 35, 33, 36, 4, 37, 2, 34, 32, 35, 33,
            38, 32, 2, 2, 34, 32, 35, 33, 39, 32, 40, 2, 4, 32, 2, 2,
            41, 42, 43, 44, 41, 42, 43, 44, 45, 42, 46, 2, 41, 42, 43, 44,
            47, 42, 2, 44, 41, 42, 43, 44, 48, 42, 49, 2, 41, 42, 43, 44,
            50, 51, 4, 52, 50, 51, 53, 52, 54, 51, 55, 2, 50, 51, 53, 52,
            56, 51, 2, 52, 4, 51, 53, 52, 57, 51, 4, 52, 4, 51, 53, 52,
            58, 59, 4, 60, 58, 59, 61, 60, 62, 59, 4, 59, 58, 59, 61, 60,
            63, 59, 2, 60, 4, 59, 61, 60, 64, 59, 4, 60, 4, 59, 61, 60,
        )
        modes = (
            0, 1, 0, 1, 2, 2, 2, 2, 0, 3, 0, 0, 4, 4, 4, 4,
            5, 6, 0, 6, 7, 7, 7, 7, 0, 8, 0, 8, 9, 9, 9, 9,
            4, 1, 0, 1, 2, 2, 2, 2, 0, 3, 0, 0, 4, 4, 4, 4,
            5, 6, 0, 6, 7, 7, 7, 7, 0, 8, 0, 8, 9, 9, 9, 9,
            0, 1, 0, 1, 2, 2, 2, 2, 0, 3, 0, 0, 4, 4, 4, 4,
            5, 6, 0, 6, 7, 7, 7, 7, 0, 8, 0, 8, 9, 9, 9, 9,
            0, 1, 0, 1, 2, 2, 2, 2, 0, 3, 0, 0, 10, 4, 4, 4,
            5, 6, 0, 6, 7, 7, 7, 7, 0, 8, 0, 8, 9, 9, 9, 9,
            3, 1, 3, 1, 2, 2, 2, 2, 0, 3, 0, 0, 4, 4, 4, 4,
            5, 6, 0, 0, 7, 7, 11, 11, 0, 8, 0, 0, 0, 9, 0, 0,
            3, 1, 3, 1, 2, 2, 2, 2, 0, 3, 0, 0, 4, 4, 4, 4,
            5, 6, 0, 6, 7, 7, 11, 11, 0, 8, 0, 0, 9, 9, 8, 8,
            3, 1, 3, 1, 2, 2, 2, 2, 0, 3, 0, 0, 4, 4, 4, 4,
            5, 6, 0, 6, 7, 7, 7, 7, 0, 8, 0, 8, 9, 9, 9, 9,
            3, 1, 3, 1, 2, 2, 2, 2, 0, 3, 0, 3, 4, 4, 4, 4,
            5, 6, 0, 6, 7, 7, 7, 7, 0, 8, 0, 8, 9, 9, 9, 9,
        )
        base_cycles = (
            7, 6, 2, 8, 3, 3, 5, 5, 3, 2, 2, 2, 4, 4, 6, 6,
            2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7,
            6, 6, 2, 8, 3, 3, 5, 5, 4, 2, 2, 2, 4, 4, 6, 6,
            2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7,
            6, 6, 2, 8, 3, 3, 5, 5, 3, 2, 2, 2, 3, 4, 6, 6,
            2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7,
            6, 6, 2, 8, 3, 3, 5, 5, 4, 2, 2, 2, 5, 4, 6, 6,
            2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7,
            2, 6, 2, 6, 3, 3, 3, 3, 2, 2, 2, 2, 4, 4, 4, 4,
            2, 6, 2, 6, 4, 4, 4, 4, 2, 5, 2, 5, 5, 5, 5, 5,
            2, 6, 2, 6, 3, 3, 3, 3, 2, 2, 2, 2, 4, 4, 4, 4,
            2, 5, 2, 5, 4, 4, 4, 4, 2, 4, 2, 4, 4, 4, 4, 4,
            2, 6, 2, 8, 3, 3, 5, 5, 2, 2, 2, 2, 4, 4, 6, 6,
            2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7,
            2, 6, 2, 8, 3, 3, 5, 5, 2, 2, 2, 2, 4, 4, 6, 6,
            2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7,
        )
        for index in range(256):
            self._operations[index] = operations[index]
            self._modes[index] = modes[index]
            self._base_cycles[index] = base_cycles[index]

    property a:
        def __get__(self):
            return self._a
        def __set__(self, value):
            self._a = value & 255

    property x:
        def __get__(self):
            return self._x
        def __set__(self, value):
            self._x = value & 255

    property y:
        def __get__(self):
            return self._y
        def __set__(self, value):
            self._y = value & 255

    property stkp:
        def __get__(self):
            return self._stkp
        def __set__(self, value):
            self._stkp = value & 255

    property status:
        def __get__(self):
            return self._status
        def __set__(self, value):
            self._status = value & 255

    property pc:
        def __get__(self):
            return self._pc
        def __set__(self, value):
            self._pc = value & 65535

    property cycles_remaining:
        def __get__(self):
            return self._cycles

    cpdef bint complete(self):
        return self._cycles == 0

    cpdef void clock(self):
        self._clock_cpu()

    cpdef void reset(self):
        self._reset()

    cpdef void irq(self):
        self._irq()

    cpdef void nmi(self):
        self._nmi()

    def snapshot(self):
        return {'a': self._a, 'x': self._x, 'y': self._y,
                'pc': self._pc, 'stkp': self._stkp, 'status': self._status,
                'fetched': self._fetched, 'temp': self._temp,
                'addr_abs': self._addr_abs, 'addr_rel': self._addr_rel,
                'opcode': self._opcode, 'cycles': self._cycles}

    cdef inline int _read(self, int addr) except -1:
        return self._bus._read(addr & 65535, False)

    cdef inline void _write(self, int addr, int data) except *:
        self._bus._write(addr & 65535, data & 255)

    cdef int _fetch(self) except -1:
        if self._modes[self._opcode] != 0:
            self._fetched = self._read(self._addr_abs)
        return self._fetched

    cdef void _clock_cpu(self) except *:
        cdef int extra_address, extra_operation
        if self._cycles == 0:
            self._opcode = self._read(self._pc)
            self._status |= 32
            self._pc = (self._pc + 1) & 65535
            self._cycles = self._base_cycles[self._opcode]
            extra_address = self._address(self._modes[self._opcode])
            extra_operation = self._operate(self._operations[self._opcode])
            self._cycles += extra_address & extra_operation
            self._status |= 32
            if self._bus._debug:
                _LOGGER.debug('OP: %02X PC: %04X A:%02X X:%02X Y:%02X P:%02X SP:%02X',
                              self._opcode, self._pc, self._a, self._x,
                              self._y, self._status, self._stkp)
        self._cycles -= 1

    cdef int _address(self, int code) except -1:
        if code == 0:
            return self._IMP()
        elif code == 1:
            return self._IZX()
        elif code == 2:
            return self._ZP0()
        elif code == 3:
            return self._IMM()
        elif code == 4:
            return self._ABS()
        elif code == 5:
            return self._REL()
        elif code == 6:
            return self._IZY()
        elif code == 7:
            return self._ZPX()
        elif code == 8:
            return self._ABY()
        elif code == 9:
            return self._ABX()
        elif code == 10:
            return self._IND()
        elif code == 11:
            return self._ZPY()
        raise RuntimeError('Invalid native instruction dispatch')

    cdef int _operate(self, int code) except -1:
        if code == 0:
            return self._BRK()
        elif code == 1:
            return self._ORA()
        elif code == 2:
            return self._XXX()
        elif code == 3:
            return self._SLO()
        elif code == 4:
            return self._NOP()
        elif code == 5:
            return self._ASL()
        elif code == 6:
            return self._PHP()
        elif code == 7:
            return self._BPL()
        elif code == 8:
            return self._CLC()
        elif code == 9:
            return self._JSR()
        elif code == 10:
            return self._AND()
        elif code == 11:
            return self._RLA()
        elif code == 12:
            return self._BIT()
        elif code == 13:
            return self._ROL()
        elif code == 14:
            return self._PLP()
        elif code == 15:
            return self._BMI()
        elif code == 16:
            return self._SEC()
        elif code == 17:
            return self._RTI()
        elif code == 18:
            return self._EOR()
        elif code == 19:
            return self._SRE()
        elif code == 20:
            return self._LSR()
        elif code == 21:
            return self._PHA()
        elif code == 22:
            return self._JMP()
        elif code == 23:
            return self._BVC()
        elif code == 24:
            return self._CLI()
        elif code == 25:
            return self._RTS()
        elif code == 26:
            return self._ADC()
        elif code == 27:
            return self._RRA()
        elif code == 28:
            return self._ROR()
        elif code == 29:
            return self._PLA()
        elif code == 30:
            return self._BVS()
        elif code == 31:
            return self._SEI()
        elif code == 32:
            return self._STA()
        elif code == 33:
            return self._SAX()
        elif code == 34:
            return self._STY()
        elif code == 35:
            return self._STX()
        elif code == 36:
            return self._DEY()
        elif code == 37:
            return self._TXA()
        elif code == 38:
            return self._BCC()
        elif code == 39:
            return self._TYA()
        elif code == 40:
            return self._TXS()
        elif code == 41:
            return self._LDY()
        elif code == 42:
            return self._LDA()
        elif code == 43:
            return self._LDX()
        elif code == 44:
            return self._LAX()
        elif code == 45:
            return self._TAY()
        elif code == 46:
            return self._TAX()
        elif code == 47:
            return self._BCS()
        elif code == 48:
            return self._CLV()
        elif code == 49:
            return self._TSX()
        elif code == 50:
            return self._CPY()
        elif code == 51:
            return self._CMP()
        elif code == 52:
            return self._DCP()
        elif code == 53:
            return self._DEC()
        elif code == 54:
            return self._INY()
        elif code == 55:
            return self._DEX()
        elif code == 56:
            return self._BNE()
        elif code == 57:
            return self._CLD()
        elif code == 58:
            return self._CPX()
        elif code == 59:
            return self._SBC()
        elif code == 60:
            return self._ISC()
        elif code == 61:
            return self._INC()
        elif code == 62:
            return self._INX()
        elif code == 63:
            return self._BEQ()
        elif code == 64:
            return self._SED()
        raise RuntimeError('Invalid native instruction dispatch')

    cdef void _reset(self) except *:
        cdef int hi, lo
        self._addr_abs = 65532 & 65535
        lo = self._read(self._addr_abs + 0)
        hi = self._read(self._addr_abs + 1)
        self._pc = (hi << 8 | lo) & 65535
        self._a = 0 & 255
        self._x = 0 & 255
        self._y = 0 & 255
        self._stkp = 253 & 255
        self._status = (32 | 4) & 255
        self._addr_rel = 0
        self._addr_abs = 0 & 65535
        self._fetched = 0
        self._cycles = 8

    cdef void _irq(self) except *:
        cdef int hi, lo
        if self._GetFlag(4) == 0:
            self._write(256 + self._stkp, self._pc >> 8 & 255)
            self._stkp = self._stkp - 1 & 255
            self._write(256 + self._stkp, self._pc & 255)
            self._stkp = self._stkp - 1 & 255
            self._SetFlag(16, False)
            self._SetFlag(32, True)
            self._write(256 + self._stkp, self._status)
            self._SetFlag(4, True)
            self._stkp = self._stkp - 1 & 255
            self._addr_abs = 65534 & 65535
            lo = self._read(self._addr_abs + 0)
            hi = self._read(self._addr_abs + 1)
            self._pc = (hi << 8 | lo) & 65535
            self._cycles = 7

    cdef void _nmi(self) except *:
        cdef int hi, lo
        self._write(256 + self._stkp, self._pc >> 8 & 255)
        self._stkp = self._stkp - 1 & 255
        self._write(256 + self._stkp, self._pc & 255)
        self._stkp = self._stkp - 1 & 255
        self._SetFlag(16, False)
        self._SetFlag(32, True)
        self._write(256 + self._stkp, self._status)
        self._SetFlag(4, True)
        self._stkp = self._stkp - 1 & 255
        self._addr_abs = 65530 & 65535
        lo = self._read(self._addr_abs + 0)
        hi = self._read(self._addr_abs + 1)
        self._pc = (hi << 8 | lo) & 65535
        self._cycles = 8

    cdef void _SetFlag(self, int flag, bint v) noexcept:
        if v:
            self._status = (self._status | flag) & 255
        else:
            self._status = self._status & ~flag & 255

    cdef int _GetFlag(self, int flag) noexcept:
        return 1 if self._status & flag > 0 else 0

    cdef void _add_with_carry(self, int value) noexcept:
        self._temp = self._a + value + self._GetFlag(1)
        self._SetFlag(1, self._temp > 255)
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(64, ~(self._a ^ value) & (self._a ^ self._temp) & 128 != 0)
        self._SetFlag(128, self._temp & 128 > 0)
        self._a = self._temp & 255 & 255

    cdef void _set_zn(self, int value) noexcept:
        self._SetFlag(2, value & 255 == 0)
        self._SetFlag(128, bool(value & 128))

    cdef int _IMP(self) except -1:
        self._fetched = self._a
        return 0

    cdef int _IZX(self) except -1:
        cdef int hi, lo, tmp
        tmp = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        lo = self._read(tmp + self._x & 255)
        hi = self._read(tmp + self._x + 1 & 255)
        self._addr_abs = (hi << 8 | lo) & 65535 & 65535
        return 0

    cdef int _ZP0(self) except -1:
        self._addr_abs = self._read(self._pc) & 65535
        self._pc = self._pc + 1 & 65535
        self._addr_abs = self._addr_abs & 255 & 65535
        return 0

    cdef int _IMM(self) except -1:
        self._addr_abs = self._pc & 65535
        self._pc = self._pc + 1 & 65535 & 65535
        return 0

    cdef int _ABS(self) except -1:
        cdef int hi, lo
        lo = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        hi = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        self._addr_abs = (hi << 8 | lo) & 65535 & 65535
        return 0

    cdef int _REL(self) except -1:
        self._addr_rel = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        if self._addr_rel & 128:
            self._addr_rel -= 256
        return 0

    cdef int _IZY(self) except -1:
        cdef int hi, lo, tmp
        tmp = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        lo = self._read(tmp & 255)
        hi = self._read(tmp + 1 & 255)
        self._addr_abs = (hi << 8 | lo) & 65535 & 65535
        self._addr_abs = self._addr_abs + self._y & 65535
        if self._addr_abs & 65280 != hi << 8 & 65535:
            return 1
        else:
            return 0

    cdef int _ZPX(self) except -1:
        self._addr_abs = self._read(self._pc) + self._x & 65535
        self._pc = self._pc + 1 & 65535
        self._addr_abs = self._addr_abs & 255 & 65535
        return 0

    cdef int _ABY(self) except -1:
        cdef int hi, lo
        lo = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        hi = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        self._addr_abs = (hi << 8 | lo) & 65535
        self._addr_abs = self._addr_abs + self._y & 65535
        if self._addr_abs & 65280 != hi << 8 & 65535:
            return 1
        else:
            return 0

    cdef int _ABX(self) except -1:
        cdef int hi, lo
        lo = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        hi = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        self._addr_abs = (hi << 8 | lo) & 65535
        self._addr_abs = self._addr_abs + self._x & 65535
        if self._addr_abs & 65280 != hi << 8:
            return 1
        else:
            return 0

    cdef int _IND(self) except -1:
        cdef int ptr, ptr_hi, ptr_lo
        ptr_lo = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        ptr_hi = self._read(self._pc)
        self._pc = self._pc + 1 & 65535
        ptr = (ptr_hi << 8 | ptr_lo) & 65535
        if ptr_lo == 255:
            self._addr_abs = (self._read(ptr & 65280) << 8 & 65535 | self._read(ptr + 0)) & 65535
        else:
            self._addr_abs = (self._read(ptr + 1) << 8 & 65535 | self._read(ptr + 0)) & 65535
        return 0

    cdef int _ZPY(self) except -1:
        self._addr_abs = self._read(self._pc) + self._y & 65535
        self._pc = self._pc + 1 & 65535
        self._addr_abs = self._addr_abs & 255 & 65535
        return 0

    cdef int _BRK(self) except -1:
        self._pc = self._pc + 1 & 65535
        self._SetFlag(4, True)
        self._write(256 + self._stkp, self._pc >> 8 & 255)
        self._stkp = self._stkp - 1 & 255
        self._write(256 + self._stkp, self._pc & 255)
        self._stkp = self._stkp - 1 & 255
        self._SetFlag(16, True)
        self._write(256 + self._stkp, self._status)
        self._stkp = self._stkp - 1 & 255
        self._SetFlag(16, False)
        self._pc = (self._read(65534) | self._read(65535) << 8 & 65535) & 65535
        return 0

    cdef int _ORA(self) except -1:
        self._fetch()
        self._a = (self._a | self._fetched) & 255
        self._SetFlag(2, self._a == 0)
        self._SetFlag(128, self._a & 128 > 0)
        return 1

    cdef int _XXX(self) except -1:
        raise NotImplementedError(f'Unsupported CPU opcode ${self._opcode:02X} at ${self._pc - 1 & 65535:04X}')

    cdef int _SLO(self) except -1:
        cdef int value
        value = self._fetch()
        self._SetFlag(1, bool(value & 128))
        value = value << 1 & 255
        self._write(self._addr_abs, value)
        self._a = (self._a | value) & 255
        self._set_zn(self._a)
        return 0

    cdef int _NOP(self) except -1:
        if self._modes[self._opcode] != 0:
            self._fetch()
        return 1

    cdef int _ASL(self) except -1:
        self._fetch()
        self._temp = self._fetched << 1
        self._SetFlag(1, self._temp & 65280 > 0)
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(128, self._temp & 128 > 0)
        if self._modes[self._opcode] == 0:
            self._a = self._temp & 255 & 255
        else:
            self._write(self._addr_abs, self._temp & 255)
        return 0

    cdef int _PHP(self) except -1:
        self._write(256 + self._stkp, self._status | 16 | 32)
        self._SetFlag(16, False)
        self._SetFlag(32, False)
        self._stkp = self._stkp - 1 & 255
        return 0

    cdef int _BPL(self) except -1:
        if self._GetFlag(128) == 0:
            self._cycles += 1
            self._addr_abs = self._pc + self._addr_rel & 65535 & 65535
            if self._addr_abs & 65280 != self._pc & 65280:
                self._cycles += 1
            self._pc = self._addr_abs & 65535
        return 0

    cdef int _CLC(self) except -1:
        self._SetFlag(1, False)
        return 0

    cdef int _JSR(self) except -1:
        self._pc = self._pc - 1 & 65535
        self._write(256 + self._stkp, self._pc >> 8 & 255)
        self._stkp = self._stkp - 1 & 255
        self._write(256 + self._stkp, self._pc & 255)
        self._stkp = self._stkp - 1 & 255
        self._pc = self._addr_abs & 65535
        return 0

    cdef int _AND(self) except -1:
        self._fetch()
        self._a = self._a & self._fetched & 255
        self._SetFlag(2, self._a == 0)
        self._SetFlag(128, self._a & 128 > 0)
        return 1

    cdef int _RLA(self) except -1:
        cdef int original, value
        original = self._fetch()
        value = (original << 1 | self._GetFlag(1)) & 255
        self._SetFlag(1, bool(original & 128))
        self._write(self._addr_abs, value)
        self._a = self._a & value & 255
        self._set_zn(self._a)
        return 0

    cdef int _BIT(self) except -1:
        self._fetch()
        self._temp = self._a & self._fetched
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(128, self._fetched & 1 << 7 > 0)
        self._SetFlag(64, self._fetched & 1 << 6 > 0)
        return 0

    cdef int _ROL(self) except -1:
        self._fetch()
        self._temp = self._fetched << 1 & 65535 | self._GetFlag(1)
        self._SetFlag(1, self._temp & 65280 > 0)
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(128, self._temp & 128 > 0)
        if self._modes[self._opcode] == 0:
            self._a = self._temp & 255 & 255
        else:
            self._write(self._addr_abs, self._temp & 255)
        return 0

    cdef int _PLP(self) except -1:
        self._stkp = self._stkp + 1 & 255
        self._status = self._read(256 + self._stkp) & 255
        self._SetFlag(16, False)
        self._SetFlag(32, True)
        return 0

    cdef int _BMI(self) except -1:
        if self._GetFlag(128) == 1:
            self._cycles += 1
            self._addr_abs = self._pc + self._addr_rel & 65535
            if self._addr_abs & 65280 != self._pc & 65280:
                self._cycles += 1
            self._pc = self._addr_abs & 65535
        return 0

    cdef int _SEC(self) except -1:
        self._SetFlag(1, True)
        return 0

    cdef int _RTI(self) except -1:
        self._stkp = self._stkp + 1 & 255
        self._status = self._read(256 + self._stkp) & 255
        self._status = self._status & ~16 & 255
        self._status = (self._status | 32) & 255
        self._stkp = self._stkp + 1 & 255
        self._pc = self._read(256 + self._stkp) & 65535
        self._stkp = self._stkp + 1 & 255
        self._pc = (self._pc | self._read(256 + self._stkp) << 8 & 65535) & 65535
        return 0

    cdef int _EOR(self) except -1:
        self._fetch()
        self._a = (self._a ^ self._fetched) & 255
        self._SetFlag(2, self._a == 0)
        self._SetFlag(128, self._a & 128 > 0)
        return 0

    cdef int _SRE(self) except -1:
        cdef int value
        value = self._fetch()
        self._SetFlag(1, bool(value & 1))
        value >>= 1
        self._write(self._addr_abs, value)
        self._a = (self._a ^ value) & 255
        self._set_zn(self._a)
        return 0

    cdef int _LSR(self) except -1:
        self._fetch()
        self._SetFlag(1, self._fetched & 1 > 0)
        self._temp = self._fetched >> 1
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(128, self._temp & 128 > 0)
        if self._modes[self._opcode] == 0:
            self._a = self._temp & 255 & 255
        else:
            self._write(self._addr_abs, self._temp & 255)
        return 0

    cdef int _PHA(self) except -1:
        self._write(256 + self._stkp, self._a)
        self._stkp = self._stkp - 1 & 255
        return 0

    cdef int _JMP(self) except -1:
        self._pc = self._addr_abs & 65535
        return 0

    cdef int _BVC(self) except -1:
        if self._GetFlag(64) == 0:
            self._cycles += 1
            self._addr_abs = self._pc + self._addr_rel & 65535
            if self._addr_abs & 65280 != self._pc & 65280:
                self._cycles += 1
            self._pc = self._addr_abs & 65535
        return 0

    cdef int _CLI(self) except -1:
        self._SetFlag(4, False)
        return 0

    cdef int _RTS(self) except -1:
        self._stkp = self._stkp + 1 & 255
        self._pc = self._read(256 + self._stkp) & 65535
        self._stkp = self._stkp + 1 & 255
        self._pc = (self._pc | self._read(256 + self._stkp) << 8 & 65535) & 65535
        self._pc = self._pc + 1 & 65535
        return 0

    cdef int _ADC(self) except -1:
        self._add_with_carry(self._fetch())
        return 1

    cdef int _RRA(self) except -1:
        cdef int original, value
        original = self._fetch()
        value = original >> 1 | self._GetFlag(1) << 7
        self._SetFlag(1, bool(original & 1))
        self._write(self._addr_abs, value)
        self._add_with_carry(value)
        return 0

    cdef int _ROR(self) except -1:
        self._fetch()
        self._temp = self._GetFlag(1) << 7 & 65535 | self._fetched >> 1
        self._SetFlag(1, self._fetched & 1 > 0)
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(128, self._temp & 128 > 0)
        if self._modes[self._opcode] == 0:
            self._a = self._temp & 255 & 255
        else:
            self._write(self._addr_abs, self._temp & 255)
        return 0

    cdef int _PLA(self) except -1:
        self._stkp = self._stkp + 1 & 255
        self._a = self._read(256 + self._stkp) & 255
        self._SetFlag(2, self._a == 0)
        self._SetFlag(128, self._a & 128 > 0)
        return 0

    cdef int _BVS(self) except -1:
        if self._GetFlag(64) == 1:
            self._cycles += 1
            self._addr_abs = self._pc + self._addr_rel & 65535
            if self._addr_abs & 65280 != self._pc & 65280:
                self._cycles += 1
            self._pc = self._addr_abs & 65535
        return 0

    cdef int _SEI(self) except -1:
        self._SetFlag(4, True)
        return 0

    cdef int _STA(self) except -1:
        self._write(self._addr_abs, self._a)
        return 0

    cdef int _SAX(self) except -1:
        self._write(self._addr_abs, self._a & self._x)
        return 0

    cdef int _STY(self) except -1:
        self._write(self._addr_abs, self._y)
        return 0

    cdef int _STX(self) except -1:
        self._write(self._addr_abs, self._x)
        return 0

    cdef int _DEY(self) except -1:
        self._y = self._y - 1 & 255
        self._SetFlag(2, self._y == 0)
        self._SetFlag(128, self._y & 128 > 0)
        return 0

    cdef int _TXA(self) except -1:
        self._a = self._x & 255
        self._SetFlag(2, self._a == 0)
        self._SetFlag(128, self._a & 128 > 0)
        return 0

    cdef int _BCC(self) except -1:
        if self._GetFlag(1) == 0:
            self._cycles += 1
            self._addr_abs = self._pc + self._addr_rel & 65535
            if self._addr_abs & 65280 != self._pc & 65280:
                self._cycles += 1
            self._pc = self._addr_abs & 65535
        return 0

    cdef int _TYA(self) except -1:
        self._a = self._y & 255
        self._SetFlag(2, self._a == 0)
        self._SetFlag(128, self._a & 128 > 0)
        return 0

    cdef int _TXS(self) except -1:
        self._stkp = self._x & 255
        return 0

    cdef int _LDY(self) except -1:
        self._fetch()
        self._y = self._fetched & 255
        self._SetFlag(2, self._y == 0)
        self._SetFlag(128, self._y & 128 > 0)
        return 1

    cdef int _LDA(self) except -1:
        self._fetch()
        self._a = self._fetched & 255
        self._SetFlag(2, self._a == 0)
        self._SetFlag(128, self._a & 128 > 0)
        return 1

    cdef int _LDX(self) except -1:
        self._fetch()
        self._x = self._fetched & 255
        self._SetFlag(2, self._x == 0)
        self._SetFlag(128, self._x & 128 > 0)
        return 1

    cdef int _LAX(self) except -1:
        # LAX must fetch once: mapped I/O reads may have side effects.
        self._a = self._fetch()
        self._x = self._a
        self._set_zn(self._a)
        return 1

    cdef int _TAY(self) except -1:
        self._y = self._a & 255
        self._SetFlag(2, self._y == 0)
        self._SetFlag(128, self._y & 128 > 0)
        return 0

    cdef int _TAX(self) except -1:
        self._x = self._a & 255
        self._SetFlag(2, self._x == 0)
        self._SetFlag(128, self._x & 128 > 0)
        return 0

    cdef int _BCS(self) except -1:
        if self._GetFlag(1) == 1:
            self._cycles += 1
            self._addr_abs = self._pc + self._addr_rel & 65535
            if self._addr_abs & 65280 != self._pc & 65280:
                self._cycles += 1
            self._pc = self._addr_abs & 65535
        return 0

    cdef int _CLV(self) except -1:
        self._SetFlag(64, False)
        return 0

    cdef int _TSX(self) except -1:
        self._x = self._stkp & 255
        self._SetFlag(2, self._x == 0)
        self._SetFlag(128, self._x & 128 > 0)
        return 0

    cdef int _CPY(self) except -1:
        self._fetch()
        self._temp = self._y - self._fetched
        self._SetFlag(1, self._y >= self._fetched)
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(128, self._temp & 128 > 0)
        return 0

    cdef int _CMP(self) except -1:
        self._fetch()
        self._temp = self._a - self._fetched
        self._SetFlag(1, self._a >= self._fetched)
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(128, self._temp & 128 > 0)
        return 1

    cdef int _DCP(self) except -1:
        cdef int value
        value = self._fetch() - 1 & 255
        self._write(self._addr_abs, value)
        self._SetFlag(1, self._a >= value)
        self._set_zn(self._a - value)
        return 0

    cdef int _DEC(self) except -1:
        self._fetch()
        self._temp = self._fetched - 1
        self._write(self._addr_abs, self._temp & 255)
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(128, self._temp & 128 > 0)
        return 0

    cdef int _INY(self) except -1:
        self._y = self._y + 1 & 255
        self._SetFlag(2, self._y == 0)
        self._SetFlag(128, self._y & 128 > 0)
        return 0

    cdef int _DEX(self) except -1:
        self._x = self._x - 1 & 255
        self._SetFlag(2, self._x == 0)
        self._SetFlag(128, self._x & 128 > 0)
        return 0

    cdef int _BNE(self) except -1:
        if self._GetFlag(2) == 0:
            self._cycles += 1
            self._addr_abs = self._pc + self._addr_rel & 65535
            if self._addr_abs & 65280 != self._pc & 65280:
                self._cycles += 1
            self._pc = self._addr_abs & 65535
        return 0

    cdef int _CLD(self) except -1:
        self._SetFlag(8, False)
        return 0

    cdef int _CPX(self) except -1:
        self._fetch()
        self._temp = self._x - self._fetched
        self._SetFlag(1, self._x >= self._fetched)
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(128, self._temp & 128 > 0)
        return 0

    cdef int _SBC(self) except -1:
        self._add_with_carry(self._fetch() ^ 255)
        return 1

    cdef int _ISC(self) except -1:
        cdef int value
        value = self._fetch() + 1 & 255
        self._write(self._addr_abs, value)
        self._add_with_carry(value ^ 255)
        return 0

    cdef int _INC(self) except -1:
        self._fetch()
        self._temp = self._fetched + 1
        self._write(self._addr_abs, self._temp & 255)
        self._SetFlag(2, self._temp & 255 == 0)
        self._SetFlag(128, self._temp & 128 > 0)
        return 0

    cdef int _INX(self) except -1:
        self._x = self._x + 1 & 255
        self._SetFlag(2, self._x == 0)
        self._SetFlag(128, self._x & 128 > 0)
        return 0

    cdef int _BEQ(self) except -1:
        if self._GetFlag(2) == 1:
            self._cycles += 1
            self._addr_abs = self._pc + self._addr_rel & 65535
            if self._addr_abs & 65280 != self._pc & 65280:
                self._cycles += 1
            self._pc = self._addr_abs & 65535
        return 0

    cdef int _SED(self) except -1:
        self._SetFlag(8, True)
        return 0
