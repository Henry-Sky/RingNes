"""Tkinter frame renderer owned exclusively by the GUI process."""


class Display:
    def __init__(self, root, width=256, height=240, pixel_size=2,
                 tk_module=None):
        # Keep importing this module safe for headless tests and CLI --help.
        if tk_module is None:
            import tkinter as tk_module
        self.root = root
        self.width = width
        self.height = height
        self.pixel_size = pixel_size
        self.canvas = tk_module.Canvas(
            root, width=width * pixel_size, height=height * pixel_size,
            highlightthickness=0, background="black")
        self.canvas.pack()
        self.image = tk_module.PhotoImage(master=root, width=width, height=height)
        self.scaled_image = self.image
        self._image_item = self.canvas.create_image(
            0, 0, anchor="nw", image=self.scaled_image)
        self.status = tk_module.Label(
            root, anchor="w", justify="left", wraplength=width * pixel_size)
        self.status.pack(fill="x")

    def draw_frame(self, frame):
        if frame.width != self.width or frame.height != self.height:
            raise ValueError("Framebuffer dimensions do not match the display")
        rows = []
        for y in range(self.height):
            offset = y * frame.width
            row = [f"#{pixel.red:02x}{pixel.green:02x}{pixel.blue:02x}"
                   for pixel in frame.ColData[offset:offset + self.width]]
            rows.append("{" + " ".join(row) + "}")
        self.image.put(" ".join(rows))
        self._present_image()

    def draw_rgb(self, rgb):
        """Upload a shared-frame snapshot without rebuilding Pixel objects."""
        if len(rgb) != self.width * self.height * 3:
            raise ValueError("RGB framebuffer size does not match the display")
        header = f"P6\n{self.width} {self.height}\n255\n".encode("ascii")
        self.image.configure(data=header + rgb, format="PPM")
        self._present_image()

    def _present_image(self):
        # Tk owns all image updates on the same thread as mainloop().
        self.scaled_image = (self.image if self.pixel_size == 1
                             else self.image.zoom(self.pixel_size))
        self.canvas.itemconfigure(self._image_item, image=self.scaled_image)

    def set_status(self, text):
        self.status.configure(text=text)


if __name__ == "__main__":
    from main import main

    raise SystemExit(main())
