"""Tests for everything that doesn't need a Mac. Run: python3 -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bluetooth_manager
import login_item
import sleep_report
import wifi_manager
from config import Config
from controller import SleepController, is_comparison_night

LOG = """\
2026-12-27 22:52:00 -0500 Sleep               \tEntering Sleep state due to 'Clamshell Sleep':TCPKeepAlive=active Using Batt (Charge:83%) 1200 secs
2026-12-27 23:10:00 -0500 Assertions          \tPID 370(apsd) Created ApplePushServiceTask "com.apple.apsd" 00:00:00
2026-12-28 00:15:00 -0500 DarkWake            \tDarkWake from Deep Idle [CDNPB] : due to smc.70070000 SMC.OutboxNotEmpty wifibt/ Using BATT (Charge:82%) 45 secs
2026-12-28 02:15:00 -0500 DarkWake            \tDarkWake from Deep Idle [CDNPB] : due to rtc/Maintenance Using BATT (Charge:82%) 45 secs
2026-12-28 04:15:00 -0500 DarkWake            \tDarkWake from Deep Idle [CDNPB] : due to rtc/SleepService Using BATT (Charge:81%) 45 secs
2026-12-28 04:15:01 -0500 Wake Requests       \t[*process=powerd request=TCPKATurnOff deltaSecs=1]
2026-12-28 06:47:55 -0500 Wake                \tWake from Deep Idle [CDNVA] : due to smc.70070000 lid SMC.OutboxNotEmpty/HID Activity Using BATT (Charge:81%)
garbage line
""".splitlines()


def ts(text):
    return datetime.strptime(text, '%Y-%m-%d %H:%M:%S %z').timestamp()


class Radio:
    def __init__(self, on=True, works=True):
        self.on, self.works, self.connected = on, works, []

    def get_power_state(self, timeout=None):
        return self.on

    def set_power(self, state, timeout=None):
        if self.works and self.on is not None:
            self.on = state
        return self.on is state

    def get_connected_devices(self, timeout=None):
        return [{'address': 'aa'}]

    def connect_device(self, address, timeout=None):
        self.connected.append(address)
        return True


class ControllerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = folder.name
        self.config = Config(os.path.join(self.dir, 'config.json'))
        self.history = sleep_report.SleepHistory(os.path.join(self.dir, 'sleeps.json'))
        self.wifi, self.bt = Radio(), Radio()
        self.now = 1_800_000_000
        self.battery = {'percent': 83, 'plugged': False}
        self.app = self.make()

    def make(self):
        return SleepController(
            self.config, self.wifi, self.bt, self.history,
            pending_file=os.path.join(self.dir, 'pending.json'),
            clock=lambda: self.now, wait=lambda s: None,
            read_battery=lambda: dict(self.battery), read_wakes=lambda a, b: None)

    def sleep(self, hours=8, used=2):
        self.app.on_sleep()
        self.now += hours * 3600
        self.battery['percent'] -= used

    def test_full_night(self):
        self.sleep()
        self.assertFalse(self.wifi.on or self.bt.on)
        record = self.app.on_wake(self.app.cycle)
        self.assertTrue(self.wifi.on and self.bt.on)
        self.assertEqual((record['drain'], record['radios']), (2, 'off'))
        self.assertEqual(self.app.pending, {})

    def test_radio_the_user_turned_off_stays_off(self):
        self.wifi.on = False
        self.sleep()
        self.app.on_wake(self.app.cycle)
        self.assertFalse(self.wifi.on)
        self.assertTrue(self.bt.on)

    def test_wifi_works_without_blueutil(self):
        with mock.patch.object(bluetooth_manager, 'find_tool', return_value=None):
            self.bt = bluetooth_manager.BluetoothManager()
            self.app = self.make()
            self.sleep()
            self.assertFalse(self.wifi.on)
            self.app.on_wake(self.app.cycle)
        self.assertTrue(self.wifi.on)

    def test_radios_come_back_after_a_crash(self):
        self.sleep()
        self.app = self.make()  # relaunched with no wake event
        self.app.recover()
        self.assertTrue(self.wifi.on and self.bt.on)
        self.assertEqual(self.history.sleeps, [])

    def test_late_wake_does_not_touch_radios_after_new_sleep(self):
        self.sleep()
        old = self.app.cycle
        self.app.on_sleep()
        self.assertIsNone(self.app.on_wake(old))
        self.assertFalse(self.wifi.on)
        self.app.on_wake(self.app.cycle)
        self.assertTrue(self.wifi.on and self.bt.on)

    def test_stuck_radio_is_retried_after_the_next_sleep(self):
        self.sleep()
        self.wifi.works = False
        self.app.on_wake(self.app.cycle)
        self.assertFalse(self.wifi.on)
        self.wifi.works = True
        self.sleep(hours=2, used=1)
        record = self.app.on_wake(self.app.cycle)
        self.assertTrue(self.wifi.on)
        self.assertEqual(record['end'] - record['start'], 7200)

    def test_failed_switch_is_not_reported_as_radios_off(self):
        self.wifi.works = False
        self.sleep()
        self.assertEqual(self.app.on_wake(self.app.cycle)['radios'], 'mixed')

    def test_reconnect_modes(self):
        self.config.toggle_favorite('fav')
        self.sleep()
        self.app.on_wake(self.app.cycle)
        self.config.set('reconnect_mode', 'last')
        self.sleep()
        self.app.on_wake(self.app.cycle)
        self.assertEqual(self.bt.connected, ['fav', 'aa'])

    def test_comparison_night_leaves_radios_on(self):
        self.config.set('compare_nights', True)
        labels = []
        for _ in range(2):
            self.app.on_sleep()
            self.now += 8 * 3600
            labels.append(self.app.on_wake(self.app.cycle)['radios'])
            self.now += 16 * 3600
        self.assertEqual(sorted(labels), ['off', 'on'])

    def test_one_night_never_splits(self):
        self.assertEqual(is_comparison_night(datetime(2026, 12, 27, 23)),
                         is_comparison_night(datetime(2026, 12, 28, 6)))


class ReportTest(unittest.TestCase):
    def test_parse_wakes(self):
        start = ts('2026-12-27 22:52:00 -0500')
        end = ts('2026-12-28 06:48:00 -0500')
        wakes = sleep_report.parse_wakes(LOG, start, end)
        self.assertEqual(wakes['reasons'], [
            {'label': 'Scheduled by macOS', 'count': 2},
            {'label': 'Wi-Fi or Bluetooth', 'count': 1}])
        self.assertEqual(len(wakes['times']), 3)

    def test_wake_reasons_on_intel_and_apple_silicon(self):
        for reason, label in {
            'EC.LidOpen/Lid Open': 'Lid or keyboard',
            'EC.PowerButton/': 'Lid or keyboard',
            'smc.70070000 lid SMC.OutboxNotEmpty/HID Activity': 'Lid or keyboard',
            'EC.ACAttach/Maintenance': 'Power adapter',
            'ARPT/Network': 'Wi-Fi or Bluetooth',
            'GIGE/Network': 'Wired network',
            'XHC1/HID': 'Lid or keyboard',
            'EHC2': 'USB device',
            'RTC/Maintenance': 'Scheduled by macOS',
            '': 'Other',
        }.items():
            self.assertEqual(sleep_report.classify_wake(reason), label, reason)

    def test_charging_hides_drain(self):
        pending = {'time': 0, 'battery': {'percent': 50, 'plugged': False}, 'radios': 'off'}
        for after in ({'percent': 60, 'plugged': False}, {'percent': 50, 'plugged': True}, None):
            self.assertIsNone(sleep_report.make_sleep(pending, 9999, after)['drain'])

    def test_compare_needs_enough_nights(self):
        with tempfile.TemporaryDirectory() as folder:
            history = sleep_report.SleepHistory(os.path.join(folder, 'h.json'))
            for i in range(3):
                for radios, drain in (('off', 2), ('on', 8)):
                    self.assertIs(history.compare()['ready'], False)
                    history.add({'start': 0, 'end': 8 * 3600, 'drain': drain, 'radios': radios})
            result = history.compare()
        self.assertTrue(result['ready'])
        self.assertEqual((result['off']['rate'], result['on']['rate']), (0.25, 1.0))

    def test_read_battery(self):
        out = ("Now drawing from 'Battery Power'\n"
               " -InternalBattery-0 (id=1)\t83%; discharging; 5:20 remaining present: true\n")
        with mock.patch.object(sleep_report, 'run', return_value=out):
            self.assertEqual(sleep_report.read_battery(), {'percent': 83, 'plugged': False})
        with mock.patch.object(sleep_report, 'run', return_value="Now drawing from 'AC Power'\n"):
            self.assertIsNone(sleep_report.read_battery())


class ToolsTest(unittest.TestCase):
    def test_panel_avoids_syntax_older_macs_cannot_read(self):
        page = (Path(__file__).parent.parent / 'ui' / 'index.html').read_text(encoding='utf-8')
        script = page[page.index('<script>'):]
        for newer in ('?.', '??', '.inert', '.at(', 'replaceAll', 'structuredClone'):
            self.assertNotIn(newer, script)
        self.assertNotRegex(page, r'[;{ ]gap:|offset-path|inset:')

    def test_installed_app_needs_no_extra_tool(self):
        native = mock.Mock()
        native.is_available.return_value = True
        native.paired_devices.return_value = [
            {'name': 'A', 'address': 'a', 'connected': True},
            {'name': 'B', 'address': 'b', 'connected': False}]
        with mock.patch.object(bluetooth_manager, 'find_tool', return_value=None):
            bt = bluetooth_manager.BluetoothManager(native=native)
            self.assertTrue(bt.is_available())
            self.assertEqual([d['address'] for d in bt.get_connected_devices()], ['a'])

    def test_login_agent_on_older_macos(self):
        with tempfile.TemporaryDirectory() as folder:
            agent = Path(folder) / 'LaunchAgents' / 'x.plist'
            with mock.patch.object(login_item, 'SMAppService', None), \
                 mock.patch.object(login_item, 'AGENT', agent), \
                 mock.patch.object(login_item, 'app_path', return_value='/Applications/SleepWatch.app'):
                self.assertEqual(login_item.status(), 'off')
                self.assertEqual(login_item.set_enabled(True), 'on')
                self.assertEqual(login_item.set_enabled(False), 'off')

    def test_finds_homebrew_tools_outside_path(self):
        with tempfile.TemporaryDirectory() as folder:
            tool = os.path.join(folder, 'blueutil')
            with open(tool, 'w'):
                os.chmod(tool, 0o755)
            with mock.patch.object(bluetooth_manager, 'TOOL_DIRS', (folder,)), \
                 mock.patch.object(bluetooth_manager.shutil, 'which', return_value=None):
                self.assertEqual(bluetooth_manager.find_tool('blueutil'), tool)

    def test_wifi_interface(self):
        out = ('\nHardware Port: Ethernet\nDevice: en0\nEthernet Address: x\n'
               '\nHardware Port: Wi-Fi\nDevice: en1\nEthernet Address: y\n')
        with mock.patch.object(wifi_manager, 'run', return_value=out):
            self.assertEqual(wifi_manager.WiFiManager().interface, 'en1')

    def test_damaged_or_old_config(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'c.json')
            with open(path, 'w') as f:
                f.write('{"wifi_enabled": fal')
            self.assertTrue(Config(path).get('wifi_enabled'))


if __name__ == '__main__':
    unittest.main()
