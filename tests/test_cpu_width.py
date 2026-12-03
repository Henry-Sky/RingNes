"""Hardware boundary regressions using a strict, unmirrored 64 KiB bus."""

import contextlib
import io
import unittest

from cpu import Cpu6502
from utils import FLAGS


class StrictBus:
    def __init__(self):
        self.memory = bytearray(65536)
        self.writes = []

    def cpuRead(self, addr, readonly=False):
        assert 0 <= addr <= 0xFFFF, addr
        return self.memory[addr]

    def cpuWrite(self, addr, data):
        assert 0 <= addr <= 0xFFFF, addr
        assert 0 <= data <= 0xFF, data
        self.writes.append((addr, data))
        self.memory[addr] = data


class CpuWidthTests(unittest.TestCase):
    def setUp(self):
        self.bus = StrictBus()
        self.cpu = Cpu6502()
        self.cpu.connectBus(self.bus)

    def step(self, program, pc=0x8000):
        self.cpu.pc = pc
        for offset, value in enumerate(program):
            self.bus.memory[(pc + offset) & 0xFFFF] = value
        with contextlib.redirect_stdout(io.StringIO()):
            for clocks in range(1, 33):
                self.cpu.clock()
                if self.cpu.complete():
                    return clocks
        self.fail("CPU instruction did not complete")

    def flag(self, flag):
        return bool(self.cpu.status & flag.value)

    def test_register_assignment_wraps_immediately(self):
        for name in ("a", "x", "y", "status", "stkp", "pc"):
            mask = 0xFFFF if name == "pc" else 0xFF
            for value, expected in ((-1, mask), (mask + 1, 0),
                                    (mask * 2 + 2, 0)):
                with self.subTest(name=name, value=value):
                    setattr(self.cpu, name, value)
                    self.assertEqual(getattr(self.cpu, name), expected)
                    self.assertIs(type(getattr(self.cpu, name)), int)
        self.cpu.a = 255
        self.assertEqual(self.cpu.a + 1, 256)  # Intermediate values retain carry.

    def test_increment_and_decrement_flags_after_wrap(self):
        for opcode, name, initial, result in (
            (0xE8, "x", 0xFF, 0), (0xC8, "y", 0xFF, 0),
            (0xCA, "x", 0, 0xFF), (0x88, "y", 0, 0xFF),
            (0xCA, "x", 1, 0), (0x88, "y", 1, 0),
        ):
            with self.subTest(opcode=opcode, initial=initial):
                setattr(self.cpu, name, initial)
                self.cpu.status = FLAGS.C.value | FLAGS.V.value
                self.step([opcode])
                self.assertEqual(getattr(self.cpu, name), result)
                self.assertEqual(self.flag(FLAGS.Z), result == 0)
                self.assertEqual(self.flag(FLAGS.N), result >= 128)
                self.assertTrue(self.flag(FLAGS.C))
                self.assertTrue(self.flag(FLAGS.V))

    def test_adc_and_sbc_keep_carry_borrow_and_signed_overflow(self):
        values = (0, 1, 0x7F, 0x80, 0xFE, 0xFF)
        for opcode in (0x69, 0xE9):
            for a in values:
                for operand in values:
                    for carry in (0, 1):
                        with self.subTest(opcode=opcode, a=a,
                                          operand=operand, carry=carry):
                            self.cpu.a = a
                            self.cpu.status = carry
                            self.step([opcode, operand])
                            signed_a = a if a < 128 else a - 256
                            signed_b = operand if operand < 128 else operand - 256
                            if opcode == 0x69:
                                total = a + operand + carry
                                signed = signed_a + signed_b + carry
                                expected_carry = total > 255
                            else:
                                total = a - operand - (1 - carry)
                                signed = signed_a - signed_b - (1 - carry)
                                expected_carry = total >= 0
                            result = total % 256
                            self.assertEqual(self.cpu.a, result)
                            self.assertEqual(self.flag(FLAGS.C), expected_carry)
                            self.assertEqual(self.flag(FLAGS.V),
                                             not -128 <= signed <= 127)
                            self.assertEqual(self.flag(FLAGS.Z), result == 0)
                            self.assertEqual(self.flag(FLAGS.N), result >= 128)

    def test_shift_and_rotate_preserve_outgoing_carry(self):
        # accumulator opcode, memory opcode, input, carry in, result, carry out
        for acc, memory, value, carry, result, outgoing in (
            (0x0A, 0x06, 0x80, 0, 0, True),
            (0x0A, 0x06, 0xFF, 0, 0xFE, True),
            (0x2A, 0x26, 0x80, 1, 1, True),
            (0x2A, 0x26, 0x7F, 0, 0xFE, False),
            (0x4A, 0x46, 1, 0, 0, True),
            (0x6A, 0x66, 1, 1, 0x80, True),
        ):
            for opcode in (acc, memory):
                with self.subTest(opcode=opcode, value=value):
                    self.cpu.a = value
                    self.bus.memory[0x10] = value
                    self.cpu.status = carry
                    self.step([opcode] if opcode == acc else [opcode, 0x10])
                    actual = self.cpu.a if opcode == acc else self.bus.memory[0x10]
                    self.assertEqual(actual, result)
                    self.assertEqual(self.flag(FLAGS.C), outgoing)
                    self.assertEqual(self.flag(FLAGS.Z), result == 0)
                    self.assertEqual(self.flag(FLAGS.N), result >= 128)

    def test_stack_push_and_pull_wrap_within_page_one(self):
        self.cpu.stkp = 0
        self.cpu.a = 0x42
        self.step([0x48])
        self.assertEqual(self.bus.writes, [(0x100, 0x42)])
        self.assertEqual(self.cpu.stkp, 0xFF)
        self.cpu.a = 0
        self.step([0x68])
        self.assertEqual(self.cpu.a, 0x42)
        self.assertEqual(self.cpu.stkp, 0)

    def test_jsr_and_rts_wrap_pc_and_stack(self):
        self.cpu.stkp = 0
        self.step([0x20, 0x34, 0x12], pc=0xFFFE)
        self.assertEqual(self.cpu.pc, 0x1234)
        self.assertEqual(self.bus.writes, [(0x100, 0), (0x1FF, 0)])
        self.step([0x60], pc=0x1234)
        self.assertEqual(self.cpu.pc, 1)
        self.assertEqual(self.cpu.stkp, 0)
        self.cpu.stkp = 0xFD
        self.bus.memory[0x1FE:0x200] = b"\xff\xff"
        self.step([0x60])
        self.assertEqual(self.cpu.pc, 0)

    def test_immediate_and_absolute_operands_wrap_pc(self):
        self.step([0xA9, 0x42], pc=0xFFFF)
        self.assertEqual((self.cpu.a, self.cpu.pc), (0x42, 1))
        self.bus.memory[0x1234] = 0x55
        self.step([0xAD, 0x34, 0x12], pc=0xFFFE)
        self.assertEqual((self.cpu.a, self.cpu.pc), (0x55, 1))

    def test_indexed_addresses_wrap_to_16_bits(self):
        self.cpu.x = self.cpu.y = 1
        self.bus.memory[0] = 0x42
        for opcode in (0xBD, 0xB9):
            with self.subTest(opcode=opcode):
                self.assertEqual(self.step([opcode, 0xFF, 0xFF]), 5)
                self.assertEqual(self.cpu.a, 0x42)
        self.bus.memory[0x10:0x12] = b"\xff\xff"
        self.assertEqual(self.step([0xB1, 0x10]), 6)
        self.assertEqual(self.cpu.a, 0x42)

    def test_zero_page_pointer_high_byte_wraps(self):
        self.bus.memory[0xFF] = 0x34
        self.bus.memory[0] = 0x12
        self.bus.memory[0x1234] = 0x42
        self.cpu.x = self.cpu.y = 0
        for opcode in (0xA1, 0xB1):
            with self.subTest(opcode=opcode):
                self.step([opcode, 0xFF])
                self.assertEqual(self.cpu.a, 0x42)

    def test_all_branches_wrap_pc_and_count_page_crossing(self):
        for opcode, status in ((0x90, 0), (0xB0, 1), (0xF0, 2),
                               (0xD0, 0), (0x30, 0x80), (0x10, 0),
                               (0x50, 0), (0x70, 0x40)):
            with self.subTest(opcode=opcode):
                self.cpu.status = status
                self.assertEqual(self.step([opcode, 0xFE], pc=0xFFFF), 4)
                self.assertEqual(self.cpu.pc, 0xFFFF)

    def test_plp_and_rti_ignore_stacked_break_flag(self):
        self.cpu.stkp = 0xFF
        self.bus.memory[0x100] = 0xFF
        self.step([0x28])
        self.assertEqual(self.cpu.status, 0xEF)
        self.cpu.stkp = 0xFE
        self.bus.memory[0x1FF] = 0x10
        self.bus.memory[0x100:0x102] = b"\x34\x12"
        self.step([0x40])
        self.assertEqual(self.cpu.pc, 0x1234)
        self.assertEqual(self.cpu.status, 0x20)
        self.assertEqual(self.cpu.stkp, 1)

    def test_interrupt_stack_wraps_without_touching_other_pages(self):
        self.bus.memory[0xFFFA:0xFFFC] = b"\x34\x12"
        self.cpu.pc = 0xFFFF
        self.cpu.stkp = 0
        self.cpu.nmi()
        self.assertEqual(self.cpu.pc, 0x1234)
        self.assertEqual([addr for addr, _ in self.bus.writes],
                         [0x100, 0x1FF, 0x1FE])
        self.assertEqual(self.cpu.stkp, 0xFD)

    def test_irq_and_nmi_stack_the_original_interrupt_mask(self):
        for method in ("irq", "nmi"):
            for masked in (False, True):
                with self.subTest(method=method, masked=masked):
                    bus = StrictBus()
                    cpu = Cpu6502()
                    cpu.connectBus(bus)
                    cpu.pc, cpu.stkp = 0x4567, 0xFD
                    original = 0x79 | (FLAGS.I.value if masked else 0)
                    cpu.status = original
                    bus.memory[0xFFFA:0xFFFC] = bytes([0x34, 0x12])
                    bus.memory[0xFFFE:] = bytes([0x78, 0x56])
                    getattr(cpu, method)()
                    if method == "irq" and masked:
                        self.assertEqual(bus.writes, [])
                        self.assertEqual((cpu.pc, cpu.stkp), (0x4567, 0xFD))
                        self.assertEqual(cpu.status, original)
                    else:
                        self.assertEqual(bus.memory[0x1FD:0x1FF],
                                         bytes([0x45, 0]))
                        self.assertEqual(bus.memory[0x1FC], 0x67)
                        self.assertEqual(bus.memory[0x1FB], original & ~0x10)
                        self.assertTrue(cpu.status & FLAGS.I.value)
                        self.assertEqual(cpu.pc,
                                         0x5678 if method == "irq" else 0x1234)

    def test_brk_pushes_wrapped_return_address(self):
        self.cpu.stkp = 0
        self.bus.memory[0xFFFE] = 0x34
        # The opcode at $FFFF doubles as the interrupt vector high byte.
        self.step([0x00], pc=0xFFFF)
        self.assertEqual(self.bus.writes[:2], [(0x100, 0), (0x1FF, 1)])
        self.assertEqual(self.cpu.pc, 0x0034)
