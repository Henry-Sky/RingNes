"""Capture a bounded PPU ROM run without Tkinter; inspect its result screen.

Exit 0 means frames were captured, not that the ROM passed its tests. Old
blargg PPU ROMs report success as the on-screen number 1, not $6000 status.
"""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import struct
import time
import traceback
import zlib

from bus import Bus
from cartridge import Cartridge


ROOT = Path(__file__).resolve().parents[1]


def write_frame_png(path, frame):
    """Export the actual RGB framebuffer using only the standard library."""
    def chunk(kind, data):
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    rows = bytearray()
    for y in range(frame.height):
        rows.append(0)  # PNG filter: None
        offset = y * frame.width
        for pixel in frame.ColData[offset:offset + frame.width]:
            rows.extend((pixel.red, pixel.green, pixel.blue))
    header = struct.pack(">IIBBBBB", frame.width, frame.height, 8, 2, 0, 0, 0)
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    path.write_bytes(data)


def capture_rom(rom, frames, output_directory):
    if frames < 1:
        raise ValueError("frames must be positive")
    output_directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f%z")
    prefix = output_directory / f"ppu-{rom.stem}-{stamp}"
    image_path = prefix.with_suffix(".png")
    report_path = prefix.with_suffix(".json")
    report = {
        "rom": str(rom.resolve()),
        "rom_sha256": hashlib.sha256(rom.read_bytes()).hexdigest(),
        "requested_frames": frames, "captured_frames": 0,
        "ppu_clocks": 0, "capture_completed": False,
        "conformance": "not_evaluated", "error": None,
        "image": str(image_path), "report": str(report_path),
    }
    bus = Bus()
    bus.insertCartridge(Cartridge(rom))
    bus.reset()
    start = time.perf_counter()
    try:
        for _ in range(frames * 90000):
            bus.clock()
            report["ppu_clocks"] += 1
            if bus.ppu.frame_complete:
                bus.ppu.frame_complete = False
                report["captured_frames"] += 1
                if report["captured_frames"] % 4 == 0:
                    print(f"{rom.name}: frame {report['captured_frames']}", flush=True)
                if report["captured_frames"] == frames:
                    report["capture_completed"] = True
                    break
    except Exception:
        report["error"] = traceback.format_exc()
    if not report["capture_completed"] and report["error"] is None:
        report["error"] = "PPU frame clock budget exceeded"
    report["wall_seconds"] = round(time.perf_counter() - start, 3)
    report["final_cpu_pc"] = bus.cpu.pc
    report["ppu_registers"] = {
        "control": bus.ppu.cpuRead(0, True),
        "mask": bus.ppu.cpuRead(1, True),
        "vram": bus.ppu.vram_addr, "tram": bus.ppu.tram_addr,
        "fine_x": bus.ppu.fine_x,
    }
    report["palette"] = list(bus.ppu._Ppu2c02__tblPalette)
    report["nametable_text"] = [
        ["".join(chr(value) if 32 <= value < 127 else "."
                 for value in table[row * 32:row * 32 + 32])
         for row in range(30)] for table in bus.ppu._Ppu2c02__tblName]
    write_frame_png(image_path, bus.ppu.GetScreen())
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom_path", type=Path)
    parser.add_argument("--frames", type=int, default=12)
    parser.add_argument("--log-directory", type=Path, default=ROOT / "logs")
    args = parser.parse_args()
    try:
        report = capture_rom(args.rom_path, args.frames, args.log_directory)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(report, indent=2))
    return 0 if report["capture_completed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
