import argparse

from bus import Bus
from utils import ColorMap
from cartridge import Cartridge


class RingNES(object):
    def __init__(self, rom_path: str):
        self.bus = Bus()
        self.cart = Cartridge(rom_path)
        self.screen = None

        self.bEmulationRun = False
        self.fResidualTime = 0.0

    def Start(self):
        if self.onUserCreate():
            pass

    def onUserCreate(self) -> bool:
        if not self.cart.bImageValid:
            return False
        # Insert Cartridge
        self.bus.insertCartridge(self.cart)
        # Reset NES
        self.bus.reset()
        return True

    def onUserUpdate(self, fElapsedTime) -> bool:
        self.bus.ppu.GetScreen().Clear(ColorMap["DARK_BLUE"])
        if self.bEmulationRun:
            if self.fResidualTime > 0.0:
                self.fResidualTime -= fElapsedTime
            else:
                self.fResidualTime += (1.0 / 60.0) - fElapsedTime
                while not self.bus.ppu.frame_complete:
                    self.bus.clock()
                self.bus.ppu.frame_complete = False
        else:
            pass
        return True


def main():
    parser = argparse.ArgumentParser(description="Run the RingNes emulator")
    parser.add_argument("rom_path", help="path to an iNES .nes ROM file")
    args = parser.parse_args()

    nes = RingNES(args.rom_path)
    nes.Start()


if __name__ == '__main__':
    main()
