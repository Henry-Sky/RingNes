"""Spawned emulation core and bounded communication with the GUI process."""

from dataclasses import dataclass
import logging
import multiprocessing
import os
from pathlib import Path
import time
import traceback

from bus import Bus
from cartridge import Cartridge
from backend import BACKENDS
from native_build import load_native_bus
from audio import AudioPlayer


WIDTH = 256
HEIGHT = 240
FRAME_BYTES = WIDTH * HEIGHT * 3
CLOCK_BATCH = 1024
MAX_FRAME_CLOCKS = 100000
FRAME_SECONDS = 1 / 60


@dataclass(frozen=True)
class FrameSnapshot:
    sequence: int
    rgb: bytes
    core_fps: float


def _invalidate_frame(lock, valid, fps):
    with lock:
        valid.value = False
        fps.value = 0.0


def _run_core(rom_path, connection, stop, buttons, pixels, frame_lock,
              sequence, valid, fps, debug, log_path, backend='python',
              frame_pending=None, audio_enabled=False):
    """Only this process owns CPU/PPU/Bus. No Tk objects cross this boundary."""
    logger = logging.getLogger(__name__)
    player = None
    try:
        # ctypes slice assignment converts each channel through Python.
        # A byte view copies the complete frame while holding the same lock.
        pixel_view = memoryview(pixels).cast('B')
        if log_path is not None:
            logging.basicConfig(
                filename=log_path,
                level=logging.DEBUG if debug else logging.INFO,
                format=("%(asctime)s %(processName)s %(levelname)s "
                        "%(name)s: %(message)s"),
                force=True)
        cart = Cartridge(rom_path)
        if backend == 'cython':
            bus = load_native_bus()(cart, debug=debug)
        else:
            bus = Bus(backend=backend)
            bus.insertCartridge(cart)
            if bus.backend == 'cython':
                bus = load_native_bus()(cart, debug=debug)
        bus.reset()
        if audio_enabled:
            bus.apu.enable_sampling()
            player = AudioPlayer()
            player.start()
        connection.send({'type': 'ready', 'pid': os.getpid(),
                         'backend': bus.backend, 'audio': audio_enabled})
        paused = False
        failed = False
        frame_clocks = 0
        next_frame_at = time.perf_counter()
        fps_started = next_frame_at
        fps_frames = 0
        current_fps = 0.0
        pending_pcm = b''
        while not stop.is_set():
            while connection.poll():
                command, payload = connection.recv()
                if command == 'pause':
                    paused = bool(payload)
                    if player is not None:
                        player.set_paused(paused)
                        bus.apu.drain_pcm()
                        pending_pcm = b''
                    fps_started = next_frame_at = time.perf_counter()
                    fps_frames = 0
                    current_fps = 0.0
                    with frame_lock:
                        fps.value = 0.0
                    connection.send({'type': 'paused', 'paused': paused})
                elif command == 'reset':
                    try:
                        bus.controllers[0].set_buttons(0)
                        bus.reset()
                        frame_clocks = 0
                        paused, failed = bool(payload), False
                        if player is not None:
                            player.set_paused(paused)
                            pending_pcm = b''
                        fps_started = next_frame_at = time.perf_counter()
                        fps_frames = 0
                        current_fps = 0.0
                        _invalidate_frame(frame_lock, valid, fps)
                        connection.send({'type': 'reset', 'paused': paused})
                        logger.info('Reset emulation core')
                    except Exception as error:
                        failed = True
                        _invalidate_frame(frame_lock, valid, fps)
                        connection.send({'type': 'error', 'message': str(error),
                                         'traceback': traceback.format_exc()})
                        logger.exception('Core reset failed')
            if stop.is_set():
                break
            if paused or failed:
                connection.poll(0.05)
                continue
            if player is not None:
                player.check_error()
                if pending_pcm:
                    if not player.submit(pending_pcm):
                        connection.poll(0.003)
                        continue
                    pending_pcm = b''
                if player.queued_frames >= player.target_frames:
                    # Sound-device consumption paces simulation. Never wait
                    # on a full audio queue without checking control commands.
                    connection.poll(0.003)
                    continue
            remaining = (next_frame_at - time.perf_counter()
                         if player is None else 0)
            if remaining > 0:
                # A control command interrupts frame pacing immediately.
                connection.poll(min(remaining, 0.05))
                continue
            with buttons.get_lock():
                state = buttons.value
            bus.controllers[0].set_buttons(state)
            try:
                budget = min(CLOCK_BATCH, MAX_FRAME_CLOCKS - frame_clocks)
                if bus.backend == 'cython':
                    frame_clocks += bus.advance(budget)
                else:
                    for _ in range(budget):
                        bus.clock()
                        frame_clocks += 1
                        if bus.ppu.frame_complete:
                            break
                if player is not None and bus.apu.buffered_samples >= player.block_frames:
                    pending_pcm = bus.apu.drain_pcm()
                if bus.ppu.frame_complete:
                    bus.ppu.frame_complete = False
                    frame_clocks = 0
                    if bus.backend == 'cython':
                        rgb = bus.ppu.rgb_bytes()
                    else:
                        rgb = bytes(
                            channel for pixel in bus.ppu.GetScreen().ColData
                            for channel in (pixel.red, pixel.green, pixel.blue))
                    now = time.perf_counter()
                    fps_frames += 1
                    elapsed = now - fps_started
                    if elapsed >= 1 or current_fps == 0:
                        current_fps = min(fps_frames / max(elapsed, 1e-9),
                                          1 / FRAME_SECONDS)
                    if elapsed >= 1:
                        fps_started, fps_frames = now, 0
                    with frame_lock:
                        pixel_view[:] = rgb
                        sequence.value += 1
                        valid.value = True
                        fps.value = current_fps
                        notify = (frame_pending is not None
                                  and not frame_pending.value)
                        if notify:
                            frame_pending.value = True
                    if notify:
                        # One outstanding notice bounds pipe storage even when
                        # the GUI stops consuming. RGB stays in shared memory.
                        connection.send({'type': 'frame'})
                    # Slow cores run continuously; fast cores are capped.
                    next_frame_at = max(next_frame_at + FRAME_SECONDS, now)
                elif frame_clocks >= MAX_FRAME_CLOCKS:
                    raise RuntimeError(
                        'PPU did not finish a frame within '
                        f'{MAX_FRAME_CLOCKS} clocks')
            except Exception as error:
                failed = True
                if player is not None:
                    player.set_paused(True)
                    pending_pcm = b''
                _invalidate_frame(frame_lock, valid, fps)
                connection.send({'type': 'error', 'message': str(error),
                                 'traceback': traceback.format_exc()})
                logger.exception('Emulation failed')
    except (EOFError, BrokenPipeError, ConnectionResetError):
        # The GUI closed or disappeared; leave no orphaned emulation loop.
        pass
    except Exception as error:
        logger.exception('Cannot start emulation core')
        try:
            connection.send({'type': 'error', 'message': str(error),
                             'traceback': traceback.format_exc()})
        except (EOFError, BrokenPipeError, OSError):
            pass
    finally:
        if player is not None:
            try:
                player.close()
                logger.info('Closed audio output; underruns=%d', player.underruns)
            except Exception:
                logger.exception('Cannot close audio output')
        connection.close()
        logging.shutdown()


