import unittest

from controller import Button, StandardController


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.pad = StandardController()

    def latch(self, value):
        self.pad.set_buttons(value)
        self.pad.write_strobe(1)
        self.pad.write_strobe(0)

    def test_every_button_combination_is_serialized_lsb_first(self):
        for value in range(256):
            with self.subTest(value=value):
                self.latch(value)
                self.assertEqual([self.pad.read() for _ in range(8)],
                                 [(value >> bit) & 1 for bit in range(8)])
                self.assertEqual([self.pad.read() for _ in range(12)], [1] * 12)

    def test_high_strobe_returns_live_a_without_advancing(self):
        self.pad.write_strobe(1)
        self.pad.set_buttons(Button.B)
        self.assertEqual([self.pad.read() for _ in range(12)], [0] * 12)
        self.pad.set_buttons(Button.A | Button.START)
        self.assertEqual([self.pad.read() for _ in range(12)], [1] * 12)
        self.pad.write_strobe(0)
        self.assertEqual([self.pad.read() for _ in range(4)], [1, 0, 0, 1])

    def test_button_changes_do_not_modify_frozen_report(self):
        self.latch(Button.A | Button.RIGHT)
        self.assertEqual(self.pad.read(), 1)
        self.pad.set_buttons(Button.B)
        self.assertEqual([self.pad.read() for _ in range(7)], [0] * 6 + [1])
        self.pad.write_strobe(1)
        self.pad.write_strobe(0)
        self.assertEqual([self.pad.read() for _ in range(8)], [0, 1] + [0] * 6)

    def test_repeated_low_writes_do_not_reload_or_restart_report(self):
        self.latch(Button.A | Button.SELECT)
        self.assertEqual(self.pad.read(), 1)
        self.pad.set_buttons(0xFF)
        self.pad.write_strobe(0)
        self.pad.write_strobe(2)
        self.assertEqual([self.pad.read() for _ in range(7)], [0, 1] + [0] * 5)

    def test_only_strobe_bit_zero_is_used(self):
        self.pad.set_buttons(Button.B)
        self.pad.write_strobe(0xFF)
        self.assertEqual(self.pad.read(), 0)
        self.pad.write_strobe(0xFE)
        self.assertEqual([self.pad.read() for _ in range(2)], [0, 1])

    def test_debug_reads_do_not_consume_serial_bits(self):
        self.latch(0xAA)
        for bit in [0, 1] * 4 + [1, 1]:
            self.assertEqual(self.pad.read(readonly=True), bit)
            self.assertEqual(self.pad.read(readonly=True), bit)
            self.assertEqual(self.pad.read(), bit)

    def test_reset_reinitializes_protocol_and_preserves_live_buttons(self):
        self.latch(Button.A)
        self.pad.read()
        self.pad.reset()
        self.assertEqual(self.pad.buttons, Button.A)
        self.assertEqual(self.pad.read(), 0)
        self.pad.write_strobe(1)
        self.assertEqual(self.pad.read(), 1)

    def test_button_storage_keeps_eight_bits_and_raw_opposites(self):
        self.latch(0x1FF)
        self.assertEqual(self.pad.buttons, 0xFF)
        self.assertEqual([self.pad.read() for _ in range(8)], [1] * 8)
