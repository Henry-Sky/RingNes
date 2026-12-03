import unittest
from pathlib import Path
import tempfile

from bus import Bus
from cartridge import Cartridge
from controller import Button, StandardController


class BusControllerTests(unittest.TestCase):
    def setUp(self):
        self.bus = Bus()

    def latch(self):
        self.bus.cpuWrite(0x4016, 1)
        self.bus.cpuWrite(0x4016, 0)

    def test_both_ports_share_strobe_but_shift_independently(self):
        self.bus.controllers[1] = StandardController()
        self.bus.controllers[0].set_buttons(0x85)
        self.bus.controllers[1].set_buttons(0x4A)
        self.latch()
        self.assertEqual([self.bus.cpuRead(0x4016, False) & 1 for _ in range(8)],
                         [1, 0, 1, 0, 0, 0, 0, 1])
        self.assertEqual([self.bus.cpuRead(0x4017, False) & 1 for _ in range(8)],
                         [0, 1, 0, 1, 0, 0, 1, 0])

    def test_unplugged_second_port_returns_zero_even_after_eight_reads(self):
        self.latch()
        self.bus.cpuWrite(0x100, 0xE0)
        self.assertEqual([self.bus.cpuRead(0x4017, False) for _ in range(12)],
                         [0xE0] * 12)

    def test_port_4017_writes_do_not_change_controller_strobe(self):
        self.bus.controllers[0].set_buttons(Button.A)
        self.bus.cpuWrite(0x4016, 1)
        self.bus.cpuWrite(0x4017, 0)
        self.bus.controllers[0].set_buttons(Button.B)
        self.assertEqual(self.bus.cpuRead(0x4016, False) & 1, 0)
        self.bus.cpuWrite(0x4016, 0)
        self.bus.cpuRead(0x4016, False)
        self.bus.cpuWrite(0x4017, 1)
        self.assertEqual(self.bus.cpuRead(0x4016, False) & 1, 1)

    def test_open_bus_high_bits_come_from_latest_real_read_or_write(self):
        self.bus.controllers[0].set_buttons(Button.A)
        self.latch()
        self.bus.cpuWrite(0x100, 0xA0)
        self.assertEqual(self.bus.cpuRead(0x4016, False), 0xA1)
        self.bus.cpuWrite(0x101, 0x60)
        self.bus.cpuRead(0x100, False)
        self.assertEqual(self.bus.cpuRead(0x4016, False), 0xA0)

    def test_debugger_reads_change_neither_bus_latch_nor_report_position(self):
        self.bus.controllers[0].set_buttons(Button.A)
        self.latch()
        self.bus.cpuWrite(0x100, 0xC0)
        self.bus.cpuRam[0x101] = 0x20
        self.bus.cpuRead(0x101, True)
        self.assertEqual(self.bus.cpu_data_latch, 0xC0)
        self.assertEqual(self.bus.cpuRead(0x4016, True), 0xC1)
        self.assertEqual(self.bus.cpuRead(0x4016, True), 0xC1)
        self.assertEqual(self.bus.cpu_data_latch, 0xC0)
        self.assertEqual(self.bus.cpuRead(0x4016, False), 0xC1)
        self.assertEqual(self.bus.cpuRead(0x4016, False), 0xC0)

    def test_real_cpu_poll_reads_correct_4016_high_bits(self):
        # LDA $4016 leaves $40 (the operand address high byte) on the data bus.
        self.bus.controllers[0].set_buttons(Button.A)
        self.latch()
        self.bus.cpuRam[0x200:0x203] = bytes([0xAD, 0x16, 0x40])
        self.bus.cpu.pc = 0x200
        self.bus.cpu.clock()
        self.assertEqual(self.bus.cpu.a, 0x41)

    def test_real_cpu_program_latches_and_reads_eight_buttons_from_nrom(self):
        self.bus.controllers[0].set_buttons(0x99)
        program = bytes([
            0xA9, 1, 0x8D, 0x16, 0x40,
            0xA9, 0, 0x8D, 0x16, 0x40,
            0xA2, 0,
            0xAD, 0x16, 0x40, 0x29, 1, 0x9D, 0, 3,
            0xE8, 0xE0, 8, 0xD0, 0xF3,
        ])
        with tempfile.TemporaryDirectory() as directory:
            rom = Path(directory) / "generated-controller-test.nes"
            prg = bytearray([0xEA]) * 16384
            prg[:len(program)] = program
            prg[-4:-2] = bytes([0, 0x80])
            rom.write_bytes(b"NES\x1a" + bytes([1, 0]) + bytes(10) + prg)
            self.bus.insertCartridge(Cartridge(rom))
            self.bus.reset()
            for _ in range(5000):
                self.bus.clock()
                if (self.bus.cpu.pc == 0x8000 + len(program)
                        and self.bus.cpu.complete()):
                    break
            else:
                self.fail("CPU controller polling program did not finish")
        self.assertEqual(list(self.bus.cpuRam[0x300:0x308]),
                         [1, 0, 0, 1, 1, 0, 0, 1])

    def test_bus_reset_resets_controller_protocol(self):
        self.bus.controllers[0].set_buttons(Button.A)
        self.latch()
        self.bus.cpuRead(0x4016, False)
        self.bus.reset()
        self.assertEqual(self.bus.controllers[0].buttons, Button.A)
        self.assertEqual(self.bus.cpuRead(0x4016, False) & 1, 0)
        self.bus.cpuWrite(0x4016, 1)
        self.assertEqual(self.bus.cpuRead(0x4016, False) & 1, 1)
