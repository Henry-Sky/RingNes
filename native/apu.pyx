# cython: language_level=3
"""Typed APU and PCM kernel, equivalent to apu.py and apu_channels.py.

No clocks are skipped. Python modules remain the behavioral reference;
all per-clock channel, mixing and sample arithmetic stays in C here.
"""

import math as _apu_math
from libc.math cimport floor
from libc.stdint cimport int64_t
from apu import PULSE_MIX as _py_pulse_mix, TND_MIX as _py_tnd_mix
from apu import LENGTH_TABLE as _py_lengths
from apu_channels import DUTY as _py_duty, TRIANGLE as _py_triangle
from apu_channels import NOISE_PERIODS as _py_noise_periods

cdef int APU_CPU_NUM = 19687500
cdef int APU_CPU_DEN = 11
cdef int _apu_duty[4][8]
cdef int _apu_triangle[32]
cdef int _apu_noise_periods[16]
cdef int _apu_lengths[32]
cdef double _apu_pulse_mix[31]
cdef double _apu_tnd_mix[32768]
for _i in range(4):
    for _j in range(8):
        _apu_duty[_i][_j] = _py_duty[_i][_j]
for _i in range(32):
    _apu_triangle[_i] = _py_triangle[_i]
    _apu_lengths[_i] = _py_lengths[_i]
for _i in range(16):
    _apu_noise_periods[_i] = _py_noise_periods[_i]
for _i in range(31):
    _apu_pulse_mix[_i] = _py_pulse_mix[_i]
for _i in range(32768):
    _apu_tnd_mix[_i] = _py_tnd_mix[_i]

cdef inline int _apu_round_even(double value) noexcept:
    cdef double lower = floor(value)
    cdef double fraction = value - lower
    cdef int result = <int>lower
    if fraction > 0.5 or (fraction == 0.5 and result & 1):
        result += 1
    return result

cdef class NativeEnvelope:
    cdef public int control, divider, decay
    cdef public bint start

    def __init__(self):
        self.control = 0
        self.start = False
        self.divider = self.decay = 0

    cpdef void clock(self) noexcept:
        cdef int period = self.control & 15
        if self.start:
            self.start = False
            self.decay = 15
            self.divider = period
        elif self.divider:
            self.divider -= 1
        else:
            self.divider = period
            if self.decay:
                self.decay -= 1
            elif self.control & 0x20:
                self.decay = 15

    cpdef int output(self) noexcept:
        return self.control & 15 if self.control & 0x10 else self.decay

cdef class NativePulse:
    cdef public int control, sweep, period, timer, sequence, sweep_divider
    cdef public bint first, sweep_reload
    cdef public NativeEnvelope envelope

    def __init__(self, first):
        self.first = first
        self.control = self.sweep = self.period = 0
        self.timer = self.sequence = self.sweep_divider = 0
        self.sweep_reload = False
        self.envelope = NativeEnvelope()

    cpdef void write(self, int register, int data) noexcept:
        if register == 0:
            self.control = self.envelope.control = data
        elif register == 1:
            self.sweep = data
            self.sweep_reload = True
        elif register == 2:
            self.period = (self.period & 0x700) | data
        elif register == 3:
            self.period = (self.period & 255) | ((data & 7) << 8)
            self.sequence = 0
            self.envelope.start = True

    cpdef void clock_timer(self) noexcept:
        if self.timer:
            self.timer -= 1
        else:
            self.timer = self.period
            self.sequence = (self.sequence + 1) & 7

    cpdef int sweep_target(self) noexcept:
        cdef int change = self.period >> (self.sweep & 7)
        if self.sweep & 8:
            return max(0, self.period - change - int(self.first))
        return self.period + change

    cpdef void clock_sweep(self) noexcept:
        cdef int target = self.sweep_target()
        if (self.sweep_divider == 0 and self.sweep & 0x80
                and self.sweep & 7 and self.period >= 8 and target <= 0x7FF):
            self.period = target
        if self.sweep_divider == 0 or self.sweep_reload:
            self.sweep_divider = (self.sweep >> 4) & 7
            self.sweep_reload = False
        else:
            self.sweep_divider -= 1

    cpdef int output(self, int length) noexcept:
        if (not length or self.period < 8 or self.sweep_target() > 0x7FF
                or not _apu_duty[self.control >> 6][self.sequence]):
            return 0
        return self.envelope.output()

