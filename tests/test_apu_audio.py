"""Waveform hardware behavior and deterministic, device-free PCM checks."""

from array import array
import statistics
import sys
import unittest

from apu import Apu2A03, CPU_CLOCK_NUM, CPU_CLOCK_DEN, PULSE_MIX, TND_MIX
from apu_channels import Envelope, Pulse, Triangle, Noise
from tests.run_apu_audio import configure_tone


class WaveformTests(unittest.TestCase):
    envelope_class = Envelope
    pulse_class = Pulse
    triangle_class = Triangle
    noise_class = Noise

    def test_envelope_divider_decay_restart_and_constant_override(self):
        env = self.envelope_class()
        env.control = 0x11
        env.start = True
        env.clock()
        self.assertEqual((env.decay, env.divider, env.output()), (15, 1, 1))
        env.clock()
        self.assertEqual(env.decay, 15)
        env.clock()
        self.assertEqual(env.decay, 14)
        env.control = 1
        self.assertEqual(env.output(), 14)
        env.start = True
        env.clock()
        self.assertEqual(env.decay, 15)

    def test_envelope_loop_and_nonloop_zero(self):
        env = self.envelope_class()
        env.control = 0x20
        env.clock()
        self.assertEqual(env.decay, 15)
        for _ in range(15):
            env.clock()
        self.assertEqual(env.decay, 0)
        env.control = 0
        env.clock()
        self.assertEqual(env.decay, 0)

    def test_pulse_duty_sequences_and_length_gate(self):
        expected = ('01000000', '01100000', '01111000', '10011111')
        pulse = self.pulse_class(True)
        pulse.write(1, 8)
        pulse.write(2, 20)
        for duty in range(4):
            pulse.write(0, (duty << 6) | 0x1F)
            values = []
            for position in range(8):
                pulse.sequence = position
                values.append(str(int(pulse.output(1) != 0)))
                self.assertEqual(pulse.output(0), 0)
            self.assertEqual(''.join(values), expected[duty])

    def test_pulse_timer_period_and_register_write_phase(self):
        pulse = self.pulse_class(True)
        pulse.write(2, 10)
        pulse.clock_timer()
        self.assertEqual(pulse.sequence, 1)
        for _ in range(10):
            pulse.clock_timer()
        self.assertEqual(pulse.sequence, 1)
        pulse.clock_timer()
        self.assertEqual(pulse.sequence, 2)
        pulse.timer = 5
        pulse.write(2, 30)
        self.assertEqual(pulse.sequence, 2)
        pulse.write(3, 1)
        self.assertEqual((pulse.period, pulse.sequence, pulse.timer), (286, 0, 5))
        self.assertTrue(pulse.envelope.start)

    def test_sweep_negation_differs_between_pulses(self):
        for first, target in ((True, 49), (False, 50)):
            pulse = self.pulse_class(first)
            pulse.period = 100
            pulse.write(1, 0x89)
            pulse.clock_sweep()
            self.assertEqual(pulse.period, target)
            self.assertFalse(pulse.sweep_reload)

    def test_sweep_mutes_even_when_disabled_but_negate_can_prevent_overflow(self):
        pulse = self.pulse_class(True)
        pulse.write(0, 0xFF)
        pulse.period = 0x500
        self.assertEqual(pulse.output(1), 0)
        pulse.write(1, 8)
        self.assertEqual(pulse.output(1), 15)
        pulse.period = 7
        self.assertEqual(pulse.output(1), 0)

    def test_sweep_reload_does_not_skip_a_due_sweep_and_divider_counts(self):
        pulse = self.pulse_class(False)
        pulse.period = 100
        pulse.write(1, 0xA1)  # Enabled, divider 2, positive half-period delta.
        pulse.clock_sweep()
        self.assertEqual((pulse.period, pulse.sweep_divider), (150, 2))
        pulse.clock_sweep()
        pulse.clock_sweep()
        self.assertEqual(pulse.period, 150)
        pulse.clock_sweep()
        self.assertEqual(pulse.period, 225)

    def test_triangle_linear_reload_and_control(self):
        tri = self.triangle_class()
        tri.write(0, 3)
        tri.write(3, 0)
        tri.clock_linear()
        self.assertEqual(tri.linear, 3)
        self.assertFalse(tri.reload)
        tri.clock_linear()
        self.assertEqual(tri.linear, 2)
        tri.write(0, 0x83)
        tri.write(3, 0)
        for _ in range(4):
            tri.clock_linear()
            self.assertEqual(tri.linear, 3)
        self.assertTrue(tri.reload)

    def test_triangle_sequence_holds_dac_when_halted_and_high_write_keeps_phase(self):
        tri = self.triangle_class()
        tri.sequence = 0
        tri.period = 2
        tri.linear = 3
        tri.clock_timer(1)
        self.assertEqual(tri.output(), 14)
        for _ in range(2):
            tri.clock_timer(1)
        self.assertEqual(tri.output(), 14)
        tri.clock_timer(1)
        self.assertEqual(tri.output(), 13)
        for _ in range(20):
            tri.clock_timer(0)
        self.assertEqual(tri.output(), 13)
        tri.write(3, 0)
        self.assertEqual(tri.sequence, 2)

    def test_noise_period_is_in_cpu_clocks_and_short_mode_uses_bit_six(self):
        noise = self.noise_class()
        noise.clock_timer()  # One half-rate APU tick.
        self.assertEqual(noise.shift, 0x4000)
        noise.clock_timer()
        self.assertEqual(noise.shift, 0x4000)
        noise.clock_timer()
        self.assertEqual(noise.shift, 0x2000)  # Four CPU clocks per shift.
        for mode, expected in ((0, 0x4020), (0x80, 0x20)):
            noise.shift = 0x41
            noise.timer = 0
            noise.write(2, mode)
            noise.clock_timer()
            self.assertEqual(noise.shift, expected)

    def test_noise_long_sequence_repeats_after_32767_shifts(self):
        noise = self.noise_class()
        for _ in range(32766):
            noise.timer = 0
            noise.clock_timer()
            self.assertNotEqual(noise.shift, 1)
        noise.timer = 0
        noise.clock_timer()
        self.assertEqual(noise.shift, 1)

    def test_noise_gate_envelope_and_mode_write_preserve_lfsr(self):
        noise = self.noise_class()
        noise.write(0, 0x1F)
        noise.shift = 2
        noise.write(2, 0x80)
        noise.write(3, 0)
        self.assertEqual(noise.shift, 2)
        self.assertEqual(noise.output(1), 15)
        self.assertEqual(noise.output(0), 0)
        noise.shift = 3
        self.assertEqual(noise.output(1), 0)


