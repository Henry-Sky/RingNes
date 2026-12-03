import unittest
from unittest.mock import Mock

from display import Display
from framebuffer import FrameBuffer, Pixel


class DisplayTests(unittest.TestCase):
    def test_frame_upload_uses_frame_stride_and_keeps_scaled_image(self):
        tk = Mock()
        display = Display(Mock(), width=2, height=2, pixel_size=3, tk_module=tk)
        frame = FrameBuffer(2, 2)
        for index, color in enumerate((Pixel(255, 0, 0), Pixel(0, 255, 0),
                                       Pixel(0, 0, 255), Pixel(0, 0, 0))):
            frame.ColData[index] = color
        display.draw_frame(frame)
        tk.PhotoImage.return_value.put.assert_called_once_with(
            "{#ff0000 #00ff00} {#0000ff #000000}")
        tk.PhotoImage.return_value.zoom.assert_called_once_with(3)
        self.assertIs(display.scaled_image,
                      tk.PhotoImage.return_value.zoom.return_value)
        tk.Canvas.return_value.create_image.assert_called_once_with(
            0, 0, anchor="nw", image=tk.PhotoImage.return_value)

    def test_wrong_frame_dimensions_are_rejected(self):
        display = Display(Mock(), width=2, height=2, tk_module=Mock())
        with self.assertRaisesRegex(ValueError, "dimensions"):
            display.draw_frame(FrameBuffer(3, 2))

    def test_rgb_snapshot_uploads_binary_ppm_without_pixel_objects(self):
        tk = Mock()
        display = Display(Mock(), width=2, height=1, pixel_size=1, tk_module=tk)
        rgb = bytes((0, 10, 255, 255, 32, 0))
        display.draw_rgb(rgb)
        tk.PhotoImage.return_value.configure.assert_called_once_with(
            data=b'P6\n2 1\n255\n' + rgb, format='PPM')
        tk.PhotoImage.return_value.zoom.assert_not_called()
        self.assertIs(display.scaled_image, display.image)

    def test_rgb_snapshot_size_must_match_display(self):
        display = Display(Mock(), width=2, height=1, tk_module=Mock())
        with self.assertRaisesRegex(ValueError, 'size'):
            display.draw_rgb(bytes(5))
