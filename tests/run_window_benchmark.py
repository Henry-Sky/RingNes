"""Compare real Tk window cadence; requires a desktop and a local ROM."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import statistics
import sys
import time

from display import Display
from main import RingNES


ROOT = Path(__file__).resolve().parents[1]


def measure(rom_path, mode, frames, warmup, scale, audio=False):
    import tkinter as tk

    (ROOT / 'logs').mkdir(exist_ok=True)
    root = tk.Tk()
    app = RingNES(rom_path, scale=scale, audio=audio,
                  log_path=ROOT / 'logs/window-audio-core.log' if audio else None)
    if mode == 'baseline':
        # Reproduce the former 8 ms poll and default _tkinter wait.
        app._watch_core = lambda: None
        app._configure_tk_wait = lambda: None
    original = Display.draw_rgb
    stamps, draws, cpu_stamps = [], [], []
    count = 0
    timed_out = False

    def draw(display, rgb):
        nonlocal count
        started = time.perf_counter()
        original(display, rgb)
        ended = time.perf_counter()
        count += 1
        if count > warmup:
            stamps.append(ended)
            draws.append(ended - started)
            cpu_stamps.append(time.process_time())
        if count >= warmup + frames:
            root.after_idle(app.close)

    def timeout():
        nonlocal timed_out
        timed_out = True
        app.close()

    Display.draw_rgb = draw
    root.after(30000, timeout)
    try:
        exit_code = app.start(root)
    finally:
        Display.draw_rgb = original
    if timed_out or exit_code or len(stamps) < frames:
        raise RuntimeError(f'{mode}: incomplete window benchmark '
                           f'({len(stamps)}/{frames} frames, exit {exit_code})')
    intervals = [b - a for a, b in zip(stamps, stamps[1:])]
    elapsed = stamps[-1] - stamps[0]
    return {
        'mode': mode, 'frames': len(stamps),
        'display_fps': len(intervals) / elapsed,
        'mean_frame_ms': statistics.mean(intervals) * 1000,
        'p95_frame_ms': sorted(intervals)[int((len(intervals) - 1) * 0.95)] * 1000,
        'mean_upload_ms': statistics.mean(draws) * 1000,
        'gui_cpu_percent': (cpu_stamps[-1] - cpu_stamps[0]) / elapsed * 100,
        'core_fps': app._core_fps, 'worker_reaped': not app.core.is_alive,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rom_path', type=Path)
    parser.add_argument('--frames', type=int, default=180)
    parser.add_argument('--warmup', type=int, default=30)
    parser.add_argument('--scale', type=int, choices=(1, 2, 3, 4), default=2)
    parser.add_argument('--mode', choices=('compare', 'baseline', 'optimized'),
                        default='compare')
    parser.add_argument('--audio', action='store_true',
                        help='include PCM generation and real audio playback')
    args = parser.parse_args()
    if args.frames < 2 or args.warmup < 0:
        parser.error('frames must be at least 2 and warmup must be nonnegative')
    modes = ('baseline', 'optimized') if args.mode == 'compare' else (args.mode,)
    results = [measure(args.rom_path, mode, args.frames, args.warmup, args.scale, args.audio)
               for mode in modes]
    report = {'python': sys.version, 'scale': args.scale, 'warmup': args.warmup,
              'audio': args.audio,
              'scope': 'Real Tk RGB uploads; core paced by audio when enabled, '
                       'otherwise capped at 60 FPS. '
                       'Cadence does not measure physical monitor presentation.',
              'results': results}
    directory = ROOT / 'logs'
    directory.mkdir(exist_ok=True)
    stamp = datetime.now().astimezone().strftime('%Y%m%d-%H%M%S-%f%z')
    path = directory / f'window-benchmark-{stamp}.json'
    path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    print(f'Report: {path}')


if __name__ == '__main__':
    main()