class PcmTests(unittest.TestCase):
    apu_class = Apu2A03

    @staticmethod
    def clock(apu, count):
        for _ in range(count):
            apu.clock()

    def test_disabled_capture_has_no_buffer_growth(self):
        apu = self.apu_class()
        configure_tone(apu)
        self.clock(apu, 60000)
        self.assertEqual(apu.buffered_samples, 0)

    def test_rational_sample_count_and_drain_preserve_fractional_phase(self):
        apu = self.apu_class(sample_rate=48000)
        total = emitted = 0
        for chunk in (1, 37, 80, 1024, 4999, 20000):
            self.clock(apu, chunk)
            total += chunk
            emitted += len(apu.drain_pcm()) // 2
            self.assertEqual(emitted, total * 48000 * CPU_CLOCK_DEN // CPU_CLOCK_NUM)

    def test_pcm_is_identical_for_different_drain_boundaries(self):
        whole, split = (self.apu_class(sample_rate=48000) for _ in range(2))
        for apu in (whole, split):
            configure_tone(apu)
        self.clock(whole, 20000)
        blocks = []
        for _ in range(200):
            self.clock(split, 100)
            blocks.append(split.drain_pcm())
        self.assertEqual(b''.join(blocks), whole.drain_pcm())

    def test_silence_and_reset_clear_buffers_and_filter_history(self):
        apu = self.apu_class(sample_rate=48000)
        self.clock(apu, 2000)
        self.assertEqual(set(apu.drain_pcm()), {0})
        configure_tone(apu)
        self.clock(apu, 2000)
        self.assertGreater(apu.buffered_samples, 0)
        apu.reset()
        self.assertEqual(apu.buffered_samples, 0)
        self.assertEqual(apu._sample_phase, 0)
        self.assertEqual(apu._lp_output, 0)

    def test_capture_capacity_is_bounded_and_overflow_is_explicit(self):
        apu = self.apu_class(sample_rate=48000, max_samples=1)
        with self.assertRaisesRegex(BufferError, 'drain'):
            self.clock(apu, 100)
        self.assertEqual(apu.buffered_samples, 1)
        self.assertEqual(len(apu.drain_pcm()), 2)

    def test_nonlinear_mixer_zero_and_dmc_direct_dac(self):
        self.assertEqual(PULSE_MIX[0], 0)
        self.assertEqual(TND_MIX[0], 0)
        self.assertAlmostEqual(PULSE_MIX[15], 95.88 / (8128 / 15 + 100))
        apu = self.apu_class()
        apu.cpu_write(0x4011, 0xFF)
        self.assertEqual(apu.channel_levels()[-1], 127)
        self.assertGreater(apu.mixed_output(), 0)
        self.assertEqual(apu.read_status() & 0x10, 0)

    def test_pulse_and_triangle_pcm_frequencies_match_timer_equations(self):
        for channel, factor, frequency in (('pulse1', 16, 440),
                                           ('triangle', 32, 220)):
            apu = self.apu_class(sample_rate=48000)
            configure_tone(apu, channel)
            self.clock(apu, 120000)
            samples = array('h')
            samples.frombytes(apu.drain_pcm())
            if sys.byteorder != 'little':
                samples.byteswap()
            edges = [i for i in range(241, len(samples))
                     if samples[i - 1] <= 0 < samples[i]]
            self.assertGreater(len(edges), 10)
            observed = 48000 / statistics.mean(b - a for a, b in zip(edges, edges[1:]))
            period = round(CPU_CLOCK_NUM / CPU_CLOCK_DEN / (factor * frequency)) - 1
            expected = CPU_CLOCK_NUM / CPU_CLOCK_DEN / (factor * (period + 1))
            self.assertAlmostEqual(observed, expected, delta=1)
            self.assertLess(max(map(abs, samples)), 32767)

    def test_sampling_configuration_bounds(self):
        for rate in (0, 7999, 192001, 48000.5):
            with self.assertRaises(ValueError):
                self.apu_class(sample_rate=rate)
        with self.assertRaises(ValueError):
            self.apu_class(sample_rate=48000, max_samples=0)
