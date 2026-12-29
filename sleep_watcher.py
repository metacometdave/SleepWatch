"""Sleep and wake notifications from macOS."""
import objc
from AppKit import NSWorkspace, NSWorkspaceDidWakeNotification, NSWorkspaceWillSleepNotification
from Foundation import NSObject


class SleepWatcher(NSObject):
    """Calls on_sleep and on_wake on the main thread.

    macOS waits (up to 30 seconds) for sleep observers to return, so on_sleep
    must do its work before returning, not in a background thread. on_wake must
    return quickly.
    """

    @objc.python_method
    def start(self, on_sleep, on_wake):
        self._on_sleep = on_sleep
        self._on_wake = on_wake
        center = NSWorkspace.sharedWorkspace().notificationCenter()
        center.addObserver_selector_name_object_(
            self, 'systemWillSleep:', NSWorkspaceWillSleepNotification, None)
        center.addObserver_selector_name_object_(
            self, 'systemDidWake:', NSWorkspaceDidWakeNotification, None)

    @objc.python_method
    def stop(self):
        NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)

    def systemWillSleep_(self, notification):
        self._on_sleep()

    def systemDidWake_(self, notification):
        self._on_wake()
