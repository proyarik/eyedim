"""Tests for the panel-test controller (phase 4)."""

import os
import sys
import unittest
from contextlib import contextmanager

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image

from eyedim_ui.panel_test import PanelTestController  # noqa: E402


class FakeCanvas:
    def __init__(self, master, **kwargs):
        self.master = master
        self.kwargs = kwargs
        self.images = []
        self.texts = []

    def pack(self, **kwargs):
        pass

    def delete(self, *args):
        pass

    def config(self, **kwargs):
        self.kwargs.update(kwargs)

    def create_image(self, *args, **kwargs):
        self.images.append((args, kwargs))
        return 1

    def create_text(self, *args, **kwargs):
        self.texts.append((args, kwargs))
        return 2

    def bbox(self, _tid):
        return (0, 0, 10, 10)

    def create_rectangle(self, *args, **kwargs):
        return 3

    def tag_lower(self, *args):
        pass

    def winfo_exists(self):
        return 1


class FakeWindow:
    def __init__(self, master, **kwargs):
        self.master = master
        self.bindings = {}
        self.destroyed = False
        self.lifted = False
        self.focused = False

    def overrideredirect(self, _flag):
        pass

    def attributes(self, *args):
        pass

    def geometry(self, _value):
        pass

    def bind(self, sequence, callback):
        self.bindings[sequence] = callback

    def destroy(self):
        self.destroyed = True

    def lift(self):
        self.lifted = True

    def focus_force(self):
        self.focused = True


class FakeTk:
    def __init__(self, dpi_active=None):
        self.windows = []
        self.canvases = []
        self.dpi_active = dpi_active if dpi_active is not None else []
        self.creation_scope = []

    def Toplevel(self, master, **kwargs):
        win = FakeWindow(master, **kwargs)
        self.windows.append(win)
        self.creation_scope.append(bool(self.dpi_active))
        return win

    def Canvas(self, master, **kwargs):
        canvas = FakeCanvas(master, **kwargs)
        self.canvases.append(canvas)
        return canvas


class FakeRoot:
    def __init__(self):
        self.jobs = []
        self.cancelled = []
        self.idle = 0

    def after(self, ms, callback):
        self.jobs.append((ms, callback))
        return len(self.jobs)

    def after_cancel(self, job):
        self.cancelled.append(job)

    def update_idletasks(self):
        self.idle += 1


class TestPanelController(unittest.TestCase):
    def _controller(self, rects):
        self.dpi_active = [False]
        self.tk = FakeTk(self.dpi_active)
        self.root = FakeRoot()
        self.suppressed = [False]
        self.neutral = []
        self.restored = []

        @contextmanager
        def dpi_scope():
            self.dpi_active[0] = True
            try:
                yield
            finally:
                self.dpi_active[0] = False

        return PanelTestController(
            tk=self.tk,
            root=self.root,
            rects=lambda: list(rects),
            solids=[(0, 0, 0)],
            patterns=[lambda w, h: Image.new("RGB", (w, h), "white")],
            hint_ms=100,
            translate=lambda key: {
                "test_screens": ["A"],
                "test_hint": "{}/{}/{}",
            }[key],
            close_popup=lambda: None,
            close_about=lambda: None,
            get_suppressed=lambda: self.suppressed[0],
            set_suppressed=lambda flag: self.suppressed.__setitem__(0, flag),
            request_neutral=lambda: self.neutral.append(1),
            restore_gamma=lambda: self.restored.append(1),
            shutting_down=type("S", (), {"is_set": lambda self: False})(),
            logger=lambda msg: None,
            photo_factory=lambda img, canvas: "photo",
            dpi_scope=dpi_scope,
        )

    def test_open_and_close(self):
        ctrl = self._controller([(0, 0, 10, 10), (10, 0, 20, 10)])
        ctrl.show()
        self.assertEqual(len(ctrl.windows), 2)
        self.assertTrue(self.suppressed[0])
        self.assertEqual(self.neutral, [1])
        self.assertEqual(self.root.idle, 1)
        self.assertEqual(self.tk.creation_scope, [True, True])
        ctrl.close()
        self.assertFalse(ctrl.is_open())
        self.assertFalse(self.suppressed[0])
        self.assertEqual(self.restored, [1])
        self.assertTrue(all(w.destroyed for w in self.tk.windows))

    def test_no_screens_cleans_up(self):
        ctrl = self._controller([])
        ctrl.show()
        self.assertFalse(ctrl.is_open())
        self.assertFalse(self.suppressed[0])
        self.assertEqual(self.neutral, [])

    def test_toggle(self):
        ctrl = self._controller([(0, 0, 10, 10)])
        ctrl.toggle()
        self.assertTrue(ctrl.is_open())
        ctrl.toggle()
        self.assertFalse(ctrl.is_open())

    def test_escape_binding_closes(self):
        ctrl = self._controller([(0, 0, 10, 10)])
        ctrl.show()
        self.tk.windows[0].bindings["<Escape>"](None)
        self.assertFalse(ctrl.is_open())


if __name__ == "__main__":
    unittest.main()
