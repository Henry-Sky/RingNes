"""Command-line entry point and single-threaded emulator lifecycle."""

import argparse
import logging
from pathlib import Path
import sys
import time
from datetime import datetime

from bus import Bus
from cartridge import Cartridge
from display import Display
from keyboard import KeyboardInput


LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent


class RingNES:
    CLOCKS_PER_SLICE = 2000
    MAX_CLOCKS_PER_FRAME = 100000
    SLICE_SECONDS = 0.008
    FRAME_SECONDS = 1 / 60

    def __init__(self, rom_path, scale=2):
        self.bus = Bus()
        self.cart = Cartridge(rom_path)
        self.rom_path = Path(rom_path)
        self.scale = scale
        self.root = None
        self.screen = None
        self.running = False
        self.paused = False
        self.exit_code = 0
        self._after_id = None
        self._frame_clocks = 0
        self._frame_started = 0.0
        self._closed = False
        self.keyboard = KeyboardInput(self._set_buttons, self._handle_hotkey)

    def _set_buttons(self, buttons):
        controller = self.bus.controllers[0]
        if controller is not None:
            controller.set_buttons(buttons)

    def _handle_hotkey(self, action):
        {"pause": self.toggle_pause, "reset": self.reset,
         "quit": self.close}[action]()

    def on_user_create(self):
        if not self.cart.ImageValid():
            raise ValueError("ROM cartridge initialization failed")
        self.bus.insertCartridge(self.cart)
        self.bus.reset()

    def start(self, root=None):
        self.on_user_create()
        if root is None:
            try:
                import tkinter as tk
            except ImportError as error:
                raise RuntimeError(
                    "Tkinter is unavailable in this Python environment; "
                    "use a Python installation with Tk support"
                ) from error
            try:
                root = tk.Tk()
            except tk.TclError as error:
                raise RuntimeError(f"Cannot open the Tkinter window: {error}") from error
        self.root = root
        try:
            self.screen = Display(root, pixel_size=self.scale)
            root.title(f"RingNes - {self.rom_path.name}")
            root.protocol("WM_DELETE_WINDOW", self.close)
            self.keyboard.bind(root)
            root.focus_set()
            self.running = True
            self._frame_started = time.perf_counter()
            self._set_status()
            self._after_id = root.after(0, self._tick)
            LOGGER.info("Started %s", self.rom_path)
            root.mainloop()
        finally:
            self.close()
        return self.exit_code

    def _set_status(self):
        state = "Paused" if self.paused else "Running"
        self.screen.set_status(
            f"{state} | Arrows: move | Z: A | X: B | Enter: Start | "
            "Right Shift: Select | Space: pause | R: reset | Esc: quit")

    def _tick(self):
        self._after_id = None
        if not self.running:
            return
        delay = 16
        try:
            if not self.paused:
                deadline = time.perf_counter() + self.SLICE_SECONDS
                delay = 1
                for _ in range(self.CLOCKS_PER_SLICE):
                    self.bus.clock()
                    self._frame_clocks += 1
                    if self.bus.ppu.frame_complete:
                        self.screen.draw_frame(self.bus.ppu.GetScreen())
                        self.bus.ppu.frame_complete = False
                        self._frame_clocks = 0
                        elapsed = time.perf_counter() - self._frame_started
                        delay = max(1, int((self.FRAME_SECONDS - elapsed) * 1000))
                        self._frame_started = time.perf_counter() + delay / 1000
                        break
                    if self._frame_clocks >= self.MAX_CLOCKS_PER_FRAME:
                        raise RuntimeError(
                            "PPU did not finish a frame within "
                            f"{self.MAX_CLOCKS_PER_FRAME} clocks")
                    if time.perf_counter() >= deadline:
                        break
        except Exception as error:
            self.exit_code = 1
            self.running = False
            self.keyboard.set_enabled(False)
            LOGGER.exception("Emulation failed")
            self.screen.set_status(f"Emulation stopped: {error}. See runtime log.")
            return
        self._after_id = self.root.after(delay, self._tick)

    def toggle_pause(self, event=None):
        if self.running:
            self.paused = not self.paused
            self.keyboard.set_enabled(not self.paused)
            self._frame_started = time.perf_counter()
            self._set_status()

    def reset(self, event=None):
        self.keyboard.clear_buttons()
        self.bus.reset()
        self.keyboard.set_enabled(not self.paused)
        self._frame_clocks = 0
        self._frame_started = time.perf_counter()
        self.exit_code = 0
        if not self.running:
            self.running = True
            self._after_id = self.root.after(0, self._tick)
        self._set_status()
        LOGGER.info("Reset emulator")

    def stop(self):
        self.running = False
        self.keyboard.enabled = False
        self.keyboard.release_all()
        if self._after_id is not None:
            self.root.after_cancel(self._after_id)
            self._after_id = None

    def close(self, event=None):
        if self._closed:
            return
        self.stop()
        self._closed = True
        self.root.destroy()
        LOGGER.info("Closed emulator")


def configure_logging(debug=False):
    directory = ROOT / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f%z")
    path = directory / f"runtime-{stamp}.log"
    file_handler = logging.FileHandler(path, encoding="utf-8")
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[file_handler, console_handler],
        force=True,
    )
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the RingNes Tkinter emulator")
    parser.add_argument("rom_path", help="path to an iNES .nes ROM file")
    parser.add_argument("--scale", type=int, choices=(1, 2, 3, 4), default=2,
                        help="integer display scale (default: 2)")
    parser.add_argument("--debug", action="store_true",
                        help="write CPU instruction details to the runtime log")
    args = parser.parse_args(argv)
    try:
        log_path = configure_logging(args.debug)
    except OSError as error:
        print(f"Cannot create runtime log: {error}", file=sys.stderr)
        return 1
    print(f"Runtime log: {log_path}", flush=True)
    try:
        return RingNES(args.rom_path, args.scale).start()
    except (OSError, ValueError, RuntimeError) as error:
        LOGGER.error("Cannot start emulator: %s", error)
        LOGGER.debug("Startup failure", exc_info=True)
        return 1
    finally:
        logging.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
