"""
Author: Henry-Sky <https://github.com/Henry-Sky>
Date: 2024-06-18
"""

import logging

from Mapper.mapper_000 import Mapper_000
from Mapper.mapper_001 import Mapper_001
from Mapper.mapper_002 import Mapper_002
from Mapper.mapper_003 import Mapper_003
from Mapper.mapper_004 import Mapper_004
from mirroring import Mirroring


LOGGER = logging.getLogger(__name__)


class Cartridge(object):
    def __init__(self, path):
        self.bImageValid = False

        self.nMapperID = 0
        self.nPRGBanks = 0
        self.nCHRBanks = 0

        self.vPRGMemory = []
        self.vCHRMemory = []
        self.hw_mirror = Mirroring.HORIZONTAL
        self.pMapper = None

        with open(path, 'rb') as f:
            header = f.read(16)
            if len(header) != 16 or header[:4] != b"NES\x1a":
                raise ValueError("Invalid iNES ROM: expected a 16-byte NES header")
            if (header[7] & 0x0C) == 0x08:
                raise ValueError("NES 2.0 ROMs are not supported")
            mapper_id = (header[7] & 0xF0) | (header[6] >> 4)
            if mapper_id not in (0, 1, 2, 3, 4):
                raise ValueError(f"Unsupported mapper: {mapper_id}")
            if header[4] == 0 or (mapper_id == 0 and header[4] not in (1, 2)):
                raise ValueError("Invalid PRG bank count for this cartridge")
            trainer_size = 512 if header[6] & 0x04 else 0
            expected_size = (16 + trainer_size
                             + header[4] * 16384 + header[5] * 8192)
            if f.seek(0, 2) < expected_size:
                raise ValueError("Truncated iNES ROM: missing trainer, PRG or CHR data")
            f.seek(16 + trainer_size)
            self.nPRGBanks, self.nCHRBanks = header[4], header[5]
            self.vPRGMemory = list(f.read(self.nPRGBanks * 16384))
            self.vCHRMemory = (list(f.read(self.nCHRBanks * 8192))
                               if self.nCHRBanks else bytearray(8192))
            self.hw_mirror = (Mirroring.VERTICAL if header[6] & 1
                              else Mirroring.HORIZONTAL)
            self.nMapperID = mapper_id
            mapper_types = {0: Mapper_000, 1: Mapper_001, 2: Mapper_002,
                            3: Mapper_003, 4: Mapper_004}
            self.pMapper = mapper_types[mapper_id](self.nPRGBanks, self.nCHRBanks)
        self.bImageValid = True
        LOGGER.info("Loaded %s: mapper=%d PRG=%d CHR=%d mirror=%s",
                    path, self.nMapperID, self.nPRGBanks,
                    self.nCHRBanks, self.hw_mirror.name)

    def ImageValid(self) -> bool:
        return self.bImageValid

    def cpuWrite(self, addr: int, data: int) -> bool:
        addr &= 0xFFFF
        data &= 0xFF
        flag, mapped_addr = self.pMapper.cpuMapWrite(addr, data)
        if flag:
            if mapped_addr == 0xFFFFFFFF:
                return True
            else:
                self.vPRGMemory[mapped_addr] = data
                return True
        else:
            return False

    def cpuRead(self, addr: int, readonly: bool) -> (bool, int):
        addr &= 0xFFFF
        flag, mapped_addr, data = self.pMapper.cpuMapRead(addr)
        if flag:
            if mapped_addr == 0xFFFFFFFF:
                return True, data & 0xFF
            else:
                data = self.vPRGMemory[mapped_addr]
                return True, data & 0xFF
        else:
            return False, 0x00

    def ppuWrite(self, addr: int, data: int) -> bool:
        addr &= 0x3FFF
        data &= 0xFF
        flag, mapped_addr = self.pMapper.ppuMapWrite(addr, data)
        if flag:
            self.vCHRMemory[mapped_addr] = data
            return True
        else:
            return False

    def ppuRead(self, addr: int) -> (bool, int):
        addr &= 0x3FFF
        flag, mapped_addr = self.pMapper.ppuMapRead(addr)
        if flag:
            data = self.vCHRMemory[mapped_addr]
            return True, data
        else:
            return False, 0x0

    def GetMapper(self):
        return self.pMapper

    def reset(self):
        if self.pMapper is not None:
            self.pMapper.reset()

    def Mirror(self):
        m = self.pMapper.mirror()
        if m == Mirroring.HARDWARE:
            return self.hw_mirror
        else:
            return m
