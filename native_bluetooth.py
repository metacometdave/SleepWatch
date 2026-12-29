"""Bluetooth through macOS itself, so nothing extra has to be installed.

Power uses the same IOBluetooth calls as blueutil. Device calls must run on a
process's main thread. Connecting can block for many seconds, so SleepWatch
runs `connect` in a separate process (see BluetoothManager).
"""
import ctypes
import time

FRAMEWORK = '/System/Library/Frameworks/IOBluetooth.framework'

_library = None


def _load():
    global _library
    if _library is None:
        library = ctypes.CDLL(f'{FRAMEWORK}/IOBluetooth')
        library.IOBluetoothPreferencesAvailable.restype = ctypes.c_int
        library.IOBluetoothPreferenceGetControllerPowerState.restype = ctypes.c_int
        library.IOBluetoothPreferenceSetControllerPowerState.argtypes = [ctypes.c_int]
        library.IOBluetoothPreferenceSetControllerPowerState.restype = None
        _library = library
    return _library


def is_available():
    """False if this Mac has no Bluetooth, or macOS no longer offers these calls."""
    try:
        return bool(_load().IOBluetoothPreferencesAvailable())
    except (OSError, AttributeError):
        return False


def get_power():
    return bool(_load().IOBluetoothPreferenceGetControllerPowerState())


def set_power(state, timeout=3):
    """Switch Bluetooth, then wait for macOS to report the change."""
    _load().IOBluetoothPreferenceSetControllerPowerState(1 if state else 0)
    deadline = time.monotonic() + timeout
    while get_power() is not state:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def _device_class():
    import objc
    objc.loadBundle('IOBluetooth', {}, bundle_path=FRAMEWORK)
    return objc.lookUpClass('IOBluetoothDevice')


def paired_devices():
    return [{
        'name': device.name(),
        'address': str(device.addressString()),
        'connected': bool(device.isConnected()),
    } for device in _device_class().pairedDevices() or []]


def connect(address):
    device = _device_class().deviceWithAddressString_(address)
    return bool(device) and device.openConnection() == 0
