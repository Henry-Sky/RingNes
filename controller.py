"""Standard NES controller protocol, independent of keyboard and GUI code."""

from enum import IntFlag

from registers import UnsignedRegister


class Button(IntFlag):
    NONE = 0
    A = 1 << 0
    B = 1 << 1
    SELECT = 1 << 2
    START = 1 << 3
    UP = 1 << 4
    DOWN = 1 << 5
    LEFT = 1 << 6
    RIGHT = 1 << 7


class StandardController:
    buttons = UnsignedRegister(8)
    _shift = UnsignedRegister(8)

    def __init__(self):
        self.buttons = 0
        self.reset()

    def set_buttons(self, buttons):
        self.buttons = int(buttons)
        if self._strobe:
            self._shift = self.buttons

    def write_strobe(self, value):
        strobe = bool(value & 1)
        # High continuously loads; only a falling edge freezes a new report.
        if strobe or self._strobe:
            self._shift = self.buttons
        self._strobe = strobe

    def read(self, readonly=False):
        if self._strobe:
            return self.buttons & 1
        bit = self._shift & 1
        if not readonly:
            # Nintendo standard pads shift in ones after their eight buttons.
            self._shift = (self._shift >> 1) | 0x80
        return bit

    def reset(self):
        """Reset the serial interface without changing physical button state."""
        self._strobe = False
        self._shift = 0
