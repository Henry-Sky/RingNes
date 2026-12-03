import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from cartridge import Cartridge


class CartridgeWidthTests(unittest.TestCase):
    def test_invalid_or_incomplete_roms_are_rejected(self):
        base = b"NES\x1a" + bytes([1, 1]) + bytes(10)
        cases = [
            (b"NES", "header"),
            (b"BAD!" + base[4:], "header"),
            (base, "Truncated"),
            (base[:7] + bytes([8]) + base[8:], "NES 2.0"),
            (base[:6] + bytes([0xF0]) + base[7:], "Unsupported mapper"),
            (base[:4] + bytes([0]) + base[5:], "PRG bank count"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.nes"
            for data, message in cases:
                with self.subTest(message=message):
                    path.write_bytes(data)
                    with self.assertRaisesRegex(ValueError, message):
                        Cartridge(path)

    def test_trainer_is_skipped_before_prg_rom(self):
        header = b"NES\x1a" + bytes([1, 0, 4]) + bytes(9)
        prg = bytes([0x42]) + bytes(16383)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trainer.nes"
            path.write_bytes(header + bytes([0x99]) * 512 + prg)
            cart = Cartridge(path)
            self.assertEqual(cart.cpuRead(0x8000, True), (True, 0x42))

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
