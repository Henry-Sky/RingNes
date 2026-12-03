"""PPU behavior and regressions for the defects identified in the review.

Phase injection isolates a hardware event without clocking from power-on.
Assertions check observable registers, memory, pixels or fetch addresses.
"""

import unittest
from unittest.mock import patch

from Mapper.mapper import Mapper
from ppu import OamEntry, Ppu2c02
from mirroring import Mirroring
from framebuffer import Pixel


class StubCartridge:
    def __init__(self):
        self.mirror = Mirroring.HORIZONTAL
        self.mapper = Mapper(1, 0)

    def ppuRead(self, addr):
        return False, 0

    def ppuWrite(self, addr, data):
        return False

    def Mirror(self):
        return self.mirror

    def GetMapper(self):
        return self.mapper


class PpuFixture(unittest.TestCase):
    def setUp(self):
        self.ppu = Ppu2c02()
        self.cart = StubCartridge()
        self.ppu.connectCart(self.cart)

    def phase(self, line, dot):
        self.ppu._Ppu2c02__scanline = line
        self.ppu._Ppu2c02__cycle = dot

    def prepare_pixel(self, mask, dot=10, sprites=1):
        self.phase(20, dot)
        self.ppu.cpuWrite(1, mask)
        self.ppu.sprite_count = sprites
        self.ppu.GetColourFromPaletteRam = lambda pal, pixel: Pixel(pal, pixel, 0)
        for index in range(sprites):
            self.ppu.spriteScanline[index] = OamEntry(0, 0, index + 1, 0)
            # This dot shifts before sampling, so $40 becomes the visible $80.
            self.ppu.sprite_shifter_pattern_lo[index] = 0x40
            self.ppu.sprite_shifter_pattern_hi[index] = 0

    def pixel(self, x=9):
        color = self.ppu.GetScreen().GetPixel(x, 20)
        return color.red, color.green  # Palette and pixel encoded by the fixture.


