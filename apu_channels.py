"""Python 2A03 waveform units; length counters are owned by Apu2A03.

See NESdev APU Pulse/Triangle/Noise/Envelope. Timer state keeps its reload
phase on register writes; only pulse high-register writes reset wave phase.
"""

DUTY = (
    (0, 1, 0, 0, 0, 0, 0, 0),
    (0, 1, 1, 0, 0, 0, 0, 0),
    (0, 1, 1, 1, 1, 0, 0, 0),
    (1, 0, 0, 1, 1, 1, 1, 1),
)
TRIANGLE = tuple(range(15, -1, -1)) + tuple(range(16))
# Entries express CPU clocks, not reload values or half-rate APU clocks.
NOISE_PERIODS = (4, 8, 16, 32, 64, 96, 128, 160,
                 202, 254, 380, 508, 762, 1016, 2034, 4068)


class Envelope:
    def __init__(self):
        self.control = 0
        self.start = False
        self.divider = self.decay = 0

    def clock(self):
        period = self.control & 15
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

    def output(self):
        return self.control & 15 if self.control & 0x10 else self.decay


class Pulse:
    def __init__(self, first):
        self.first = first
        self.control = self.sweep = self.period = 0
        self.timer = self.sequence = self.sweep_divider = 0
        self.sweep_reload = False
        self.envelope = Envelope()

    def write(self, register, data):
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

    def clock_timer(self):
        if self.timer:
            self.timer -= 1
        else:
            self.timer = self.period
            self.sequence = (self.sequence + 1) & 7

    def sweep_target(self):
        change = self.period >> (self.sweep & 7)
        if self.sweep & 8:
            return max(0, self.period - change - int(self.first))
        return self.period + change

    def clock_sweep(self):
        target = self.sweep_target()
        if (self.sweep_divider == 0 and self.sweep & 0x80
                and self.sweep & 7 and self.period >= 8 and target <= 0x7FF):
            self.period = target
        if self.sweep_divider == 0 or self.sweep_reload:
            self.sweep_divider = (self.sweep >> 4) & 7
            self.sweep_reload = False
        else:
            self.sweep_divider -= 1

    def output(self, length):
        if (not length or self.period < 8 or self.sweep_target() > 0x7FF
                or not DUTY[self.control >> 6][self.sequence]):
            return 0
        return self.envelope.output()


class Triangle:
    def __init__(self):
        self.control = self.period = self.timer = 0
        self.linear = 0
        self.reload = False
        self.sequence = 15  # Deterministic initial DAC zero.

    def write(self, register, data):
        if register == 0:
            self.control = data
        elif register == 2:
            self.period = (self.period & 0x700) | data
        elif register == 3:
            self.period = (self.period & 255) | ((data & 7) << 8)
            self.reload = True  # Does not reset the waveform phase.

    def clock_linear(self):
        if self.reload:
            self.linear = self.control & 0x7F
        elif self.linear:
            self.linear -= 1
        if not self.control & 0x80:
            self.reload = False

    def clock_timer(self, length):
        if self.timer:
            self.timer -= 1
        else:
            self.timer = self.period
            if length and self.linear:
                self.sequence = (self.sequence + 1) & 31

    def output(self):
        # Stopping the sequencer holds the DAC level rather than forcing zero.
        return TRIANGLE[self.sequence]


class Noise:
    def __init__(self):
        self.control = self.mode_period = self.timer = 0
        self.shift = 1  # A zero LFSR could never produce noise.
        self.envelope = Envelope()

    def write(self, register, data):
        if register == 0:
            self.control = self.envelope.control = data
        elif register == 2:
            self.mode_period = data
        elif register == 3:
            self.envelope.start = True

    def clock_timer(self):
        if self.timer:
            self.timer -= 1
        else:
            self.timer = NOISE_PERIODS[self.mode_period & 15] // 2 - 1
            tap = 6 if self.mode_period & 0x80 else 1
            feedback = (self.shift ^ (self.shift >> tap)) & 1
            self.shift = (self.shift >> 1) | (feedback << 14)

    def output(self, length):
        if not length or self.shift & 1:
            return 0
        return self.envelope.output()
