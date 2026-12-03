"""Nametable mirroring modes shared by cartridges, mappers and the PPU."""

from enum import Enum


class Mirroring(Enum):
    HARDWARE = "hardware"
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"
    ONESCREEN_LO = "onescreen_lo"
    ONESCREEN_HI = "onescreen_hi"
