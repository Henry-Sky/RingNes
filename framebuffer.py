"""Pixels and image buffers independent of NES hardware and Tkinter."""


class Pixel:
    def __init__(self, red: int, green: int, blue: int, alpha=0xff):
        self.red = red
        self.green = green
        self.blue = blue
        self.alpha = alpha
        self.n = self.red | (self.green << 8) | (self.blue << 16) | (self.alpha << 24)


class FrameBuffer(object):
    def __init__(self, w: int, h: int):
        self.width = w
        self.height = h
        self.ColData = [Pixel(0xFF, 0xFF, 0xFF, 0xFF) for i in range(self.width * self.height)]

    def SetPixel(self, x: int, y: int, p: Pixel) -> bool:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.ColData[y * self.width + x] = p
            return True
        else:
            return False

    def GetPixel(self, x: int, y: int) -> Pixel:
        if 0 <= x < self.width and 0 <= y < self.height:
            return self.ColData[y * self.width + x]
        else:
            return Pixel(0, 0, 0, 0)

    def Clear(self, p: Pixel):
        for a in self.ColData:
            a = p
