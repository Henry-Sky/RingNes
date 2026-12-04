"""Real spawn-process integration using temporary, generated NROM programs."""

import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from controller import Button
from palette import create_nes_palette
from runtime import EmulatorProcess, FRAME_BYTES, _run_core


def write_rom(path, program=None):
    if program is None:
        # Keep rendering disabled and select backdrop color $10/$11 from live A.
        program = bytes([
            0x78, 0xA9, 0, 0x8D, 1, 0x20,
            0xA9, 1, 0x8D, 0x16, 0x40, 0xAD, 0x16, 0x40,
            0x29, 1, 0x09, 0x10, 0xAA,
            0xA9, 0x3F, 0x8D, 6, 0x20, 0xA9, 0, 0x8D, 6, 0x20,
            0x8A, 0x8D, 7, 0x20, 0x4C, 6, 0x80])
    prg = bytearray([0xEA]) * 16384
    prg[:len(program)] = program
    prg[0x3FFA:] = bytes([0, 0x80]) * 3
    path.write_bytes(b'NES\x1a' + bytes([1, 0]) + bytes(10) + prg)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.rom = Path(self.directory.name) / 'generated.nes'
        write_rom(self.rom)
        self.core = EmulatorProcess(
            self.rom, log_path=Path(self.directory.name) / 'core.log')

    def tearDown(self):
        self.core.close()
        self.directory.cleanup()

    def wait_for(self, callback, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = callback()
            if result:
                return result
            time.sleep(0.01)
        self.fail('Timed out waiting for emulation process')

    def event(self, kind):
        return self.wait_for(lambda: next(
            (event for event in self.core.poll_events() if event['type'] == kind), None))

    def test_spawn_frames_buttons_pause_reset_and_resume(self):
        self.core.start()
        ready = self.event('ready')
        self.assertNotEqual(ready['pid'], os.getpid())
        self.assertEqual(ready['pid'], self.core.pid)
        first = self.wait_for(self.core.latest_frame)
        self.assertEqual(len(first.rgb), FRAME_BYTES)
        self.assertGreater(first.core_fps, 0)
        self.assertLessEqual(first.core_fps, 60)
        self.core.set_buttons(Button.A)
        palette = create_nes_palette()
        color = palette[0x11]
        expected = bytes((color.red, color.green, color.blue))
        changed = self.wait_for(lambda: self._frame_matching(first.sequence, expected))
        self.assertNotEqual(first.rgb, changed.rgb)
        self.core.set_paused(True)
        self.assertTrue(self.event('paused')['paused'])
        paused = self.core.latest_frame()
        time.sleep(0.15)
        self.assertIsNone(self.core.latest_frame(paused.sequence))
        self.core.reset(paused=True)
        self.assertTrue(self.event('reset')['paused'])
        self.assertIsNone(self.core.latest_frame())
        self.core.set_paused(False)
        self.assertFalse(self.event('paused')['paused'])
        reset_frame = self.wait_for(self.core.latest_frame)
        color = palette[0x10]
        # PPU palette RAM survives reset; early pixels precede CPU setup.
        center = (120 * 256 + 128) * 3
        self.assertEqual(reset_frame.rgb[center:center + 3],
                         bytes((color.red, color.green, color.blue)))
        self.assertGreater(reset_frame.sequence, paused.sequence)
        self.core.close()
        self.assertFalse(self.core.is_alive)

    def _frame_matching(self, previous, expected):
        frame = self.core.latest_frame(previous)
        return frame if frame and frame.rgb[:3] == expected else None

    def test_frame_snapshot_is_immutable_and_lock_never_blocks_ui(self):
        self.core._pixels[:] = bytes([7]) * FRAME_BYTES
        self.core._valid.value = True
        self.core._sequence.value = 1
        frame = self.core.latest_frame()
        self.core._pixels[0] = 9
        self.assertEqual(frame.rgb[0], 7)
        self.assertIsNone(self.core.latest_frame(1))
        with self.core._frame_lock:
            self.assertIsNone(self.core.latest_frame())

    def test_frame_notifications_are_coalesced_without_stalling_core(self):
        self.core.start()
        self.event('ready')
        first = self.wait_for(self.core.latest_frame)

        def progressed():
            frame = self.core.latest_frame(first.sequence)
            return frame and frame.sequence >= first.sequence + 3

        # Deliberately consume no pipe events while multiple frames complete.
        self.wait_for(progressed)
        self.assertTrue(self.core._frame_pending.value)
        self.core.set_paused(True)
        events = []

        def paused():
            events.extend(self.core.poll_events())
            return any(event['type'] == 'paused' for event in events)

        self.wait_for(paused)
        self.assertEqual(sum(event['type'] == 'frame' for event in events), 1)
        self.assertFalse(self.core._frame_pending.value)
        previous = self.core.latest_frame().sequence
        self.core.set_paused(False)
        self.wait_for(lambda: self.core.latest_frame(previous))
        self.wait_for(lambda: self.core._frame_pending.value)
        self.assertEqual(self.core.event_fileno(), self.core._connection.fileno())

    def test_invalid_rom_reports_error_and_child_exits(self):
        self.rom.write_bytes(b'bad')
        self.core.start()
        error = self.event('error')
        self.assertIn('header', error['message'])
        self.assertIn('Traceback', error['traceback'])
        self.wait_for(lambda: not self.core.is_alive)

    def test_runtime_error_stays_available_for_commands_and_exits_cleanly(self):
        write_rom(self.rom, bytes([0x02]))
        self.core.start()
        error = self.event('error')
        self.assertIn('Unsupported CPU opcode', error['message'])
        self.assertTrue(self.core.is_alive)
        self.assertIsNone(self.core.latest_frame())
        self.core.reset(paused=True)
        self.event('reset')
        self.assertTrue(self.core.is_alive)
        self.core.close()
        self.assertFalse(self.core.is_alive)

    def test_dead_process_can_restart_with_new_ipc(self):
        self.core.start()
        self.event('ready')
        old_pid = self.core.pid
        self.core._process.terminate()
        self.wait_for(lambda: not self.core.is_alive)
        self.core.restart()
        self.event('ready')
        self.assertNotEqual(old_pid, self.core.pid)
        self.assertIsNotNone(self.wait_for(self.core.latest_frame))

    def test_disconnected_gui_pipe_does_not_leave_a_running_core(self):
        self.core.start()
        self.event('ready')
        self.core._connection.close()
        self.wait_for(lambda: not self.core.is_alive)

    def test_close_before_start_and_repeated_close(self):
        self.core.close()
        self.core.close()
        self.assertIsNone(self.core.latest_frame())
        self.assertEqual(self.core.poll_events(), [])
        with self.assertRaisesRegex(RuntimeError, 'closed'):
            self.core.start()

    def test_frame_watchdog_reports_error_without_waiting_for_a_frame(self):
        connection = Mock()
        connection.poll.side_effect = [False, True]
        connection.recv.side_effect = EOFError
        stop = Mock()
        stop.is_set.return_value = False
        bus = Mock()
        bus.controllers = [Mock()]
        bus.ppu.frame_complete = False
        with (patch('runtime.Bus', return_value=bus),
              patch('runtime.Cartridge'), patch('runtime.MAX_FRAME_CLOCKS', 3),
              self.assertLogs('runtime', level='ERROR')):
            _run_core(str(self.rom), connection, stop, self.core._buttons,
                      self.core._pixels, self.core._frame_lock,
                      self.core._sequence, self.core._valid, self.core._fps,
                      False, None)
        self.assertEqual(bus.clock.call_count, 3)
        error = next(call.args[0] for call in connection.send.call_args_list
                     if call.args[0]['type'] == 'error')
        self.assertIn('3 clocks', error['message'])

    def test_audio_generates_pcm_and_handles_pause_reset_resume(self):
        # CPU programs pulse 1, then loops forever. No device or Tk required.
        program = bytearray([0x78])
        for addr, value in ((0x4017, 0xC0), (0x4015, 1), (0x4000, 0xBF),
                            (0x4001, 8), (0x4002, 0xFD), (0x4003, 0x08)):
            program.extend((0xA9, value, 0x8D, addr & 255, addr >> 8))
        loop = 0x8000 + len(program)
        program.extend((0x4C, loop & 255, loop >> 8))
        write_rom(self.rom, program)
        blocks = []
        player = Mock()
        player.queued_frames, player.target_frames, player.block_frames = 0, 960, 480
        player.submit.side_effect = lambda data: blocks.append(bytes(data)) or True
        stop = Mock()
        stop.is_set.side_effect = lambda: len(blocks) >= 3
        connection = Mock()
        commands = iter((('pause', True), ('reset', True), ('pause', False)))
        remaining = [3]

        def poll(timeout=0):
            return len(blocks) >= 1 and remaining[0] > 0

        def receive():
            remaining[0] -= 1
            return next(commands)

        connection.poll.side_effect = poll
        connection.recv.side_effect = receive
        with patch('runtime.AudioPlayer', return_value=player):
            _run_core(str(self.rom), connection, stop, self.core._buttons,
                      self.core._pixels, self.core._frame_lock,
                      self.core._sequence, self.core._valid, self.core._fps,
                      False, None, backend=self.core.backend, audio_enabled=True)
        self.assertEqual(len(blocks), 3)
        self.assertTrue(any(any(block) for block in blocks))
        self.assertTrue(all(len(block) >= 960 for block in blocks))
        self.assertEqual([call.args[0] for call in
                          player.set_paused.call_args_list], [True, True, False])
        events = [call.args[0]['type'] for call in connection.send.call_args_list]
        self.assertEqual(events, ['ready', 'paused', 'reset', 'paused'])
        player.close.assert_called_once()

    def test_audio_device_start_failure_is_reported_and_closed(self):
        connection = Mock()
        player = Mock()
        player.start.side_effect = RuntimeError('device unavailable')
        with (patch('runtime.AudioPlayer', return_value=player),
              self.assertLogs('runtime', level='ERROR')):
            _run_core(str(self.rom), connection, self.core._stop,
                      self.core._buttons, self.core._pixels, self.core._frame_lock,
                      self.core._sequence, self.core._valid, self.core._fps,
                      False, None, backend=self.core.backend, audio_enabled=True)
        error = connection.send.call_args.args[0]
        self.assertEqual(error['type'], 'error')
        self.assertIn('device unavailable', error['message'])
        player.close.assert_called_once()

    def test_audio_can_be_selected_on_native_cpu_backend(self):
        core = EmulatorProcess(self.rom, backend='cython', audio=True)
        self.addCleanup(core.close)
        self.assertTrue(core.audio)
        self.assertEqual(core.backend, 'cython')
