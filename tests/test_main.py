"""Headless lifecycle tests; GUI objects are replaced, CPU/PPU stay separate."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from main import RingNES, main
from controller import Button, StandardController


class MainTests(unittest.TestCase):
    def setUp(self):
        self.cart = Mock()
        with patch("main.Bus") as bus_class, patch("main.Cartridge",
                                                 return_value=self.cart):
            self.app = RingNES("generated.nes")
        self.bus = bus_class.return_value
        self.bus.ppu = SimpleNamespace(frame_complete=False,
                                       GetScreen=Mock(return_value="frame"))
        self.root = Mock()
        self.root.after.return_value = "scheduled"
        self.screen = Mock()
        self.app.root = self.root
        self.app.screen = self.screen
        self.app.running = True
        self.app.SLICE_SECONDS = 10  # Deterministic clock-count limit in tests.
        self.app.CLOCKS_PER_SLICE = 4

    def test_start_connects_resets_enters_mainloop_and_cleans_up(self):
        with patch("main.Display", return_value=self.screen):
            self.assertEqual(self.app.start(self.root), 0)
        self.bus.insertCartridge.assert_called_once_with(self.cart)
        self.bus.reset.assert_called_once()
        self.root.mainloop.assert_called_once()
        self.root.after.assert_called_once_with(0, self.app._tick)
        self.root.after_cancel.assert_called_once_with("scheduled")
        self.root.destroy.assert_called_once()
        self.assertFalse(self.app.running)
        self.root.bind.assert_any_call("<KeyPress>", self.app.keyboard.on_key_press)
        self.root.bind.assert_any_call("<KeyRelease>", self.app.keyboard.on_key_release)
        self.root.bind.assert_any_call("<FocusOut>", self.app.keyboard.on_focus_out)

    def test_tick_yields_to_ui_before_frame_completes(self):
        self.app._tick()
        self.assertEqual(self.bus.clock.call_count, 4)
        self.screen.draw_frame.assert_not_called()
        self.root.after.assert_called_once_with(1, self.app._tick)

    def test_failed_display_setup_destroys_window(self):
        with patch("main.Display", side_effect=RuntimeError("display failed")):
            with self.assertRaisesRegex(RuntimeError, "display failed"):
                self.app.start(self.root)
        self.root.mainloop.assert_not_called()
        self.root.destroy.assert_called_once()

    def test_frame_is_presented_only_after_completion(self):
        def clock():
            self.bus.ppu.frame_complete = True
        self.bus.clock.side_effect = clock
        self.app._tick()
        self.bus.clock.assert_called_once()
        self.screen.draw_frame.assert_called_once_with("frame")
        self.assertFalse(self.bus.ppu.frame_complete)
        self.assertEqual(self.app._frame_clocks, 0)

    def test_pause_stops_clocks_and_resume_continues(self):
        self.app.toggle_pause()
        self.app._tick()
        self.bus.clock.assert_not_called()
        self.app.toggle_pause()
        self.app._tick()
        self.assertEqual(self.bus.clock.call_count, 4)

    def test_keyboard_updates_real_controller_and_pause_reset_release_buttons(self):
        self.bus.controllers = [StandardController(), None]
        self.app.keyboard.on_key_press(SimpleNamespace(keysym="z", keycode=52))
        self.assertEqual(self.bus.controllers[0].buttons, Button.A)
        self.app.toggle_pause()
        self.assertEqual(self.bus.controllers[0].buttons, 0)
        self.app.toggle_pause()
        self.app.keyboard.on_key_press(SimpleNamespace(keysym="Up", keycode=111))
        self.assertEqual(self.bus.controllers[0].buttons, Button.UP)
        self.app.reset()
        self.assertEqual(self.bus.controllers[0].buttons, 0)
        self.app.keyboard.on_key_press(SimpleNamespace(keysym="x", keycode=53))
        self.app.stop()
        self.assertEqual(self.bus.controllers[0].buttons, 0)

    def test_close_cancels_callback_and_destroys_window_once(self):
        self.app._after_id = "scheduled"
        self.app.close()
        self.app.close()
        self.root.after_cancel.assert_called_once_with("scheduled")
        self.root.destroy.assert_called_once()
        self.app._tick()
        self.bus.clock.assert_not_called()

    def test_runtime_error_stops_scheduling_and_reset_recovers(self):
        self.bus.clock.side_effect = ValueError("broken frame")
        with self.assertLogs("main", level="ERROR"):
            self.app._tick()
        self.assertFalse(self.app.running)
        self.assertEqual(self.app.exit_code, 1)
        self.root.after.assert_not_called()
        self.assertIn("broken frame", self.screen.set_status.call_args.args[0])
        self.bus.clock.side_effect = None
        self.app.reset()
        self.bus.reset.assert_called_once()
        self.assertTrue(self.app.running)
        self.assertEqual(self.app.exit_code, 0)
        self.root.after.assert_called_once_with(0, self.app._tick)

    def test_missing_ppu_frame_stops_at_watchdog_limit(self):
        self.app.MAX_CLOCKS_PER_FRAME = 3
        with self.assertLogs("main", level="ERROR"):
            self.app._tick()
        self.assertEqual(self.bus.clock.call_count, 3)
        self.assertFalse(self.app.running)
        self.assertEqual(self.app.exit_code, 1)

    def test_invalid_rom_fails_before_window_is_created(self):
        with (patch("main.configure_logging"),
              patch("main.Cartridge", side_effect=ValueError("Invalid iNES ROM")),
              patch("main.Display") as display,
              patch("main.logging.shutdown"),
              patch("main.LOGGER") as logger,
              patch("builtins.print")):
            self.assertEqual(main(["bad.nes"]), 1)
        display.assert_not_called()
        logger.error.assert_called_once()
