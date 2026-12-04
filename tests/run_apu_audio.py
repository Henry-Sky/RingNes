"""Render Python APU audio to WAV, with an optional local ROM or device output."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import time

from apu import Apu2A03, CPU_CLOCK_NUM, CPU_CLOCK_DEN, SAMPLE_RATE
from audio import AudioPlayer, WaveSink
from bus import Bus
from cartridge import Cartridge


ROOT = Path(__file__).resolve().parents[1]


def configure_tone(apu, channel='mix'):
    """Generated register fixture: pulse A4, triangle A3 and quiet noise."""
    selected = range(4) if channel == 'mix' else (
        {'pulse1': 0, 'pulse2': 1, 'triangle': 2, 'noise': 3}[channel],)
    apu.cpu_write(0x4017, 0xC0)
    apu.cpu_write(0x4015, sum(1 << index for index in selected))
    for index in selected:
        if index < 2:
            frequency = 440 if index == 0 else 660
            period = round(CPU_CLOCK_NUM / CPU_CLOCK_DEN / (16 * frequency)) - 1
            base = 0x4000 + 4 * index
            apu.cpu_write(base, 0xB8)  # 50% duty, halt length, constant volume 8.
            apu.cpu_write(base + 1, 8)  # Disable sweep without overflow muting.
            apu.cpu_write(base + 2, period & 255)
            apu.cpu_write(base + 3, (period >> 8) | 0x08)
        elif index == 2:
            period = round(CPU_CLOCK_NUM / CPU_CLOCK_DEN / (32 * 220)) - 1
            apu.cpu_write(0x4008, 0xFF)
            apu.cpu_write(0x400A, period & 255)
            apu.cpu_write(0x400B, (period >> 8) | 0x08)
        else:
            apu.cpu_write(0x400C, 0x32)
            apu.cpu_write(0x400E, 4)
            apu.cpu_write(0x400F, 0x08)


def render(output, seconds=1, channel='mix', rom=None, play=False):
    if not 0 < seconds <= 3600:
        raise ValueError('Duration must be greater than 0 and at most 3600 seconds')
    if rom is None:
        apu = Apu2A03(sample_rate=SAMPLE_RATE)
        configure_tone(apu, channel)
        clock = apu.clock
    else:
        bus = Bus()
        bus.insertCartridge(Cartridge(rom))
        bus.reset()
        apu = bus.apu
        apu.enable_sampling()
        clock = bus.clock
    # Ceiling ensures enough clocks for floor(seconds * sample_rate) samples.
    clocks = int(seconds * CPU_CLOCK_NUM / CPU_CLOCK_DEN + 0.999999)
    expected_samples = clocks * SAMPLE_RATE * CPU_CLOCK_DEN // CPU_CLOCK_NUM
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    sample_count = peak = 0
    from array import array
    import sys
    with WaveSink(output) as sink:
        while apu.cpu_cycle < clocks:
            clock()
            if apu.buffered_samples >= 480:
                pcm = apu.drain_pcm()
                sink.write(pcm)
                samples = array('h')
                samples.frombytes(pcm)
                if sys.byteorder != 'little':
                    samples.byteswap()
                peak = max(peak, max(map(abs, samples), default=0))
                sample_count += len(samples)
        pcm = apu.drain_pcm()
        sink.write(pcm)
        samples = array('h')
        samples.frombytes(pcm)
        if sys.byteorder != 'little':
            samples.byteswap()
        peak = max(peak, max(map(abs, samples), default=0))
        sample_count += len(samples)
    report = {'wav': str(output.resolve()), 'sample_rate': SAMPLE_RATE,
              'samples': sample_count, 'expected_samples': expected_samples,
              'peak': peak, 'render_seconds': time.perf_counter() - started,
              'simulated_seconds': clocks * CPU_CLOCK_DEN / CPU_CLOCK_NUM,
              'source': str(rom) if rom is not None else channel}
    if sample_count != expected_samples:
        raise RuntimeError(f'Incorrect audio sample count: {report}')
    if play:
        # Render first, then stream the finished file at the device's rate.
        # This also allows listening when Python emulation is below real time.
        import wave
        player = AudioPlayer()
        try:
            player.start()
            with wave.open(str(output), 'rb') as source:
                pcm = source.readframes(player.block_frames)
                while pcm:
                    player.check_error()
                    if player.queued_frames >= player.target_frames:
                        time.sleep(0.002)
                        continue
                    if player.submit(pcm):
                        pcm = source.readframes(player.block_frames)
            # Pad the tail so even a short file can pass the prebuffer gate.
            player.submit(bytes(player.target_frames * 2))
            while player.queued_frames:
                player.check_error()
                time.sleep(0.002)
            time.sleep(0.05)  # Let the final device buffer reach the output.
            report['underruns'] = player.underruns
        finally:
            player.close()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom', type=Path)
    parser.add_argument('--seconds', type=float, default=1)
    parser.add_argument('--channel', choices=('mix', 'pulse1', 'pulse2',
                                             'triangle', 'noise'), default='mix')
    parser.add_argument('--output', type=Path, default=ROOT / 'logs/apu-demo.wav')
    parser.add_argument('--play', action='store_true')
    args = parser.parse_args()
    report = render(args.output, args.seconds, args.channel, args.rom, args.play)
    path = ROOT / 'logs'
    path.mkdir(exist_ok=True)
    stamp = datetime.now().astimezone().strftime('%Y%m%d-%H%M%S-%f%z')
    (path / f'apu-audio-{stamp}.json').write_text(
        json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
