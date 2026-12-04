"""NTSC register/frame timing tests, without waveforms or an audio device."""

import unittest

from apu import Apu2A03


class ApuTests(unittest.TestCase):
    apu_class = Apu2A03

    def setUp(self):
        self.apu = self.apu_class()
        self.advance(3)  # Complete the initial deterministic reset write.

    def advance(self, count):
        for _ in range(count):
            self.apu.clock()

    def test_power_up_is_silent_and_frame_irq_enabled(self):
        apu = self.apu_class()
        self.assertEqual(apu.enabled, 0)
        self.assertEqual(apu.length_counters, (0, 0, 0, 0))
        self.assertEqual(apu.read_status(), 0)
        self.assertFalse(apu.five_step)
        self.assertFalse(apu.irq_inhibit)
        self.assertFalse(apu.irq)

    def test_register_address_and_data_widths(self):
        self.apu.cpu_write(0x14000, -1)
        self.assertEqual(self.apu.snapshot()['registers'][0], 255)
        self.apu.cpu_write(0x4004, (1 << 100) + 0x42)
        self.assertEqual(self.apu.snapshot()['registers'][4], 0x42)
        self.apu.cpu_write(0x4015, 0xFF)
        self.assertEqual(self.apu.enabled, 0x1F)
        self.apu.cpu_write(0x4017, 0xFF)
        self.assertEqual(self.apu.snapshot()['registers'][0x17], 0xC0)

    def test_unused_and_non_apu_addresses_do_not_create_registers(self):
        before = self.apu.snapshot()
        for addr in (0x4009, 0x400D, 0x4014, 0x4016, 0x4018, 0x8000):
            self.apu.cpu_write(addr, 0xFF)
        self.assertEqual(self.apu.snapshot(), before)

    def test_every_length_table_entry_and_each_channel_status(self):
        expected = (10, 254, 20, 2, 40, 4, 80, 6, 160, 8, 60, 10, 14,
                    12, 26, 14, 12, 16, 24, 18, 48, 20, 96, 22, 192,
                    24, 72, 26, 16, 28, 32, 30)
        for channel in range(4):
            self.apu.cpu_write(0x4015, 1 << channel)
            for index, length in enumerate(expected):
                self.apu.cpu_write(0x4003 + 4 * channel, index << 3)
                self.assertEqual(self.apu.length_counters[channel], length)
                self.assertEqual(self.apu.read_status(readonly=True), 1 << channel)

    def test_disabled_channels_cannot_reload_or_resume_old_length(self):
        for channel in range(4):
            bit = 1 << channel
            reg = 0x4003 + 4 * channel
            self.apu.cpu_write(reg, 0)
            self.assertEqual(self.apu.read_status(), 0)
            self.apu.cpu_write(0x4015, bit)
            self.assertEqual(self.apu.read_status(), 0)
            self.apu.cpu_write(reg, 0)
            self.assertEqual(self.apu.read_status(), bit)
            self.apu.cpu_write(0x4015, 0)
            self.assertEqual(self.apu.read_status(), 0)

    def test_four_step_events_and_irq_window_are_cpu_clocked(self):
        events = []
        previous = (0, 0)
        for cycle in range(1, 29831):
            self.apu.clock()
            current = (self.apu.quarter_frame_ticks, self.apu.half_frame_ticks)
            if current != previous:
                events.append((cycle, current))
                previous = current
            self.assertEqual(self.apu.frame_irq, cycle >= 29828)
        self.assertEqual(events, [(7457, (1, 0)), (14913, (2, 1)),
                                  (22371, (3, 1)), (29829, (4, 2))])
        self.assertEqual(self.apu.frame_cycle, 0)
        self.advance(7457)
        self.assertEqual(self.apu.quarter_frame_ticks, 5)

    def test_five_step_events_skip_fourth_step_and_never_set_irq(self):
        self.apu.cpu_write(0x4017, 0x80)
        self.advance(4)
        self.assertTrue(self.apu.five_step)
        self.assertEqual((self.apu.quarter_frame_ticks,
                          self.apu.half_frame_ticks), (1, 1))
        events = []
        previous = (1, 1)
        for cycle in range(1, 37283):
            self.apu.clock()
            current = (self.apu.quarter_frame_ticks, self.apu.half_frame_ticks)
            if current != previous:
                events.append((cycle, current))
                previous = current
            self.assertFalse(self.apu.irq)
        self.assertEqual(events, [(7457, (2, 1)), (14913, (3, 2)),
                                  (22371, (4, 2)), (37281, (5, 3))])
        self.assertEqual(self.apu.frame_cycle, 0)

    def test_4017_reset_delay_depends_on_write_phase(self):
        for parity, delay in ((0, 3), (1, 4)):
            with self.subTest(parity=parity):
                if self.apu.cpu_cycle % 2 != parity:
                    self.advance(1)
                self.apu.cpu_write(0x4017, 0x80)
                quarter = self.apu.quarter_frame_ticks
                for _ in range(delay - 1):
                    self.apu.clock()
                    self.assertEqual(self.apu.quarter_frame_ticks, quarter)
                self.apu.clock()
                self.assertEqual(self.apu.frame_cycle, 0)
                self.assertEqual(self.apu.quarter_frame_ticks, quarter + 1)

    def test_pending_4017_write_is_replaced_by_the_latest_write(self):
        self.apu.cpu_write(0x4017, 0x80)
        self.advance(1)
        self.apu.cpu_write(0x4017, 0)
        self.advance(3)
        self.assertFalse(self.apu.five_step)
        self.assertEqual(self.apu.frame_cycle, 0)
        self.assertEqual(self.apu.quarter_frame_ticks, 0)

    def test_irq_is_reasserted_on_all_three_end_cycles(self):
        self.advance(29827)
        for _ in range(3):
            self.apu.clock()
            self.assertEqual(self.apu.read_status(), 0x40)
            # A coincident set wins over a status read at this resolution.
            self.assertTrue(self.apu.irq)
        self.advance(1)
        self.assertEqual(self.apu.read_status(), 0x40)
        self.assertEqual(self.apu.read_status(), 0)
        self.assertFalse(self.apu.irq)

    def test_status_peek_has_no_side_effect_and_only_bit_five_is_open(self):
        self.advance(29831)
        before = self.apu.snapshot()
        self.assertEqual(self.apu.read_status(0xFF, readonly=True), 0x60)
        self.assertEqual(self.apu.snapshot(), before)
        self.assertEqual(self.apu.read_status(0xDF), 0x40)
        self.assertFalse(self.apu.frame_irq)

    def test_inhibit_clears_irq_immediately_and_blocks_future_irq(self):
        self.advance(29828)
        self.apu.cpu_write(0x4017, 0x40)
        self.assertFalse(self.apu.irq)
        self.advance(60000)
        self.assertFalse(self.apu.irq)

    def test_five_step_write_without_inhibit_does_not_ack_old_irq(self):
        self.advance(29831)
        self.apu.cpu_write(0x4017, 0x80)
        self.assertTrue(self.apu.frame_irq)
        self.advance(4 + 37282)
        self.assertTrue(self.apu.frame_irq)
        self.assertEqual(self.apu.read_status(), 0x40)
        self.assertFalse(self.apu.irq)

    def test_dmc_irq_source_survives_reads_but_enable_writes_ack_it(self):
        self.apu.dmc_irq = True  # Inject future DMC source; no sample engine yet.
        self.assertEqual(self.apu.read_status(), 0x80)
        self.assertTrue(self.apu.irq)
        self.apu.cpu_write(0x4010, 0x80)
        self.assertTrue(self.apu.irq)
        self.apu.cpu_write(0x4010, 0)
        self.assertFalse(self.apu.irq)
        self.apu.dmc_irq = True
        self.apu.cpu_write(0x4015, 0x10)
        self.assertFalse(self.apu.irq)
        self.assertEqual(self.apu.read_status(), 0)  # Not a fake active DMC.

    def test_lengths_decrement_only_on_half_frames_and_respect_halt(self):
        self.apu.cpu_write(0x4015, 0x0F)
        for channel, halt in enumerate((0x20, 0x20, 0x80, 0x20)):
            self.apu.cpu_write(0x4000 + channel * 4, halt)
            self.apu.cpu_write(0x4003 + channel * 4, 3 << 3)  # Length 2.
        self.advance(14913)
        self.assertEqual(self.apu.length_counters, (2, 2, 2, 2))
        for channel in range(4):
            self.apu.cpu_write(0x4000 + channel * 4, 0)
        self.advance(29829 - 14913)
        self.assertEqual(self.apu.length_counters, (1, 1, 1, 1))
        self.advance(29830 + 14913 - 29829)
        self.assertEqual(self.apu.length_counters, (0, 0, 0, 0))
        self.assertEqual(self.apu.read_status() & 0x0F, 0)

    def test_adjacent_4017_reset_does_not_double_clock_frame_units(self):
        for position, expected in ((7454, (1, 0, 2)), (14910, (2, 1, 1))):
            with self.subTest(position=position):
                self.setUp()
                self.apu.cpu_write(0x4015, 1)
                self.apu.cpu_write(0x4003, 3 << 3)
                self.advance(position)
                self.apu.cpu_write(0x4017, 0x80)
                self.advance(4)
                self.assertEqual((self.apu.quarter_frame_ticks,
                                  self.apu.half_frame_ticks,
                                  self.apu.length_counters[0]), expected)

    def test_warm_reset_clears_activity_and_retains_frame_mode(self):
        self.apu.cpu_write(0x4017, 0xC0)
        self.advance(4)
        self.apu.cpu_write(0x4015, 15)
        self.apu.cpu_write(0x4003, 0)
        self.apu.dmc_irq = self.apu.frame_irq = True
        self.apu.reset()
        self.assertTrue(self.apu.five_step)
        self.assertFalse(self.apu.irq_inhibit)
        self.assertFalse(self.apu.irq)
        self.assertEqual(self.apu.read_status(), 0)
        self.advance(3)
        self.assertEqual((self.apu.quarter_frame_ticks,
                          self.apu.half_frame_ticks), (1, 1))

    def test_snapshot_register_storage_is_immutable(self):
        snapshot = self.apu.snapshot()
        self.apu.cpu_write(0x4000, 0xFF)
        self.assertEqual(snapshot['registers'][0], 0)
