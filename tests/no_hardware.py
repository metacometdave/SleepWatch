"""Keeps tests away from the real WiFi and Bluetooth, even when they run on a Mac.

Each test module calls block() and check(). A test that forgets its fakes then
fails, instead of switching off the radios of whoever ran it.
"""
from unittest import mock

import bluetooth_manager
import native_bluetooth
import wifi_manager

_attempts = []
_patches = []


def _blocked(args, timeout=None):
    _attempts.append(args)


def block():
    for target, name, value in (
        (wifi_manager, 'run', _blocked),
        (bluetooth_manager, 'run', _blocked),
        (native_bluetooth, '_load', mock.Mock(side_effect=OSError('blocked in tests'))),
    ):
        patch = mock.patch.object(target, name, value)
        patch.start()
        _patches.append(patch)


def check():
    while _patches:
        _patches.pop().stop()
    attempts, _attempts[:] = list(_attempts), []
    if attempts:
        raise AssertionError(f'Tests tried to use real hardware: {attempts}')
