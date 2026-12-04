"""NTSC Python APU and optional PCM synthesis; DMC sample DMA is pending.

One clock() is one CPU clock, including clocks stolen by OAM DMA. Cycle 0
is a get/APU phase; a $4017 write after it takes effect three clocks later,
or four clocks later after a put phase. Bus clocks this device before CPU
accesses, so reads can distinguish an IRQ raised on that very clock.

Timing references: https://www.nesdev.org/wiki/APU_Frame_Counter and
https://www.nesdev.org/wiki/APU_Status . CPU instruction-level I/O still
limits hardware accuracy; these clocks do not repair CPU bus microcycles.
"""

from array import array
import math
import sys

from apu_channels import Pulse, Triangle, Noise


# NTSC CPU frequency = 19,687,500 / 11 Hz. Keep sample phase rational.
CPU_CLOCK_NUM = 19687500
CPU_CLOCK_DEN = 11
SAMPLE_RATE = 48000

PULSE_MIX = tuple(95.88 / (8128 / value + 100) if value else 0.0
                  for value in range(31))


def _tnd_value(triangle, noise, dmc):
    value = triangle / 8227 + noise / 12241 + dmc / 22638
    return 159.79 / (1 / value + 100) if value else 0.0


# Exact three-dimensional table, rather than the smaller approximate TND LUT.
TND_MIX = tuple(_tnd_value(t, n, d) for t in range(16)
                for n in range(16) for d in range(128))


LENGTH_TABLE = (
    10, 254, 20, 2, 40, 4, 80, 6, 160, 8, 60, 10, 14, 12, 26, 14,
    12, 16, 24, 18, 48, 20, 96, 22, 192, 24, 72, 26, 16, 28, 32, 30,
)


