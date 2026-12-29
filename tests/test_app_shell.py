"""Runs the real sleepwatch.py against stand-ins for macOS, so its wiring is tested on any computer."""
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import no_hardware  # noqa: E402

MOUSE = '00-11-22-33-44-bb'


def setUpModule():
    no_hardware.block()


def tearDownModule():
    no_hardware.check()


class FakeRadio:
    """Stands in for WiFiManager or BluetoothManager."""

    def __init__(self, *args):
        self.on = True

    def get_power_state(self):
        return self.on

    def set_power(self, state):
        self.on = state
        return True

    def is_available(self):
        return True

    def get_paired_devices(self):
        return []

    get_connected_devices = get_paired_devices


class FakeNSObject:
    def __init_subclass__(cls, **kwargs):
        pass

    @classmethod
    def alloc(cls):
        return cls()

    def init(self):
        return self


def fake_macos():
    objc = mock.MagicMock()
    objc.python_method = lambda f: f
    helper = mock.MagicMock()
    helper.callAfter = lambda f, *a: f(*a)
    helper.callLater = lambda t, f, *a: None
    foundation, appkit = mock.MagicMock(), mock.MagicMock()
    foundation.NSObject = FakeNSObject
    appkit.NSEventMaskLeftMouseUp = appkit.NSEventMaskRightMouseUp = 4
    tools = types.ModuleType('PyObjCTools')
    tools.AppHelper = helper
    return {'objc': objc, 'AppKit': appkit, 'Foundation': foundation,
            'PyObjCTools': tools, 'WebKit': mock.MagicMock()}


class AppShellTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        patch = mock.patch.dict(sys.modules, fake_macos())
        patch.start()
        self.addCleanup(patch.stop)
        for name in ('sleepwatch', 'sleep_watcher'):
            sys.modules.pop(name, None)
        import config
        import controller
        import sleep_report
        import sleepwatch
        self.app_module = sleepwatch
        self.opened = []
        for target, name, value in (
            (config, 'CONFIG_FILE', home / 'config.json'),
            (controller, 'PENDING_FILE', home / 'pending.json'),
            (sleep_report, 'HISTORY_FILE', home / 'sleeps.json'),
            (sleepwatch, 'DATA_DIR', home / 'data'),
            (sleepwatch, 'WiFiManager', FakeRadio),
            (sleepwatch, 'BluetoothManager', FakeRadio),
            (sleepwatch, 'in_background', lambda work, *args: work(*args)),
            (sleepwatch, 'open_url', self.opened.append),
            (sleepwatch, 'check_for_updates', lambda: (True, '9.0.0')),
        ):
            change = mock.patch.object(target, name, value)
            change.start()
            self.addCleanup(change.stop)
        self.app = sleepwatch.AppDelegate.alloc().init()
        self.app.applicationDidFinishLaunching_(None)
        self.app.controller.wait = lambda seconds: None

    def send(self, body, main_frame=True, from_file=True):
        message = mock.MagicMock()
        message.body.return_value = body
        message.frameInfo().isMainFrame.return_value = main_frame
        self.app.web.URL().isFileURL.return_value = from_file
        self.app.userContentController_didReceiveScriptMessage_(None, message)

    def last_state(self):
        script = self.app.web.evaluateJavaScript_completionHandler_.call_args[0][0]
        self.assertTrue(script.startswith('SleepWatch.update('))
        return json.loads(script[len('SleepWatch.update('):-1])

    def test_panel_gets_state_and_can_change_settings(self):
        self.send({'action': 'ready', 'value': None})
        self.assertEqual(self.last_state()['update']['version'], '9.0.0')
        self.send({'action': 'set', 'value': {'key': 'wifi_enabled', 'on': False}})
        self.send({'action': 'choose', 'value': {'key': 'reconnect_mode', 'to': 'last'}})
        self.send({'action': 'favorite', 'value': MOUSE})
        self.assertFalse(self.app.config.get('wifi_enabled'))
        self.assertEqual(self.app.config.get('reconnect_mode'), 'last')
        self.assertEqual(self.app.config.get('favorite_devices'), [MOUSE])

    def test_appearance_choice_is_applied_and_remembered(self):
        look = self.app_module.NSAppearance.appearanceNamed_
        for choice, name in (('dark', 'NSAppearanceNameDarkAqua'), ('light', 'NSAppearanceNameAqua')):
            self.send({'action': 'choose', 'value': {'key': 'appearance', 'to': choice}})
            self.assertEqual(self.app.config.get('appearance'), choice)
            look.assert_called_with(name)
            self.app.popover.setAppearance_.assert_called_with(look.return_value)
        self.send({'action': 'choose', 'value': {'key': 'appearance', 'to': 'auto'}})
        self.app.popover.setAppearance_.assert_called_with(None)

    def test_unknown_or_malformed_messages_change_nothing(self):
        before = dict(self.app.config.config)
        for body in (None, 5, 'quit', [], {}, {'action': 'set'}, {'action': 'set', 'value': None},
                     {'action': 'set', 'value': {'key': 'hide_icon', 'on': True}},
                     {'action': 'set', 'value': {'key': '__class__', 'on': True}},
                     {'action': 'set', 'value': {'key': ['x'], 'on': True}},
                     {'action': 'choose', 'value': {'key': 'appearance', 'to': 'evil'}},
                     {'action': 'choose', 'value': {'key': 'hide_icon', 'to': 'auto'}},
                     {'action': 'choose', 'value': {'key': 'wifi_enabled', 'to': 'auto'}}, {'action': 'favorite', 'value': '--power 0'},
                     {'action': 'open', 'value': 'file:///etc/passwd'}):
            self.send(body)
        self.assertEqual(self.app.config.config, before)
        self.assertEqual(self.opened, [])

    def test_only_our_page_is_obeyed(self):
        order = {'action': 'choose', 'value': {'key': 'reconnect_mode', 'to': 'last'}}
        self.send(order, main_frame=False)
        self.send(order, from_file=False)
        self.assertEqual(self.app.config.get('reconnect_mode'), 'favorites')

    def test_update_button_only_opens_the_project_page(self):
        self.send({'action': 'update', 'value': 'https://evil.example'})
        self.assertEqual(self.opened, ['https://github.com/metacometdave/SleepWatch/releases'])

    def test_device_names_cannot_break_out_of_the_script(self):
        name = '</script>"); alert(1); ("\u2028\\'
        self.app.hardware['devices'] = [{'name': name, 'address': MOUSE, 'connected': True}]
        self.send({'action': 'ready', 'value': None})
        self.assertEqual(self.last_state()['devices'][0]['name'], name)

    def test_sleep_and_wake_notifications_reach_the_controller(self):
        self.app.watcher.systemWillSleep_(None)
        self.assertEqual(self.app.controller.cycle, 1)
        self.assertFalse(self.app.wifi.on or self.app.bluetooth.on)
        self.app.watcher.systemDidWake_(None)
        self.assertTrue(self.app.wifi.on and self.app.bluetooth.on)
        self.assertEqual(self.app.controller.pending, {})

    @unittest.skipIf(sys.platform == 'win32', 'needs flock')
    def test_second_copy_does_not_start(self):
        self.assertTrue(self.app_module.only_copy_running())
        code = ('import fcntl, os, sys; h = os.open(sys.argv[1], os.O_RDWR)\n'
                'try: fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)\nexcept OSError: sys.exit(3)')
        lock = os.fspath(self.app_module.DATA_DIR / 'lock')
        self.assertEqual(subprocess.run([sys.executable, '-c', code, lock], check=False).returncode, 3)


if __name__ == '__main__':
    unittest.main()