cdef class NativeTriangle:
    cdef public int control, period, timer, linear, sequence
    cdef public bint reload

    def __init__(self):
        self.control = self.period = self.timer = 0
        self.linear = 0
        self.reload = False
        self.sequence = 15  # Deterministic initial DAC zero.

    cpdef void write(self, int register, int data) noexcept:
        if register == 0:
            self.control = data
        elif register == 2:
            self.period = (self.period & 0x700) | data
        elif register == 3:
            self.period = (self.period & 255) | ((data & 7) << 8)
            self.reload = True  # Does not reset the waveform phase.

    cpdef void clock_linear(self) noexcept:
        if self.reload:
            self.linear = self.control & 0x7F
        elif self.linear:
            self.linear -= 1
        if not self.control & 0x80:
            self.reload = False

    cpdef void clock_timer(self, int length) noexcept:
        if self.timer:
            self.timer -= 1
        else:
            self.timer = self.period
            if length and self.linear:
                self.sequence = (self.sequence + 1) & 31

    cpdef int output(self) noexcept:
        # Stopping the sequencer holds the DAC level rather than forcing zero.
        return _apu_triangle[self.sequence]

cdef class NativeNoise:
    cdef public int control, mode_period, timer, shift
    cdef public NativeEnvelope envelope

    def __init__(self):
        self.control = self.mode_period = self.timer = 0
        self.shift = 1  # A zero LFSR could never produce noise.
        self.envelope = NativeEnvelope()

    cpdef void write(self, int register, int data) noexcept:
        if register == 0:
            self.control = self.envelope.control = data
        elif register == 2:
            self.mode_period = data
        elif register == 3:
            self.envelope.start = True

    cpdef void clock_timer(self) noexcept:
        cdef int tap, feedback
        if self.timer:
            self.timer -= 1
        else:
            self.timer = _apu_noise_periods[self.mode_period & 15] // 2 - 1
            tap = 6 if self.mode_period & 0x80 else 1
            feedback = (self.shift ^ (self.shift >> tap)) & 1
            self.shift = (self.shift >> 1) | (feedback << 14)

    cpdef int output(self, int length) noexcept:
        if not length or self.shift & 1:
            return 0
        return self.envelope.output()

