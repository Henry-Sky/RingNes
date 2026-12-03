from types import SimpleNamespace
import unittest

from controller import Button
from keyboard import KeyboardInput


class EventRoot:
    """Deterministic event queue for release/repeat/focus transitions."""
    def __init__(self):
        self.callbacks = {}
        self.bindings = {}
        self.serial = 0
        self.focus = self

    def bind(self, name, callback):
        self.bindings[name] = callback

    def after_idle(self, callback):
        self.serial += 1
        self.callbacks[self.serial] = callback
        return self.serial

    def after_cancel(self, callback):
        del self.callbacks[callback]

    def run_idle(self):
        callbacks = list(self.callbacks.items())
        for identifier, callback in callbacks:
            if identifier in self.callbacks:
                del self.callbacks[identifier]
                callback()

    def focus_get(self):
        return self.focus

    def winfo_toplevel(self):
        return self


class KeyboardTests(unittest.TestCase):
    def setUp(self):
        self.root = EventRoot()
        self.states = []
        self.actions = []
        self.keyboard = KeyboardInput(self.states.append, self.actions.append)
        self.keyboard.bind(self.root)

    def event(self, key, code=None):
        return SimpleNamespace(keysym=key, keycode=code)

    def press(self, key, code=None):
        return self.keyboard.on_key_press(self.event(key, code))

    def release(self, key, code=None):
        self.keyboard.on_key_release(self.event(key, code))
        self.root.run_idle()

    def test_default_keys_press_and_release_expected_buttons(self):
        for key, button in (
            ("z", Button.A), ("x", Button.B), ("Return", Button.START),
            ("KP_Enter", Button.START), ("Shift_R", Button.SELECT),
            ("Up", Button.UP), ("Down", Button.DOWN),
            ("Left", Button.LEFT), ("Right", Button.RIGHT),
        ):
            with self.subTest(key=key):
                self.press(key)
                self.assertEqual(self.states[-1], button)
                self.release(key)
                self.assertEqual(self.states[-1], 0)

    def test_auto_repeat_does_not_toggle_buttons_or_actions(self):
        self.press("z", 52)
        self.press("z", 52)
        self.keyboard.on_key_release(self.event("z", 52))
        self.press("z", 52)
        self.root.run_idle()
        self.assertEqual(self.states, [Button.A])
        self.press("space", 65)
        self.keyboard.on_key_release(self.event("space", 65))
        self.press("space", 65)
        self.root.run_idle()
        self.assertEqual(self.actions, ["pause"])

    def test_physical_release_survives_changed_shift_keysym(self):
        self.press("z", 52)
        self.release("Z", 52)
        self.assertEqual(self.states, [Button.A, 0])

    def test_multiple_alias_keys_keep_button_until_both_are_released(self):
        self.press("Return", 36)
        self.press("KP_Enter", 104)
        self.release("Return", 36)
        self.assertEqual(self.states[-1], Button.START)
        self.release("KP_Enter", 104)
        self.assertEqual(self.states[-1], 0)

    def test_opposite_directions_neutralize_and_releasing_restores_other(self):
        self.press("Up")
        self.press("Right")
        self.assertEqual(self.states[-1], Button.UP | Button.RIGHT)
        self.press("Down")
        self.assertEqual(self.states[-1], Button.RIGHT)
        self.press("Left")
        self.assertEqual(self.states[-1], 0)
        self.release("Down")
        self.assertEqual(self.states[-1], Button.UP)
        self.release("Left")
        self.assertEqual(self.states[-1], Button.UP | Button.RIGHT)

    def test_pause_clears_gameplay_but_keeps_hotkey_repeat_guard(self):
        def action(name):
            self.actions.append(name)
            self.keyboard.set_enabled(not self.keyboard.enabled)
        self.keyboard.on_action = action
        self.press("z")
        self.press("space")
        self.assertFalse(self.keyboard.enabled)
        self.assertEqual(self.states[-1], 0)
        self.press("space")
        self.assertEqual(self.actions, ["pause"])
        self.press("x")
        self.assertEqual(self.states[-1], 0)
        self.release("z")
        self.release("space")
        self.press("space")
        self.assertTrue(self.keyboard.enabled)
        self.press("x")
        self.assertEqual(self.states[-1], Button.B)

    def test_focus_loss_releases_all_and_cancels_pending_release(self):
        self.press("z")
        self.keyboard.on_key_release(self.event("z"))
        self.keyboard.on_focus_out()
        self.root.focus = None
        self.root.run_idle()
        self.assertEqual(self.states[-1], 0)
        self.assertEqual(self.root.callbacks, {})
        self.press("z")
        self.assertEqual(self.states[-1], Button.A)

    def test_focus_change_between_children_keeps_gameplay_state(self):
        self.press("z")
        self.root.focus = SimpleNamespace(winfo_toplevel=lambda: self.root)
        self.keyboard.on_focus_out()
        self.root.run_idle()
        self.assertEqual(self.states[-1], Button.A)

    def test_reset_clears_buttons_without_repeating_held_reset_key(self):
        self.keyboard.on_action = lambda action: (
            self.actions.append(action), self.keyboard.clear_buttons())
        self.press("Up")
        self.press("R", 27)
        self.press("r", 27)
        self.assertEqual(self.actions, ["reset"])
        self.assertEqual(self.states[-1], 0)

    def test_unknown_keys_are_ignored_and_escape_requests_quit(self):
        self.assertIsNone(self.press("q"))
        self.assertEqual(self.states, [])
        self.press("Escape")
        self.assertEqual(self.actions, ["quit"])
