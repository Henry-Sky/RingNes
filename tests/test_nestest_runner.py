"""Validate the ROM runner with tiny, generated iNES fixtures."""

from pathlib import Path
import tempfile
import unittest

from tests.run_nestest import parse_reference, run_nestest


class NestestRunnerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.rom = self.directory / "generated.nes"
        self.reference = self.directory / "reference.log"
        self.logs = self.directory / "logs"

    def make_fixture(self, program, status="24"):
        # NROM-128 mirrors $8000-$BFFF at the automation entry $C000.
        header = b"NES\x1a" + bytes([1, 1]) + bytes(10)
        prg = bytearray(16384)
        prg[:len(program)] = bytes(program)
        self.rom.write_bytes(header + prg + bytes(8192))
        self.reference.write_text(
            f"C000  60 RTS A:00 X:00 Y:00 P:{status} SP:FD "
            "PPU: 0, 21 CYC:7\n"
        )

    def test_matching_trace_and_normal_return_pass(self):
        self.make_fixture([0x60])  # RTS to $0001 via the zeroed stack.
        report = run_nestest(self.rom, self.reference, self.logs)
        self.assertTrue(report["passed"])
        self.assertTrue(report["completed"])
        self.assertEqual(report["executed_instructions"], 1)
        self.assertEqual(report["cycles"], 13)
        for key in ("trace_log", "runtime_log", "report_file"):
            self.assertTrue(Path(report[key]).is_file())

    def test_mismatch_fails_even_if_rom_returns(self):
        self.make_fixture([0x60], status="20")
        report = run_nestest(self.rom, self.reference, self.logs)
        self.assertTrue(report["completed"])
        self.assertFalse(report["passed"])
        self.assertEqual(report["first_mismatch"]["line"], 1)

    def test_loop_stops_at_instruction_limit(self):
        self.make_fixture([0x4C, 0, 0xC0])  # JMP $C000
        report = run_nestest(self.rom, self.reference, self.logs,
                             max_instructions=3)
        self.assertFalse(report["passed"])
        self.assertFalse(report["completed"])
        self.assertEqual(report["executed_instructions"], 3)
        self.assertEqual(report["stop_reason"], "instruction_limit")

    def test_invalid_reference_is_rejected(self):
        self.reference.write_text("not a CPU trace\n")
        with self.assertRaisesRegex(ValueError, "line 1"):
            parse_reference(self.reference)