class Apu2A03:
    """Python reference for register-visible APU behavior, without audio I/O."""

    def __init__(self, sample_rate=None, max_samples=4800):
        self._registers = bytearray(0x18)
        self._lengths = [0] * 4
        self._last_4017 = 0
        self.pulses = (Pulse(True), Pulse(False))
        self.triangle = Triangle()
        self.noise = Noise()
        self.sample_rate = None
        self._max_samples = max_samples
        self.dmc_irq = False  # Reserved source: DMC does not generate it yet.
        self.reset()
        if sample_rate is not None:
            self.enable_sampling(sample_rate, max_samples)

    def enable_sampling(self, sample_rate=SAMPLE_RATE, max_samples=4800):
        if not isinstance(sample_rate, int) or not 8000 <= sample_rate <= 192000:
            raise ValueError('Sample rate must be an integer from 8000 to 192000')
        if not isinstance(max_samples, int) or max_samples < 1:
            raise ValueError('PCM capacity must be a positive sample count')
        self.sample_rate = sample_rate
        self._max_samples = max_samples
        self._sample_step = sample_rate * CPU_CLOCK_DEN
        self._highpass = math.exp(-2 * math.pi * 90 / sample_rate)
        self._lowpass = 1 - math.exp(-2 * math.pi * 14000 / sample_rate)
        self.clear_pcm()

    def clear_pcm(self):
        """Discard buffered audio and sample/filter history at reset/seek."""
        self._pcm = array('h')
        self._sample_phase = 0
        self._sample_area = 0.0
        self._hp_input = self._hp_output = self._lp_output = 0.0

    @property
    def buffered_samples(self):
        return len(self._pcm)

    def drain_pcm(self):
        """Return mono signed 16-bit little-endian samples in order."""
        samples, self._pcm = self._pcm, array('h')
        if sys.byteorder != 'little':
            samples.byteswap()
        return samples.tobytes()

    @property
    def irq(self):
        return self.frame_irq or self.dmc_irq

    @property
    def length_counters(self):
        return tuple(self._lengths)

    def reset(self):
        # A warm reset silences channels, retains the last sequencer mode,
        # and re-applies it with IRQ inhibit cleared. Choose a deterministic
        # reset phase; analog power-up variation is outside this model.
        self.enabled = 0
        self._lengths[:] = [0] * 4
        for offset in (0, 4, 12):
            self._registers[offset] &= 0xDF  # Pulse/noise length halt resets.
        for index, pulse in enumerate(self.pulses):
            pulse.write(0, self._registers[index * 4])
        self.noise.write(0, self._registers[12])
        self._registers[0x15] = 0
        self._last_4017 &= 0x80
        self._registers[0x17] = self._last_4017
        self.five_step = bool(self._last_4017 & 0x80)
        self.irq_inhibit = False
        self.frame_irq = self.dmc_irq = False
        self.cpu_cycle = self.frame_cycle = 0
        self.quarter_frame_ticks = self.half_frame_ticks = 0
        self._last_frame_tick = -2
        self._irq_set_cycle = -1
        self._reset_delay = 3
        self.clear_pcm()

    def cpu_write(self, addr, data):
        addr &= 0xFFFF
        data &= 0xFF
        if 0x4000 <= addr <= 0x4013:
            if addr in (0x4009, 0x400D):
                return  # Unused hardware addresses, not extra latches.
            self._registers[addr - 0x4000] = data
            if addr < 0x4008:
                self.pulses[(addr - 0x4000) >> 2].write(addr & 3, data)
            elif addr < 0x400C:
                self.triangle.write(addr & 3, data)
            elif addr < 0x4010:
                self.noise.write(addr & 3, data)
            if addr in (0x4003, 0x4007, 0x400B, 0x400F):
                channel = (addr - 0x4000) >> 2
                if self.enabled & (1 << channel):
                    self._lengths[channel] = LENGTH_TABLE[data >> 3]
            elif addr == 0x4010 and not data & 0x80:
                self.dmc_irq = False
        elif addr == 0x4015:
            self.enabled = data & 0x1F
            self._registers[0x15] = self.enabled
            for channel in range(4):
                if not self.enabled & (1 << channel):
                    self._lengths[channel] = 0
            self.dmc_irq = False
            # Bit 4 is latched, but no DMA/sample engine exists in this stage.
            # Do not claim DMC-active status or fabricate sample completion.
        elif addr == 0x4017:
            self._last_4017 = data & 0xC0
            self._registers[0x17] = self._last_4017
            self.irq_inhibit = bool(data & 0x40)
            if self.irq_inhibit:
                self.frame_irq = False
            self._reset_delay = 4 if self.cpu_cycle & 1 else 3

    def read_status(self, open_bus=0, readonly=False):
        status = open_bus & 0x20
        for channel, length in enumerate(self._lengths):
            if length:
                status |= 1 << channel
        status |= 0x40 if self.frame_irq else 0
        status |= 0x80 if self.dmc_irq else 0
        if not readonly and self._irq_set_cycle != self.cpu_cycle:
            self.frame_irq = False
        return status

    def _frame_tick(self, half=False):
        # Adjacent sequencer and $4017 reset signals belong to the same APU
        # cycle, and must not clock the envelope/length units twice.
        if self.cpu_cycle - self._last_frame_tick < 2:
            return
        self._last_frame_tick = self.cpu_cycle
        self.quarter_frame_ticks += 1
        for pulse in self.pulses:
            pulse.envelope.clock()
        self.noise.envelope.clock()
        self.triangle.clock_linear()
        if half:
            self.half_frame_ticks += 1
            for channel, offset in enumerate((0, 4, 8, 12)):
                halt_mask = 0x80 if channel == 2 else 0x20
                halted = self._registers[offset] & halt_mask
                if self._lengths[channel] and not halted:
                    self._lengths[channel] -= 1
            for pulse in self.pulses:
                pulse.clock_sweep()

    def channel_levels(self):
        return (self.pulses[0].output(self._lengths[0]),
                self.pulses[1].output(self._lengths[1]),
                self.triangle.output(), self.noise.output(self._lengths[3]),
                self._registers[0x11] & 0x7F)

    def mixed_output(self):
        p1, p2, triangle, noise, dmc = self.channel_levels()
        return PULSE_MIX[p1 + p2] + TND_MIX[(triangle * 16 + noise) * 128 + dmc]

    def _sample(self):
        # Integrate the mixed DAC over each sample interval, splitting a CPU
        # clock at fractional boundaries. Phase survives drain/video frames.
        mixed = self.mixed_output()
        phase = self._sample_phase + self._sample_step
        if phase < CPU_CLOCK_NUM:
            self._sample_area += mixed * self._sample_step
            self._sample_phase = phase
            return
        if len(self._pcm) >= self._max_samples:
            raise BufferError('PCM buffer full; drain samples before advancing')
        weight = CPU_CLOCK_NUM - self._sample_phase
        average = (self._sample_area + mixed * weight) / CPU_CLOCK_NUM
        high = self._highpass * (self._hp_output + average - self._hp_input)
        self._hp_input, self._hp_output = average, high
        self._lp_output += self._lowpass * (high - self._lp_output)
        self._pcm.append(max(-32768, min(32767, round(self._lp_output * 16384))))
        self._sample_phase = phase - CPU_CLOCK_NUM
        self._sample_area = mixed * self._sample_phase

    def clock(self):
        self.cpu_cycle += 1
        self.frame_cycle += 1
        cycle = self.frame_cycle
        if cycle in (7457, 14913, 22371):
            self._frame_tick(half=cycle == 14913)
        if self.five_step:
            if cycle == 37281:
                self._frame_tick(half=True)
            elif cycle == 37282:
                self.frame_cycle = 0
        else:
            if 29828 <= cycle <= 29830 and not self.irq_inhibit:
                self.frame_irq = True
                self._irq_set_cycle = self.cpu_cycle
            if cycle == 29829:
                self._frame_tick(half=True)
            elif cycle == 29830:
                self.frame_cycle = 0
        if self._reset_delay:
            self._reset_delay -= 1
            if self._reset_delay == 0:
                self.five_step = bool(self._last_4017 & 0x80)
                self.frame_cycle = 0
                if self.five_step:
                    self._frame_tick(half=True)
        self.triangle.clock_timer(self._lengths[2])
        if not self.cpu_cycle & 1:
            for pulse in self.pulses:
                pulse.clock_timer()
            self.noise.clock_timer()
        if self.sample_rate is not None:
            self._sample()

    def snapshot(self):
        """Immutable values for tests/debugging; counters are software ints."""
        def envelope_state(envelope):
            return (envelope.control, envelope.start, envelope.divider,
                    envelope.decay)

        return {
            'registers': bytes(self._registers), 'enabled': self.enabled,
            'length_counters': self.length_counters,
            'cpu_cycle': self.cpu_cycle, 'frame_cycle': self.frame_cycle,
            'five_step': self.five_step, 'irq_inhibit': self.irq_inhibit,
            'frame_irq': self.frame_irq, 'dmc_irq': self.dmc_irq,
            'quarter_frame_ticks': self.quarter_frame_ticks,
            'half_frame_ticks': self.half_frame_ticks,
            'reset_delay': self._reset_delay,
            'pulses': tuple((p.control, p.sweep, p.period, p.timer, p.sequence,
                             p.sweep_divider, p.sweep_reload,
                             envelope_state(p.envelope)) for p in self.pulses),
            'triangle': (self.triangle.control, self.triangle.period,
                         self.triangle.timer, self.triangle.sequence,
                         self.triangle.linear, self.triangle.reload),
            'noise': (self.noise.control, self.noise.mode_period,
                      self.noise.timer, self.noise.shift,
                      envelope_state(self.noise.envelope)),
            'sample_phase': self._sample_phase,
            'buffered_samples': self.buffered_samples,
        }
