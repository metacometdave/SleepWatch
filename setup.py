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
        'LSMinimumSystemVersion': '11.0',
        'LSUIElement': True,  # menu bar only, no Dock icon
        'NSHumanReadableCopyright': 'MIT License',
        'NSHighResolutionCapable': True,
        # macOS stops blueutil if the app that runs it doesn't declare this.
        'NSBluetoothAlwaysUsageDescription':
            'SleepWatch turns Bluetooth off while your Mac sleeps and reconnects your devices.',
    },
    'includes': ['AppKit', 'Foundation', 'WebKit', 'ServiceManagement', 'PyObjCTools.AppHelper'],
}

setup(
    name='SleepWatch',
    version=__version__,
    app=['sleepwatch.py'],
    data_files=[('', ['icon.png']), ('ui', ['ui/index.html'])],
    options={'py2app': OPTIONS},
)
