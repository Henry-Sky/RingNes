from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from sprite import Sprite
from tests.run_ppu_rom import write_frame_png
from utils import Pixel


class PpuCaptureTests(unittest.TestCase):
    def test_png_export_preserves_rgb_pixels_dimensions_and_chunk_checksums(self):
        frame = Sprite(2, 1)
        frame.SetPixel(0, 0, Pixel(255, 0, 0))
        frame.SetPixel(1, 0, Pixel(0, 128, 255))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "frame.png"
            write_frame_png(path, frame)
            data = path.read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        chunks = {}
        offset = 8
        while offset < len(data):
            size = struct.unpack(">I", data[offset:offset + 4])[0]
            kind = data[offset + 4:offset + 8]
            body = data[offset + 8:offset + 8 + size]
            crc = struct.unpack(">I", data[offset + 8 + size:offset + 12 + size])[0]
            self.assertEqual(crc, zlib.crc32(kind + body) & 0xFFFFFFFF)
            chunks[kind] = body
            offset += 12 + size
        self.assertEqual(struct.unpack(">II", chunks[b"IHDR"][:8]), (2, 1))
        self.assertEqual(zlib.decompress(chunks[b"IDAT"]),
                         bytes([0, 255, 0, 0, 0, 128, 255]))
        self.assertEqual(chunks[b"IEND"], b"")