class PpuBehaviorTests(PpuFixture):
    def test_render_palette_matches_mirrored_bus_reads_and_grayscale(self):
        for value in range(64):
            for index in range(32):
                self.ppu.ppuWrite(0x3F00 + index, (value + index) & 0x3F)
            for mask in (0, 1):
                self.ppu.cpuWrite(1, mask)
                for palette in range(8):
                    for pixel in range(4):
                        address = 0x3F00 + palette * 4 + pixel
                        expected = self.ppu.palScreen[self.ppu.ppuRead(address)]
                        self.assertIs(
                            self.ppu.GetColourFromPaletteRam(palette, pixel),
                            expected)

    def test_mid_scanline_palette_and_grayscale_changes_keep_earlier_pixels(self):
        self.phase(20, 1)
        self.ppu.ppuWrite(0x3F00, 1)
        self.ppu.clock()
        self.ppu.ppuWrite(0x3F00, 0x21)
        self.ppu.clock()
        self.ppu.cpuWrite(1, 1)
        self.ppu.clock()
        frame = self.ppu.GetScreen()
        self.assertIs(frame.GetPixel(0, 20), self.ppu.palScreen[1])
        self.assertIs(frame.GetPixel(1, 20), self.ppu.palScreen[0x21])
        self.assertIs(frame.GetPixel(2, 20), self.ppu.palScreen[0x20])

    def test_nonvisible_dots_still_fetch_tiles_and_raise_vblank_nmi(self):
        self.ppu.cpuWrite(1, 0x18)
        self.phase(20, 321)
        with (patch.object(self.ppu, 'ppuRead', return_value=0x25) as read,
              patch.object(self.ppu.sprScreen, 'SetPixel') as draw):
            self.ppu.clock()
        self.assertEqual(self.ppu.bg_next_tile_id, 0x25)
        self.assertIn(0x2000, [call.args[0] for call in read.call_args_list])
        draw.assert_not_called()
        self.ppu.cpuWrite(0, 0x80)
        self.phase(241, 1)
        with patch.object(self.ppu.sprScreen, 'SetPixel') as draw:
            self.ppu.clock()
        self.assertTrue(self.ppu.cpuRead(2, True) & 0x80)
        self.assertTrue(self.ppu.nmi)
        draw.assert_not_called()

    def test_nmi_enable_is_edge_sensitive_and_status_read_lowers_line(self):
        self.phase(241, 1)
        self.ppu.cpuWrite(0, 0x80)
        self.ppu.clock()
        self.assertTrue(self.ppu.nmi)
        self.ppu.nmi = False  # Bus consumes the edge, not the line level.
        self.ppu.cpuWrite(0, 0x80)
        self.assertFalse(self.ppu.nmi)
        self.ppu.cpuWrite(0, 0)
        self.ppu.cpuWrite(0, 0x80)
        self.assertTrue(self.ppu.nmi)
        self.ppu.nmi = False
        self.ppu.cpuRead(2, False)
        self.ppu.cpuWrite(0, 0x80)
        self.assertFalse(self.ppu.nmi)

    def test_read_only_ports_return_io_latch_including_status_writes(self):
        self.ppu.cpuWrite(2, 0xAB)
        for port in (0, 1, 3, 5, 6):
            self.assertEqual(self.ppu.cpuRead(port, False), 0xAB)
        self.assertEqual(self.ppu.ppu_data_buffer, 0)

    def test_palette_cpu_read_preserves_open_bus_high_bits(self):
        self.ppu.ppuWrite(0x3F00, 0x23)
        self.ppu.ppuWrite(0x2F00, 0x42)
        self.ppu.vram_addr = 0x3F00
        self.ppu.cpuWrite(2, 0xC0)
        self.assertEqual(self.ppu.cpuRead(7, False), 0xE3)
        self.assertEqual(self.ppu.io_latch, 0xE3)
        self.assertEqual(self.ppu.ppu_data_buffer, 0x42)

    def test_debugger_reads_preserve_latches_addresses_and_status(self):
        self.ppu.vram_addr = 0x2000
        self.ppu.ppu_data_buffer = 0x42
        self.ppu.cpuWrite(5, 0xAB)
        self.ppu._Ppu2c02__status = 0x80
        before = (self.ppu.vram_addr, self.ppu.ppu_data_buffer,
                  self.ppu.io_latch, self.ppu.address_latch)
        self.assertEqual(self.ppu.cpuRead(7, True), 0x42)
        self.assertEqual(self.ppu.cpuRead(2, True), 0x8B)
        self.assertEqual((self.ppu.vram_addr, self.ppu.ppu_data_buffer,
                          self.ppu.io_latch, self.ppu.address_latch), before)
        self.assertTrue(self.ppu.cpuRead(2, True) & 0x80)

    def test_one_screen_banks_are_distinct_and_all_tables_alias(self):
        for mode, value in ((Mirroring.ONESCREEN_LO, 0x11),
                            (Mirroring.ONESCREEN_HI, 0x22)):
            self.cart.mirror = mode
            self.ppu.ppuWrite(0x2C55, value)
        for mode, value in ((Mirroring.ONESCREEN_LO, 0x11),
                            (Mirroring.ONESCREEN_HI, 0x22)):
            self.cart.mirror = mode
            for base in (0x2000, 0x2400, 0x2800, 0x2C00, 0x3000):
                self.assertEqual(self.ppu.ppuRead(base + 0x55), value)

    def test_reset_preserves_oam_palette_and_external_memories(self):
        self.ppu.ppuWrite(0x2000, 0xAA)
        self.ppu.ppuWrite(0, 0xBB)
        self.ppu.ppuWrite(0x3F01, 0x0C)
        self.ppu.write_oam_byte(0, 0x5A)
        self.ppu.oam_addr = 7
        self.ppu.cpuWrite(0, 0xFF)
        self.ppu.cpuWrite(1, 0xFF)
        self.ppu.reset()
        self.assertEqual(self.ppu.ppuRead(0x2000), 0xAA)
        self.assertEqual(self.ppu.ppuRead(0), 0xBB)
        self.assertEqual(self.ppu.ppuRead(0x3F01), 0x0C)
        self.assertEqual(self.ppu.read_oam_byte(0), 0x5A)
        self.assertEqual(self.ppu.oam_addr, 7)

    def test_horizontal_nametable_mirrors(self):
        self.ppu.ppuWrite(0x2000, 0x12)
        self.ppu.ppuWrite(0x2800, 0x34)
        for addr, value in ((0x2000, 0x12), (0x2400, 0x12),
                            (0x2800, 0x34), (0x2C00, 0x34),
                            (0x3000, 0x12), (0x3800, 0x34)):
            self.assertEqual(self.ppu.ppuRead(addr), value)

    def test_sprite_left_clip_boundary_and_enable_combinations(self):
        for mask, dot, expected in (
            (0, 10, (0, 0)), (0x08, 10, (0, 0)),
            (0x10, 8, (0, 0)), (0x10, 9, (5, 1)),
            (0x14, 8, (5, 1)), (0x14, 9, (5, 1)),
        ):
            with self.subTest(mask=mask, dot=dot):
                self.prepare_pixel(mask, dot=dot)
                if not mask & 0x10:
                    self.ppu.sprite_shifter_pattern_lo[0] = 0x80
                self.ppu.clock()
                self.assertEqual(self.pixel(dot - 1), expected)

    def test_transparent_sprites_do_not_replace_opaque_pixels(self):
        self.prepare_pixel(0x14, sprites=2)
        self.ppu.sprite_shifter_pattern_lo[1] = 0
        self.ppu.clock()
        self.assertEqual(self.pixel(), (5, 1))
        self.prepare_pixel(0x14, sprites=2)
        self.ppu.sprite_shifter_pattern_lo[0] = 0
        self.ppu.clock()
        self.assertEqual(self.pixel(), (6, 1))
        self.assertFalse(self.ppu.bSpriteZeroBeingRendered)

    def test_background_priority_is_applied_after_oam_selection(self):
        self.prepare_pixel(0x1E, sprites=2)
        self.ppu.bg_shifter_pattern_lo = 0x4000
        self.ppu.spriteScanline[0].attribute |= 0x20
        self.ppu.clock()
        self.assertEqual(self.pixel(), (0, 1))


    def test_vertical_nametable_mirrors(self):
        self.cart.mirror = Mirroring.VERTICAL
        self.ppu.ppuWrite(0x2000, 0x12)
        self.ppu.ppuWrite(0x2400, 0x34)
        for addr, value in ((0x2000, 0x12), (0x2800, 0x12),
                            (0x2400, 0x34), (0x2C00, 0x34),
                            (0x3000, 0x12), (0x3400, 0x34)):
            self.assertEqual(self.ppu.ppuRead(addr), value)

    def test_ppudata_delays_reads_and_writes_preserve_buffer(self):
        self.ppu.ppuWrite(0x2000, 0x42)
        self.ppu.ppuWrite(0x2001, 0x55)
        self.ppu.ppu_data_buffer = 0x11
        self.ppu.vram_addr = 0x2000
        self.assertEqual(self.ppu.cpuRead(7, False), 0x11)
        self.ppu.cpuWrite(7, 0x66)
        self.ppu.vram_addr = 0x2000
        self.assertEqual(self.ppu.cpuRead(7, False), 0x42)
        self.assertEqual(self.ppu.ppuRead(0x2001), 0x66)

    def test_status_read_clears_vblank_and_shared_write_latch(self):
        self.ppu._Ppu2c02__status = 0xE0
        self.ppu.cpuWrite(5, 0x11)
        self.assertEqual(self.ppu.address_latch, 1)
        self.assertEqual(self.ppu.cpuRead(2, False) & 0xE0, 0xE0)
        self.assertEqual(self.ppu.cpuRead(2, True) & 0xE0, 0x60)
        self.assertEqual(self.ppu.address_latch, 0)

    def test_vblank_begins_at_scanline_241_dot_one(self):
        self.ppu.cpuWrite(0, 0x80)
        self.phase(241, 0)
        self.ppu.clock()
        self.assertEqual(self.ppu.cpuRead(2, True) & 0x80, 0)
        self.assertFalse(self.ppu.nmi)
        self.ppu.clock()
        self.assertEqual(self.ppu.cpuRead(2, True) & 0x80, 0x80)
        self.assertTrue(self.ppu.nmi)

    def test_complete_frame_lengths_with_and_without_rendering(self):
        # Avoid framebuffer/color work in this timing-only fixture.
        self.ppu.ppuRead = lambda *args: 0
        black = Pixel(0, 0, 0)
        self.ppu.GetColourFromPaletteRam = lambda *args: black
        self.ppu.sprScreen.SetPixel = lambda *args: None
        for mask, lengths in ((0, (89342, 89342)), (8, (89342, 89341))):
            self.ppu.cpuWrite(1, mask)
            self.phase(-1, 0)
            self.ppu.odd_frame = False
            for expected in lengths:
                self.ppu.frame_complete = False
                clocks = 0
                while not self.ppu.frame_complete and clocks < 90000:
                    self.ppu.clock()
                    clocks += 1
                self.assertTrue(self.ppu.frame_complete)
                self.assertEqual(clocks, expected)

    def test_exactly_eight_sprites_do_not_overflow(self):
        self.ppu.cpuWrite(1, 0x18)
        for sprite in self.ppu.OAM:
            sprite.y = 0xFF
        for sprite in self.ppu.OAM[:8]:
            sprite.y = 20
        self.phase(20, 257)
        self.ppu.clock()
        self.assertEqual(self.ppu.sprite_count, 8)
        self.assertEqual(self.ppu.cpuRead(2, True) & 0x20, 0)

    def test_sprite_zero_hit_clip_boundaries_and_background_priority(self):
        for mask, x, expected in (
            (0x18, 1, False), (0x1A, 1, False), (0x1C, 1, False),
            (0x1E, 1, True), (0x1E, 254, True), (0x1E, 255, False),
            (0x16, 20, False), (0x0E, 20, False), (0x9E, 20, True),
        ):
            with self.subTest(mask=mask, x=x):
                self.prepare_pixel(mask, dot=x + 1)
                self.ppu.bg_shifter_pattern_lo = 0x4000
                self.ppu.spriteScanline[0].attribute |= 0x20
                self.ppu._Ppu2c02__status = 0
                self.ppu.bSpriteZEroHitPossible = True
                self.ppu.clock()
                self.assertEqual(bool(self.ppu.cpuRead(2, True) & 0x40), expected)

    def test_overflow_keeps_first_eight_sprites_and_latches_until_prerender(self):
        self.ppu.cpuWrite(1, 0x18)
        for sprite in self.ppu.OAM:
            sprite.y = 0xFF
        for index, sprite in enumerate(self.ppu.OAM[:9]):
            sprite.y = 20
            sprite.id = index
        self.phase(20, 257)
        self.ppu.clock()
        self.assertEqual(self.ppu.sprite_count, 8)
        self.assertEqual([sprite.id for sprite in self.ppu.spriteScanline],
                         list(range(8)))
        self.assertTrue(self.ppu.cpuRead(2, True) & 0x20)
        self.phase(40, 257)  # No sprites on this line must not clear the flag.
        self.ppu.clock()
        self.assertTrue(self.ppu.cpuRead(2, True) & 0x20)
        self.phase(-1, 1)
        self.ppu.clock()
        self.assertFalse(self.ppu.cpuRead(2, True) & 0x20)

    def test_disabled_rendering_does_not_evaluate_sprite_overflow(self):
        self.phase(20, 257)
        for sprite in self.ppu.OAM[:9]:
            sprite.y = 20
        self.ppu.clock()
        self.assertEqual(self.ppu.sprite_count, 0)
        self.assertFalse(self.ppu.cpuRead(2, True) & 0x20)

    def test_odd_frame_skip_samples_rendering_at_prerender_boundary(self):
        self.ppu.odd_frame = True
        self.phase(-1, 339)
        self.ppu.clock()  # Rendering disabled: keep dot 340.
        self.assertEqual((self.ppu._Ppu2c02__scanline,
                          self.ppu._Ppu2c02__cycle), (-1, 340))
        self.ppu.cpuWrite(1, 8)  # Enabling after the boundary cannot skip again.
        self.ppu.clock()
        self.assertEqual((self.ppu._Ppu2c02__scanline,
                          self.ppu._Ppu2c02__cycle), (0, 0))
        self.ppu.odd_frame = False
        self.phase(-1, 339)
        self.ppu.clock()
        self.assertEqual((self.ppu._Ppu2c02__scanline,
                          self.ppu._Ppu2c02__cycle), (-1, 340))

    def test_complete_frame_writes_each_visible_pixel_once(self):
        self.phase(-1, 0)
        self.ppu.ppuRead = lambda *args: 0
        black = Pixel(0, 0, 0)
        self.ppu.GetColourFromPaletteRam = lambda *args: black
        coordinates = []
        self.ppu.sprScreen.SetPixel = lambda x, y, color: coordinates.append((x, y))
        for _ in range(89342):
            self.ppu.clock()
        self.assertTrue(self.ppu.frame_complete)
        self.assertEqual(len(coordinates), 256 * 240)
        self.assertEqual(set(coordinates),
                         {(x, y) for y in range(240) for x in range(256)})


    def test_8x16_sprite_fetch_chooses_bank_tile_and_vertical_flip(self):
        self.ppu.cpuWrite(0, 0x20)
        self.ppu.sprite_count = 1
        for row, flip, address in ((2, 0, 0x1022), (10, 0, 0x1032),
                                    (2, 0x80, 0x1035), (10, 0x80, 0x1025)):
            with self.subTest(row=row, flip=flip):
                self.phase(20, 340)
                self.ppu.spriteScanline[0] = OamEntry(20 - row, 3, flip, 0)
                with patch.object(self.ppu, "ppuRead", return_value=0) as read:
                    self.ppu.clock()
                addresses = [call.args[0] for call in read.call_args_list]
                self.assertIn(address, addresses)
                self.assertIn(address + 8, addresses)

    def test_horizontal_sprite_flip_reverses_both_pattern_planes(self):
        self.phase(20, 340)
        self.ppu.sprite_count = 1
        self.ppu.spriteScanline[0] = OamEntry(20, 3, 0x40, 0)
        planes = {0x30: 0x16, 0x38: 0xA1}
        with patch.object(self.ppu, 'ppuRead',
                          side_effect=lambda addr: planes.get(addr, 0)):
            self.ppu.clock()
        self.assertEqual(self.ppu.sprite_shifter_pattern_lo[0], 0x68)
        self.assertEqual(self.ppu.sprite_shifter_pattern_hi[0], 0x85)