class EmulatorProcess:
    """GUI-side handle with shared storage for the latest complete RGB frame."""

    def __init__(self, rom_path, debug=False, log_path=None, backend='python',
                 audio=False):
        if backend not in BACKENDS:
            raise ValueError(f'Unknown backend: {backend}')
        self.audio = bool(audio)
        self.backend = backend
        self.rom_path = str(Path(rom_path).resolve())
        self.debug = debug
        self.log_path = str(log_path) if log_path is not None else None
        self._context = multiprocessing.get_context('spawn')
        self._process = None
        self._closed = False
        self._create_ipc()

    def _create_ipc(self):
        ctx = self._context
        self._connection, self._child_connection = ctx.Pipe()
        self._stop = ctx.Event()
        self._buttons = ctx.Value('B', 0)
        self._pixels = ctx.RawArray('B', FRAME_BYTES)
        self._frame_lock = ctx.Lock()
        self._sequence = ctx.RawValue('Q', 0)
        self._valid = ctx.RawValue('b', False)
        self._fps = ctx.RawValue('d', 0.0)
        self._frame_pending = ctx.RawValue('b', False)

    @property
    def is_alive(self):
        return self._process is not None and self._process.is_alive()

    @property
    def pid(self):
        return self._process.pid if self._process is not None else None

    def start(self):
        if self._closed or self._process is not None:
            raise RuntimeError(
                'Emulation process has already been started or closed')
        self._process = self._context.Process(
            name='NES-Core', target=_run_core,
            args=(self.rom_path, self._child_connection, self._stop,
                  self._buttons, self._pixels, self._frame_lock,
                  self._sequence, self._valid, self._fps,
                  self.debug, self.log_path, self.backend, self._frame_pending,
                  self.audio),
            daemon=True)
        self._process.start()
        self._child_connection.close()

    def set_buttons(self, buttons):
        with self._buttons.get_lock():
            self._buttons.value = int(buttons) & 0xFF

    def _send(self, command, payload=None):
        if self._closed:
            raise RuntimeError('Emulation process is closed')
        self._connection.send((command, payload))

    def set_paused(self, paused):
        self._send('pause', bool(paused))

    def reset(self, paused=False):
        self.set_buttons(0)
        self._send('reset', bool(paused))

    def poll_events(self):
        events = []
        if not self._closed:
            try:
                while self._connection.poll():
                    event = self._connection.recv()
                    if event['type'] == 'frame':
                        with self._frame_lock:
                            self._frame_pending.value = False
                    events.append(event)
            except (EOFError, OSError):
                pass
        return events

    def event_fileno(self):
        """Readable control/frame notices for Tk's Unix file handler."""
        return self._connection.fileno()

    def latest_frame(self, previous_sequence=None):
        # Never make the UI wait for the core while it copies a frame.
        if self._closed or not self._frame_lock.acquire(False):
            return None
        try:
            if not self._valid.value or self._sequence.value == previous_sequence:
                return None
            return FrameSnapshot(
                self._sequence.value, bytes(self._pixels), self._fps.value)
        finally:
            self._frame_lock.release()

    def restart(self):
        self.close()
        self._create_ipc()
        self._process = None
        self._closed = False
        self.start()

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._stop.set()
        process = self._process
        if process is not None and process.pid is not None:
            process.join(timeout=1)
            if process.is_alive():
                process.terminate()
                process.join(timeout=1)
            if process.is_alive():
                process.kill()
                process.join()
            process.close()
            self._process = None
        self._connection.close()
        self._child_connection.close()
