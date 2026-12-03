"""Behavioral regressions for all 80 nestest-compatible unofficial encodings."""

import unittest

from cpu import Cpu6502
from tests.test_cpu_width import StrictBus


class RecordingBus(StrictBus):
    def __init__(self):
        super().__init__()
        self.reads = []

    def cpuRead(self, addr, readonly=False):
        self.reads.append(addr)
        return super().cpuRead(addr, readonly)


class UnofficialCpuTests(unittest.TestCase):
    def setUp(self):
        self.bus = RecordingBus()
        self.cpu = Cpu6502()
        self.cpu.connectBus(self.bus)

    def prepare(self, mode, value=0, crossing=True):
        """Use wrapping zero-page pointers and crossing indexed addresses."""
        self.cpu.pc = 0x8000
        self.cpu.x, self.cpu.y = 3, 5
        self.cpu.status = 0x65
        self.bus.reads.clear()
        self.bus.writes.clear()
        if mode == "IMP":
            return [], None
        if mode == "IMM":
            return [value], 0x8001
        if mode == "ZP0":
            operands, target = [0x10], 0x10
        elif mode == "ZPX":
            operands, target = [0xFE], 1
        elif mode == "ZPY":
            operands, target = [0xFC], 1
        elif mode == "ABS":
            operands, target = [0x10, 0x20], 0x2010
        elif mode == "ABX":
            operands = [0xFD if crossing else 0x10, 0x20]
            target = 0x2100 if crossing else 0x2013
        elif mode == "ABY":
            operands = [0xFF if crossing else 0x10, 0x20]
            target = 0x2104 if crossing else 0x2015
        elif mode == "IZX":
            operands, target = [0xFE], 0x2010
            self.bus.memory[1:3] = bytes([0x10, 0x20])
        elif mode == "IZY":
            operands = [0xFF]
            self.bus.memory[0xFF] = 0xFF if crossing else 0x10
            self.bus.memory[0] = 0x20
            target = 0x2104 if crossing else 0x2015
        else:
            self.fail(f"Unknown fixture addressing mode: {mode}")
        self.bus.memory[target] = value
        return operands, target

    def execute(self, opcode, operands):
        program = bytes([opcode, *operands])
        self.bus.memory[0x8000:0x8000 + len(program)] = program
        for clocks in range(1, 33):
            self.cpu.clock()
            if self.cpu.complete():
                self.assertEqual(self.cpu.pc, 0x8000 + len(program))
                return clocks
        self.fail("Instruction did not complete")

    def test_nop_lengths_reads_flags_and_page_crossing_cycles(self):
        for opcodes, mode, cycles in (
            ((0x1A, 0x3A, 0x5A, 0x7A, 0xDA, 0xFA), "IMP", 2),
            ((0x80, 0x82, 0x89, 0xC2, 0xE2), "IMM", 2),
            ((0x04, 0x44, 0x64), "ZP0", 3),
            ((0x14, 0x34, 0x54, 0x74, 0xD4, 0xF4), "ZPX", 4),
            ((0x0C,), "ABS", 4),
            ((0x1C, 0x3C, 0x5C, 0x7C, 0xDC, 0xFC), "ABX", 4),
        ):
            for opcode in opcodes:
                for crossing in (False, True):
                    with self.subTest(opcode=opcode, crossing=crossing):
                        operands, target = self.prepare(mode, 0x42, crossing)
                        self.cpu.a = 0xA5
                        expected = cycles + int(mode == "ABX" and crossing)
                        self.assertEqual(self.execute(opcode, operands), expected)
                        self.assertEqual((self.cpu.a, self.cpu.x, self.cpu.y,
                                          self.cpu.status), (0xA5, 3, 5, 0x65))
                        self.assertEqual(self.bus.writes, [])
                        if target is not None:
                            self.assertEqual(self.bus.reads.count(target), 1)

    def test_lax_all_modes_and_indexed_read_timing(self):
        for opcode, mode, base in (
            (0xA3, "IZX", 6), (0xA7, "ZP0", 3), (0xAF, "ABS", 4),
            (0xB3, "IZY", 5), (0xB7, "ZPY", 4), (0xBF, "ABY", 4),
        ):
            for crossing in (False, True):
                with self.subTest(opcode=opcode, crossing=crossing):
                    operands, target = self.prepare(mode, 0x80, crossing)
                    extra = int(crossing and mode in ("IZY", "ABY"))
                    self.assertEqual(self.execute(opcode, operands), base + extra)
                    self.assertEqual((self.cpu.a, self.cpu.x), (0x80, 0x80))
                    self.assertEqual(self.cpu.status, 0xE5)
                    self.assertEqual(self.bus.reads.count(target), 1)
                    self.assertEqual(self.bus.writes, [])

    def test_sax_all_modes_preserve_flags_and_store_a_and_x(self):
        for opcode, mode, cycles in (
            (0x83, "IZX", 6), (0x87, "ZP0", 3),
            (0x8F, "ABS", 4), (0x97, "ZPY", 4),
        ):
            with self.subTest(opcode=opcode):
                operands, target = self.prepare(mode)
                self.cpu.a = 0xA5
                self.assertEqual(self.execute(opcode, operands), cycles)
                self.assertEqual(self.bus.writes, [(target, 1)])
                self.assertEqual(self.cpu.status, 0x65)
                self.assertEqual((self.cpu.a, self.cpu.x), (0xA5, 3))

    def test_composite_rmw_all_modes_flags_and_fixed_cycles(self):
        # base, old memory, old A, carry in, new memory, new A, new status
        vectors = (
            (0x00, 0x81, 0x10, 0, 0x02, 0x12, 0x65),  # SLO
            (0x20, 0x80, 0x03, 1, 0x01, 0x01, 0x65),  # RLA
            (0x40, 0x03, 0x01, 0, 0x01, 0x00, 0x67),  # SRE
            (0x60, 0x01, 0x7F, 0, 0x00, 0x80, 0xE4),  # RRA
            (0xC0, 0x00, 0x80, 0, 0xFF, 0x80, 0xE4),  # DCP
            (0xE0, 0xFF, 0x80, 1, 0x00, 0x80, 0xA5),  # ISC
        )
        for base, value, a, carry, memory, result, status in vectors:
            for suffix, mode, cycles in (
                (3, "IZX", 8), (7, "ZP0", 5), (15, "ABS", 6),
                (19, "IZY", 8), (23, "ZPX", 6),
                (27, "ABY", 7), (31, "ABX", 7),
            ):
                for crossing in (False, True):
                    opcode = base + suffix
                    with self.subTest(opcode=opcode, crossing=crossing):
                        operands, target = self.prepare(mode, value, crossing)
                        self.cpu.a = a
                        self.cpu.status = 0x64 | carry
                        self.assertEqual(self.execute(opcode, operands), cycles)
                        self.assertEqual(self.cpu.a, result)
                        self.assertEqual(self.cpu.status, status)
                        self.assertEqual(self.bus.memory[target], memory)
                        self.assertEqual(self.bus.reads.count(target), 1)
                        self.assertEqual((self.cpu.x, self.cpu.y), (3, 5))

    def test_unofficial_sbc_matches_binary_borrow_and_overflow(self):
        operands, _ = self.prepare("IMM", 1)
        self.cpu.a = 0x80
        self.assertEqual(self.execute(0xEB, operands), 2)
        self.assertEqual(self.cpu.a, 0x7F)
        self.assertEqual(self.cpu.status, 0x65)

    def test_unimplemented_opcode_reports_its_location(self):
        self.cpu.pc = 0x8000
        self.bus.memory[0x8000] = 0x8B  # Unstable XAA is outside this support set.
        with self.assertRaisesRegex(NotImplementedError, r"\$8B.*\$8000"):
            self.cpu.clock()
