"""Compare Python/native whole-core FPS and frame-boundary state, without Tk."""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import platform
import sys
import time

from bus import Bus
from cartridge import Cartridge
from native_build import load_native_bus

ROOT = Path(__file__).resolve().parents[1]


def frame_state(bus, rgb):
    return {
        'rgb_sha256': hashlib.sha256(rgb).hexdigest(),
        'cpu': {name: getattr(bus.cpu, name)
                for name in ('a', 'x', 'y', 'pc', 'status', 'stkp')},
        'cpu_ram_sha256': hashlib.sha256(bus.cpuRam).hexdigest(),
        'ppu_ports': [bus.ppu.cpuRead(index, True) for index in range(8)],
        'vram': bus.ppu.vram_addr, 'tram': bus.ppu.tram_addr,
        'fine_x': bus.ppu.fine_x, 'nmi': bus.ppu.nmi,
        'oam': [bus.ppu.read_oam_byte(index) for index in range(256)],
        'apu': bus.apu.snapshot(),
    }


def compare(rom, frames=12, warmup=4, include_ppu_only=False):
    if frames < 1 or warmup < 0:
        raise ValueError('frames must be positive and warmup nonnegative')
    buses = {}
    modes = ('python', 'cython-ppu', 'cython') if include_ppu_only else ('python', 'cython')
    for backend in modes:
        cart = Cartridge(rom)
        bus = Bus(backend='python' if backend == 'python' else 'cython')
        bus.insertCartridge(cart)
        if backend == 'cython':
            bus = load_native_bus()(cart)
        bus.reset()
        buses[backend] = bus
    samples = {backend: [] for backend in buses}
    states = []
    for index in range(frames + warmup):
        boundary = {}
        order = modes if index % 2 == 0 else tuple(reversed(modes))
        for backend in order:
            bus = buses[backend]
            bus.ppu.frame_complete = False
            clocks = 0
            start = time.perf_counter()
            while not bus.ppu.frame_complete:
                if backend == 'cython':
                    clocks += bus.advance(min(1024, 100000 - clocks))
                else:
                    bus.clock()
                    clocks += 1
                if clocks >= 100000:
                    raise RuntimeError('Frame watchdog exceeded')
            elapsed = time.perf_counter() - start
            rgb_start = time.perf_counter()
            rgb = (bus.ppu.rgb_bytes() if backend != 'python' else bytes(
                channel for pixel in bus.ppu.GetScreen().ColData
                for channel in (pixel.red, pixel.green, pixel.blue)))
            rgb_seconds = time.perf_counter() - rgb_start
            boundary[backend] = frame_state(bus, rgb)
            boundary[backend]['clocks'] = clocks
            if index >= warmup:
                samples[backend].append({'core_seconds': elapsed,
                                         'rgb_seconds': rgb_seconds})
        for backend in modes[1:]:
            if boundary['python'] != boundary[backend]:
                differences = [key for key in boundary['python']
                               if boundary['python'][key] != boundary[backend][key]]
                raise RuntimeError(
                    f'Backend mismatch ({backend}) at frame {index}: {differences}')
        states.append({'frame': index,
                       'rgb_sha256': boundary['python']['rgb_sha256'],
                       'clocks': boundary['python']['clocks']})
    results = {}
    for backend, timings in samples.items():
        core_seconds = sum(value['core_seconds'] for value in timings)
        rgb_seconds = sum(value['rgb_seconds'] for value in timings)
        results[backend] = {
            'core_fps': frames / core_seconds,
            'with_rgb_fps': frames / (core_seconds + rgb_seconds),
            'mean_frame_ms': core_seconds / frames * 1000,
            'mean_rgb_ms': rgb_seconds / frames * 1000,
            'samples': timings}
    return {
        'rom': str(Path(rom).resolve()), 'warmup_frames': warmup,
        'timed_frames': frames, 'matching_frames': len(states),
        'order': 'alternated per frame', 'python': sys.version,
        'platform': platform.platform(), 'results': results,
        'speedup': results['cython']['core_fps'] / results['python']['core_fps'],
        'frame_checks': states,
        'scope': 'Native CPU/PPU/Bus/DMA/controllers versus Python reference; no GUI or IPC'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rom', type=Path)
    parser.add_argument('--frames', type=int, default=12)
    parser.add_argument('--warmup', type=int, default=4)
    parser.add_argument('--include-ppu-only', action='store_true',
                        help='also measure the previous Python CPU/native PPU bridge')
    args = parser.parse_args()
    try:
        report = compare(args.rom, args.frames, args.warmup, args.include_ppu_only)
    except (OSError, ValueError, RuntimeError, NotImplementedError) as error:
        parser.exit(1, f'{error}\n')
    directory = ROOT / 'logs'
    directory.mkdir(exist_ok=True)
    stamp = datetime.now().astimezone().strftime('%Y%m%d-%H%M%S-%f%z')
    path = directory / f'native-benchmark-{args.rom.stem}-{stamp}.json'
    path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({**{key: report[key] for key in ('matching_frames', 'speedup')},
                      'fps': {backend: data['core_fps']
                              for backend, data in report['results'].items()},
                      'report': str(path)}, indent=2))


if __name__ == '__main__':
    main()
