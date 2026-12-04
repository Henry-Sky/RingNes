# cython: language_level=3
"""NROM core: typed CPU, PPU, bus, DMA and controllers in one extension."""

import logging
from apu import Apu2A03
from libc.stdint cimport uint64_t

_LOGGER = logging.getLogger('native.cpu')

cdef class NativeBus
cdef class NativeCpu

include "ppu.pyx"
include "cpu.pyx"
include "bus.pyx"
