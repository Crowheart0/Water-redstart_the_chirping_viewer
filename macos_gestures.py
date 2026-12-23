"""Route AppKit scroll and magnify events to the photo canvas only."""
from collections import deque
import logging
import math


def monitor_zoom(canvas):
    """Queue screen coordinates and zoom steps, or return None for Tk fallback."""
    try:
        from AppKit import (NSEvent, NSEventMaskMagnify, NSEventMaskScrollWheel,
                            NSEventTypeMagnify, NSScreen)
    except ImportError:
        return None

    # AppKit dispatch runs inside Tcl's event loop. Re-entering tkinter from
    # this callback can crash _tkinter, even on the main thread.
    events = deque(maxlen=128)

    def handle(event):
        try:
            # AppKit uses points from the lower left, Tk from the upper left.
            # With no associated window, locationInWindow is already global.
            point = event.locationInWindow()
            window = event.window()
            if window is not None:
                point = window.convertPointToScreen_(point)
            x = math.floor(point.x)
            y = math.floor(NSScreen.screens()[0].frame().size.height - point.y)
            if event.type() == NSEventTypeMagnify:
                # AppKit reports a relative change. One wheel step scales by 1.1.
                delta = event.magnification()
                if delta <= -1:
                    return event
                steps = math.log1p(delta) / math.log(1.1)
            else:
                steps = event.scrollingDeltaY()
                if event.hasPreciseScrollingDeltas():
                    steps /= 10.0
            if steps:
                events.append((x, y, steps))
        except Exception:
            # Never let a Python exception escape through the AppKit callback.
            logging.exception("Unable to process macOS zoom gesture")
        return event

    monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
        NSEventMaskScrollWheel | NSEventMaskMagnify, handle)
    if monitor is None:
        return None
    canvas.bind("<Destroy>", lambda event: NSEvent.removeMonitor_(monitor), add="+")
    return events
