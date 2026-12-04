# cython: language_level=3
"""Typed PPU backend for NROM; Python ppu.py remains the reference model."""

from libc.stdint cimport uint8_t, uint16_t
from libc.string cimport memset
from cpython.bytes cimport PyBytes_FromStringAndSize

from Mapper.mapper_000 import Mapper_000
from mirroring import Mirroring
from palette import create_nes_palette
from framebuffer import FrameBuffer, Pixel

cdef struct Sprite:
    uint8_t y
    uint8_t id
    uint8_t attribute
    uint8_t x

cdef inline uint8_t _reverse_byte(uint8_t value) noexcept:
    value = ((value & 0xF0) >> 4) | ((value & 0x0F) << 4)
    value = ((value & 0xCC) >> 2) | ((value & 0x33) << 2)
    return ((value & 0xAA) >> 1) | ((value & 0x55) << 1)

cdef class NativePpu:
    cdef uint16_t _vram_addr
    cdef uint16_t _tram_addr
    cdef uint8_t _fine_x
    cdef uint8_t _address_latch
    cdef uint8_t _oam_addr
    cdef uint8_t _ppu_data_buffer
    cdef uint8_t _io_latch
    cdef uint8_t _control
    cdef uint8_t _mask
    cdef uint8_t _status
    cdef uint8_t _bg_next_tile_id
    cdef uint8_t _bg_next_tile_attrib
    cdef uint8_t _bg_next_tile_lsb
    cdef uint8_t _bg_next_tile_msb
    cdef uint16_t _bg_shifter_pattern_lo
    cdef uint16_t _bg_shifter_pattern_hi
    cdef uint16_t _bg_shifter_attrib_lo
    cdef uint16_t _bg_shifter_attrib_hi
    cdef int _scanline, _cycle, _sprite_count, _mirror
    cdef bint _nmi_output, _connected, _chr_ram
    cdef public bint nmi, frame_complete, odd_frame
    cdef public bint bSpriteZEroHitPossible, bSpriteZeroBeingRendered
    cdef Sprite _oam[64]
    cdef Sprite _sprites[8]
    cdef uint8_t _sprite_lo[8]
    cdef uint8_t _sprite_hi[8]
    cdef uint8_t _name[2048]
    cdef uint8_t _pattern[8192]
    cdef uint8_t _palette[32]
    cdef uint8_t _colors[64][3]
    cdef uint8_t _rgb[184320]
    cdef const uint8_t[::1] _chr_view
    cdef uint8_t[::1] _chr_writable
    cdef object _cart, _chr_owner, _debug_names, _debug_patterns
    cdef public object palScreen

    def __cinit__(self):
        cdef int index
        self.palScreen = create_nes_palette()
        for index in range(64):
            self._colors[index][0] = self.palScreen[index].red
            self._colors[index][1] = self.palScreen[index].green
            self._colors[index][2] = self.palScreen[index].blue
        memset(self._rgb, 255, sizeof(self._rgb))
        self._debug_names = [None, None]
        self._debug_patterns = [None, None]
        self.reset()

    def connectCart(self, cart):
        if cart.nMapperID != 0 or type(cart.GetMapper()) is not Mapper_000:
            raise NotImplementedError('Cython PPU currently supports Mapper 000 only')
        if len(cart.vCHRMemory) < 8192:
            raise ValueError('NROM requires at least 8 KiB CHR storage')
        mirror = cart.Mirror()
        if mirror not in (Mirroring.HORIZONTAL, Mirroring.VERTICAL):
            raise NotImplementedError('Unsupported NROM mirror mode')
        ram = cart.nCHRBanks == 0
        owner = cart.vCHRMemory if ram else bytes(cart.vCHRMemory)
        if ram and not isinstance(owner, bytearray):
            raise TypeError('CHR RAM must be a shared bytearray')
        self._chr_view = owner
        if ram:
            self._chr_writable = owner
        self._chr_owner = owner
        self._cart = cart
        self._chr_ram = ram
        self._mirror = 1 if mirror == Mirroring.VERTICAL else 0
        self._connected = True

    cdef int _name_index(self, int addr) noexcept:
        cdef int table = (addr & 0x0FFF) >> 10
        if self._mirror == 1:
            table &= 1
        else:
            table >>= 1
        return table * 1024 + (addr & 0x03FF)

    cdef int _ppu_read(self, int addr) except -1:
        addr &= 0x3FFF
        if addr < 0x2000:
            if self._connected:
                return self._chr_view[addr]
            return self._pattern[addr]
        if addr < 0x3F00:
            return self._name[self._name_index(addr)]
        addr &= 0x1F
        if addr & 0x13 == 0x10:
            addr &= 0x0F
        return self._palette[addr] & (0x30 if self._mask & 1 else 0x3F)

    cdef void _ppu_write(self, int addr, int data) except *:
        addr &= 0x3FFF
        data &= 0xFF
        if addr < 0x2000:
            if self._connected:
                if self._chr_ram:
                    self._chr_writable[addr] = data
            else:
                self._pattern[addr] = data
        elif addr < 0x3F00:
            self._name[self._name_index(addr)] = data
        else:
            addr &= 0x1F
            if addr & 0x13 == 0x10:
                addr &= 0x0F
            self._palette[addr] = data & 0x3F

    def ppuRead(self, addr, readonly=False):
        return self._ppu_read(addr & 0x3FFF)

    def ppuWrite(self, addr, data):
        self._ppu_write(addr & 0x3FFF, data & 0xFF)

    cdef int _read_oam_byte(self, int addr) noexcept:
        return (<uint8_t*>self._oam)[addr & 255]

    cdef void _write_oam_byte(self, int addr, int data) noexcept:
        (<uint8_t*>self._oam)[addr & 255] = data & 255

    def read_oam_byte(self, addr):
        return self._read_oam_byte(addr & 255)

    def write_oam_byte(self, addr, data):
        self._write_oam_byte(addr & 255, data & 255)

    def cpuWrite(self, addr, data):
        self._cpu_write(addr & 7, data & 255)

    def cpuRead(self, addr, readonly=False):
        return self._cpu_read(addr & 7, bool(readonly))

    cdef inline int _color_index(self, int palette, int pixel) noexcept:
        cdef int address = ((palette << 2) + pixel) & 31
        if address & 0x13 == 0x10:
            address &= 15
        return self._palette[address] & (0x30 if self._mask & 1 else 0x3F)

    cdef inline void _draw_pixel(self, int x, int y, int palette, int pixel) noexcept:
        cdef int color = self._color_index(palette, pixel)
        cdef int offset = (y * 256 + x) * 3
        self._rgb[offset] = self._colors[color][0]
        self._rgb[offset + 1] = self._colors[color][1]
        self._rgb[offset + 2] = self._colors[color][2]

    def GetColourFromPaletteRam(self, palette, pixel):
        return self.palScreen[self._color_index(palette & 7, pixel & 3)]

    def rgb_bytes(self):
        return PyBytes_FromStringAndSize(<char*>self._rgb, sizeof(self._rgb))

    def GetScreen(self):
        # Debug adapter only. Live display uses rgb_bytes(), without Pixels.
        frame = FrameBuffer(256, 240)
        rgb = self.rgb_bytes()
        frame.ColData = [Pixel(rgb[i], rgb[i + 1], rgb[i + 2])
                         for i in range(0, len(rgb), 3)]
        return frame

    def GetNameTable(self, index):
        if index not in (0, 1):
            raise IndexError('Name table index must be 0 or 1')
        if self._debug_names[index] is None:
            self._debug_names[index] = FrameBuffer(256, 240)
        return self._debug_names[index]

    def set_phase(self, scanline, cycle):
        # Deterministic test/debug entry; never used by the live clock loop.
        if not -1 <= scanline <= 260 or not 0 <= cycle <= 340:
            raise ValueError('Invalid PPU phase')
        self._scanline, self._cycle = scanline, cycle

    def snapshot(self):
        return {
            'scanline': self._scanline, 'cycle': self._cycle,
            'control': self._control, 'mask': self._mask, 'status': self._status,
            'nmi_output': bool(self._nmi_output), 'nmi': bool(self.nmi),
            'frame_complete': bool(self.frame_complete), 'odd_frame': bool(self.odd_frame),
            'sprite_count': self._sprite_count,
            'sprite_zero_possible': bool(self.bSpriteZEroHitPossible),
            'sprite_zero_rendered': bool(self.bSpriteZeroBeingRendered),
            'name_ram': PyBytes_FromStringAndSize(<char*>self._name, sizeof(self._name)),
            'pattern_ram': (bytes(self._chr_view) if self._connected else
                            PyBytes_FromStringAndSize(<char*>self._pattern, sizeof(self._pattern))),
            'palette_ram': PyBytes_FromStringAndSize(<char*>self._palette, sizeof(self._palette)),
            'oam': PyBytes_FromStringAndSize(<char*>self._oam, sizeof(self._oam)),
            'sprites': PyBytes_FromStringAndSize(<char*>self._sprites, sizeof(self._sprites)),
            'sprite_lo': PyBytes_FromStringAndSize(<char*>self._sprite_lo, sizeof(self._sprite_lo)),
            'sprite_hi': PyBytes_FromStringAndSize(<char*>self._sprite_hi, sizeof(self._sprite_hi)),
            'vram_addr': self._vram_addr,
            'tram_addr': self._tram_addr,
            'fine_x': self._fine_x,
            'address_latch': self._address_latch,
            'oam_addr': self._oam_addr,
            'ppu_data_buffer': self._ppu_data_buffer,
            'io_latch': self._io_latch,
            'bg_next_tile_id': self._bg_next_tile_id,
            'bg_next_tile_attrib': self._bg_next_tile_attrib,
            'bg_next_tile_lsb': self._bg_next_tile_lsb,
            'bg_next_tile_msb': self._bg_next_tile_msb,
            'bg_shifter_pattern_lo': self._bg_shifter_pattern_lo,
            'bg_shifter_pattern_hi': self._bg_shifter_pattern_hi,
            'bg_shifter_attrib_lo': self._bg_shifter_attrib_lo,
            'bg_shifter_attrib_hi': self._bg_shifter_attrib_hi,
        }

    property vram_addr:
        def __get__(self):
            return self._vram_addr
        def __set__(self, value):
            self._vram_addr = value & 32767

    property tram_addr:
        def __get__(self):
            return self._tram_addr
        def __set__(self, value):
            self._tram_addr = value & 32767

    property fine_x:
        def __get__(self):
            return self._fine_x
        def __set__(self, value):
            self._fine_x = value & 7

    property address_latch:
        def __get__(self):
            return self._address_latch
        def __set__(self, value):
            self._address_latch = value & 1

    property oam_addr:
        def __get__(self):
            return self._oam_addr
        def __set__(self, value):
            self._oam_addr = value & 255

    property ppu_data_buffer:
        def __get__(self):
            return self._ppu_data_buffer
        def __set__(self, value):
            self._ppu_data_buffer = value & 255

    property io_latch:
        def __get__(self):
            return self._io_latch
        def __set__(self, value):
            self._io_latch = value & 255

    property control:
        def __get__(self):
            return self._control
        def __set__(self, value):
            self._control = value & 255

    property mask:
        def __get__(self):
            return self._mask
        def __set__(self, value):
            self._mask = value & 255

    property status:
        def __get__(self):
            return self._status
        def __set__(self, value):
            self._status = value & 255

    property bg_next_tile_id:
        def __get__(self):
            return self._bg_next_tile_id
        def __set__(self, value):
            self._bg_next_tile_id = value & 255

    property bg_next_tile_attrib:
        def __get__(self):
            return self._bg_next_tile_attrib
        def __set__(self, value):
            self._bg_next_tile_attrib = value & 255

    property bg_next_tile_lsb:
        def __get__(self):
            return self._bg_next_tile_lsb
        def __set__(self, value):
            self._bg_next_tile_lsb = value & 255

    property bg_next_tile_msb:
        def __get__(self):
            return self._bg_next_tile_msb
        def __set__(self, value):
            self._bg_next_tile_msb = value & 255

    property bg_shifter_pattern_lo:
        def __get__(self):
            return self._bg_shifter_pattern_lo
        def __set__(self, value):
            self._bg_shifter_pattern_lo = value & 65535

    property bg_shifter_pattern_hi:
        def __get__(self):
            return self._bg_shifter_pattern_hi
        def __set__(self, value):
            self._bg_shifter_pattern_hi = value & 65535

    property bg_shifter_attrib_lo:
        def __get__(self):
            return self._bg_shifter_attrib_lo
        def __set__(self, value):
            self._bg_shifter_attrib_lo = value & 65535

    property bg_shifter_attrib_hi:
        def __get__(self):
            return self._bg_shifter_attrib_hi
        def __set__(self, value):
            self._bg_shifter_attrib_hi = value & 65535

    cpdef void reset(self):
        # Reset timing/registers, preserving OAM, VRAM, CHR and displayed RGB.
        self.frame_complete = False
        self.nmi = False
        self._nmi_output = False
        self._control = 0
        self._mask = 0
        self._io_latch = 0
        self.odd_frame = False
        self._sprite_count = 0
        memset(self._sprite_lo, 0, sizeof(self._sprite_lo))
        memset(self._sprite_hi, 0, sizeof(self._sprite_hi))
        self.bSpriteZEroHitPossible = False
        self.bSpriteZeroBeingRendered = False
        self._fine_x = 0
        self._address_latch = 0
        self._ppu_data_buffer = 0
        self._scanline = 0
        self._cycle = 0
        self._bg_next_tile_id = 0
        self._bg_next_tile_attrib = 0
        self._bg_next_tile_lsb = 0
        self._bg_next_tile_msb = 0
        self._bg_shifter_pattern_lo = 0
        self._bg_shifter_pattern_hi = 0
        self._bg_shifter_attrib_lo = 0
        self._bg_shifter_attrib_hi = 0
        self._status = 0
        self._vram_addr = 0
        self._tram_addr = 0

    cdef void _cpu_write(self, int addr, int data) except *:
        # Every write charges the I/O latch, including read-only ports.
        addr &= 7
        data &= 255
        self._io_latch = data & 255
        if addr == 0:
            self._control = data & 255
            self._update_nmi_output()
            self._tram_addr = (self._tram_addr & ~3072 | (data & 3) << 10) & 32767
        elif addr == 1:
            self._mask = data & 255
        elif addr == 2:
            pass
        elif addr == 3:
            self._oam_addr = data & 255
        elif addr == 4:
            self._write_oam_byte(self._oam_addr, data)
            self._oam_addr = self._oam_addr + 1 & 255
        elif addr == 5:
            if self._address_latch == 0:
                self._fine_x = data & 7
                self._tram_addr = (self._tram_addr & ~31 | data >> 3) & 32767
                self._address_latch = 1
            else:
                self._tram_addr = (self._tram_addr & ~28672 | (data & 7) << 12) & 32767
                self._tram_addr = (self._tram_addr & ~992 | data >> 3 << 5) & 32767
                self._address_latch = 0
        elif addr == 6:
            if self._address_latch == 0:
                self._tram_addr = ((data & 63) << 8 | self._tram_addr & 255) & 32767
                self._address_latch = 1
            else:
                self._tram_addr = (self._tram_addr & 65280 | data) & 32767
                self._vram_addr = self._tram_addr & 32767
                self._address_latch = 0
        elif addr == 7:
            self._ppu_write(self._vram_addr, data)
            self._vram_addr = self._vram_addr + (32 if self._control & 4 else 1) & 32767
        else:
            pass

    cdef int _cpu_read(self, int addr, bint readonly) except -1:
        cdef int data, address
        addr &= 7
        if readonly and addr in (0, 1):
            return self._control if addr == 0 else self._mask
        data = self._io_latch
        if addr == 2:
            data = self._status & 224 | self._io_latch & 31
            if not readonly:
                self._status = self._status & ~128 & 255
                self._address_latch = 0
                self._update_nmi_output()
        elif addr == 4:
            data = self._read_oam_byte(self._oam_addr)
            if self._oam_addr & 3 == 2:
                data &= 227
        elif addr == 7:
            # Palette reads bypass delay but refill from underlying nametable.
            address = self._vram_addr & 16383
            data = self._ppu_data_buffer
            if address >= 16128:
                data = self._ppu_read(address) | self._io_latch & 192
            if not readonly:
                self._ppu_data_buffer = self._ppu_read(address - 4096 if address >= 16128 else address) & 255
                self._vram_addr = self._vram_addr + (32 if self._control & 4 else 1) & 32767
        if not readonly:
            self._io_latch = data & 255
        return data

    cdef void _update_nmi_output(self) noexcept:
        # nmi is an edge latch; the Python Bus consumes it at the same dot.
        cdef bint output
        output = bool(self._status & self._control & 128)
        if output and (not self._nmi_output):
            self.nmi = True
        self._nmi_output = output

    cdef void _increment_scroll_x(self, int mask) noexcept:
        cdef int vram
        if mask & 24:
            vram = self._vram_addr
            if vram & 31 == 31:
                vram = vram & ~31 ^ 1024
            else:
                vram += 1
            self._vram_addr = vram & 32767

    cdef void _increment_scroll_y(self, int mask) noexcept:
        cdef int vram, coarse_y
        if mask & 24:
            vram = self._vram_addr
            if vram & 28672 != 28672:
                vram += 4096
            else:
                vram &= ~28672
                coarse_y = vram >> 5 & 31
                if coarse_y == 29:
                    vram = vram & ~992 ^ 2048
                elif coarse_y == 31:
                    vram &= ~992
                else:
                    vram += 32
            self._vram_addr = vram & 32767

    cdef void _transfer_address_x(self, int mask) noexcept:
        if mask & 24:
            self._vram_addr = (self._vram_addr & ~1055 | self._tram_addr & 1055) & 32767

    cdef void _transfer_address_y(self, int mask) noexcept:
        if mask & 24:
            self._vram_addr = (self._vram_addr & ~31712 | self._tram_addr & 31712) & 32767

    cdef void _load_background_shifters(self) noexcept:
        cdef int attribute
        self._bg_shifter_pattern_lo = (self._bg_shifter_pattern_lo & 65280 | self._bg_next_tile_lsb) & 65535
        self._bg_shifter_pattern_hi = (self._bg_shifter_pattern_hi & 65280 | self._bg_next_tile_msb) & 65535
        attribute = self._bg_next_tile_attrib
        self._bg_shifter_attrib_lo = (self._bg_shifter_attrib_lo & 65280 | (255 if attribute & 1 else 0)) & 65535
        self._bg_shifter_attrib_hi = (self._bg_shifter_attrib_hi & 65280 | (255 if attribute & 2 else 0)) & 65535

    cdef void _update_shifters(self, int mask, int cycle) noexcept:
        cdef int index, x
        cdef Sprite sprite
        if mask & 8:
            self._bg_shifter_pattern_lo = self._bg_shifter_pattern_lo << 1 & 65535
            self._bg_shifter_pattern_hi = self._bg_shifter_pattern_hi << 1 & 65535
            self._bg_shifter_attrib_lo = self._bg_shifter_attrib_lo << 1 & 65535
            self._bg_shifter_attrib_hi = self._bg_shifter_attrib_hi << 1 & 65535
        if mask & 16 and 1 <= cycle < 258:
            for index in range(self._sprite_count):
                sprite = self._sprites[index]
                x = sprite.x
                if x > 0:
                    self._sprites[index].x = x - 1
                else:
                    self._sprite_lo[index] = self._sprite_lo[index] << 1 & 255
                    self._sprite_hi[index] = self._sprite_hi[index] << 1 & 255

    cpdef void clock(self):
        self._clock_dot()

    cdef void _clock_dot(self) except *:
        # Exactly one PPU dot; Bus interleaves CPU/DMA after every third call.
        cdef int mask, control, cycle, scanline, flag, vram, attribute, addr
        cdef int i, nOAMEntry, sprite_height, diff, sprite_id, row
        cdef int sprite_pattern_bits_lo, sprite_pattern_bits_hi
        cdef int sprite_pattern_addr_lo, sprite_pattern_addr_hi
        cdef int bg_pixel, bg_palette, bit_mux, p0_pixel, p1_pixel, bg_pal0, bg_pal1
        cdef int fg_pixel, fg_palette, fg_priority, fg_pixel_lo, fg_pixel_hi, pixel, palette
        cdef Sprite sprite
        mask = self._mask
        control = self._control
        cycle = self._cycle
        scanline = self._scanline
        if -1 <= scanline < 240:
            if cycle == 1 and scanline == -1:
                self._status = self._status & ~224 & 255
                self._update_nmi_output()
                for i in range(8):
                    self._sprite_lo[i] = 0
                    self._sprite_hi[i] = 0
            if 2 <= cycle < 258 or 321 <= cycle < 338:
                self._update_shifters(mask, cycle)
                flag = (cycle - 1) % 8
                if flag == 0:
                    self._load_background_shifters()
                    self._bg_next_tile_id = self._ppu_read(8192 | self._vram_addr & 4095) & 255
                    pass
                elif flag == 2:
                    vram = self._vram_addr
                    attribute = self._ppu_read(9152 | vram & 3072 | vram >> 4 & 56 | vram >> 2 & 7)
                    if vram >> 5 & 2:
                        attribute >>= 4
                    if vram & 2:
                        attribute >>= 2
                    self._bg_next_tile_attrib = attribute & 3 & 255
                    pass
                elif flag == 4:
                    addr = ((control & 16) << 8) + (self._bg_next_tile_id << 4) + ((self._vram_addr & 28672) >> 12)
                    self._bg_next_tile_lsb = self._ppu_read(addr) & 255
                    pass
                elif flag == 6:
                    addr = ((control & 16) << 8) + (self._bg_next_tile_id << 4) + ((self._vram_addr & 28672) >> 12) + 8
                    self._bg_next_tile_msb = self._ppu_read(addr) & 255
                    pass
                elif flag == 7:
                    self._increment_scroll_x(mask)
                    pass
            if cycle == 256:
                self._increment_scroll_y(mask)
            if cycle == 257:
                self._load_background_shifters()
                self._transfer_address_x(mask)
            if cycle == 338 or cycle == 340:
                self._bg_next_tile_id = self._ppu_read(8192 | self._vram_addr & 4095) & 255
            if 280 <= cycle < 305:
                if scanline == -1:
                    self._transfer_address_y(mask)
            if cycle == 257 and scanline >= 0:
                # Preserve reference evaluation order and ordinary ninth-sprite overflow.
                memset(self._sprites, 255, sizeof(self._sprites))
                self._sprite_count = 0
                for i in range(8):
                    self._sprite_lo[i] = 0
                    self._sprite_hi[i] = 0
                nOAMEntry = 0
                self.bSpriteZEroHitPossible = False
                sprite_height = 16 if control & 32 else 8
                while nOAMEntry < 64 and mask & 24:
                    sprite = self._oam[nOAMEntry]
                    diff = scanline - sprite.y
                    if 0 <= diff < sprite_height:
                        if self._sprite_count < 8:
                            if nOAMEntry == 0:
                                self.bSpriteZEroHitPossible = True
                            self._sprites[self._sprite_count] = sprite
                            self._sprite_count += 1
                        else:
                            self._status = (self._status | 32) & 255
                            break
                    nOAMEntry += 1
            if cycle == 340:
                sprite_pattern_bits_lo = 255
                sprite_pattern_bits_hi = 255
                sprite_pattern_addr_lo = 255
                sprite_pattern_addr_hi = 255
                for i in range(self._sprite_count):
                    sprite = self._sprites[i]
                    attribute = sprite.attribute
                    sprite_id = sprite.id
                    row = scanline - sprite.y
                    if not control & 32:
                        if not attribute & 128:
                            sprite_pattern_addr_lo = (control & 8) << 9 | sprite_id << 4 | row
                        else:
                            sprite_pattern_addr_lo = (control & 8) << 9 | sprite_id << 4 | 7 - row
                    elif not attribute & 128:
                        if row < 8:
                            sprite_pattern_addr_lo = (sprite_id & 1) << 12 | (sprite_id & 254) << 4 | row & 7
                        else:
                            sprite_pattern_addr_lo = (sprite_id & 1) << 12 | (sprite_id & 254) + 1 << 4 | row & 7
                    elif row < 8:
                        sprite_pattern_addr_lo = (sprite_id & 1) << 12 | (sprite_id & 254) + 1 << 4 | 7 - row & 7
                    else:
                        sprite_pattern_addr_lo = (sprite_id & 1) << 12 | (sprite_id & 254) << 4 | 7 - row & 7
                    sprite_pattern_addr_hi = sprite_pattern_addr_lo + 8
                    sprite_pattern_bits_lo = self._ppu_read(sprite_pattern_addr_lo)
                    sprite_pattern_bits_hi = self._ppu_read(sprite_pattern_addr_hi)
                    if attribute & 64:
                        sprite_pattern_bits_lo = _reverse_byte(sprite_pattern_bits_lo)
                        sprite_pattern_bits_hi = _reverse_byte(sprite_pattern_bits_hi)
                    self._sprite_lo[i] = sprite_pattern_bits_lo
                    self._sprite_hi[i] = sprite_pattern_bits_hi
        if scanline == 240:
            pass
        # VBlank begins at scanline 241, dot 1.
        if 241 <= scanline < 261:
            if scanline == 241 and cycle == 1:
                self._status = (self._status | 128) & 255
                self._update_nmi_output()
        self.bSpriteZeroBeingRendered = False
        if 0 <= scanline < 240 and 1 <= cycle <= 256:
            bg_pixel = 0
            bg_palette = 0
            if mask & 8:
                if mask & 2 or cycle >= 9:
                    bit_mux = 32768 >> self._fine_x
                    p0_pixel = 1 if self._bg_shifter_pattern_lo & bit_mux > 0 else 0
                    p1_pixel = 1 if self._bg_shifter_pattern_hi & bit_mux > 0 else 0
                    bg_pixel = p1_pixel << 1 | p0_pixel
                    if bg_pixel:
                        bg_pal0 = self._bg_shifter_attrib_lo & bit_mux > 0
                        bg_pal1 = self._bg_shifter_attrib_hi & bit_mux > 0
                        bg_palette = bg_pal1 << 1 | bg_pal0
            fg_pixel = 0
            fg_palette = 0
            fg_priority = 0
            if mask & 16 and (mask & 4 or cycle >= 9):
                for i in range(self._sprite_count):
                    sprite = self._sprites[i]
                    if sprite.x == 0:
                        fg_pixel_lo = self._sprite_lo[i] & 128 > 0
                        fg_pixel_hi = self._sprite_hi[i] & 128 > 0
                        fg_pixel = fg_pixel_hi << 1 | fg_pixel_lo
                        if fg_pixel != 0:
                            attribute = sprite.attribute
                            fg_palette = (attribute & 3) + 4
                            fg_priority = attribute & 32 == 0
                            if i == 0:
                                self.bSpriteZeroBeingRendered = True
                            break
            pixel = 0
            palette = 0
            if bg_pixel == 0 and fg_pixel == 0:
                pixel = 0
                palette = 0
            elif bg_pixel == 0 and fg_pixel > 0:
                pixel = fg_pixel
                palette = fg_palette
            elif bg_pixel > 0 and fg_pixel == 0:
                pixel = bg_pixel
                palette = bg_palette
            elif bg_pixel > 0 and fg_pixel > 0:
                if fg_priority:
                    pixel = fg_pixel
                    palette = fg_palette
                else:
                    pixel = bg_pixel
                    palette = bg_palette
                if self.bSpriteZEroHitPossible and self.bSpriteZeroBeingRendered:
                    if mask & 24 == 24 and 0 <= scanline < 240 and (1 <= cycle <= 255):
                        self._status = (self._status | 64) & 255
            self._draw_pixel(cycle - 1, scanline, palette, pixel)
        self._cycle += 1
        # Odd rendering frames skip the final pre-render dot.
        if self._scanline == -1 and self._cycle == 340 and self.odd_frame and self._mask & 24:
            self._cycle = 0
            self._scanline = 0
        if self._cycle >= 341:
            self._cycle = 0
            self._scanline += 1
            if self._scanline >= 261:
                self._scanline = -1
                self.frame_complete = True
                self.odd_frame = not self.odd_frame

    def GetPatternTable(self, int i, int palette):
        cdef int y, x, nOffset, row, col, tile_lsb, tile_msb, pixel
        if i not in (0, 1) or not 0 <= palette < 8:
            raise ValueError('Invalid pattern preview selection')
        if self._debug_patterns[i] is None:
            self._debug_patterns[i] = FrameBuffer(128, 128)
        for y in range(16):
            for x in range(16):
                nOffset = y * 256 + x * 16
                for row in range(8):
                    tile_lsb = self._ppu_read(i * 4096 + nOffset + row + 0)
                    tile_msb = self._ppu_read(i * 4096 + nOffset + row + 8)
                    for col in range(8):
                        pixel = tile_lsb & 1 | (tile_msb & 1) << 1
                        tile_lsb >>= 1
                        tile_msb >>= 1
                        self._debug_patterns[i].SetPixel(
                            x=x * 8 + (7 - col), y=y * 8 + row,
                            p=self.GetColourFromPaletteRam(palette, pixel))
        return self._debug_patterns[i]
