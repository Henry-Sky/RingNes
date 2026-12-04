"""Paired whole-core benchmark: previous Python APU versus native APU.

Both variants use the same native CPU/PPU/Bus. PCM generation is enabled;
no window, device I/O or frame limiter is included in the timed region.
"""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import platform
import sys
import tempfile
import time

from cartridge import Cartridge
from native_build import load_native_bus
from tests.run_benchmark import frame_state
from tests.test_runtime import write_rom

ROOT = Path(__file__).resolve().parents[1]


def write_tone_rom(path):
    program = bytearray([0x78])  # SEI; sustained four-channel register fixture.
    settings = ((0x4017, 0xC0), (0x4015, 15),
                (0x4000, 0xB8), (0x4001, 8), (0x4002, 0xFD), (0x4003, 8),
                (0x4004, 0x78), (0x4005, 8), (0x4006, 0xA8), (0x4007, 8),
                (0x4008, 0xFF), (0x400A, 0xFD), (0x400B, 8),
                (0x400C, 0x32), (0x400E, 0x80), (0x400F, 8), (0x4011, 64))
    for addr, value in settings:
        program.extend((0xA9, value, 0x8D, addr & 255, addr >> 8))
    loop = 0x8000 + len(program)
    program.extend((0x4C, loop & 255, loop >> 8))
    write_rom(path, program)


def compare(rom, frames=12, warmup=4):
    if frames < 1 or warmup < 0:
        raise ValueError('frames must be positive and warmup nonnegative')
    factory = load_native_bus()
    buses = {mode: factory(Cartridge(rom), apu_backend=mode)
             for mode in ('python', 'cython')}
    for bus in buses.values():
        bus.reset()
        bus.apu.enable_sampling()
    times = {mode: [] for mode in buses}
    checks = []
    for frame in range(frames + warmup):
        states = {}
        order = ('python', 'cython') if frame % 2 == 0 else ('cython', 'python')
        for mode in order:
            bus = buses[mode]
            bus.ppu.frame_complete = False
            dots = 0
            started = time.perf_counter()
            while not bus.ppu.frame_complete:
                dots += bus.advance(min(1024, 100000 - dots))
                if dots >= 100000:
                    raise RuntimeError('PPU frame watchdog exceeded')
            elapsed = time.perf_counter() - started
            pcm = bus.apu.drain_pcm()
            state = frame_state(bus, bus.ppu.rgb_bytes())
            state.update(ppu_dots=dots, pcm_samples=len(pcm) // 2,
                         pcm_sha256=hashlib.sha256(pcm).hexdigest())
            states[mode] = state
            if frame >= warmup:
                times[mode].append(elapsed)
        if states['python'] != states['cython']:
            changed = [key for key in states['python']
                       if states['python'][key] != states['cython'][key]]
            raise RuntimeError(f'Frame {frame}: backend mismatch in {changed}')
        checks.append({'frame': frame, 'samples': states['python']['pcm_samples'],
                       'pcm_sha256': states['python']['pcm_sha256']})
    results = {mode: {'core_fps': frames / sum(values),
                      'mean_frame_ms': sum(values) / frames * 1000,
                      'samples_seconds': values} for mode, values in times.items()}
    return {'rom': str(Path(rom).resolve()), 'python': sys.version,
            'platform': platform.platform(), 'warmup_frames': warmup,
            'timed_frames': frames, 'matching_frames': len(checks),
            'scope': __doc__, 'order': 'alternated per frame',
            'results': results, 'frame_checks': checks,
            'speedup': results['cython']['core_fps'] / results['python']['core_fps']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path)
    parser.add_argument('--frames', type=int, default=12)
    parser.add_argument('--warmup', type=int, default=4)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        rom = args.rom
        if rom is None:
            rom = Path(directory) / 'four-channel-tone.nes'
            write_tone_rom(rom)
        report = compare(rom, args.frames, args.warmup)
    output = ROOT / 'logs'
    output.mkdir(exist_ok=True)
    stamp = datetime.now().astimezone().strftime('%Y%m%d-%H%M%S-%f%z')
    path = output / f'apu-benchmark-{stamp}.json'
    path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'matching_frames': report['matching_frames'],
                      'speedup': report['speedup'],
                      'fps': {key: value['core_fps']
                              for key, value in report['results'].items()},
                      'report': str(path)}, indent=2))


if __name__ == '__main__':
    main()
