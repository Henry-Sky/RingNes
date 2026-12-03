"""Exercise CPU instructions without the PPU or a third-party ROM."""

import contextlib
import io
import unittest

from cpu import Cpu6502
from utils import FLAGS


class MemoryBus:
    def __init__(self):
        self.memory = bytearray(0x10000)

    def cpuRead(self, addr, readonly=False):
        return self.memory[addr & 0xFFFF]

    def cpuWrite(self, addr, data):
        self.memory[addr & 0xFFFF] = data & 0xFF


class CpuTests(unittest.TestCase):
    def setUp(self):
        self.bus = MemoryBus()
        self.cpu = Cpu6502()
        self.cpu.connectBus(self.bus)

    def run_program(self, program, instructions):
        self.bus.memory[0x8000:0x8000 + len(program)] = bytes(program)
        self.cpu.pc = 0x8000
        with contextlib.redirect_stdout(io.StringIO()):
            for _ in range(instructions):
                for _ in range(20):
                    self.cpu.clock()
                    if self.cpu.complete():
                        break
                else:
                    self.fail("INSTRUCTION did not finish within 20 CPU clocks")

    def test_reset_reads_little_endian_vector(self):
        self.bus.memory[0xFFFC:0xFFFE] = bytes([0x34, 0x82])
        self.cpu.reset()
        self.assertEqual(self.cpu.pc, 0x8234)
        self.assertEqual(self.cpu.stkp, 0xFD)
        self.assertTrue(self.cpu.status & FLAGS.I.value)

    def test_lda_updates_zero_and_negative_flags(self):
        for value, zero, negative in [(0, True, False), (0x80, False, True),
                                      (1, False, False)]:
            with self.subTest(value=value):
                self.run_program([0xA9, value], 1)
                self.assertEqual(self.cpu.a, value)
                self.assertEqual(bool(self.cpu.status & FLAGS.Z.value), zero)
                self.assertEqual(bool(self.cpu.status & FLAGS.N.value), negative)

    def test_adc_wraps_to_byte_and_sets_carry(self):
        # CLC; LDA #$FF; ADC #$01
        self.run_program([0x18, 0xA9, 0xFF, 0x69, 0x01], 3)
        self.assertEqual(self.cpu.a, 0)
        self.assertTrue(self.cpu.status & FLAGS.C.value)
        self.assertTrue(self.cpu.status & FLAGS.Z.value)

    def test_zero_page_x_address_wraps(self):
        self.bus.memory[0x01] = 0x42
        self.bus.memory[0x101] = 0x99
        # LDX #$02; LDA $FF,X: zero-page addressing wraps at $FF.
        self.run_program([0xA2, 0x02, 0xB5, 0xFF], 2)
        self.assertEqual(self.cpu.a, 0x42)
