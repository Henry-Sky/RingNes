"""Command-line entry point and GUI for a separate emulation core process."""

import argparse
from collections import deque
import logging
from pathlib import Path
import sys
import time
from datetime import datetime

from display import Display
from keyboard import KeyboardInput
from runtime import EmulatorProcess
from backend import BACKENDS


LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent


class RingNES:
    POLL_MS = 8
    WATCHDOG_MS = 250
    TK_WAIT_MS = 2

    def __init__(self, rom_path, scale=2, debug=False, log_path=None,
                 backend='cython', audio=True):
        self.rom_path = Path(rom_path)
        self.scale = scale
        self.core = EmulatorProcess(rom_path, debug=debug, log_path=log_path,
                                    backend=backend, audio=audio)
        self._audio_enabled = bool(audio)
        self._backend = backend
        self.root = None
        self.screen = None
        self.running = False
        self.paused = False
        self.exit_code = 0
        self._after_id = None
        self._event_fd = None
        self._tk_wait_restore = None
        self._closed = False
        self._ready = False
        self._failed = False
        self._reset_pending = False
        self._last_sequence = None
        self._core_fps = 0.0
        self._display_fps = 0.0
        self._presented_at = deque(maxlen=60)
        self._status_updated = 0.0
        self.keyboard = KeyboardInput(self.core.set_buttons, self._handle_hotkey)

    def _handle_hotkey(self, action):
        {"pause": self.toggle_pause, "reset": self.reset,
         "quit": self.close}[action]()

    def start(self, root=None):
        try:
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
            self._configure_tk_wait()
            self.screen = Display(root, pixel_size=self.scale)
            root.title(f"RingNes - {self.rom_path.name}")
            root.protocol("WM_DELETE_WINDOW", self.close)
            self.keyboard.bind(root)
            self.keyboard.set_enabled(False)
            root.focus_set()
            self.core.start()
            self._watch_core()
            self.running = True
            self._set_status()
            self._after_id = root.after(0, self._tick)
            LOGGER.info("Started %s in core process %s", self.rom_path, self.core.pid)
            root.mainloop()
        finally:
            self.close()
        return self.exit_code

    def _set_status(self):
        if self._failed:
            return
        state = ("Resetting" if self._reset_pending else
                 "Starting" if not self._ready else
                 "Paused" if self.paused else "Running")
        audio = ' | Audio: on' if self._audio_enabled else ''
        self.screen.set_status(
            f"{state} [{self._backend}] | Core: {self._core_fps:.1f} FPS | "
            f"Display: {self._display_fps:.1f} FPS{audio} | "
            "Arrows: move | Z: A | X: B | Enter: Start | "
            "Right Shift: Select | Space: pause | R: reset | Esc: quit")

    def _fail(self, message, details=None):
        self._failed = True
        self.exit_code = 1
        self.keyboard.set_enabled(False)
        self.screen.set_status(
            f"Emulation stopped: {message}. R: reset. See runtime log.")
        LOGGER.error("Emulation stopped: %s%s", message,
                     "\n" + details if details else "")

    def _watch_core(self):
        # Unix Tk can wake directly on the IPC pipe. Windows Tk falls back
        # to polling; the watchdog still checks worker liveness on Unix.
        handler = getattr(self.root, 'createfilehandler', None)
        if handler is not None:
            fd = self.core.event_fileno()
            handler(fd, 2, self._on_core_ready)  # tkinter.READABLE
            self._event_fd = fd

    def _configure_tk_wait(self):
        # _tkinter polls non-threaded Tcl with a default 20 ms sleep. Some
        # Tcl 9 builds omit this platform flag and take that same path.
        # A 20 ms sleep alone exceeds the budget for a 60 Hz display.
        platform = self.root.tk.call('array', 'get', 'tcl_platform', 'threaded')
        if platform and self.root.tk.getboolean(
                self.root.tk.call('set', 'tcl_platform(threaded)')):
            return
        import _tkinter
        previous = _tkinter.getbusywaitinterval()
        if previous > self.TK_WAIT_MS:
            _tkinter.setbusywaitinterval(self.TK_WAIT_MS)
            self._tk_wait_restore = (_tkinter, previous)

    def _unwatch_core(self):
        if self._event_fd is not None:
            self.root.deletefilehandler(self._event_fd)
            self._event_fd = None

    def _on_core_ready(self, fd, mask):
        if self._after_id is not None:
            self.root.after_cancel(self._after_id)
            self._after_id = None
        self._tick()

    def _tick(self):
        self._after_id = None
        if not self.running:
            return
        try:
            for event in self.core.poll_events():
                if event['type'] == 'error':
                    self._fail(event['message'], event.get('traceback'))
                elif event['type'] in ('ready', 'reset'):
                    self._backend = event.get('backend', self._backend)
                    self._ready = True
                    self._failed = self._reset_pending = False
                    self.exit_code = 0
                    self._presented_at.clear()
                    self.keyboard.set_enabled(not self.paused)
                    self._set_status()
            if not self.core.is_alive and not self._failed:
                self._fail('Core process exited unexpectedly')
            if not self.core.is_alive:
                self._unwatch_core()
            if (self._ready and not
                    (self._failed or self._reset_pending or self.paused)):
                frame = self.core.latest_frame(self._last_sequence)
                if frame is not None:
                    self.screen.draw_rgb(frame.rgb)
                    self._last_sequence = frame.sequence
                    self._core_fps = frame.core_fps
                    self._presented_at.append(time.perf_counter())
                    if len(self._presented_at) > 1:
                        span = self._presented_at[-1] - self._presented_at[0]
                        self._display_fps = (
                            (len(self._presented_at) - 1) / max(span, 1e-9))
            now = time.perf_counter()
            if now - self._status_updated >= 0.5:
                self._status_updated = now
                self._set_status()
        except Exception as error:
            # A failed renderer must not leave the core consuming CPU.
            self._unwatch_core()
            self.core.close()
            self._fail(str(error))
        delay = self.WATCHDOG_MS if self._event_fd is not None else self.POLL_MS
        self._after_id = self.root.after(delay, self._tick)

    def toggle_pause(self, event=None):
        if (self.running and self._ready and not
                (self._failed or self._reset_pending)):
            self.paused = not self.paused
            self.keyboard.set_enabled(not self.paused)
            try:
                self.core.set_paused(self.paused)
            except (OSError, RuntimeError) as error:
                self._fail(str(error))
            self._core_fps = self._display_fps = 0.0
            self._presented_at.clear()
            self._set_status()

    def reset(self, event=None):
        if (not self.running or self._reset_pending
                or not (self._ready or self._failed)):
            return
        self.keyboard.set_enabled(False)
        self._reset_pending = True
        self._failed = False
        self._last_sequence = None
        self._presented_at.clear()
        self._core_fps = self._display_fps = 0.0
        try:
            if self.core.is_alive:
                self.core.reset(paused=self.paused)
            else:
                self.paused = False
                self._ready = False
                self._unwatch_core()
                self.core.restart()
                self._watch_core()
            self._set_status()
            LOGGER.info("Requested core reset")
        except (OSError, RuntimeError) as error:
            self._reset_pending = False
            self._fail(str(error))

    def stop(self):
        self.running = False
        self._unwatch_core()
        self.keyboard.enabled = False
        self.keyboard.release_all()
        if self._after_id is not None:
            self.root.after_cancel(self._after_id)
            self._after_id = None
        self.core.close()
        if self._tk_wait_restore is not None:
            module, previous = self._tk_wait_restore
            module.setbusywaitinterval(previous)
            self._tk_wait_restore = None

    def close(self, event=None):
        if self._closed:
            return
        self._closed = True
        self.stop()
        if self.root is not None:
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
        format="%(asctime)s %(processName)s %(levelname)s %(name)s: %(message)s",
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
    parser.add_argument('--backend', choices=BACKENDS, default='cython',
                        help='core backend (default: cython); requires a native build')
    parser.add_argument('--no-audio', action='store_false', dest='audio',
                        help='disable audio playback (enabled by default)')
    args = parser.parse_args(argv)
    try:
        log_path = configure_logging(args.debug)
    except OSError as error:
        print(f"Cannot create runtime log: {error}", file=sys.stderr)
        return 1
    print(f"Runtime log: {log_path}", flush=True)
    try:
        options = {'debug': args.debug, 'log_path': log_path,
                   'backend': args.backend, 'audio': args.audio}
        return RingNES(args.rom_path, args.scale, **options).start()
    except (OSError, ValueError, RuntimeError) as error:
        LOGGER.error("Cannot start emulator: %s", error)
        LOGGER.debug("Startup failure", exc_info=True)
        return 1
    finally:
        logging.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
