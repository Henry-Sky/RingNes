"""
Author: Henry-Sky <https://github.com/Henry-Sky>
Date: 2024-06-18
"""

from cpu import Cpu6502
from ppu import Ppu2c02
from cartridge import Cartridge
from controller import StandardController
from registers import UnsignedRegister
from backend import BACKENDS, select_ppu
from apu import Apu2A03


class Bus:
    dma_page = UnsignedRegister(8)
    dma_addr = UnsignedRegister(8)
    dma_data = UnsignedRegister(8)
    cpu_data_latch = UnsignedRegister(8)

    def __init__(self, backend='python'):
        if backend not in BACKENDS:
            raise ValueError(f'Unknown backend: {backend}')
        self._backend_request = backend
        self.backend = 'python'
        self.__nSystemClockCounter = 0
        self.__nmi_pending = False
        self.cpu_data_latch = 0
        self.controllers = [StandardController(), None]  # 1P connected, 2P unplugged.
        self.cpuRam = bytearray(2 * 1024)  # $0000 ~ $07FF NES 2KB RAM
        self.ppu = Ppu2c02()
        self.apu = Apu2A03()
        self.cpu = Cpu6502()
        self.cpu.connectBus(self)
        self.__cart = None

        self.dma_page = 0x00
        self.dma_addr = 0x00
        self.dma_data = 0x00

        self.dma_dummy = True
        self.dma_transfer = False

    def cpuWrite(self, addr: int, data: int):
        addr &= 0xFFFF
        data &= 0xFF
        self.cpu_data_latch = data
        if 0x4000 <= addr <= 0x4013 or addr in (0x4015, 0x4017):
            self.apu.cpu_write(addr, data)
        elif self.__cart is not None and self.__cart.cpuWrite(addr, data):
            pass
        elif 0x0000 <= addr <= 0x1FFF:
            # 8KB [$0000~$1FFF]: 2KB Ram and 3 * 2KB Mirror Ram
            self.cpuRam[addr & 0x07ff] = data
        elif 0x2000 <= addr <= 0x3fff:
            # 8KB [$2000~$3FFF]: 1024 Mirror * 8B PPU Resister
            self.ppu.cpuWrite(addr & 0x0007, data)
        elif addr == 0x4014:
            self.dma_page = data
            self.dma_addr = 0
            self.dma_dummy = True
            self.dma_transfer = True
        elif addr == 0x4016:
            for controller in self.controllers:
                if controller is not None:
                    controller.write_strobe(data)

    def cpuRead(self, addr: int, readonly: bool) -> int:
        addr &= 0xFFFF
        if addr == 0x4015:
            # Internal APU status keeps D5 open, but does not drive/update
            # the external CPU data latch and cannot be intercepted by a cart.
            return self.apu.read_status(self.cpu_data_latch, readonly)
        bCartRead, data = (self.__cart.cpuRead(addr, readonly)
                          if self.__cart is not None else (False, 0))
        if bCartRead:
            pass
        elif 0x0000 <= addr <= 0x1FFF:
            # 8KB [$0000~$1FFF]: 2KB Ram and 3 * 2KB Mirror Ram
            data = self.cpuRam[addr & 0x07ff]
        elif 0x2000 <= addr <= 0x3fff:
            # 8KB [$2000~$3FFF]: 1024 Mirror * 8B PPU Resister
            data = self.ppu.cpuRead(addr & 0x0007, readonly)
        elif 0x4000 <= addr <= 0x4014:
            data = self.cpu_data_latch  # APU and OAM DMA registers are write-only.
        elif addr in (0x4016, 0x4017):
            controller = self.controllers[addr & 1]
            bit = controller.read(readonly) if controller is not None else 0
            # NES-001 ports: D0 serial data, D1-D4 idle peripherals,
            # D5-D7 retain the previous CPU data-bus value.
            data = (self.cpu_data_latch & 0xE0) | bit
        data &= 0xFF
        if not readonly:
            self.cpu_data_latch = data
        return data

    def insertCartridge(self, cart: Cartridge):
        ppu, backend = select_ppu(cart, self._backend_request, self.ppu)
        ppu.connectCart(cart)
        self.ppu = ppu
        self.backend = backend
        self.__cart = cart

    def reset(self):
        self.cpu_data_latch = 0
        for controller in self.controllers:
            if controller is not None:
                controller.reset()
        if self.__cart is not None:
            self.__cart.reset()
        self.cpu.reset()
        self.ppu.reset()
        self.apu.reset()
        self.__nSystemClockCounter = 0
        self.__nmi_pending = False
        self.dma_page = 0x00
        self.dma_addr = 0x00
        self.dma_data = 0x00
        self.dma_dummy = True
        self.dma_transfer = False

    def clock(self):
        self.ppu.clock()
        if self.ppu.nmi:
            self.ppu.nmi = False
            self.__nmi_pending = True
        if self.__nSystemClockCounter % 3 == 0:
            self.apu.clock()  # Runs even while DMA prevents CPU execution.
            if self.dma_transfer:
                if self.dma_dummy:
                    if self.__nSystemClockCounter % 2 == 1:
                        self.dma_dummy = False
                else:
                    if self.__nSystemClockCounter % 2 == 0:
                        self.dma_data = self.cpuRead(self.dma_page << 8 | self.dma_addr, False)
                    else:
                        self.ppu.write_oam_byte(self.ppu.oam_addr, self.dma_data)
                        self.ppu.oam_addr += 1
                        self.dma_addr += 1
                        if self.dma_addr == 0x00:
                            self.dma_transfer = False
                            self.dma_dummy = True
            else:
                # Latch edges during instructions/DMA; service at the next
                # CPU instruction boundary rather than interrupting mid-cycle.
                if self.cpu.complete():
                    if self.__nmi_pending:
                        self.cpu.nmi()
                        self.__nmi_pending = False
                    elif (self.apu.irq
                          or (self.__cart is not None
                              and self.__cart.GetMapper().irqState())):
                        # IRQ is a level, not an edge latch. The source keeps
                        # it asserted through masking/DMA/NMI and acknowledges
                        # it via its own register writes, never CPU entry.
                        self.cpu.irq()
                self.cpu.clock()

        self.__nSystemClockCounter += 1