cdef class NativeApu:
    cdef uint8_t _registers[24]
    cdef uint8_t _lengths[4]
    cdef NativePulse _pulse0, _pulse1
    cdef public NativeTriangle triangle
    cdef public NativeNoise noise
    cdef public object sample_rate
    cdef public int enabled, frame_cycle
    cdef public int64_t cpu_cycle, quarter_frame_ticks, half_frame_ticks
    cdef int64_t _last_frame_tick, _irq_set_cycle
    cdef public bint five_step, irq_inhibit, frame_irq, dmc_irq
    cdef int _last_4017, _reset_delay, _max_samples, _pcm_count
    cdef public int _sample_phase
    cdef int _sample_step
    cdef double _sample_area, _hp_input, _hp_output
    cdef public double _lp_output
    cdef double _highpass, _lowpass
    cdef object _pcm_owner
    cdef uint8_t[::1] _pcm

    def __init__(self, sample_rate=None, max_samples=4800):
        self._pulse0, self._pulse1 = NativePulse(True), NativePulse(False)
        self.triangle = NativeTriangle()
        self.noise = NativeNoise()
        self.sample_rate = None
        self._max_samples = max_samples
        self._pcm_owner = bytearray()
        self._pcm = self._pcm_owner
        self.reset()
        if sample_rate is not None:
            self.enable_sampling(sample_rate, max_samples)

    property pulses:
        def __get__(self):
            return (self._pulse0, self._pulse1)

    property irq:
        def __get__(self):
            return bool(self._irq())

    cdef inline bint _irq(self) noexcept:
        return self.frame_irq or self.dmc_irq

    property length_counters:
        def __get__(self):
            return tuple(self._lengths[i] for i in range(4))

    property buffered_samples:
        def __get__(self):
            return self._pcm_count

    def enable_sampling(self, sample_rate=48000, max_samples=4800):
        if not isinstance(sample_rate, int) or not 8000 <= sample_rate <= 192000:
            raise ValueError('Sample rate must be an integer from 8000 to 192000')
        if not isinstance(max_samples, int) or max_samples < 1:
            raise ValueError('PCM capacity must be a positive sample count')
        self.sample_rate = sample_rate
        self._max_samples = max_samples
        self._sample_step = sample_rate * APU_CPU_DEN
        # Calculate coefficients through the same libm/Python path as apu.py.
        self._highpass = _apu_math.exp(-2 * _apu_math.pi * 90 / sample_rate)
        self._lowpass = 1 - _apu_math.exp(-2 * _apu_math.pi * 14000 / sample_rate)
        self._pcm_owner = bytearray(max_samples * 2)
        self._pcm = self._pcm_owner
        self.clear_pcm()

    cpdef void clear_pcm(self):
        self._pcm_count = 0
        self._sample_phase = 0
        self._sample_area = 0.0
        self._hp_input = self._hp_output = self._lp_output = 0.0

    def drain_pcm(self):
        cdef object result
        if self._pcm_count == 0:
            return b''
        result = PyBytes_FromStringAndSize(<char*>&self._pcm[0], self._pcm_count * 2)
        self._pcm_count = 0
        return result

    cpdef void reset(self):
        self.enabled = 0
        memset(self._lengths, 0, sizeof(self._lengths))
        self._registers[0] &= 0xDF
        self._registers[4] &= 0xDF
        self._registers[12] &= 0xDF
        self._pulse0.write(0, self._registers[0])
        self._pulse1.write(0, self._registers[4])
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
        self._cpu_write(addr & 65535, data & 255)

    cdef void _cpu_write(self, int addr, int data) except *:
        cdef int channel
        if 0x4000 <= addr <= 0x4013:
            if addr == 0x4009 or addr == 0x400D:
                return
            self._registers[addr - 0x4000] = data
            if addr < 0x4004:
                self._pulse0.write(addr & 3, data)
            elif addr < 0x4008:
                self._pulse1.write(addr & 3, data)
            elif addr < 0x400C:
                self.triangle.write(addr & 3, data)
            elif addr < 0x4010:
                self.noise.write(addr & 3, data)
            if addr <= 0x400F and addr & 3 == 3:
                channel = (addr - 0x4000) >> 2
                if self.enabled & (1 << channel):
                    self._lengths[channel] = _apu_lengths[data >> 3]
            elif addr == 0x4010 and not data & 0x80:
                self.dmc_irq = False
        elif addr == 0x4015:
            self.enabled = data & 0x1F
            self._registers[0x15] = self.enabled
            for channel in range(4):
                if not self.enabled & (1 << channel):
                    self._lengths[channel] = 0
            self.dmc_irq = False
        elif addr == 0x4017:
            self._last_4017 = data & 0xC0
            self._registers[0x17] = self._last_4017
            self.irq_inhibit = bool(data & 0x40)
            if self.irq_inhibit:
                self.frame_irq = False
            self._reset_delay = 4 if self.cpu_cycle & 1 else 3

    def read_status(self, open_bus=0, readonly=False):
        return self._read_status(open_bus & 255, bool(readonly))

    cdef int _read_status(self, int open_bus, bint readonly) noexcept:
        cdef int channel, status = open_bus & 0x20
        for channel in range(4):
            if self._lengths[channel]:
                status |= 1 << channel
        if self.frame_irq:
            status |= 0x40
        if self.dmc_irq:
            status |= 0x80
        if not readonly and self._irq_set_cycle != self.cpu_cycle:
            self.frame_irq = False
        return status

    cdef void _frame_tick(self, bint half) noexcept:
        cdef int channel, halt_mask
        if self.cpu_cycle - self._last_frame_tick < 2:
            return
        self._last_frame_tick = self.cpu_cycle
        self.quarter_frame_ticks += 1
        self._pulse0.envelope.clock()
        self._pulse1.envelope.clock()
        self.noise.envelope.clock()
        self.triangle.clock_linear()
        if half:
            self.half_frame_ticks += 1
            for channel in range(4):
                halt_mask = 0x80 if channel == 2 else 0x20
                if self._lengths[channel] and not self._registers[channel * 4] & halt_mask:
                    self._lengths[channel] -= 1
            self._pulse0.clock_sweep()
            self._pulse1.clock_sweep()

    def channel_levels(self):
        return (self._pulse0.output(self._lengths[0]),
                self._pulse1.output(self._lengths[1]), self.triangle.output(),
                self.noise.output(self._lengths[3]), self._registers[0x11] & 0x7F)

    cpdef double mixed_output(self) noexcept:
        cdef int pulse = (self._pulse0.output(self._lengths[0])
                          + self._pulse1.output(self._lengths[1]))
        cdef int triangle = self.triangle.output()
        cdef int noise = self.noise.output(self._lengths[3])
        cdef int dmc = self._registers[0x11] & 0x7F
        return _apu_pulse_mix[pulse] + _apu_tnd_mix[(triangle * 16 + noise) * 128 + dmc]

    cdef void _sample(self) except *:
        cdef double mixed = self.mixed_output()
        cdef int phase = self._sample_phase + self._sample_step
        cdef int weight, value, offset
        cdef double average, high
        if phase < APU_CPU_NUM:
            self._sample_area += mixed * self._sample_step
            self._sample_phase = phase
            return
        if self._pcm_count >= self._max_samples:
            raise BufferError('PCM buffer full; drain samples before advancing')
        weight = APU_CPU_NUM - self._sample_phase
        average = (self._sample_area + mixed * weight) / APU_CPU_NUM
        high = self._highpass * (self._hp_output + average - self._hp_input)
        self._hp_input = average
        self._hp_output = high
        self._lp_output += self._lowpass * (high - self._lp_output)
        value = _apu_round_even(self._lp_output * 16384)
        if value < -32768:
            value = -32768
        elif value > 32767:
            value = 32767
        offset = self._pcm_count * 2
        self._pcm[offset] = value & 255
        self._pcm[offset + 1] = (value >> 8) & 255
        self._pcm_count += 1
        self._sample_phase = phase - APU_CPU_NUM
        self._sample_area = mixed * self._sample_phase

    cdef void _clock_cpu(self) except *:
        cdef int cycle
        self.cpu_cycle += 1
        self.frame_cycle += 1
        cycle = self.frame_cycle
        if cycle == 7457 or cycle == 14913 or cycle == 22371:
            self._frame_tick(cycle == 14913)
        if self.five_step:
            if cycle == 37281:
                self._frame_tick(True)
            elif cycle == 37282:
                self.frame_cycle = 0
        else:
            if 29828 <= cycle <= 29830 and not self.irq_inhibit:
                self.frame_irq = True
                self._irq_set_cycle = self.cpu_cycle
            if cycle == 29829:
                self._frame_tick(True)
            elif cycle == 29830:
                self.frame_cycle = 0
        if self._reset_delay:
            self._reset_delay -= 1
            if self._reset_delay == 0:
                self.five_step = bool(self._last_4017 & 0x80)
                self.frame_cycle = 0
                if self.five_step:
                    self._frame_tick(True)
        self.triangle.clock_timer(self._lengths[2])
        if not self.cpu_cycle & 1:
            self._pulse0.clock_timer()
            self._pulse1.clock_timer()
            self.noise.clock_timer()
        if self.sample_rate is not None:
            self._sample()

    cpdef void clock(self):
        self._clock_cpu()

    cpdef void advance(self, int cycles):
        if cycles < 0 or cycles > 10000000:
            raise ValueError('APU clock budget must be between 0 and 10000000')
        cdef int i
        for i in range(cycles):
            self._clock_cpu()

    def snapshot(self):
        def envelope_state(envelope):
            return (envelope.control, envelope.start, envelope.divider, envelope.decay)
        return {
            'registers': bytes(self._registers[:24]), 'enabled': self.enabled,
            'length_counters': self.length_counters,
            'cpu_cycle': self.cpu_cycle, 'frame_cycle': self.frame_cycle,
            'five_step': bool(self.five_step), 'irq_inhibit': bool(self.irq_inhibit),
            'frame_irq': bool(self.frame_irq), 'dmc_irq': bool(self.dmc_irq),
            'quarter_frame_ticks': self.quarter_frame_ticks,
            'half_frame_ticks': self.half_frame_ticks, 'reset_delay': self._reset_delay,
            'pulses': tuple((p.control, p.sweep, p.period, p.timer, p.sequence,
                             p.sweep_divider, bool(p.sweep_reload),
                             envelope_state(p.envelope)) for p in self.pulses),
            'triangle': (self.triangle.control, self.triangle.period,
                         self.triangle.timer, self.triangle.sequence,
                         self.triangle.linear, bool(self.triangle.reload)),
            'noise': (self.noise.control, self.noise.mode_period,
                      self.noise.timer, self.noise.shift,
                      envelope_state(self.noise.envelope)),
            'sample_phase': self._sample_phase, 'buffered_samples': self._pcm_count,
        }
