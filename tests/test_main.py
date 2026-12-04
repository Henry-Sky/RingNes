"""GUI lifecycle with a mocked process handle; no emulator clocks in Tk."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from controller import Button
from main import RingNES, main
from runtime import FrameSnapshot


class MainTests(unittest.TestCase):
    def setUp(self):
        with patch('main.EmulatorProcess') as core_class:
            self.app = RingNES('generated.nes')
        self.core = core_class.return_value
        self.core.is_alive = True
        self.core.poll_events.return_value = []
        self.core.latest_frame.return_value = None
        self.root = Mock()
        self.root.after.return_value = 'scheduled'
        self.screen = Mock()
        self.app.root = self.root
        self.app.screen = self.screen
        self.app.running = True
        self.app._ready = True

    def test_start_launches_worker_binds_keys_and_always_closes(self):
        with patch('main.Display', return_value=self.screen):
            self.assertEqual(self.app.start(self.root), 0)
        self.core.start.assert_called_once()
        self.root.mainloop.assert_called_once()
        self.root.after.assert_called_once_with(0, self.app._tick)
        self.root.after_cancel.assert_called_once_with('scheduled')
        self.root.destroy.assert_called_once()
        self.core.close.assert_called_once()
        self.root.bind.assert_any_call('<KeyPress>', self.app.keyboard.on_key_press)
        self.root.bind.assert_any_call('<KeyRelease>', self.app.keyboard.on_key_release)
        self.root.bind.assert_any_call('<FocusOut>', self.app.keyboard.on_focus_out)

    def test_failed_display_setup_closes_core_and_window(self):
        with patch('main.Display', side_effect=RuntimeError('display failed')):
            with self.assertRaisesRegex(RuntimeError, 'display failed'):
                self.app.start(self.root)
        self.core.start.assert_not_called()
        self.core.close.assert_called_once()
        self.root.destroy.assert_called_once()

    def test_failed_process_start_cleans_up(self):
        self.core.start.side_effect = OSError('spawn failed')
        with patch('main.Display', return_value=self.screen):
            with self.assertRaisesRegex(OSError, 'spawn failed'):
                self.app.start(self.root)
        self.core.close.assert_called_once()
        self.root.destroy.assert_called_once()

    def test_poll_without_new_frame_does_not_upload(self):
        self.app._tick()
        self.screen.draw_rgb.assert_not_called()
        self.root.after.assert_called_once_with(self.app.POLL_MS, self.app._tick)

    def test_pipe_notifications_wake_gui_and_keep_one_watchdog(self):
        self.core.event_fileno.return_value = 42
        self.app._watch_core()
        self.root.createfilehandler.assert_called_once_with(
            42, 2, self.app._on_core_ready)
        self.app._after_id = 'old-watchdog'
        self.app._on_core_ready(42, 2)
        self.root.after_cancel.assert_called_once_with('old-watchdog')
        self.root.after.assert_called_once_with(
            self.app.WATCHDOG_MS, self.app._tick)
        self.app.close()
        self.root.deletefilehandler.assert_called_once_with(42)

    def test_tk_without_file_handlers_keeps_polling(self):
        self.root.createfilehandler = None
        self.app._watch_core()
        self.app._tick()
        self.assertIsNone(self.app._event_fd)
        self.root.after.assert_called_once_with(self.app.POLL_MS, self.app._tick)

    def test_dead_worker_unwatches_pipe_before_restart(self):
        self.core.event_fileno.side_effect = [42, 43]
        self.app._watch_core()
        self.core.is_alive = False
        with self.assertLogs('main', level='ERROR'):
            self.app._tick()
        self.root.deletefilehandler.assert_called_once_with(42)
        self.app.reset()
        self.core.restart.assert_called_once()
        self.assertEqual(self.app._event_fd, 43)

    def test_nonthreaded_tk_wait_is_reduced_and_restored_on_close(self):
        self.root.tk.call.return_value = ''  # Tcl 9 can omit the threaded flag.
        module = Mock()
        module.getbusywaitinterval.return_value = 20
        with patch.dict('sys.modules', {'_tkinter': module}):
            self.app._configure_tk_wait()
        module.setbusywaitinterval.assert_called_once_with(2)
        self.app.close()
        self.app.close()
        self.assertEqual([call.args[0] for call in
                          module.setbusywaitinterval.call_args_list], [2, 20])

    def test_threaded_tk_does_not_change_global_wait(self):
        self.root.tk.call.return_value = ('threaded', '1')
        self.root.tk.getboolean.return_value = True
        module = Mock()
        with patch.dict('sys.modules', {'_tkinter': module}):
            self.app._configure_tk_wait()
        module.getbusywaitinterval.assert_not_called()

    def test_already_short_tk_wait_is_preserved(self):
        self.root.tk.call.return_value = ('threaded', '0')
        self.root.tk.getboolean.return_value = False
        module = Mock()
        module.getbusywaitinterval.return_value = 1
        with patch.dict('sys.modules', {'_tkinter': module}):
            self.app._configure_tk_wait()
        self.app.close()
        module.setbusywaitinterval.assert_not_called()

    def test_latest_snapshot_is_displayed_once_by_sequence(self):
        self.core.latest_frame.return_value = FrameSnapshot(7, b'pixels', 1.5)
        self.app._tick()
        self.screen.draw_rgb.assert_called_once_with(b'pixels')
        self.assertEqual(self.app._last_sequence, 7)
        self.assertEqual(self.app._core_fps, 1.5)
        self.core.latest_frame.return_value = None
        self.app._tick()
        self.core.latest_frame.assert_called_with(7)
        self.assertEqual(self.screen.draw_rgb.call_count, 1)

    def test_pause_sends_control_and_stops_frame_uploads(self):
        self.app.toggle_pause()
        self.core.set_paused.assert_called_with(True)
        self.app._tick()
        self.core.latest_frame.assert_not_called()
        self.app.toggle_pause()
        self.core.set_paused.assert_called_with(False)
        self.app._tick()
        self.core.latest_frame.assert_called_once()

    def test_keyboard_publishes_bits_and_clears_them_on_controls(self):
        self.app.keyboard.on_key_press(SimpleNamespace(keysym='z', keycode=52))
        self.core.set_buttons.assert_called_with(Button.A)
        self.app.toggle_pause()
        self.core.set_buttons.assert_called_with(0)
        self.app.toggle_pause()
        self.app.keyboard.on_key_press(SimpleNamespace(keysym='Up', keycode=111))
        self.core.set_buttons.assert_called_with(Button.UP)
        self.app.reset()
        self.core.set_buttons.assert_called_with(0)
        self.core.reset.assert_called_once_with(paused=False)
        self.app.stop()
        self.core.set_buttons.assert_called_with(0)
        self.core.close.assert_called_once()

    def test_reset_waits_for_ack_before_showing_frames_or_enabling_keys(self):
        self.app.reset()
        self.assertTrue(self.app._reset_pending)
        self.assertFalse(self.app.keyboard.enabled)
        self.app._tick()
        self.core.latest_frame.assert_not_called()
        self.core.poll_events.return_value = [{'type': 'reset', 'paused': False}]
        self.app._tick()
        self.assertFalse(self.app._reset_pending)
        self.assertTrue(self.app.keyboard.enabled)
        self.core.latest_frame.assert_called_once_with(None)

    def test_close_is_idempotent_and_cancels_polling(self):
        self.app._after_id = 'scheduled'
        self.app.close()
        self.app.close()
        self.app._tick()
        self.root.after_cancel.assert_called_once_with('scheduled')
        self.root.destroy.assert_called_once()
        self.core.close.assert_called_once()
        self.core.poll_events.assert_not_called()

    def test_worker_error_is_reported_and_polling_remains_available(self):
        self.core.poll_events.return_value = [
            {'type': 'error', 'message': 'broken frame', 'traceback': 'details'}]
        with self.assertLogs('main', level='ERROR'):
            self.app._tick()
        self.assertTrue(self.app._failed)
        self.assertTrue(self.app.running)
        self.assertEqual(self.app.exit_code, 1)
        self.assertIn('broken frame', self.screen.set_status.call_args.args[0])
        self.root.after.assert_called_once()
        self.app.reset()
        self.core.reset.assert_called_once_with(paused=False)

    def test_dead_worker_is_reported_and_reset_restarts_it(self):
        self.core.is_alive = False
        with self.assertLogs('main', level='ERROR'):
            self.app._tick()
        self.assertTrue(self.app._failed)
        self.app.reset()
        self.core.restart.assert_called_once()
        self.core.poll_events.return_value = [{'type': 'ready', 'pid': 123}]
        self.core.is_alive = True
        self.app._tick()
        self.assertFalse(self.app._failed)
        self.assertEqual(self.app.exit_code, 0)

    def test_renderer_error_closes_worker(self):
        self.core.latest_frame.return_value = FrameSnapshot(1, b'bad', 1)
        self.screen.draw_rgb.side_effect = ValueError('render failed')
        with self.assertLogs('main', level='ERROR'):
            self.app._tick()
        self.core.close.assert_called_once()
        self.assertTrue(self.app._failed)

    def test_cli_passes_debug_and_log_path_to_worker(self):
        with (patch('main.configure_logging', return_value='runtime.log'),
              patch('main.RingNES') as app_class,
              patch('main.logging.shutdown'), patch('builtins.print')):
            app_class.return_value.start.return_value = 0
            self.assertEqual(main(['game.nes', '--debug', '--scale', '3']), 0)
        app_class.assert_called_once_with(
            'game.nes', 3, debug=True, log_path='runtime.log',
            backend='cython', audio=True)

    def test_cli_can_explicitly_select_python_backend(self):
        with (patch('main.configure_logging', return_value='runtime.log'),
              patch('main.RingNES') as app_class,
              patch('main.logging.shutdown'), patch('builtins.print')):
            app_class.return_value.start.return_value = 0
            self.assertEqual(main(['game.nes', '--backend', 'python']), 0)
        app_class.assert_called_once_with(
            'game.nes', 2, debug=False, log_path='runtime.log',
            backend='python', audio=True)

    def test_cli_defaults_to_audio_with_python_cpu_backend(self):
        with (patch('main.configure_logging', return_value='runtime.log'),
              patch('main.RingNES') as app_class,
              patch('main.logging.shutdown'), patch('builtins.print')):
            app_class.return_value.start.return_value = 0
            self.assertEqual(main(['game.nes', '--backend', 'python']), 0)
        app_class.assert_called_once_with(
            'game.nes', 2, debug=False, log_path='runtime.log',
            backend='python', audio=True)

    def test_cli_defaults_to_audio_with_native_cpu_backend(self):
        with (patch('main.configure_logging', return_value='runtime.log'),
              patch('main.RingNES') as app_class,
              patch('main.logging.shutdown'), patch('builtins.print')):
            app_class.return_value.start.return_value = 0
            self.assertEqual(main(['game.nes']), 0)
        app_class.assert_called_once_with(
            'game.nes', 2, debug=False, log_path='runtime.log',
            backend='cython', audio=True)

    def test_cli_can_disable_audio(self):
        with (patch('main.configure_logging', return_value='runtime.log'),
              patch('main.RingNES') as app_class,
              patch('main.logging.shutdown'), patch('builtins.print')):
            app_class.return_value.start.return_value = 0
            self.assertEqual(main(['game.nes', '--no-audio']), 0)
        app_class.assert_called_once_with(
            'game.nes', 2, debug=False, log_path='runtime.log',
            backend='cython', audio=False)
