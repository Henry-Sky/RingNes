import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from cartridge import Cartridge


class CartridgeWidthTests(unittest.TestCase):
    def test_chr_ram_and_cartridge_bus_widths(self):
        with tempfile.TemporaryDirectory() as directory:
            rom = Path(directory) / "generated.nes"
            header = b"NES\x1a" + bytes([1, 0]) + bytes(10)
            prg = bytearray(16384)
            prg[-1] = 0x42
            rom.write_bytes(header + prg)
            with contextlib.redirect_stdout(io.StringIO()):
                cart = Cartridge(rom)
            self.assertEqual(cart.cpuRead(0x1FFFF, True), (True, 0x42))
            self.assertTrue(cart.ppuWrite(0x5FFF, 0x1FF))
            self.assertEqual(cart.ppuRead(0x1FFF), (True, 0xFF))
            self.assertTrue(cart.ppuWrite(0, -1))
            self.assertEqual(cart.ppuRead(0x4000), (True, 0xFF))
