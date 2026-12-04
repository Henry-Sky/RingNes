"""NROM memory mapping and one-clock ordering equivalent to bus.py."""

cdef class NativeController:
    cdef uint8_t _buttons, _shift
    cdef bint _strobe

    property buttons:
        def __get__(self):
            return self._buttons
        def __set__(self, value):
            self._buttons = value & 255

    cpdef void set_buttons(self, buttons):
        self._buttons = int(buttons) & 255
        if self._strobe:
            self._shift = self._buttons

    cdef void _write_strobe(self, int value) noexcept:
        cdef bint strobe = bool(value & 1)
        if strobe or self._strobe:
            self._shift = self._buttons
        self._strobe = strobe

    def write_strobe(self, value):
        self._write_strobe(value & 1)

    cdef int _read(self, bint readonly) noexcept:
        cdef int bit
        if self._strobe:
            return self._buttons & 1
        bit = self._shift & 1
        if not readonly:
            self._shift = (self._shift >> 1) | 128
        return bit

    cpdef int read(self, bint readonly=False):
        return self._read(readonly)

    cpdef void reset(self):
        self._strobe = False
        self._shift = 0

    def snapshot(self):
        return {'buttons': self._buttons, 'shift': self._shift,
                'strobe': bool(self._strobe)}


cdef class NativeBus:
    cdef public NativeCpu cpu
    cdef public NativePpu ppu
    cdef readonly object apu
    cdef NativeApu _apu
    cdef public object cpuRam
    cdef public list controllers
    cdef uint8_t[::1] _ram
    cdef const uint8_t[::1] _prg
    cdef object _prg_owner, _cart
    cdef NativeController _pad0, _pad1
    cdef int _prg_mask
    cdef uint64_t _clock_counter
    cdef bint _nmi_pending, _debug
    cdef public bint irq_line
    cdef uint8_t _dma_page, _dma_addr, _dma_data, _data_latch
    cdef public bint dma_dummy, dma_transfer

    def __init__(self, cart, debug=False, apu_backend='cython'):
        if cart.nMapperID != 0 or type(cart.GetMapper()) is not Mapper_000:
            raise NotImplementedError('Cython core currently supports Mapper 000 only')
        if cart.nPRGBanks not in (1, 2) or len(cart.vPRGMemory) != cart.nPRGBanks * 16384:
            raise ValueError('Invalid NROM PRG storage')
        self._cart = cart
        self._debug = bool(debug)
        self._prg_owner = bytes(cart.vPRGMemory)
        self._prg = self._prg_owner
        self._prg_mask = 32767 if cart.nPRGBanks == 2 else 16383
        self.cpuRam = bytearray(2048)
        self._ram = self.cpuRam
        self._pad0 = NativeController()
        self._pad1 = None
        self.controllers = [self._pad0, None]
        self.ppu = NativePpu()
        self.ppu.connectCart(cart)
        if apu_backend == 'cython':
            self._apu = NativeApu()
            self.apu = self._apu
        elif apu_backend == 'python':
            from apu import Apu2A03
            self.apu = Apu2A03()  # Previous bridge, for paired benchmarks.
        else:
            raise ValueError('Unknown APU backend: ' + str(apu_backend))
        self.cpu = NativeCpu(self)
        self.dma_dummy = True

    property backend:
        def __get__(self):
            return 'cython'

    property dma_page:
        def __get__(self):
            return self._dma_page
        def __set__(self, value):
            self._dma_page = value & 255

    property dma_addr:
        def __get__(self):
            return self._dma_addr
        def __set__(self, value):
            self._dma_addr = value & 255

    property dma_data:
        def __get__(self):
            return self._dma_data
        def __set__(self, value):
            self._dma_data = value & 255

    property cpu_data_latch:
        def __get__(self):
            return self._data_latch
        def __set__(self, value):
            self._data_latch = value & 255

    cdef void _sync_controllers(self) except *:
        if len(self.controllers) != 2:
            raise ValueError('Exactly two controller ports are required')
        for pad in self.controllers:
            if pad is not None and not isinstance(pad, NativeController):
                raise TypeError('Native core requires NativeController or None')
        self._pad0 = self.controllers[0]
        self._pad1 = self.controllers[1]

    cdef int _read(self, int addr, bint readonly) except -1:
        cdef int data = 0
        cdef NativeController pad
        addr &= 65535
        if addr == 16405:
            if self._apu is not None:
                return self._apu._read_status(self._data_latch, readonly)
            return self.apu.read_status(self._data_latch, bool(readonly))
        if addr >= 32768:
            data = self._prg[addr & self._prg_mask]
        elif addr <= 8191:
            data = self._ram[addr & 2047]
        elif addr <= 16383:
            data = self.ppu._cpu_read(addr & 7, readonly)
        elif addr <= 16404:
            data = self._data_latch
        elif addr == 16406 or addr == 16407:
            pad = self._pad0 if addr == 16406 else self._pad1
            data = (self._data_latch & 224) | (pad._read(readonly) if pad is not None else 0)
        if not readonly:
            self._data_latch = data & 255
        return data & 255

    def cpuRead(self, addr, readonly=False):
        self._sync_controllers()
        return self._read(addr & 65535, bool(readonly))

    cdef void _write(self, int addr, int data) except *:
        addr &= 65535
        data &= 255
        self._data_latch = data
        if 16384 <= addr <= 16403 or addr == 16405 or addr == 16407:
            if self._apu is not None:
                self._apu._cpu_write(addr, data)
            else:
                self.apu.cpu_write(addr, data)
            return
        if addr >= 32768:
            return  # NROM PRG is read-only, including CPU RMW instructions.
        if addr <= 8191:
            self._ram[addr & 2047] = data
        elif addr <= 16383:
            self.ppu._cpu_write(addr & 7, data)
        elif addr == 16404:
            self._dma_page = data
            self._dma_addr = 0
            self.dma_dummy = True
            self.dma_transfer = True
        elif addr == 16406:
            if self._pad0 is not None:
                self._pad0._write_strobe(data)
            if self._pad1 is not None:
                self._pad1._write_strobe(data)

    def cpuWrite(self, addr, data):
        self._sync_controllers()
        self._write(addr & 65535, data & 255)

    cpdef void reset(self):
        self._sync_controllers()
        self._data_latch = 0
        if self._pad0 is not None:
            self._pad0.reset()
        if self._pad1 is not None:
            self._pad1.reset()
        self._cart.reset()
        self.cpu._reset()
        self.ppu.reset()
        self.apu.reset()
        self._clock_counter = 0
        self._nmi_pending = False
        self.irq_line = False
        self._dma_page = self._dma_addr = self._dma_data = 0
        self.dma_dummy = True
        self.dma_transfer = False

    cdef void _clock_dot(self) except *:
        # Preserve PPU -> NMI latch -> CPU/DMA -> counter ordering exactly.
        self.ppu._clock_dot()
        if self.ppu.nmi:
            self.ppu.nmi = False
            self._nmi_pending = True
        if self._clock_counter % 3 == 0:
            if self._apu is not None:
                self._apu._clock_cpu()
            else:
                self.apu.clock()
            if self.dma_transfer:
                if self.dma_dummy:
                    if self._clock_counter & 1:
                        self.dma_dummy = False
                elif self._clock_counter & 1 == 0:
                    self._dma_data = self._read((self._dma_page << 8) | self._dma_addr, False)
                else:
                    self.ppu._write_oam_byte(self.ppu._oam_addr, self._dma_data)
                    self.ppu._oam_addr = (self.ppu._oam_addr + 1) & 255
                    self._dma_addr = (self._dma_addr + 1) & 255
                    if self._dma_addr == 0:
                        self.dma_transfer = False
                        self.dma_dummy = True
            else:
                if self.cpu._cycles == 0:
                    if self._nmi_pending:
                        self.cpu._nmi()
                        self._nmi_pending = False
                    elif (self.irq_line or (self._apu._irq() if self._apu is not None
                                           else self.apu.irq)):
                        self.cpu._irq()
                self.cpu._clock_cpu()
        self._clock_counter += 1

    cpdef void clock(self):
        self._sync_controllers()
        self._clock_dot()

    cpdef int advance(self, int max_dots=1024):
        cdef int count = 0
        if max_dots < 0 or max_dots > 100000:
            raise ValueError('Clock budget must be between 0 and 100000')
        self._sync_controllers()
        while count < max_dots and not self.ppu.frame_complete:
            self._clock_dot()
            count += 1
        return count

    def snapshot(self):
        return {'clock_counter': self._clock_counter,
                'nmi_pending': bool(self._nmi_pending), 'irq_line': bool(self.irq_line),
                'dma_page': self._dma_page, 'dma_addr': self._dma_addr,
                'dma_data': self._dma_data, 'dma_dummy': bool(self.dma_dummy),
                'dma_transfer': bool(self.dma_transfer), 'cpu_data_latch': self._data_latch,
                'cpu_ram': bytes(self.cpuRam), 'prg': bytes(self._prg),
                'apu': self.apu.snapshot(),
                'controllers': [pad.snapshot() if pad is not None else None
                                for pad in self.controllers]}
