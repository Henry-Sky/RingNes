import unittest

from Mapper.mapper_000 import Mapper_000
from Mapper.mapper_001 import Mapper_001
from Mapper.mapper_002 import Mapper_002
from Mapper.mapper_003 import Mapper_003
from Mapper.mapper_004 import Mapper_004


class Mapper000Tests(unittest.TestCase):
    def test_16k_prg_bank_is_mirrored(self):
        mapper = Mapper_000(1, 1)
        for addr in (0x8000, 0x8123, 0xBFFE):
            with self.subTest(addr=addr):
                self.assertEqual(mapper.cpuMapRead(addr),
                                 mapper.cpuMapRead(addr + 0x4000))

    def test_32k_prg_banks_are_distinct(self):
        mapper = Mapper_000(2, 1)
        self.assertEqual(mapper.cpuMapRead(0x8000), (True, 0, 0))
        self.assertEqual(mapper.cpuMapRead(0xC000), (True, 0x4000, 0))

    def test_chr_rom_rejects_writes(self):
        self.assertEqual(Mapper_000(1, 1).ppuMapWrite(0x1234, 0xFF),
                         (False, 0x1234))

    def test_chr_ram_accepts_writes(self):
        self.assertEqual(Mapper_000(1, 0).ppuMapWrite(0x1234, 0xFF),
                         (True, 0x1234))

    def test_last_prg_and_chr_addresses_are_mapped(self):
        for banks, offset in ((1, 0x3FFF), (2, 0x7FFF)):
            mapper = Mapper_000(banks, 0)
            self.assertEqual(mapper.cpuMapRead(0xFFFF), (True, offset, 0))
            self.assertEqual(mapper.cpuMapWrite(0xFFFF, 0), (True, 0xFFFFFFFF))
            self.assertEqual(mapper.ppuMapRead(0x1FFF), (True, 0x1FFF))
            self.assertEqual(mapper.ppuMapWrite(0x1FFF, 0), (True, 0x1FFF))


class MapperWidthTests(unittest.TestCase):
    def test_mmc3_irq_level_remains_until_source_acknowledges(self):
        mapper = Mapper_004(8, 1)
        mapper.bIRQActive = True
        self.assertTrue(mapper.irqState())
        self.assertTrue(mapper.irqState())
        mapper.cpuMapWrite(0xE000, 0)
        self.assertFalse(mapper.irqState())
        mapper.cpuMapWrite(0xE001, 0)
        self.assertFalse(mapper.irqState())
        mapper.bIRQActive = True
        mapper.irqClear()
        self.assertFalse(mapper.irqState())

    def test_mapper_two_bank_endpoints(self):
        mapper = Mapper_002(4, 0)
        mapper.nPRGBankSelectLo = 1
        mapper.nPRGBankSelectHi = 3
        self.assertEqual(mapper.cpuMapRead(0xBFFF), (True, 0x7FFF, 0))
        self.assertEqual(mapper.cpuMapRead(0xFFFF), (True, 0xFFFF, 0))
        self.assertEqual(mapper.cpuMapWrite(0xFFFF, 0x102), (False, 0))
        self.assertEqual(mapper.nPRGBankSelectLo, 2)
        self.assertEqual(mapper.cpuMapWrite(0x1234, 0), (False, 0))

    def test_mapper_three_boundary_and_unmapped_writes(self):
        mapper = Mapper_003(2, 1)
        self.assertEqual(mapper.cpuMapRead(0xFFFF), (True, 0x7FFF, 0))
        self.assertEqual(mapper.cpuMapWrite(0xFFFF, 0x103), (False, 0xFFFF))
        self.assertEqual(mapper.nCHRBankSelect, 3)
        self.assertEqual(mapper.cpuMapWrite(0x1000, 0), (False, 0x1000))

    def test_mmc1_five_bit_serial_load(self):
        mapper = Mapper_001(2, 1)
        for _ in range(5):
            mapper.cpuMapWrite(0x8000, 0x101)
        self.assertEqual(mapper.nControlRegister, 0x1F)
        self.assertEqual(mapper.nLoadRegisterCount, 0)
        mapper.cpuMapWrite(0x6000, 0x1FF)
        self.assertEqual(mapper.cpuMapRead(0x6000)[2], 0xFF)

    def test_mmc3_windows_preserve_offsets_above_64k(self):
        mapper = Mapper_004(8, 1)
        # These are ROM offsets, not 16-bit CPU addresses.
        mapper.pPRGBank = [0x10000, 0x12000, 0x14000, 0x16000]
        for addr, offset in ((0x9FFF, 0x11FFF), (0xBFFF, 0x13FFF),
                             (0xDFFF, 0x15FFF), (0xFFFF, 0x17FFF)):
            with self.subTest(addr=addr):
                self.assertEqual(mapper.cpuMapRead(addr), (True, offset, 0))

    def test_mmc3_byte_register_writes(self):
        mapper = Mapper_004(8, 1)
        mapper.cpuMapWrite(0xC000, 0x1FF)
        self.assertEqual(mapper.nIRQReload, 0xFF)
        mapper.nIRQCounter = 0
        mapper.nIRQCounter -= 1
        self.assertEqual(mapper.nIRQCounter, 0xFF)
        mapper.cpuMapWrite(0x6000, -1)
        self.assertEqual(mapper.cpuMapRead(0x6000)[2], 0xFF)
        mapper.cpuMapWrite(0x8000, 0)
        mapper.cpuMapWrite(0x8001, 0x1FF)
        self.assertEqual(mapper.pRegister[0], 0xFF)
