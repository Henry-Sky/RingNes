"""Native/Python differential checks; optional extension must be built first."""

from pathlib import Path
import random
import tempfile
import unittest

from bus import Bus
from cartridge import Cartridge
from native_build import extension_path, load_native_ppu
from ppu import Ppu2c02
from tests.test_runtime import write_rom

NativePpu = load_native_ppu() if extension_path().is_file() else None
REGISTERS = (
    'vram_addr', 'tram_addr', 'fine_x', 'address_latch', 'oam_addr',
    'ppu_data_buffer', 'io_latch', 'bg_next_tile_id', 'bg_next_tile_attrib',
    'bg_next_tile_lsb', 'bg_next_tile_msb', 'bg_shifter_pattern_lo',
    'bg_shifter_pattern_hi', 'bg_shifter_attrib_lo', 'bg_shifter_attrib_hi')


def reference_snapshot(ppu, cart=None):
    result = {name: getattr(ppu, name) for name in REGISTERS}
    for name in ('scanline', 'cycle', 'control', 'mask', 'status', 'nmi_output'):
        result[name] = getattr(ppu, '_Ppu2c02__' + name)
    result.update(
        nmi=ppu.nmi, frame_complete=ppu.frame_complete, odd_frame=ppu.odd_frame,
        sprite_count=ppu.sprite_count,
        sprite_zero_possible=ppu.bSpriteZEroHitPossible,
        sprite_zero_rendered=ppu.bSpriteZeroBeingRendered,
        name_ram=b''.join(ppu._Ppu2c02__tblName),
        pattern_ram=(bytes(cart.vCHRMemory) if cart is not None else
                     b''.join(ppu._Ppu2c02__tblPattern)),
        palette_ram=bytes(ppu._Ppu2c02__tblPalette),
        oam=bytes(ppu.read_oam_byte(index) for index in range(256)),
        sprites=bytes(value for sprite in ppu.spriteScanline
                      for value in (sprite.y, sprite.id, sprite.attribute, sprite.x)),
        sprite_lo=bytes(ppu.sprite_shifter_pattern_lo),
        sprite_hi=bytes(ppu.sprite_shifter_pattern_hi))
    return result


def reference_rgb(ppu):
    return bytes(channel for pixel in ppu.GetScreen().ColData
                 for channel in (pixel.red, pixel.green, pixel.blue))