class PpuRegressionTests(PpuFixture):
    def test_pattern_preview_decodes_all_four_pixel_values(self):
        self.ppu.ppuWrite(0, 0x50)
        self.ppu.ppuWrite(8, 0x30)
        for index, color in enumerate((0x0F, 1, 2, 3)):
            self.ppu.ppuWrite(0x3F00 + index, color)
        frame = self.ppu.GetPatternTable(0, 0)
        self.assertEqual([frame.GetPixel(x, 0).n for x in range(4)],
                         [self.ppu.palScreen[i].n for i in (0x0F, 1, 2, 3)])

    def test_nametable_debug_framebuffers_are_independent(self):
        color = Pixel(1, 2, 3)
        self.ppu.GetNameTable(0).SetPixel(0, 0, color)
        self.assertEqual(self.ppu.GetNameTable(0).GetPixel(0, 0).n, color.n)
        self.assertNotEqual(self.ppu.GetNameTable(1).GetPixel(0, 0).n, color.n)

    def test_enabling_nmi_during_vblank_triggers_an_edge(self):
        self.ppu._Ppu2c02__status = 0x80
        self.ppu.cpuWrite(0, 0x80)
        self.assertTrue(self.ppu.nmi)

    def test_disabled_sprites_do_not_appear_after_left_column(self):
        self.prepare_pixel(0)
        self.ppu.sprite_shifter_pattern_lo[0] = 0x80  # Mask disables shifting.
        self.ppu.clock()
        self.assertEqual(self.pixel(), (0, 0))

    def test_left_column_sprite_clipping(self):
        self.prepare_pixel(0x10, dot=2)
        self.ppu.clock()
        self.assertEqual(self.pixel(x=1), (0, 0))

    def test_first_opaque_sprite_has_priority(self):
        self.prepare_pixel(0x14, sprites=2)
        self.ppu.clock()
        self.assertEqual(self.pixel(), (5, 1))

    def test_sprite_zero_hit_uses_background_enable_bit(self):
        self.prepare_pixel(0x1E)
        self.ppu.bg_shifter_pattern_lo = 0x4000
        self.ppu.bSpriteZEroHitPossible = True
        self.ppu.clock()
        self.assertEqual(self.ppu.cpuRead(2, True) & 0x40, 0x40)

    def test_sprite_zero_hit_never_occurs_at_x_255(self):
        self.prepare_pixel(0x9E, dot=256)
        self.ppu.bg_shifter_pattern_lo = 0x4000
        self.ppu.bSpriteZEroHitPossible = True
        self.ppu.clock()
        self.assertEqual(self.ppu.cpuRead(2, True) & 0x40, 0)

    def test_ninth_in_range_sprite_sets_overflow(self):
        self.ppu.cpuWrite(1, 0x18)
        for sprite in self.ppu.OAM:
            sprite.y = 0xFF
        for sprite in self.ppu.OAM[:9]:
            sprite.y = 20
        self.phase(20, 257)
        self.ppu.clock()
        self.assertEqual(self.ppu.cpuRead(2, True) & 0x20, 0x20)

    def test_oam_attribute_reads_clear_unused_bits(self):
        self.ppu.cpuWrite(3, 2)
        self.ppu.cpuWrite(4, 0xFF)
        self.ppu.cpuWrite(3, 2)
        self.assertEqual(self.ppu.cpuRead(4, False), 0xE3)

    def test_one_screen_low_maps_all_nametables(self):
        self.cart.mirror = Mirroring.ONESCREEN_LO
        self.ppu.ppuWrite(0x2000, 0x5A)
        self.assertEqual(self.ppu.ppuRead(0x2C00), 0x5A)

    def test_one_screen_high_maps_all_nametables(self):
        self.cart.mirror = Mirroring.ONESCREEN_HI
        self.ppu.ppuWrite(0x2400, 0x5A)
        self.assertEqual(self.ppu.ppuRead(0x2800), 0x5A)

    def test_status_low_bits_come_from_ppu_io_latch(self):
        self.ppu.cpuWrite(1, 0x1F)
        self.assertEqual(self.ppu.cpuRead(2, False) & 0x1F, 0x1F)

    def test_pattern_preview_high_plane_has_weight_two(self):
        self.ppu.ppuWrite(8, 0x80)
        self.ppu.ppuWrite(0x3F01, 1)
        self.ppu.ppuWrite(0x3F02, 2)
        frame = self.ppu.GetPatternTable(0, 0)
        self.assertEqual(frame.GetPixel(0, 0).n, self.ppu.palScreen[2].n)

    def test_pattern_previews_have_independent_framebuffers(self):
        self.ppu.ppuWrite(0, 0x80)
        self.ppu.ppuWrite(0x3F01, 1)
        first = self.ppu.GetPatternTable(0, 0)
        before = first.GetPixel(0, 0).n
        self.ppu.GetPatternTable(1, 0)
        self.assertEqual(first.GetPixel(0, 0).n, before)

    def test_odd_frame_skips_at_end_of_prerender(self):
        self.ppu.cpuWrite(1, 8)
        self.ppu.odd_frame = True
        self.phase(-1, 339)
        self.ppu.clock()
        self.assertEqual((self.ppu._Ppu2c02__scanline,
                          self.ppu._Ppu2c02__cycle), (0, 0))

    def test_reset_clears_control_and_mask_registers(self):
        self.ppu.cpuWrite(0, 0xFF)
        self.ppu.cpuWrite(1, 0xFF)
        self.ppu.reset()
        self.assertEqual((self.ppu.cpuRead(0, True),
                          self.ppu.cpuRead(1, True)), (0, 0))
