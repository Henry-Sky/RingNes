"""Optional real-ROM loading and complete nestest CPU regression tests."""

import contextlib
import io
from pathlib import Path
import unittest
import tempfile

from cartridge import Cartridge
from tests.run_nestest import run_nestest


NESTEST = Path(__file__).resolve().parents[1] / "Roms/nestest.nes"
REFERENCE = NESTEST.with_suffix(".log")


class RomTests(unittest.TestCase):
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
