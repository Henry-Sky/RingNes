import unittest
from unittest.mock import patch

from bus import Bus


class BusTests(unittest.TestCase):
    def setUp(self):
        self.bus = Bus()

    def test_ram_endpoints_and_all_mirrors(self):
        for base in (0, 0x7FF):
            for mirror in (0, 0x800, 0x1000, 0x1800):
                with self.subTest(base=base, mirror=mirror):
                    self.bus.cpuWrite(base + mirror, 0x5A)
                    for read_mirror in (0, 0x800, 0x1000, 0x1800):
                        self.assertEqual(
                            self.bus.cpuRead(base + read_mirror, True), 0x5A)

    def test_cpu_bus_masks_address_and_data(self):
        self.bus.cpuWrite(0x10000, 0x1FF)
        self.assertEqual(self.bus.cpuRead(0, True), 0xFF)
        self.bus.cpuWrite(-0x10000, -1)
        self.assertEqual(self.bus.cpuRead(0x10000, True), 0xFF)

    def test_nmi_waits_for_the_current_instruction_to_finish(self):
        self.bus.cpuWrite(0x100, 0xA9)
        self.bus.cpuWrite(0x101, 0x42)
        self.bus.cpu.pc = 0x100
        self.bus.cpu.stkp = 0xFD
        self.bus.clock()  # Start a two-cycle LDA, leaving one cycle pending.
        self.assertFalse(self.bus.cpu.complete())
        self.bus.ppu.nmi = True
        for _ in range(3):
            self.bus.clock()
        self.assertTrue(self.bus.cpu.complete())
        self.assertEqual(self.bus.cpu.pc, 0x102)
        self.assertEqual(self.bus.cpu.stkp, 0xFD)
        for _ in range(3):
            self.bus.clock()
        self.assertEqual(self.bus.cpu.stkp, 0xFA)
        self.assertEqual(self.bus.cpuRead(0x1FD, True), 1)
        self.assertEqual(self.bus.cpuRead(0x1FC, True), 2)

    def test_nmi_during_dma_is_latched_until_cpu_resumes(self):
        self.bus.cpu.pc = 0x100
        self.bus.cpu.stkp = 0xFD
        self.bus.cpuWrite(0x4014, 2)
        self.bus.ppu.nmi = True
        with patch.object(self.bus.ppu, "clock"):
            for _ in range(1600):
                self.bus.clock()
                if not self.bus.dma_transfer:
                    break
            self.assertFalse(self.bus.dma_transfer)
            self.assertFalse(self.bus.ppu.nmi)
            self.assertEqual(self.bus.cpu.stkp, 0xFD)
            for _ in range(3):
                self.bus.clock()
        self.assertEqual(self.bus.cpu.stkp, 0xFA)
        self.assertEqual(self.bus.cpuRead(0x1FD, True), 1)
        self.assertEqual(self.bus.cpuRead(0x1FC, True), 0)

    def test_dma_transfers_256_bytes_then_wraps_and_releases_cpu(self):
        # Test both alignment phases without PPU rendering or CPU execution.
        for alignment in (0, 3):
            with self.subTest(alignment=alignment):
                bus = Bus()
                with (patch.object(bus.ppu, "clock"),
                      patch.object(bus.cpu, "clock") as cpu_clock):
                    for _ in range(alignment):
                        bus.clock()
                    cpu_clock.reset_mock()
                    for i in range(256):
                        bus.cpuWrite(0x200 + i, i)
                    bus.ppu.oam_addr = 0xF0
                    bus.cpuWrite(0x4014, 0x102)
                    clocks = 0
                    while bus.dma_transfer and clocks < 1600:
                        bus.clock()
                        clocks += 1
                    self.assertFalse(bus.dma_transfer)
                    cpu_clock.assert_not_called()
                    self.assertIn((clocks + 2) // 3, (513, 514))
                    self.assertEqual(bus.dma_addr, 0)
                    self.assertEqual(bus.ppu.oam_addr, 0xF0)
                    for i in range(256):
                        self.assertEqual(bus.ppu.read_oam_byte(0xF0 + i), i)
                    for _ in range(3):
                        bus.clock()
                    cpu_clock.assert_called_once()
