"""
Setup script for building SleepWatch as a standalone macOS application.
"""
import os
import sys

from setuptools import setup

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from version import __version__  # noqa: E402

OPTIONS = {
    'argv_emulation': False,
    'iconfile': 'icon.png',
    'plist': {
        'CFBundleName': 'SleepWatch',
        'CFBundleDisplayName': 'SleepWatch',
        'CFBundleIdentifier': 'com.sleepwatch.app',
        'CFBundleVersion': __version__,
        'CFBundleShortVersionString': __version__,
        'LSMinimumSystemVersion': '10.13',
        'LSUIElement': True,  # menu bar only, no Dock icon
        'NSHumanReadableCopyright': 'MIT License',
        'NSHighResolutionCapable': True,
        # macOS stops an app that uses Bluetooth without declaring why.
        'NSBluetoothAlwaysUsageDescription':
            'SleepWatch turns Bluetooth off while your Mac sleeps and reconnects your devices.',
        'NSBluetoothPeripheralUsageDescription':  # the same, for macOS 10.15
            'SleepWatch turns Bluetooth off while your Mac sleeps and reconnects your devices.',
    },
    'includes': ['AppKit', 'Foundation', 'WebKit', 'ServiceManagement', 'PyObjCTools.AppHelper'],
}

setup(
    name='SleepWatch',
    version=__version__,
    app=['sleepwatch.py'],
    data_files=[('', ['icon.png', 'icon@2x.png']), ('ui', ['ui/index.html'])],
    options={'py2app': OPTIONS},
)
