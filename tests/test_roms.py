"""Optional ROM loading checks and complete nestest CPU regression tests."""

import contextlib
import io
from pathlib import Path
import unittest
import tempfile

from cartridge import Cartridge
from tests.run_nestest import run_nestest


NESTEST = Path(__file__).resolve().parents[1] / "Roms/nestest.nes"
REFERENCE = NESTEST.with_suffix(".log")
PPU_ROMS = [NESTEST.parent / f"ppu-{name}.nes"
            for name in ("palette_ram", "sprite_ram", "vram_access")]


class RomTests(unittest.TestCase):
    @unittest.skipUnless(all(path.is_file() for path in PPU_ROMS),
                         "Run python -m tests.download_roms --suite ppu first")
    def test_prepared_ppu_roms_load_as_nrom_with_chr_ram(self):
        for path in PPU_ROMS:
            with self.subTest(rom=path.name):
                cart = Cartridge(path)
                self.assertTrue(cart.ImageValid())
                self.assertEqual(cart.nMapperID, 0)
                self.assertEqual(cart.nPRGBanks, 1)
                self.assertEqual(cart.nCHRBanks, 0)
                self.assertEqual(len(cart.vCHRMemory), 8192)
                entry = (cart.cpuRead(0xFFFC, True)[1]
                         | (cart.cpuRead(0xFFFD, True)[1] << 8))
                self.assertGreaterEqual(entry, 0x8000)

    @unittest.skipUnless(NESTEST.is_file() and REFERENCE.is_file(),
                         "Run python -m tests.download_roms first")
    def test_full_nestest_trace_registers_cycles_and_success_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            report = run_nestest(NESTEST, REFERENCE, Path(directory))
        self.assertTrue(report["passed"], report)
        self.assertTrue(report["completed"])
        self.assertEqual(report["matched_prefix"], 8991)
        self.assertEqual(report["executed_instructions"], 8991)
        self.assertEqual(report["mismatched_boundaries"], 0)
        self.assertEqual(report["cycles"], 26560)
        self.assertEqual(report["result_codes"], [0, 0])
        self.assertEqual(report["final_pc"], 1)

    @unittest.skipUnless(NESTEST.is_file(), "Run python -m tests.download_roms first")
    def test_nestest_loads_as_nrom(self):
        with contextlib.redirect_stdout(io.StringIO()):
            cart = Cartridge(NESTEST)
        self.assertTrue(cart.ImageValid())
        self.assertEqual(cart.nMapperID, 0)
        self.assertEqual(len(cart.vPRGMemory), 16384)
        self.assertEqual(len(cart.vCHRMemory), 8192)
        # The automation entry at $C000 starts with JMP $C5F5.
        self.assertEqual([cart.cpuRead(addr, True)[1]
                          for addr in range(0xC000, 0xC003)],
                         [0x4C, 0xF5, 0xC5])
