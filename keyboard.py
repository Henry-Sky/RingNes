"""Tk event adapter; all controller and emulator updates stay on one thread."""

from controller import Button


class KeyboardInput:
    KEY_BINDINGS = {
        "z": Button.A, "x": Button.B,
        "Return": Button.START, "KP_Enter": Button.START,
        "Shift_R": Button.SELECT,
        "Up": Button.UP, "Down": Button.DOWN,
        "Left": Button.LEFT, "Right": Button.RIGHT,
    }
    HOTKEYS = {"space": "pause", "r": "reset", "Escape": "quit"}

    def __init__(self, on_buttons, on_action):
        self.on_buttons = on_buttons
        self.on_action = on_action
        self.root = None
        self.enabled = True
        self._pressed = {}
        self._releases = {}
        self._focus_check = None
        self._last_buttons = 0

    def bind(self, root):
        self.root = root
        root.bind("<KeyPress>", self.on_key_press)
        root.bind("<KeyRelease>", self.on_key_release)
        root.bind("<FocusOut>", self.on_focus_out)

    @staticmethod
    def _key(event):
        key = event.keysym
        return key.lower() if len(key) == 1 else key

    def _token(self, event):
        code = getattr(event, "keycode", None)
        # Physical identity survives Shift changing 'z' into 'Z' on release.
        return ("code", code) if isinstance(code, int) and code > 0 else (
            "key", self._key(event))

    def on_key_press(self, event):
        key = self._key(event)
        token = self._token(event)
        if token in self._releases:
            self.root.after_cancel(self._releases.pop(token))
        if token in self._pressed:
            return "break"
        if key in self.HOTKEYS:
            self._pressed[token] = key
            self.on_action(self.HOTKEYS[key])
        elif key in self.KEY_BINDINGS:
            if self.enabled:
                self._pressed[token] = key
                self._publish()
        else:
            return None
        return "break"

    def on_key_release(self, event):
        token = self._token(event)
        if token not in self._pressed:
            return None
        if token not in self._releases:
            if self.root is None:
                self._release(token)
            else:
                # Some systems synthesize release/press pairs for auto-repeat.
                # A repeated press cancels this release before the idle phase.
                self._releases[token] = self.root.after_idle(
                    lambda: self._release(token))
        return "break"

    def _release(self, token):
        self._releases.pop(token, None)
        self._pressed.pop(token, None)
        self._publish()

    def _publish(self, force=False):
        buttons = Button.NONE
        if self.enabled:
            for key in self._pressed.values():
                buttons |= self.KEY_BINDINGS.get(key, Button.NONE)
            for pair in (Button.UP | Button.DOWN, Button.LEFT | Button.RIGHT):
                if buttons & pair == pair:
                    buttons &= ~pair
        value = int(buttons)
        if force or value != self._last_buttons:
            self._last_buttons = value
            self.on_buttons(value)

    def clear_buttons(self):
        # Keep held hotkeys for repeat suppression when pausing or resetting.
        for token, key in list(self._pressed.items()):
            if key in self.KEY_BINDINGS:
                if token in self._releases:
                    self.root.after_cancel(self._releases.pop(token))
                del self._pressed[token]
        self._publish(force=True)

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        self.clear_buttons()

    def release_all(self):
        if self.root is not None:
            for callback in self._releases.values():
                self.root.after_cancel(callback)
            if self._focus_check is not None:
                self.root.after_cancel(self._focus_check)
        self._releases.clear()
        self._focus_check = None
        self._pressed.clear()
        self._publish(force=True)

    def on_focus_out(self, event=None):
        if self._focus_check is None:
            self._focus_check = self.root.after_idle(self._check_focus)

    def _check_focus(self):
        self._focus_check = None
        focused = self.root.focus_get()
        if focused is None or focused.winfo_toplevel() != self.root:
            self.release_all()
