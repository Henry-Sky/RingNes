"""Run hardware/PCM contracts and state/byte differential tests on native APU."""

import random
import unittest

from apu import Apu2A03
from native_build import extension_path, load_native_module
from tests.test_apu import ApuTests as _ApuTests
from tests.test_apu_audio import PcmTests as _PcmTests, WaveformTests as _WaveformTests
from tests.run_apu_audio import configure_tone

module = load_native_module() if extension_path().is_file() else None
NativeApu = module.NativeApu if module else None


@unittest.skipIf(module is None, 'Build native core first')
class NativeApuContractTests(_ApuTests):
    apu_class = NativeApu


@unittest.skipIf(module is None, 'Build native core first')
class NativePcmContractTests(_PcmTests):
    apu_class = NativeApu


@unittest.skipIf(module is None, 'Build native core first')
class NativeWaveformContractTests(_WaveformTests):
    envelope_class = module.NativeEnvelope if module else None
    pulse_class = module.NativePulse if module else None
    triangle_class = module.NativeTriangle if module else None
    noise_class = module.NativeNoise if module else None


@unittest.skipIf(module is None, 'Build native core first')
class NativeApuDifferentialTests(unittest.TestCase):
    def assert_equal(self, reference, native):
        self.assertEqual(reference.snapshot(), native.snapshot())
        self.assertEqual(reference.channel_levels(), native.channel_levels())
        self.assertEqual(reference.mixed_output(), native.mixed_output())
        self.assertEqual(reference._lp_output, native._lp_output)
        self.assertEqual(reference.drain_pcm(), native.drain_pcm())

    def test_all_four_tones_and_noise_modes_match_exact_pcm(self):
        for rate in (8000, 44100, 48000, 96000, 192000):
            for channel in ('pulse1', 'pulse2', 'triangle', 'noise', 'mix'):
                with self.subTest(rate=rate, channel=channel):
                    reference = Apu2A03(sample_rate=rate)
                    native = NativeApu(sample_rate=rate)
                    for apu in (reference, native):
                        configure_tone(apu, channel)
                        apu.cpu_write(0x400E, 0x80)  # Short, fastest noise.
                    for _ in range(3):
                        for _ in range(4096):
                            reference.clock()
                        native.advance(4096)
                        self.assert_equal(reference, native)

    def test_random_timed_writes_reads_resets_and_sampling_reconfiguration(self):
        reference = Apu2A03(sample_rate=48000)
        native = NativeApu(sample_rate=48000)
        rng = random.Random(0x2A03)
        addresses = list(range(0x4000, 0x4018))
        for index in range(1000):
            count = rng.randrange(1, 1500)
            for _ in range(count):
                reference.clock()
            native.advance(count)
            address, value = rng.choice(addresses), rng.randrange(-256, 512)
            reference.cpu_write(address, value)
            native.cpu_write(address, value)
            readonly = bool(index & 1)
            data_latch = rng.randrange(256)
            self.assertEqual(reference.read_status(data_latch, readonly),
                             native.read_status(data_latch, readonly))
            if index % 137 == 0:
                reference.reset()
                native.reset()
            if index % 113 == 0:
                rate = rng.choice((44100, 48000, 96000))
                reference.enable_sampling(rate)
                native.enable_sampling(rate)
            self.assert_equal(reference, native)

    def test_frame_event_boundaries_match_cycle_by_cycle(self):
        reference, native = Apu2A03(), NativeApu()
        for value in (0, 0x80, 0x40, 0xC0, 0):
            reference.cpu_write(0x4017, value)
            native.cpu_write(0x4017, value)
            for cycle in range(38000):
                reference.clock()
                native.clock()
                if cycle % 200 == 0 or reference.frame_cycle in (
                        7456, 7457, 7458, 14913, 22371, 29828, 29829, 29830,
                        37280, 37281, 0):
                    self.assert_equal(reference, native)
                    self.assertEqual(reference.read_status(0x20), native.read_status(0x20))

    def test_clock_budgets_and_python_integer_io_masking(self):
        native = NativeApu()
        for count in (-1, 10000001):
            with self.assertRaises(ValueError):
                native.advance(count)
        reference = Apu2A03()
        for value in (-1, 1 << 100, (1 << 100) + 255):
            reference.cpu_write(0x14003, value)
            native.cpu_write(0x14003, value)
        self.assert_equal(reference, native)
        native.advance(0)


del _ApuTests, _PcmTests, _WaveformTests
