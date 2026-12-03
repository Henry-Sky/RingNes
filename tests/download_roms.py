"""Download pinned CPU/PPU test resources with SHA-256 verification."""

import argparse
import hashlib
from pathlib import Path
import urllib.request


REVISION = "95d8f621ae55cee0d09b91519a8989ae0e64753b"
BASE_URL = ("https://raw.githubusercontent.com/christopherpow/nes-test-roms/"
            f"{REVISION}/other")
DESTINATION = Path(__file__).resolve().parents[1] / "Roms"
SHA256 = {
    "nestest.nes": "f67d55fd6b3cf0bad1cc85f1df0d739c65b53e79cecb7fea8f77ec0eadab0004",
    "nestest.txt": "8291241ba9a0885b9a604a4685101a1473e22b3aa070bc828e3b8c342d7f71fb",
    "nestest.log": "442c4dd5539c7e88b3fd73c7b732a7eadbd22b47c2cd9e58397ef147f64f6f8f",
}
PPU_BASE_URL = ("https://raw.githubusercontent.com/christopherpow/nes-test-roms/"
                f"{REVISION}/blargg_ppu_tests_2005.09.15b")
PPU_SHA256 = {
    "palette_ram.nes": "11c1de16c67795b247169819a34b9d4dd46165478d6de19d7cd6e7311e906a80",
    "sprite_ram.nes": "81275795ea64dfe22f05e35ef3316e6cf84eba40fc9538fc637a08bf263a3110",
    "vram_access.nes": "a0cde2a3c98d9f62afcba62d4e8f4f4228574ff96ce96fbfdc777e1393c16ee6",
    "readme.txt": "733ccb7bab15485fbc0f6152e05dd2a353e585b8bbb854054c7d8abea9a9a36f",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("cpu", "ppu", "all"), default="cpu")
    args = parser.parse_args()
    assets = []
    if args.suite in ("cpu", "all"):
        assets.extend((name, f"{BASE_URL}/{name}", digest)
                      for name, digest in SHA256.items())
    if args.suite in ("ppu", "all"):
        assets.extend(("ppu-tests-readme.txt" if name == "readme.txt"
                       else f"ppu-{name}", f"{PPU_BASE_URL}/{name}", digest)
                      for name, digest in PPU_SHA256.items())
    DESTINATION.mkdir(parents=True, exist_ok=True)
    for name, url, expected_hash in assets:
        target = DESTINATION / name
        if (target.is_file()
                and hashlib.sha256(target.read_bytes()).hexdigest() == expected_hash):
            print(f"Verified: {target}")
            continue
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read(2 * 1024 * 1024 + 1)
        if hashlib.sha256(data).hexdigest() != expected_hash:
            raise ValueError(f"SHA-256 mismatch: {name}; file was not saved")
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(data)
        temporary.replace(target)
        print(f"Downloaded: {target}")


if __name__ == "__main__":
    main()