@unittest.skipIf(NativePpu is None, 'Build optional extension with native_build.py')
class NativePpuTests(unittest.TestCase):
    def setUp(self):
        self.reference = Ppu2c02()
        self.native = NativePpu()

    def assert_same(self, cart=None):
        self.assertEqual(reference_snapshot(self.reference, cart), self.native.snapshot())

    def phase(self, line, dot):
        self.reference._Ppu2c02__scanline = line
        self.reference._Ppu2c02__cycle = dot
        self.native.set_phase(line, dot)

    def test_initial_state_and_register_widths(self):
        self.assert_same()
        for name, bits in (('vram_addr', 15), ('tram_addr', 15),
                           ('fine_x', 3), ('address_latch', 1),
                           ('oam_addr', 8), ('bg_shifter_pattern_lo', 16)):
            for value in (-1, 1 << bits, (1 << 100) + 3):
                setattr(self.reference, name, value)
                setattr(self.native, name, value)
                self.assert_same()

    def test_random_cpu_and_ppu_port_sequences(self):
        rng = random.Random(6502)
        for index in range(600):
            port = rng.randrange(8)
            address = rng.randrange(-0x10000, 0x20000)
            value = rng.randrange(-1000, 1000)
            operation = rng.randrange(4)
            if operation == 0:
                self.reference.cpuWrite(port, value)
                self.native.cpuWrite(port, value)
            elif operation == 1:
                readonly = bool(rng.randrange(2))
                self.assertEqual(self.reference.cpuRead(port, readonly),
                                 self.native.cpuRead(port, readonly))
            elif operation == 2:
                self.reference.ppuWrite(address, value)
                self.native.ppuWrite(address, value)
            else:
                self.assertEqual(self.reference.ppuRead(address),
                                 self.native.ppuRead(address))
            if index % 17 == 0:
                self.assert_same()
        self.assert_same()

    def test_palette_mirrors_grayscale_and_mid_scanline_writes(self):
        for ppu in (self.reference, self.native):
            for index in range(32):
                ppu.ppuWrite(0x3F00 + index, index * 7)
        for mask in (0, 1):
            for ppu in (self.reference, self.native):
                ppu.cpuWrite(1, mask)
            for palette in range(8):
                for pixel in range(4):
                    self.assertEqual(
                        self.reference.GetColourFromPaletteRam(palette, pixel).n,
                        self.native.GetColourFromPaletteRam(palette, pixel).n)
        self.phase(20, 1)
        for value, mask in ((1, 0), (0x21, 0), (0x21, 1)):
            for ppu in (self.reference, self.native):
                ppu.ppuWrite(0x3F00, value)
                ppu.cpuWrite(1, mask)
                ppu.clock()
            self.assert_same()
        self.assertEqual(reference_rgb(self.reference), self.native.rgb_bytes())

    def test_vblank_nmi_io_latch_and_prerender_clear(self):
        self.phase(241, 0)
        for ppu in (self.reference, self.native):
            ppu.cpuWrite(0, 0x80)
        for _ in range(3):
            self.reference.clock()
            self.native.clock()
            self.assert_same()
        for readonly in (True, False):
            self.assertEqual(self.reference.cpuRead(2, readonly),
                             self.native.cpuRead(2, readonly))
            self.assert_same()
        self.phase(-1, 1)
        self.reference.clock()
        self.native.clock()
        self.assert_same()

    def test_two_frames_with_sprite_flips_and_odd_frame_skip(self):
        for control in (0, 0x20):
            self.reference, self.native = Ppu2c02(), NativePpu()
            for ppu in (self.reference, self.native):
                for address in range(8192):
                    ppu.ppuWrite(address, (address * 37 + (address >> 4)) & 255)
                for address in range(2048):
                    ppu.ppuWrite(0x2000 + address, (address * 17) & 255)
                for index in range(32):
                    ppu.ppuWrite(0x3F00 + index, index * 3)
                for index in range(64):
                    for field, value in enumerate(((index * 3) % 240, index * 3,
                                                    (index & 3) | ((index & 3) << 6),
                                                    (index * 13) % 256)):
                        ppu.write_oam_byte(index * 4 + field, value)
                ppu.cpuWrite(0, control)
                ppu.cpuWrite(1, 0x1E)
            self.phase(-1, 0)
            for expected_clocks in (89342, 89341):
                for ppu in (self.reference, self.native):
                    ppu.frame_complete = False
                clocks = 0
                while not self.reference.frame_complete:
                    self.reference.clock()
                    self.native.clock()
                    clocks += 1
                    if clocks % 8192 == 0:
                        self.assert_same()
                self.assertEqual(clocks, expected_clocks)
                self.assert_same()
                self.assertEqual(reference_rgb(self.reference), self.native.rgb_bytes())

    def test_reset_preserves_memory_and_oam(self):
        for ppu in (self.reference, self.native):
            ppu.ppuWrite(0x2001, 0x35)
            ppu.ppuWrite(0x3F01, 0x23)
            ppu.ppuWrite(0x123, 0x42)
            ppu.write_oam_byte(255, 0x71)
            ppu.cpuWrite(0, 0x80)
            ppu.cpuWrite(1, 0x1E)
            ppu.clock()
            ppu.reset()
        self.assert_same()

    def test_debug_frame_adapters_and_phase_validation(self):
        self.assertEqual(reference_rgb(self.reference), self.native.rgb_bytes())
        self.assertEqual(self.native.GetScreen().GetPixel(0, 0).n, 0xFFFFFFFF)
        self.assertIsNot(self.native.GetNameTable(0), self.native.GetNameTable(1))
        for ppu in (self.reference, self.native):
            ppu.ppuWrite(0, 0x50)
            ppu.ppuWrite(8, 0x30)
        expected = self.reference.GetPatternTable(0, 0)
        actual = self.native.GetPatternTable(0, 0)
        self.assertEqual([pixel.n for pixel in expected.ColData],
                         [pixel.n for pixel in actual.ColData])
        with self.assertRaises(ValueError):
            self.native.set_phase(261, 0)

    def test_chr_ram_is_shared_but_chr_rom_writes_are_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'generated.nes'
            write_rom(path)
            cart = Cartridge(path)
            self.native.connectCart(cart)
            cart.vCHRMemory[10] = 0x12
            self.assertEqual(self.native.ppuRead(10), 0x12)
            self.native.ppuWrite(10, 0x34)
            self.assertEqual(cart.ppuRead(10), (True, 0x34))
            data = bytearray(path.read_bytes())
            data[5] = 1
            data.extend(bytes([0x42]) * 8192)
            path.write_bytes(data)
            cart = Cartridge(path)
            self.native.connectCart(cart)
            self.native.ppuWrite(10, 0xFF)
            self.assertEqual(self.native.ppuRead(10), 0x42)
            self.assertEqual(cart.ppuRead(10), (True, 0x42))

    def test_nrom_horizontal_and_vertical_mirroring(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'generated.nes'
            for vertical in (False, True):
                write_rom(path)
                data = bytearray(path.read_bytes())
                data[6] = int(vertical)
                path.write_bytes(data)
                cart = Cartridge(path)
                self.reference, self.native = Ppu2c02(), NativePpu()
                self.reference.connectCart(cart)
                self.native.connectCart(Cartridge(path))
                for index in range(4096):
                    self.reference.ppuWrite(0x2000 + index, index // 1024 + 1)
                    self.native.ppuWrite(0x2000 + index, index // 1024 + 1)
                for address in range(0x2000, 0x3F00, 53):
                    self.assertEqual(self.reference.ppuRead(address), self.native.ppuRead(address))
                self.assert_same(cart)

    def test_bus_dma_and_cpu_execution_remain_identical(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'generated.nes'
            write_rom(path)
            buses = [Bus(backend=backend) for backend in ('python', 'cython')]
            for bus in buses:
                bus.insertCartridge(Cartridge(path))
                bus.reset()
                bus.ppu.oam_addr = 0xF0
                for index in range(256):
                    bus.cpuWrite(0x200 + index, index * 7)
                bus.cpuWrite(0x4014, 2)
            for index in range(25000):
                for bus in buses:
                    bus.clock()
                if index % 257 == 0:
                    self.assertEqual(buses[0].cpu.__dict__.get('_Cpu6502__cycles'),
                                     buses[1].cpu.__dict__.get('_Cpu6502__cycles'))
                    for name in ('a', 'x', 'y', 'pc', 'status', 'stkp'):
                        self.assertEqual(getattr(buses[0].cpu, name), getattr(buses[1].cpu, name))
                    self.assertEqual(reference_snapshot(buses[0].ppu, buses[0]._Bus__cart),
                                     buses[1].ppu.snapshot())
