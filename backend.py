"""Choose a PPU backend while keeping the Python implementation independent."""

import logging

from Mapper.mapper_000 import Mapper_000
from native_build import load_native_ppu
from ppu import Ppu2c02

BACKENDS = ('python', 'cython', 'auto')
LOGGER = logging.getLogger(__name__)


def select_ppu(cart, requested, current):
    if requested not in BACKENDS:
        raise ValueError(f'Unknown backend: {requested}')
    if requested == 'python':
        return current if isinstance(current, Ppu2c02) else Ppu2c02(), 'python'
    if cart.nMapperID != 0 or type(cart.GetMapper()) is not Mapper_000:
        if requested == 'cython':
            raise NotImplementedError('Cython PPU currently supports Mapper 000 only')
        LOGGER.info('Using Python PPU: mapper %s is not supported natively', cart.nMapperID)
        return current if isinstance(current, Ppu2c02) else Ppu2c02(), 'python'
    try:
        native_class = load_native_ppu()
    except RuntimeError:
        if requested == 'cython':
            raise
        LOGGER.info('Using Python PPU: native extension is not built')
        return current if isinstance(current, Ppu2c02) else Ppu2c02(), 'python'
    ppu = current if isinstance(current, native_class) else native_class()
    return ppu, 'cython'
