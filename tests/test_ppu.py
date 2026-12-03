import unittest
from unittest.mock import patch

from ppu import Ppu2c02


class PpuWidthTests(unittest.TestCase):
    def setUp(self):
        self.ppu = Ppu2c02()

    def test_vram_registers_keep_15_bits(self):
        for name in ("vram_addr", "tram_addr"):
            setattr(self.ppu, name, 0x7FFF)
            self.assertEqual(getattr(self.ppu, name), 0x7FFF)
            setattr(self.ppu, name, getattr(self.ppu, name) + 1)
            self.assertEqual(getattr(self.ppu, name), 0)
            setattr(self.ppu, name, -1)
            self.assertEqual(getattr(self.ppu, name), 0x7FFF)

    def test_reset_discards_pending_frame_and_nmi(self):
        self.ppu.frame_complete = True
        self.ppu.nmi = True
        self.ppu.reset()
        self.assertFalse(self.ppu.frame_complete)
        self.assertFalse(self.ppu.nmi)

    def test_ppudata_increment_uses_control_bit_two(self):
        for control, increment in ((0, 1), (0x80, 1), (0x04, 32), (0x84, 32)):
            for reading in (False, True):
                with self.subTest(control=control, reading=reading):
                    self.ppu.cpuWrite(0, control)
                    self.ppu.vram_addr = 0x7FFF
                    if reading:
                        self.ppu.cpuRead(7, False)
                    else:
                        self.ppu.cpuWrite(7, 0x1FF)
                    self.assertEqual(self.ppu.vram_addr, increment - 1)

    def test_ppu_memory_address_and_data_widths(self):
        self.ppu.ppuWrite(0x4000, 0x1FF)
        self.assertEqual(self.ppu.ppuRead(0), 0xFF)
        self.ppu.ppuWrite(0x1000, 0x42)
        self.assertEqual(self.ppu.ppuRead(0), 0xFF)
        self.assertEqual(self.ppu.ppuRead(0x5000), 0x42)

    def test_palette_masks_six_bits_and_mirrors(self):
        self.ppu.ppuWrite(0x3F18, 0xFF)
        self.assertEqual(self.ppu.ppuRead(0x3F08), 0x3F)
        self.ppu.cpuWrite(1, 1)
        self.assertEqual(self.ppu.ppuRead(0x3F18), 0x30)
        self.ppu.cpuWrite(1, 0x80)
        self.assertEqual(self.ppu.ppuRead(0x3F08), 0x3F)

    def test_scroll_field_writes_preserve_neighboring_bits(self):
        self.ppu.tram_addr = 0x7FFF
        self.ppu.cpuWrite(0, 0)
        self.assertEqual(self.ppu.tram_addr, 0x73FF)
        self.ppu.cpuWrite(5, 0x15)  # coarse X=2, fine X=5
        self.assertEqual(self.ppu.fine_x, 5)
        self.assertEqual(self.ppu.tram_addr, 0x73E2)
        self.ppu.cpuWrite(5, 0x2B)  # coarse Y=5, fine Y=3
        self.assertEqual(self.ppu.tram_addr, 0x30A2)
        self.assertEqual(self.ppu.address_latch, 0)

    def test_ppuaddr_high_write_clears_internal_bit_fourteen(self):
        self.ppu.tram_addr = 0x7FFF
        self.ppu.cpuWrite(6, 0xFF)
        self.assertEqual(self.ppu.tram_addr, 0x3FFF)
        self.ppu.cpuWrite(6, 0x1AB)
        self.assertEqual(self.ppu.vram_addr, 0x3FAB)

    def test_oam_byte_access_wraps_without_aliasing_sprites(self):
        self.ppu.cpuWrite(3, 0x1FF)
        self.ppu.cpuWrite(4, 0x142)
        self.assertEqual(self.ppu.oam_addr, 0)
        self.assertEqual(self.ppu.OAM[63].x, 0x42)
        self.assertEqual(self.ppu.OAM[0].x, 0)
        self.ppu.cpuWrite(4, 0x177)
        self.assertEqual(self.ppu.OAM[0].y, 0x77)
        self.ppu.cpuWrite(3, 0)
        self.assertEqual(self.ppu.cpuRead(4, False), 0x77)
        self.assertEqual(self.ppu.oam_addr, 0)

    def test_shifters_discard_bits_after_shifting(self):
        self.ppu.cpuWrite(1, 0x18)
        self.ppu.bg_shifter_pattern_lo = 0x8001
        self.ppu.bg_shifter_attrib_hi = 0x8001
        self.ppu.sprite_count = 1
        self.ppu.sprite_shifter_pattern_lo[0] = 0x80
        self.ppu.sprite_shifter_pattern_hi[0] = 0x81
        # Cycle 2 shifts once without reloading the background registers.
        with patch.object(self.ppu, "ppuRead", return_value=0):
            for _ in range(3):
                self.ppu.clock()
        self.assertEqual(self.ppu.bg_shifter_pattern_lo, 2)
        self.assertEqual(self.ppu.bg_shifter_attrib_hi, 2)
        self.assertEqual(self.ppu.sprite_shifter_pattern_lo[0], 0)
        self.assertEqual(self.ppu.sprite_shifter_pattern_hi[0], 2)

    def test_attribute_quadrant_is_selected_before_truncation(self):
        self.ppu.vram_addr = (2 << 5) | 2
        with patch.object(self.ppu, "ppuRead", return_value=0xC0):
            for _ in range(4):
                self.ppu.clock()
        self.assertEqual(self.ppu.bg_next_tile_attrib, 3)

    def test_mask_changes_apply_on_the_next_dot(self):
        self.ppu._Ppu2c02__cycle = 2
        self.ppu.bg_shifter_pattern_lo = 0x8001
        self.ppu.clock()
        self.assertEqual(self.ppu.bg_shifter_pattern_lo, 0x8001)
        self.ppu.cpuWrite(1, 0x08)
        self.ppu.clock()
        self.assertEqual(self.ppu.bg_shifter_pattern_lo, 2)
        self.ppu.cpuWrite(1, 0)
        self.ppu.clock()
        self.assertEqual(self.ppu.bg_shifter_pattern_lo, 2)

    def test_control_change_between_pattern_plane_fetches_is_observed(self):
        self.ppu._Ppu2c02__cycle = 5
        self.ppu.bg_next_tile_id = 0x0A
        self.ppu.vram_addr = 0x3000
        with patch.object(self.ppu, 'ppuRead', return_value=0) as read:
            self.ppu.clock()  # Low plane: table 0, fine Y 3.
            self.ppu.clock()
            self.ppu.cpuWrite(0, 0x10)
            self.ppu.clock()  # High plane: newly selected table 1.
        addresses = [call.args[0] for call in read.call_args_list]
        self.assertIn(0x00A3, addresses)
        self.assertIn(0x10AB, addresses)

    def test_pattern_fetch_uses_selected_table_and_fine_y(self):
        self.ppu.cpuWrite(0, 0x10)
        self.ppu.bg_next_tile_id = 0xAB
        self.ppu.vram_addr = 0x5000
        with patch.object(self.ppu, "ppuRead", return_value=0) as read:
            for _ in range(8):
                self.ppu.clock()
        addresses = [call.args[0] for call in read.call_args_list]
        self.assertIn(0x1AB5, addresses)
        self.assertIn(0x1ABD, addresses)

    def test_palette_read_uses_external_address_and_refills_buffer(self):
        self.ppu.ppuWrite(0x2F00, 0x42)
        self.ppu.ppuWrite(0x3F00, 0x23)
        self.ppu.vram_addr = 0x7F00
        self.assertEqual(self.ppu.cpuRead(7, False), 0x23)
        self.ppu.vram_addr = 0x2000
        self.assertEqual(self.ppu.cpuRead(7, False), 0x42)

    def test_prerender_clears_status_flags(self):
        self.ppu._Ppu2c02__scanline = -1
        self.ppu._Ppu2c02__cycle = 1
        self.ppu._Ppu2c02__status = 0xE0
        self.ppu.clock()
        self.assertEqual(self.ppu.cpuRead(2, True), 0)

    def test_sprite_selection_copies_oam_before_counting_down_x(self):
        self.ppu.cpuWrite(1, 0x10)
        self.ppu.OAM[0].x = 5
        self.ppu._Ppu2c02__cycle = 257
        self.ppu.clock()
        self.assertEqual(self.ppu.spriteScanline[0].x, 5)
        self.ppu.spriteScanline[0].x -= 1
        self.assertEqual(self.ppu.OAM[0].x, 5)

    def test_scroll_y_wraps_coarse_y_29_and_31(self):
        for coarse_y, nametable in ((29, 0x0800), (31, 0)):
            with self.subTest(coarse_y=coarse_y):
                ppu = Ppu2c02()
                ppu.cpuWrite(1, 0x08)
                ppu.vram_addr = 0x7000 | (coarse_y << 5)
                with patch.object(ppu, "ppuRead", return_value=0):
                    for _ in range(257):
                        ppu.clock()
                self.assertEqual(ppu.vram_addr & 0x7BE0, nametable)
