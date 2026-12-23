import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from photo_viewer import ImageViewer


class FakeCanvas:
    def __init__(self, width=1000, height=800):
        self.width = width
        self.height = height

    def winfo_width(self):
        return self.width

    def winfo_height(self):
        return self.height


class FakeTk:
    def __init__(self, precise_deltas):
        self.precise_deltas = precise_deltas

    def call(self, *_args):
        return self.precise_deltas


class ZoomTests(unittest.TestCase):
    def make_viewer(self, precise_deltas=(0, 10)):
        viewer = ImageViewer.__new__(ImageViewer)
        viewer.current_img_obj = SimpleNamespace(width=1000, height=800)
        viewer.is_fit = True
        viewer.current_scale = 1.0
        viewer.im_x = 500.0
        viewer.im_y = 400.0
        viewer.canvas = FakeCanvas()
        viewer.root = SimpleNamespace(tk=FakeTk(precise_deltas))
        viewer.display_calls = 0

        def display_image():
            viewer.display_calls += 1

        viewer.display_image = display_image
        viewer._schedule_render = display_image
        viewer._request_detail = mock.Mock()
        return viewer

    def assert_cursor_anchor_is_stable(self, viewer, event, old_anchor):
        new_anchor = (
            viewer.im_x
            + (event.x - viewer.canvas.winfo_width() / 2) / viewer.current_scale,
            viewer.im_y
            + (event.y - viewer.canvas.winfo_height() / 2) / viewer.current_scale,
        )
        self.assertAlmostEqual(new_anchor[0], old_anchor[0])
        self.assertAlmostEqual(new_anchor[1], old_anchor[1])

    def test_touchpad_scroll_zooms_at_pointer(self):
        viewer = self.make_viewer((0, 10))
        event = SimpleNamespace(x=750, y=200, delta=10)

        result = viewer.on_touchpad_scroll(event)

        self.assertEqual(result, "break")
        self.assertAlmostEqual(viewer.current_scale, 1.1)
        self.assertEqual(viewer.display_calls, 1)
        self.assert_cursor_anchor_is_stable(viewer, event, (750.0, 200.0))

    def test_horizontal_touchpad_scroll_does_not_zoom(self):
        viewer = self.make_viewer((10, 0))
        event = SimpleNamespace(x=750, y=200, delta=655360)

        viewer.on_touchpad_scroll(event)

        self.assertEqual(viewer.current_scale, 1.0)
        self.assertEqual(viewer.display_calls, 0)

    def test_windows_mouse_wheel_uses_120_delta_units(self):
        viewer = self.make_viewer()
        event = SimpleNamespace(x=250, y=600, delta=120)

        with mock.patch.object(sys, "platform", "win32"):
            viewer.on_mouse_wheel(event)

        self.assertAlmostEqual(viewer.current_scale, 1.1)
        self.assert_cursor_anchor_is_stable(viewer, event, (250.0, 600.0))

    def test_touchpad_delta_fallback_decodes_signed_values(self):
        self.assertEqual(ImageViewer._decode_touchpad_delta(10), (0, 10))
        self.assertEqual(ImageViewer._decode_touchpad_delta(65535), (0, -1))
        self.assertEqual(ImageViewer._decode_touchpad_delta(65536), (1, 0))

    def test_mac_scroll_and_pinch_are_queued_and_anchored_to_canvas(self):
        viewer = self.make_viewer("aqua")
        canvas = viewer.canvas = mock.Mock()
        canvas.winfo_width.return_value = 1000
        canvas.winfo_height.return_value = 800
        canvas.grab_current.return_value = None
        canvas.winfo_containing.return_value = canvas
        canvas.winfo_rootx.return_value = 100
        canvas.winfo_rooty.return_value = 150
        appkit = mock.Mock(NSEventMaskScrollWheel=1, NSEventMaskMagnify=2, NSEventTypeMagnify=30)
        appkit.NSScreen.screens.return_value = [mock.Mock()]
        appkit.NSScreen.screens()[0].frame().size.height = 1000
        with mock.patch.dict(sys.modules, AppKit=appkit), mock.patch.object(sys, "platform", "darwin"):
            viewer._bind_canvas_zoom()
        register = appkit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_
        mask, handle = register.call_args.args
        self.assertEqual(mask, 3)
        canvas.bind.assert_called_once_with("<Destroy>", mock.ANY, add="+")
        destroy = canvas.bind.call_args.args[1]
        canvas.reset_mock()
        event = mock.Mock()
        event.window().convertPointToScreen_.return_value = SimpleNamespace(x=850, y=650)
        event.type.return_value = 22
        event.hasPreciseScrollingDeltas.return_value = True
        event.scrollingDeltaY.return_value = 10
        self.assertIs(handle(event), event)
        self.assertFalse(canvas.mock_calls, 'AppKit callback must not re-enter Tk')
        self.assertEqual(viewer.display_calls, 0)
        viewer._apply_zoom_events()
        self.assertAlmostEqual(viewer.current_scale, 1.1)
        event.type.return_value = 30
        for delta, scale in [(0.25, 1.375), (-0.2, 1.1)]:
            event.magnification.return_value = delta
            handle(event)
            viewer._apply_zoom_events()
            self.assertAlmostEqual(viewer.current_scale, scale)
            self.assert_cursor_anchor_is_stable(viewer, SimpleNamespace(x=750, y=200), (750, 200))

        canvas.winfo_containing.return_value = None
        handle(event)
        viewer._apply_zoom_events()
        canvas.winfo_containing.return_value = canvas
        canvas.grab_current.return_value = mock.Mock()
        handle(event)
        viewer._apply_zoom_events()
        self.assertEqual(viewer.display_calls, 3)
        destroy(None)
        appkit.NSEvent.removeMonitor_.assert_called_once_with(register.return_value)

    def test_mac_uses_tk_wheel_when_appkit_is_unavailable(self):
        viewer = self.make_viewer("aqua")
        viewer.canvas = mock.Mock()
        with mock.patch.dict(sys.modules, AppKit=None), mock.patch.object(sys, "platform", "darwin"):
            viewer._bind_canvas_zoom()
        viewer.canvas.bind.assert_any_call("<MouseWheel>", viewer.on_mouse_wheel)
        viewer.canvas.bind.assert_any_call("<TouchpadScroll>", viewer.on_touchpad_scroll)


if __name__ == "__main__":
    unittest.main()
