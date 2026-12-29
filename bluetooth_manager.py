"""Bluetooth power and device management.

The installed app talks to macOS directly. When running from source, blueutil
is preferred if present: macOS stops a program that uses Bluetooth without
declaring why, and a bare Python interpreter doesn't declare it.
"""
import json
import os
import shutil
import sys

import native_bluetooth
from config import is_address
from system import run

# Apps opened from Finder don't inherit the shell's PATH, so look where
# Homebrew (Apple Silicon, Intel) and MacPorts install tools.
TOOL_DIRS = ('/opt/homebrew/bin', '/usr/local/bin', '/opt/local/bin')


def find_tool(name):
    """Full path to a command-line tool, or None if it isn't installed."""
    # Known folders first, so an unusual PATH can't swap in a different tool.
    candidates = [os.path.join(d, name) for d in TOOL_DIRS] + [shutil.which(name)]
    for path in candidates:
        if path and os.access(path, os.X_OK):
            return path
    return None


def connect_command(address):
    """The command that runs this app again just to connect one device."""
    resources = os.environ.get('RESOURCEPATH')
    if resources and getattr(sys, 'frozen', False):
        return [os.path.join(os.path.dirname(resources), 'MacOS', 'SleepWatch'), '--connect', address]
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sleepwatch.py')
    return [sys.executable, script, '--connect', address]


class BluetoothManager:
    """Reads and sets Bluetooth state. Every method is safe if neither route works."""

    def __init__(self, on_main=lambda work: work(), native=native_bluetooth):
        self._on_main = on_main
        self.native = None
        bundled = bool(getattr(sys, 'frozen', False))
        if (bundled or not find_tool('blueutil')) and native.is_available():
            self.native = native

    def is_available(self):
        return bool(self.native or find_tool('blueutil'))

    @staticmethod
    def _blueutil(*args, timeout):
        path = find_tool('blueutil')
        return run([path, *args], timeout) if path else None

    def get_power_state(self, timeout=2):
        """True = on, False = off, None = unknown."""
        if self.native:
            return self.native.get_power()
        output = self._blueutil('--power', timeout=timeout)
        return {'1': True, '0': False}.get((output or '').strip())

    def set_power(self, state, timeout=3):
        """Switch Bluetooth and confirm it took effect."""
        if self.native:
            return self.native.set_power(state, timeout)
        self._blueutil('--power', '1' if state else '0', timeout=timeout)
        return self.get_power_state() is state

    def get_paired_devices(self, timeout=5):
        if self.native:
            return self._on_main(self.native.paired_devices) or []
        output = self._blueutil('--paired', '--format', 'json', timeout=timeout)
        try:
            devices = json.loads(output or '[]')
        except (ValueError, RecursionError):
            return []
        if not isinstance(devices, list):
            return []
        return [d for d in devices if isinstance(d, dict) and is_address(d.get('address'))]

    def get_connected_devices(self, timeout=3):
        return [d for d in self.get_paired_devices(timeout) if d.get('connected')]

    def connect_device(self, address, timeout=15):
        if not is_address(address):  # it becomes a command-line argument
            return False
        if self.native:
            return run(connect_command(address), timeout) is not None
        return self._blueutil('--connect', address, timeout=timeout) is not None
