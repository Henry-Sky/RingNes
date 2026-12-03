"""Download pinned nestest resources locally, checking their SHA-256 hashes."""

import hashlib
from pathlib import Path
import urllib.request


REVISION = "95d8f621ae55cee0d09b91519a8989ae0e64753b"
BASE_URL = ("https://raw.githubusercontent.com/christopherpow/nes-test-roms/"
            f"{REVISION}/other")
DESTINATION = Path(__file__).resolve().parents[1] / "Roms/tests/nestest"
SHA256 = {
    "nestest.nes": "f67d55fd6b3cf0bad1cc85f1df0d739c65b53e79cecb7fea8f77ec0eadab0004",
    "nestest.txt": "8291241ba9a0885b9a604a4685101a1473e22b3aa070bc828e3b8c342d7f71fb",
    "nestest.log": "442c4dd5539c7e88b3fd73c7b732a7eadbd22b47c2cd9e58397ef147f64f6f8f",
}


def main():
    DESTINATION.mkdir(parents=True, exist_ok=True)
    for name, expected_hash in SHA256.items():
        target = DESTINATION / name
        if (target.is_file()
                and hashlib.sha256(target.read_bytes()).hexdigest() == expected_hash):
            print(f"Verified: {target}")
            continue
        with urllib.request.urlopen(f"{BASE_URL}/{name}", timeout=30) as response:
            data = response.read(2 * 1024 * 1024 + 1)
        if hashlib.sha256(data).hexdigest() != expected_hash:
            raise ValueError(f"SHA-256 mismatch: {name}; file was not saved")
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(data)
        temporary.replace(target)
        print(f"Downloaded: {target}")


if __name__ == "__main__":
    main()
