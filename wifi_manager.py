"""WiFi power management.

SleepWatch only switches the radio. macOS rejoins known networks by itself once
WiFi is back on, and recent releases no longer report the network name to
command-line tools, so there is no reconnect step here.
"""
from system import run

NETWORKSETUP = '/usr/sbin/networksetup'


class WiFiManager:
    """Reads and sets WiFi power."""

    def __init__(self):
        self._interface = None

    @property
    def interface(self):
        """The WiFi device name. Usually en0, but not on every Mac."""
        if self._interface is None:
            self._interface = self._find_interface()
        return self._interface or 'en0'

    @staticmethod
    def _find_interface():
        lines = (run([NETWORKSETUP, '-listallhardwareports'], timeout=2) or '').splitlines()
        for port, device in zip(lines, lines[1:], strict=False):
            if port.strip() in ('Hardware Port: Wi-Fi', 'Hardware Port: AirPort'):
                return device.partition(':')[2].strip() or None
        return None

    def get_power_state(self, timeout=2):
        """True = on, False = off, None = unknown."""
        # "Wi-Fi Power (en0): On"
        output = run([NETWORKSETUP, '-getairportpower', self.interface], timeout)
        state = (output or '').rpartition(':')[2].strip().lower()
        return {'on': True, 'off': False}.get(state)

    def set_power(self, state, timeout=3):
        """Switch WiFi and confirm it took effect."""
        run([NETWORKSETUP, '-setairportpower', self.interface, 'on' if state else 'off'], timeout)
        # networksetup can exit 0 after printing an error, so check the result.
        return self.get_power_state() is state
