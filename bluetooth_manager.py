"""Bluetooth power and device management, through blueutil."""
import json
import os
import shutil

from system import run

# Apps opened from Finder don't inherit the shell's PATH, so look in Homebrew's
# own folders as well.
HOMEBREW_DIRS = ('/opt/homebrew/bin', '/usr/local/bin')


def find_tool(name):
    """Full path to a command-line tool, or None if it isn't installed."""
    candidates = [shutil.which(name)] + [os.path.join(d, name) for d in HOMEBREW_DIRS]
    for path in candidates:
        if path and os.access(path, os.X_OK):
            return path
    return None


class BluetoothManager:
    """Reads and sets Bluetooth state. Every method is safe without blueutil."""

    @staticmethod
    def brew_path():
        return find_tool('brew')

    @staticmethod
    def is_installed():
        return find_tool('blueutil') is not None

    @staticmethod
    def _blueutil(*args, timeout):
        path = find_tool('blueutil')
        return run([path, *args], timeout) if path else None

    def get_power_state(self, timeout=2):
        """True = on, False = off, None = unknown."""
        output = self._blueutil('--power', timeout=timeout)
        return {'1': True, '0': False}.get((output or '').strip())

    def set_power(self, state, timeout=3):
        """Switch Bluetooth and confirm it took effect."""
        self._blueutil('--power', '1' if state else '0', timeout=timeout)
        return self.get_power_state() is state

    def _devices(self, flag, timeout):
        output = self._blueutil(flag, '--format', 'json', timeout=timeout)
        try:
            devices = json.loads(output or '[]')
        except json.JSONDecodeError:
            return []
        return [d for d in devices if isinstance(d, dict) and d.get('address')]

    def get_paired_devices(self, timeout=5):
        return self._devices('--paired', timeout)

    def get_connected_devices(self, timeout=3):
        return self._devices('--connected', timeout)

    def connect_device(self, address, timeout=10):
        return self._blueutil('--connect', address, timeout=timeout) is not None
