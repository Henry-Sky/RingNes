"""Python bus mapping and CPU-slot clocking for the first APU milestone."""

import unittest
from unittest.mock import Mock, patch

from bus import Bus
from controller import StandardController


class BusApuTests(unittest.TestCase):
    def setUp(self):
        self.bus = Bus()

    def test_apu_writes_mask_at_bus_boundary_and_unused_addresses_are_ignored(self):
        self.bus.cpuWrite(0x14000, 0x1FF)
        self.assertEqual(self.bus.apu.snapshot()['registers'][0], 255)
        for addr in (0x4009, 0x400D):
            self.bus.cpuWrite(addr, 0xFF)
            self.assertEqual(self.bus.apu.snapshot()['registers'][addr - 0x4000], 0)
        self.bus.cpuWrite(0x4015, 1)
        self.bus.cpuWrite(0x4003, 0)
        self.assertEqual(self.bus.cpuRead(0x4015, True), 1)

    def test_write_only_register_reads_return_open_bus_without_debug_side_effects(self):
        for addr in (0x4000, 0x4003, 0x4009, 0x4010, 0x4013, 0x4014):
            self.bus.cpuWrite(0x100, 0xA5)
            self.assertEqual(self.bus.cpuRead(addr, True), 0xA5)
            self.assertEqual(self.bus.cpuRead(addr, False), 0xA5)
            self.assertEqual(self.bus.cpu_data_latch, 0xA5)

    def test_4015_is_internal_and_preserves_the_external_bus_latch(self):
        cart = Mock()
        self.bus._Bus__cart = cart
        self.bus.cpuWrite(0x4015, 1)
        self.bus.cpuWrite(0x4003, 0)
        self.bus.cpuWrite(0x4010, 0x20)
        self.bus.apu.frame_irq = True
        self.assertEqual(self.bus.cpuRead(0x4015, True), 0x61)
        self.assertTrue(self.bus.apu.frame_irq)
        self.assertEqual(self.bus.cpuRead(0x4015, False), 0x61)
        self.assertFalse(self.bus.apu.frame_irq)
        self.assertEqual(self.bus.cpuRead(0x4015, False), 0x21)
        self.assertEqual(self.bus.cpu_data_latch, 0x20)
        cart.cpuRead.assert_not_called()
        cart.cpuWrite.assert_not_called()

    def test_4017_write_controls_apu_but_read_keeps_second_controller(self):
        self.bus.controllers[1] = StandardController()
        self.bus.controllers[1].set_buttons(1)
        self.bus.cpuWrite(0x4016, 1)
        self.bus.cpuWrite(0x4016, 0)
        self.bus.cpuWrite(0x4017, 0xC0)
        self.assertTrue(self.bus.apu.irq_inhibit)
        self.assertEqual(self.bus.apu.snapshot()['registers'][0x17], 0xC0)
        self.assertEqual(self.bus.cpuRead(0x4017, False), 0xC1)
        self.assertEqual(self.bus.cpuRead(0x4017, False), 0xC0)

    def test_apu_clocks_once_per_three_ppu_dots_even_during_dma(self):
        with (patch.object(self.bus.ppu, 'clock'),
              patch.object(self.bus.cpu, 'clock') as cpu_clock):
            for _ in range(9):
                self.bus.clock()
            self.assertEqual(self.bus.apu.cpu_cycle, 3)
            self.assertEqual(cpu_clock.call_count, 3)
            cpu_clock.reset_mock()
            self.bus.cpuWrite(0x4014, 2)
            dots = 0
            while self.bus.dma_transfer:
                self.bus.clock()
                dots += 1
            cpu_clock.assert_not_called()
            self.assertEqual(self.bus.apu.cpu_cycle, 3 + (dots + 2) // 3)
            self.assertIn(self.bus.apu.cpu_cycle - 3, (513, 514))

    def test_bus_reset_silences_apu_and_resets_its_clock_phase(self):
        self.bus.cpuWrite(0x4017, 0xC0)
        self.bus.cpuWrite(0x4015, 1)
        self.bus.cpuWrite(0x4003, 0)
        self.bus.reset()
        self.assertEqual(self.bus.apu.length_counters, (0, 0, 0, 0))
        self.assertEqual(self.bus.apu.cpu_cycle, 0)
        self.assertFalse(self.bus.apu.irq)
        self.assertTrue(self.bus.apu.five_step)
        self.assertFalse(self.bus.apu.irq_inhibit)
