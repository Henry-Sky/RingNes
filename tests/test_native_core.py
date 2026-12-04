"""Native instruction and whole-bus differential validation against Python."""

from pathlib import Path
import tempfile
import unittest

from bus import Bus
from cartridge import Cartridge
from controller import StandardController
from native_build import extension_path, load_native_bus, load_native_module
from tests.run_nestest import parse_reference
from tests.test_native_ppu import reference_snapshot, reference_rgb
from tests.test_runtime import write_rom
from tests.run_apu_audio import configure_tone

NativeBus = load_native_bus() if extension_path().is_file() else None
ROOT = Path(__file__).resolve().parents[1]


def cpu_state(cpu):
    if hasattr(cpu, 'snapshot'):
        return cpu.snapshot()
    state = {name: getattr(cpu, name) for name in ('a', 'x', 'y', 'pc', 'stkp', 'status')}
    for name in ('fetched', 'temp', 'addr_abs', 'addr_rel', 'opcode', 'cycles'):
        state[name] = getattr(cpu, '_Cpu6502__' + name)
    return state


@unittest.skipIf(NativeBus is None, 'Build native core first')
class NativeCoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / 'generated.nes'
        write_rom(self.path, bytes([0x4C, 0, 0x80]))
        self.cart = Cartridge(self.path)
        self.reference = Bus()
        self.reference.insertCartridge(self.cart)
        self.native = NativeBus(Cartridge(self.path))
        for bus in (self.reference, self.native):
            bus.reset()

    def tearDown(self):
        self.directory.cleanup()

    def assert_same(self, irq_line=False):
        self.assertEqual(cpu_state(self.reference.cpu), cpu_state(self.native.cpu))
        self.assertEqual(reference_snapshot(self.reference.ppu, self.cart),
                         self.native.ppu.snapshot())
        expected = {
            'clock_counter': self.reference._Bus__nSystemClockCounter,
            'nmi_pending': self.reference._Bus__nmi_pending,
            'irq_line': irq_line,
            'dma_page': self.reference.dma_page, 'dma_addr': self.reference.dma_addr,
            'dma_data': self.reference.dma_data, 'dma_dummy': self.reference.dma_dummy,
            'dma_transfer': self.reference.dma_transfer,
            'cpu_data_latch': self.reference.cpu_data_latch,
            'cpu_ram': bytes(self.reference.cpuRam), 'prg': bytes(self.cart.vPRGMemory),
            'apu': self.reference.apu.snapshot(),
            'controllers': [None if pad is None else {
                'buttons': pad.buttons, 'shift': pad._shift, 'strobe': pad._strobe}
                            for pad in self.reference.controllers]}
        self.assertEqual(expected, self.native.snapshot())

    def advance(self, count, irq_line=False):
        done = 0
        while done < count and not self.reference.ppu.frame_complete:
            self.reference.clock()
            done += 1
        self.assertEqual(self.native.advance(count), done)
        self.assert_same(irq_line)

    @staticmethod
    def step(cpu):
        for clocks in range(1, 33):
            cpu.clock()
            if cpu.complete():
                return clocks
        raise AssertionError('Instruction did not complete')

    def test_register_storage_masks_python_assignments(self):
        for name, bits in (('a', 8), ('x', 8), ('y', 8), ('stkp', 8),
                           ('status', 8), ('pc', 16)):
            for value in (-1, 1 << bits, (1 << 100) + 3):
                setattr(self.reference.cpu, name, value)
                setattr(self.native.cpu, name, value)
                self.assertEqual(getattr(self.reference.cpu, name),
                                 getattr(self.native.cpu, name))
                self.assertIs(type(getattr(self.native.cpu, name)), int)

    def test_all_implemented_opcode_encodings_at_six_boundary_states(self):
        lookup = self.reference.cpu._Cpu6502__lookup
        for opcode, instruction in enumerate(lookup):
            if instruction.operate.__name__ == '__XXX':
                continue
            for seed in (0, 1, 0x7F, 0x80, 0xFE, 0xFF):
                with self.subTest(opcode=hex(opcode), seed=seed):
                    ram = bytes((index * 73 + seed) & 255 for index in range(2048))
                    for bus in (self.reference, self.native):
                        bus.reset()
                        while not bus.cpu.complete():
                            bus.cpu.clock()
                        bus.cpuRam[:] = ram
                        bus.cpuRam[0x100:0x103] = bytes((opcode, 0xFE, 7))
                        bus.cpu.pc = 0x100
                        bus.cpu.a = seed
                        bus.cpu.x = seed ^ 0x55
                        bus.cpu.y = seed ^ 0xAA
                        bus.cpu.status = seed
                        bus.cpu.stkp = seed
                    self.assertEqual(self.step(self.reference.cpu), self.step(self.native.cpu))
                    self.assert_same()

    def test_unsupported_encodings_report_the_same_opcode_and_address(self):
        for opcode, instruction in enumerate(self.reference.cpu._Cpu6502__lookup):
            if instruction.operate.__name__ != '__XXX':
                continue
            messages = []
            for bus in (self.reference, self.native):
                bus.reset()
                while not bus.cpu.complete():
                    bus.cpu.clock()
                bus.cpuRam[0x100:0x103] = bytes((opcode, 0, 0))
                bus.cpu.pc = 0x100
                with self.assertRaises(NotImplementedError) as error:
                    bus.cpu.clock()
                messages.append(str(error.exception))
            self.assertEqual(messages[0], messages[1])
            self.assertIn(f'${opcode:02X}', messages[1])
            self.assert_same()

    def test_lax_reads_controller_only_once(self):
        for bus in (self.reference, self.native):
            while not bus.cpu.complete():
                bus.cpu.clock()
            bus.cpuRam[0x100:0x103] = bytes((0xAF, 0x16, 0x40))
            bus.cpu.pc = 0x100
            bus.controllers[0].set_buttons(1)
            bus.cpuWrite(0x4016, 1)
            bus.cpuWrite(0x4016, 0)
        self.assertEqual(self.step(self.reference.cpu), self.step(self.native.cpu))
        self.assertEqual((self.native.cpu.a, self.native.cpu.x), (0x41, 0x41))
        self.assert_same()

    def test_irq_nmi_preserve_original_interrupt_mask_and_stack_wrap(self):
        for method in ('irq', 'nmi'):
            for masked in (False, True):
                for stack in (0, 0xFD):
                    for bus in (self.reference, self.native):
                        bus.cpu.pc = 0x4567
                        bus.cpu.status = 0x79 | (4 if masked else 0)
                        bus.cpu.stkp = stack
                        getattr(bus.cpu, method)()
                    self.assert_same()

    def test_dma_alignments_and_vblank_nmi_with_bounded_advance(self):
        for alignment in range(3):
            for bus in (self.reference, self.native):
                bus.reset()
                bus.ppu.cpuWrite(0, 0x80)
                bus.ppu.oam_addr = 0xF0
                for index in range(256):
                    bus.cpuWrite(0x200 + index, index * 11)
            self.reference.ppu._Ppu2c02__scanline = 241
            self.reference.ppu._Ppu2c02__cycle = 0
            self.native.ppu.set_phase(241, 0)
            self.advance(alignment)
            for bus in (self.reference, self.native):
                bus.cpuWrite(0x4014, 2)
            for count in (1, 2, 3, 31, 1024, 2048):
                self.advance(count)
            self.assertFalse(self.native.dma_transfer)

    def test_dual_controller_ports_strobe_open_bus_and_readonly(self):
        self.reference.controllers[1] = StandardController()
        self.native.controllers[1] = load_native_module().NativeController()
        for bus in (self.reference, self.native):
            bus.controllers[0].set_buttons(0xA5)
            bus.controllers[1].set_buttons(0x5A)
            bus.cpuWrite(0x4016, 1)
            bus.cpuWrite(0x4016, 0)
            bus.cpuWrite(0x4017, 0xE0)
        for _ in range(12):
            for port in (0x4016, 0x4017):
                for readonly in (True, False):
                    self.assertEqual(self.reference.cpuRead(port, readonly),
                                     self.native.cpuRead(port, readonly))
                    self.assert_same()

    def test_three_frames_preserve_pixels_and_cpu_ppu_phase(self):
        for bus in (self.reference, self.native):
            bus.ppu.cpuWrite(0, 0x20)
            bus.ppu.cpuWrite(1, 0x1E)
            for address in range(8192):
                bus.ppu.ppuWrite(address, address * 37 + (address >> 4))
            for index in range(32):
                bus.ppu.ppuWrite(0x3F00 + index, index * 3)
            for index in range(64):
                for field, value in enumerate(((index * 3) % 240, index * 3,
                                                (index & 3) | ((index & 3) << 6),
                                                (index * 13) % 256)):
                    bus.ppu.write_oam_byte(index * 4 + field, value)
        for _ in range(3):
            while not self.reference.ppu.frame_complete:
                self.advance(4096)
            self.assertEqual(reference_rgb(self.reference.ppu), self.native.ppu.rgb_bytes())
            self.reference.ppu.frame_complete = self.native.ppu.frame_complete = False

    def test_python_apu_pcm_matches_with_native_cpu_and_ppu(self):
        for bus in (self.reference, self.native):
            bus.apu.enable_sampling()
            configure_tone(bus.apu)
        samples = bytearray()
        for _ in range(2):
            while not self.reference.ppu.frame_complete:
                self.advance(1024)
                expected = self.reference.apu.drain_pcm()
                self.assertEqual(self.native.apu.drain_pcm(), expected)
                samples.extend(expected)
            self.reference.ppu.frame_complete = self.native.ppu.frame_complete = False
        self.assertGreater(len(samples), 3000)
        self.assertTrue(any(samples))

    def test_apu_status_open_bus_and_irq_during_oam_dma_match(self):
        for bus in (self.reference, self.native):
            while bus.apu.frame_cycle < 29826:
                bus.apu.clock()
            bus.cpu.status = 0x20
            bus.cpuWrite(0x4014, 2)
        self.advance(2048)
        self.assertTrue(self.native.apu.irq)
        for bus in (self.reference, self.native):
            bus.cpuWrite(0x100, 0x20)
        self.assertEqual(self.reference.cpuRead(0x4015, True),
                         self.native.cpuRead(0x4015, True))
        self.assertTrue(self.native.apu.irq)
        self.assertEqual(self.reference.cpuRead(0x4015, False),
                         self.native.cpuRead(0x4015, False))
        self.assertFalse(self.native.apu.irq)
        self.assertEqual(self.native.cpu_data_latch, 0x20)
        self.assert_same()

    def test_irq_level_and_nmi_priority_at_instruction_boundaries(self):
        source = {'active': True}
        self.cart.GetMapper().irqState = lambda: source['active']
        for bus in (self.reference, self.native):
            while not bus.cpu.complete():
                bus.cpu.clock()
            bus.cpu.status = 0x20
            bus.cpu.pc = 0x100
            bus.cpuRam[0x100:0x103] = bytes((0x4C, 0, 1))
            bus.ppu.nmi = True
        self.native.irq_line = True
        for count in (1, 1, 2, 3, 7, 19, 100):
            self.advance(count, irq_line=True)
        self.assertEqual(self.native.cpu.stkp, 0xFA)
        source['active'] = False
        self.native.irq_line = False
        self.advance(50)

    def test_pc_wrap_during_immediate_operand_fetch(self):
        data = bytearray(self.path.read_bytes())
        data[16 + 16383] = 0xA9
        self.path.write_bytes(data)
        self.cart = Cartridge(self.path)
        self.reference = Bus()
        self.reference.insertCartridge(self.cart)
        self.native = NativeBus(Cartridge(self.path))
        for bus in (self.reference, self.native):
            bus.cpu.pc = 0xFFFF
            bus.cpuRam[0] = 0x42
        self.assertEqual(self.step(self.reference.cpu), self.step(self.native.cpu))
        self.assertEqual((self.native.cpu.pc, self.native.cpu.a), (1, 0x42))
        self.assert_same()

    def test_nrom_bank_mirroring_and_rom_write_protection(self):
        for banks in (1, 2):
            header = b'NES\x1a' + bytes((banks, 0)) + bytes(10)
            self.path.write_bytes(header + b'\x11' * 16384
                                  + (b'\x22' * 16384 if banks == 2 else b''))
            self.cart = Cartridge(self.path)
            self.reference = Bus()
            self.reference.insertCartridge(self.cart)
            self.native = NativeBus(Cartridge(self.path))
            for address in (0x8000, 0xBFFF, 0xC000, 0xFFFF):
                original = self.reference.cpuRead(address, True)
                self.assertEqual(self.native.cpuRead(address, True), original)
                for bus in (self.reference, self.native):
                    bus.cpuWrite(address, 0xFF)
                self.assertEqual(self.native.cpuRead(address, True), original)
                self.assert_same()

    def test_advance_limits_and_frame_boundary(self):
        with self.assertRaises(ValueError):
            self.native.advance(-1)
        with self.assertRaises(ValueError):
            self.native.advance(100001)
        self.advance(0)
        self.advance(100000)
        self.assertTrue(self.native.ppu.frame_complete)
        self.assertEqual(self.native.advance(100), 0)

    @unittest.skipUnless((ROOT / 'Roms/nestest.log').is_file()
                         and (ROOT / 'Roms/nestest.nes').is_file(), 'Download nestest first')
    def test_complete_nestest_registers_cycles_and_success_codes(self):
        core = NativeBus(Cartridge(ROOT / 'Roms/nestest.nes'))
        cpu = core.cpu
        cpu.pc, cpu.status, cpu.stkp = 0xC000, 0x24, 0xFD
        cycles = 7
        expected = parse_reference(ROOT / 'Roms/nestest.log')
        for index, wanted in enumerate(expected):
            actual = {name: getattr(cpu, name)
                      for name in ('pc', 'a', 'x', 'y', 'status', 'stkp')}
            actual['cycles'] = cycles
            self.assertEqual(actual, wanted, f'nestest instruction {index}')
            cycles += self.step(cpu)
        self.assertEqual(len(expected), 8991)
        self.assertEqual(cycles, 26560)
        self.assertEqual(cpu.pc, 1)
        self.assertEqual([core.cpuRead(2, True), core.cpuRead(3, True)], [0, 0])
