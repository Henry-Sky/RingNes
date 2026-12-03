"""Optional cartridge-loading smoke test; does not execute nestest."""

import contextlib
import io
from pathlib import Path
import unittest

from cartridge import Cartridge


NESTEST = Path(__file__).resolve().parents[1] / "Roms/tests/nestest/nestest.nes"


class RomTests(unittest.TestCase):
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
