"""Run nestest's CPU automation path and compare every instruction boundary.

Uses the real CPU, cartridge and CPU bus mapping. PPU/APU clocks are not run;
the reference PPU position is intentionally excluded from CPU comparisons.
"""

import argparse
import contextlib
from datetime import datetime
import json
from pathlib import Path
import re

from bus import Bus
from cartridge import Cartridge


ROOT = Path(__file__).resolve().parents[1]
ROM_DIRECTORY = ROOT / "Roms/tests/nestest"
TRACE_PATTERN = re.compile(
    r"^([0-9A-F]{4})\s+.*?A:([0-9A-F]{2}) X:([0-9A-F]{2}) "
    r"Y:([0-9A-F]{2}) P:([0-9A-F]{2}) SP:([0-9A-F]{2}).*?CYC:(\d+)"
)
FIELDS = ("pc", "a", "x", "y", "status", "stkp", "cycles")


def parse_reference(path):
    states = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        match = TRACE_PATTERN.fullmatch(line)
        if match is None:
            raise ValueError(f"Invalid reference trace at line {number}")
        values = [int(value, 16) for value in match.groups()[:6]]
        values.append(int(match.group(7)))
        states.append(dict(zip(FIELDS, values)))
    if not states:
        raise ValueError("Reference trace is empty")
    return states


def run_nestest(rom, reference, log_directory, max_instructions=100000):
    if max_instructions < 1:
        raise ValueError("max_instructions must be positive")
    expected = parse_reference(reference)
    log_directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f%z")
    prefix = log_directory / f"nestest-{stamp}"
    trace_path = prefix.with_suffix(".trace.log")
    runtime_path = prefix.with_suffix(".runtime.log")
    report_path = prefix.with_suffix(".json")
    report = {
        "rom": str(rom.resolve()), "reference": str(reference.resolve()),
        "scope": "CPU automation; PPU/APU timing is not validated",
        "reference_instructions": len(expected), "executed_instructions": 0,
        "matched_prefix": 0, "mismatched_boundaries": 0,
        "first_mismatch": None, "completed": False, "passed": False,
        "stop_reason": "instruction_limit", "error": None,
        "trace_log": str(trace_path), "runtime_log": str(runtime_path),
        "report_file": str(report_path),
    }
    with (runtime_path.open("w", encoding="utf-8") as runtime,
          trace_path.open("w", encoding="utf-8") as trace,
          contextlib.redirect_stdout(runtime)):
        bus = Bus()
        bus.insertCartridge(Cartridge(rom))
        cpu = bus.cpu
        # nestest's documented automation entry and canonical log state.
        # This deliberately bypasses reset/power-up behavior.
        cpu.pc, cpu.a, cpu.x, cpu.y = 0xC000, 0, 0, 0
        cpu.status, cpu.stkp = 0x24, 0xFD
        cycles = 7
        try:
            for index in range(max_instructions):
                actual = {name: getattr(cpu, name) for name in FIELDS[:-1]}
                actual["cycles"] = cycles
                trace.write(
                    f"{cpu.pc:04X} A:{cpu.a:02X} X:{cpu.x:02X} "
                    f"Y:{cpu.y:02X} P:{cpu.status:02X} SP:{cpu.stkp:02X} "
                    f"CYC:{cycles}\n"
                )
                wanted = expected[index] if index < len(expected) else None
                if actual != wanted:
                    report["mismatched_boundaries"] += 1
                    if report["first_mismatch"] is None:
                        report["first_mismatch"] = {
                            "line": index + 1, "expected": wanted,
                            "actual": actual,
                        }
                elif report["first_mismatch"] is None:
                    report["matched_prefix"] += 1

                # Continue after discrepancies to let the ROM report errors.
                # Bound both total instructions and each instruction's clocks.
                for _ in range(32):
                    cpu.clock()
                    cycles += 1
                    if cpu.complete():
                        break
                else:
                    raise RuntimeError("Instruction exceeded 32 CPU clocks")
                report["executed_instructions"] += 1
                # Zeroed initial stack returns the outermost RTS to $0001.
                if cpu.pc == 0x0001 and cpu.stkp == 0xFF:
                    report["completed"] = True
                    report["stop_reason"] = "automation_return"
                    break
        except Exception as error:
            report["stop_reason"] = "execution_error"
            report["error"] = f"{type(error).__name__}: {error}"
        report["cycles"] = cycles
        report["result_codes"] = [bus.cpuRead(2, True), bus.cpuRead(3, True)]
        report["final_pc"] = cpu.pc
        report["passed"] = (
            report["completed"] and report["first_mismatch"] is None
            and report["executed_instructions"] == len(expected)
            and report["result_codes"] == [0, 0]
        )
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, default=ROM_DIRECTORY / "nestest.nes")
    parser.add_argument("--reference", type=Path,
                        default=ROM_DIRECTORY / "nestest.log")
    parser.add_argument("--log-directory", type=Path, default=ROOT / "logs")
    parser.add_argument("--max-instructions", type=int, default=100000)
    args = parser.parse_args()
    try:
        report = run_nestest(args.rom, args.reference, args.log_directory,
                             args.max_instructions)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\nRun python -m tests.download_roms if needed.\n")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
