"""Tests for everything that doesn't need a Mac. Run: python3 -m unittest discover tests"""
import json
import os
import random
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bluetooth_manager
import login_item
import no_hardware
import sleep_report
import system
import update_checker
import update_csp
import wifi_manager
from config import Config, write_json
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


HEADPHONES, MOUSE = '00-11-22-33-44-aa', '00-11-22-33-44-bb'


def setUpModule():
    no_hardware.block()


def tearDownModule():
    no_hardware.check()


class Radio:
    def __init__(self, on=True, works=True):
        self.on, self.works, self.connected = on, works, []

    def get_power_state(self, timeout=None):
        return self.on

    def set_power(self, state, timeout=None):
        if self.works and self.on is not None:
            self.on = state
        return self.on is state

    def is_available(self):
        return self.on is not None

    def get_connected_devices(self, timeout=None):
        return [{'address': MOUSE}]

    def connect_device(self, address, timeout=None):
        self.connected.append(address)
        return True


class ControllerFixture(unittest.TestCase):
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


class ControllerTest(ControllerFixture):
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
            native = mock.Mock()
            native.is_available.return_value = False
            self.bt = bluetooth_manager.BluetoothManager(native=native)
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
        self.config.toggle_favorite(HEADPHONES)
        self.sleep()
        self.app.on_wake(self.app.cycle)
        self.config.set('reconnect_mode', 'last')
        self.sleep()
        self.app.on_wake(self.app.cycle)
        self.assertEqual(self.bt.connected, [HEADPHONES, MOUSE])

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


class CompareNightsTest(ControllerFixture):
    """Three weeks of nights must always give an answer when there is something to compare."""

    def nights(self, count=14, saving=6):
        self.config.set('compare_nights', True)
        for _ in range(count):
            before = self.wifi.on, self.bt.on
            self.battery['percent'] = 90
            self.app.on_sleep()
            drained = 8 - saving if self.app.pending['turned_off'] else 8
            self.now += 8 * 3600
            self.battery['percent'] -= drained
            self.app.on_wake(self.app.cycle)
            self.assertEqual((self.wifi.on, self.bt.on), before)
            self.now += 16 * 3600
        return self.history.compare()

    def assert_finished(self, result, radios):
        self.assertTrue(result['ready'], result)
        self.assertEqual(result['radios'], radios)
        self.assertEqual((result['off']['rate'], result['on']['rate']), (.25, 1.0))

    def test_both_radios(self):
        self.assert_finished(self.nights(), ['wifi', 'bluetooth'])

    def test_one_radio_always_kept_off(self):
        self.bt.on = False
        self.assert_finished(self.nights(), ['wifi'])

    def test_control_turned_off_for_one_radio(self):
        self.config.set('wifi_enabled', False)
        self.assert_finished(self.nights(), ['bluetooth'])
        self.assertTrue(self.wifi.on)

    def test_bluetooth_this_mac_does_not_have(self):
        self.bt.on = None
        self.assert_finished(self.nights(), ['wifi'])

    def test_nothing_to_compare_says_so(self):
        self.wifi.on = self.bt.on = False
        result = self.nights()
        self.assertEqual((result['ready'], result['skipped']), (False, 'radios'))

    def test_a_changed_setting_never_mixes_different_radios(self):
        self.nights(saving=0)
        self.config.set('bluetooth_enabled', False)
        self.assert_finished(self.nights(8), ['wifi'])

    def test_one_odd_night_does_not_restart_it(self):
        self.nights()
        self.bt.on = False
        self.nights(1)
        self.bt.on = True
        self.assert_finished(self.history.compare(), ['wifi', 'bluetooth'])

    def test_plugged_in_says_so(self):
        self.battery['plugged'] = True
        self.assertEqual(self.nights(2)['skipped'], 'power')

    def test_a_radio_that_cannot_be_switched_does_not_count(self):
        self.wifi.works = False
        self.app.on_sleep()
        self.assertIsNone(self.app.pending['compared'])

    def test_a_radio_that_cannot_be_read_does_not_count(self):
        with mock.patch.object(self.wifi, 'get_power_state', return_value=None):
            self.config.set('bluetooth_enabled', False)
            self.app.on_sleep()
        self.assertIsNone(self.app.pending['compared'])

    def test_history_from_the_previous_version_still_counts(self):
        old = {'start': 0, 'end': 8 * 3600, 'from': 80, 'to': 78, 'drain': 2, 'radios': 'off', 'wakes': None}
        write_json(self.history.path, [old] * 3 + [{**old, 'drain': 8, 'to': 72, 'radios': 'on'}] * 3)
        self.assert_finished(sleep_report.SleepHistory(self.history.path).compare(), ['wifi', 'bluetooth'])


class FailureTest(ControllerFixture):
    """One part breaking must never leave a radio in the wrong state."""

    def test_bluetooth_errors_never_stop_wifi(self):
        for method in ('get_power_state', 'get_connected_devices', 'set_power'):
            with self.subTest(method):
                self.setUp()
                with mock.patch.object(self.bt, method, side_effect=RuntimeError('IOBluetooth')):
                    self.sleep()
                    self.assertFalse(self.wifi.on)
                    self.app.on_wake(self.app.cycle)
                self.assertTrue(self.wifi.on)

    def test_failed_recovery_does_not_invent_a_long_sleep(self):
        self.sleep()
        self.app = self.make()
        self.wifi.works = False
        self.app.recover()
        self.wifi.works = True
        self.now += 5 * 86400
        self.sleep(hours=8)
        record = self.app.on_wake(self.app.cycle)
        self.assertEqual(record['end'] - record['start'], 8 * 3600)
        self.assertTrue(self.wifi.on)

    def test_full_disk_still_switches_radios(self):
        with mock.patch('config.os.open', side_effect=OSError('disk full')):
            self.sleep()
            self.assertFalse(self.wifi.on or self.bt.on)
            self.app.on_wake(self.app.cycle)
        self.assertTrue(self.wifi.on and self.bt.on)

    def test_random_sleeps_and_wakes_always_end_as_they_started(self):
        for seed in range(300):
            rng = random.Random(seed)
            self.setUp()
            self.wifi.on, self.bt.on = before = rng.random() < .7, rng.random() < .7
            stale = []
            for _ in range(rng.randint(1, 12)):
                step = rng.choice(('sleep', 'wake', 'stale wake', 'relaunch', 'glitch'))
                self.now += rng.randint(1, 40000)
                if step == 'sleep':
                    stale.append(self.app.cycle)
                    self.app.on_sleep()
                elif step == 'wake':
                    self.app.on_wake(self.app.cycle)
                elif step == 'stale wake' and stale:
                    self.app.on_wake(rng.choice(stale))
                elif step == 'relaunch':
                    self.app = self.make()
                    self.app.recover()
                    stale = []
                elif step == 'glitch':
                    self.wifi.works = not self.wifi.works
            self.wifi.works = True
            self.app.on_sleep()
            self.app.on_wake(self.app.cycle)
            self.assertEqual((self.wifi.on, self.bt.on), before, f'seed {seed}')

    def test_sleep_during_restore_wins(self):
        """The Mac goes back to sleep while a slow wake is still restoring radios."""
        self.app.wait = time.sleep
        self.app.on_sleep()
        self.wifi.works = False
        wake = threading.Thread(target=self.app.on_wake, args=(self.app.cycle,))
        wake.start()
        time.sleep(.1)
        self.wifi.works = True
        self.app.on_sleep()
        wake.join(5)
        self.assertFalse(self.wifi.on or self.bt.on)
        self.app.on_wake(self.app.cycle)
        self.assertTrue(self.wifi.on and self.bt.on)

    def test_slowest_possible_sleep_fits_in_the_time_macos_allows(self):
        spent = []

        def timed_out(args, timeout):
            spent.append(timeout)

        with mock.patch.object(wifi_manager, 'run', timed_out), \
             mock.patch.object(bluetooth_manager, 'run', timed_out), \
             mock.patch.object(sleep_report, 'run', timed_out), \
             mock.patch.object(bluetooth_manager, 'find_tool', return_value='/blueutil'):
            app = SleepController(
                self.config, wifi_manager.WiFiManager(), bluetooth_manager.BluetoothManager(),
                self.history, pending_file=os.path.join(self.dir, 'p.json'))
            # States can't all time out and still be switched, so switch as well as probe.
            with mock.patch.object(wifi_manager.WiFiManager, 'get_power_state',
                                   lambda s, timeout=2: spent.append(timeout) or True), \
                 mock.patch.object(bluetooth_manager.BluetoothManager, 'get_power_state',
                                   lambda s, timeout=2: spent.append(timeout) or True):
                app.on_sleep()
        self.assertLess(sum(spent), 25)


class DamagedFileTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'file.json'

    def start(self):
        """Load the same damaged file as settings, history and saved sleep, then use them all."""
        config = Config(self.path)
        history = sleep_report.SleepHistory(self.path)
        json.dumps([history.recent(), history.compare(), config.config])
        config.is_favorite(MOUSE)
        app = SleepController(
            config, Radio(), Radio(), history, pending_file=self.path, wait=lambda s: None,
            read_battery=lambda: None, read_wakes=lambda a, b: None)
        app.recover()
        app.on_sleep()
        app.on_wake(app.cycle)
        self.assertTrue(app.wifi.on and app.bluetooth.on)

    def test_damaged_files(self):
        for text in ('', 'null', '[]', '{}', '[1]', '[{}]', '{"recorded": false}', '[' * 100000,
                     '{"favorite_devices": "abc"}', '{"favorite_devices": [1, null]}',
                     '{"wifi_enabled": "no", "turned_off": 5}', '\udcff\x00', 'NaN', '[NaN]'):
            with self.subTest(text[:40]):
                self.path.write_text(text, encoding='utf-8', errors='surrogateescape')
                self.start()

    def test_random_damage(self):
        good = {
            'pending': {'time': 1.8e9, 'recorded': False, 'battery': {'percent': 80, 'plugged': False},
                        'wifi': True, 'bluetooth': True, 'devices': [MOUSE], 'keep_on': False,
                        'turned_off': ['wifi']},
            'history': [{'start': 0, 'end': 9999, 'from': 80, 'to': 78, 'drain': 2, 'radios': 'off',
                         'wakes': {'times': [50], 'reasons': [{'label': 'Other', 'count': 1}]}}],
        }
        junk = [None, True, -1, 1e400, float('nan'), '', '<img src=x onerror=alert(1)>', [], {}, [[]], {'a': 1}]
        rng = random.Random(1)

        def damage(value):
            if rng.random() < .15:
                return rng.choice(junk)
            if isinstance(value, dict):
                return {k: damage(v) for k, v in value.items() if rng.random() > .05}
            if isinstance(value, list):
                return [damage(v) for v in value]
            return value

        for _ in range(1500):
            data = damage(good[rng.choice(list(good))])
            self.path.write_text(json.dumps(data), encoding='utf-8')
            self.start()

    def test_markup_in_history_is_dropped(self):
        record = {'start': 0, 'end': 9999, 'from': '<img src=x>', 'to': 1, 'drain': 1,
                  'radios': 'off', 'wakes': None}
        self.path.write_text(json.dumps([record]))
        self.assertEqual(sleep_report.SleepHistory(self.path).sleeps, [])

    def test_invalid_comparison_is_dropped(self):
        record = {'start': 0, 'end': 9999, 'from': 3, 'to': 1, 'drain': 2, 'radios': 'off', 'wakes': None}
        for compared, kept in (({'side': 'off', 'radios': ['wifi']}, 1), (None, 1), ({}, 0), (5, 0),
                               ({'side': '<img>', 'radios': ['wifi']}, 0), ({'side': 'off', 'radios': ['<img>']}, 0)):
            self.path.write_text(json.dumps([{**record, 'compared': compared}]))
            self.assertEqual(len(sleep_report.SleepHistory(self.path).sleeps), kept, compared)

    def test_a_damaged_record_is_never_added(self):
        history = sleep_report.SleepHistory(self.path)
        self.assertFalse(history.add({'start': 0, 'end': 9999, 'from': 3, 'to': 1, 'drain': 2,
                                      'radios': '<img>', 'compared': None, 'wakes': None}))

    def test_unknown_choices_use_the_default(self):
        self.path.write_text('{"appearance": "neon", "reconnect_mode": "all"}')
        config = Config(self.path)
        self.assertEqual((config.get('appearance'), config.get('reconnect_mode')), ('auto', 'favorites'))


class SecurityTest(unittest.TestCase):
    def test_files_are_private_and_links_are_not_followed(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'victim'
            target.write_text('safe')
            os.symlink(target, Path(folder) / 'a.json.tmp')
            self.assertTrue(write_json(Path(folder) / 'a.json', {}))
            self.assertEqual(target.read_text(), 'safe')
            self.assertEqual(stat.S_IMODE(os.stat(Path(folder) / 'a.json').st_mode), 0o600)

    def test_only_bluetooth_addresses_reach_the_command_line(self):
        native = mock.Mock()
        bt = bluetooth_manager.BluetoothManager(native=native)
        with mock.patch.object(bluetooth_manager, 'run') as run:
            for bad in ('--power', '-h', '', None, MOUSE + '\n', MOUSE + ' --power 0', '$(id)'):
                self.assertFalse(bt.connect_device(bad))
            run.assert_not_called()
            bt.connect_device(MOUSE)
            run.assert_called_once()

    def test_update_check_trusts_nothing_it_reads(self):
        for reply, expected in {
            '{"tag_name": "v99.0.0"}': (True, '99.0.0'),
            '{"tag_name": "v0.9.0"}': (False, '0.9.0'),
            json.dumps({'tag_name': 'v' + update_checker.__version__}): (False, update_checker.__version__),
            '{"tag_name": "v99.0.0-beta"}': (False, None),
            '{"tag_name": "<img src=x>"}': (False, None),
            '{"tag_name": ["v9"]}': (False, None),
            '{"message": "rate limited"}': (False, None),
            '[]': (False, None), 'null': (False, None), '<html>': (False, None),
            '[' * 100000: (False, None), None: (False, None),
        }.items():
            with mock.patch.object(update_checker, 'run', return_value=reply) as run:
                self.assertEqual(update_checker.check_for_updates(), expected)
        command = run.call_args[0][0]
        self.assertEqual(command[1], '-q')
        self.assertIn('=https', command)
        self.assertNotIn('--insecure', command)

    def test_versions(self):
        parse = update_checker.parse_version
        self.assertEqual(parse('v1.1'), parse('1.1.0'))
        self.assertGreater(parse('1.10.0'), parse('1.9.9'))

    def test_page_allows_only_its_own_script(self):
        page = update_csp.PAGE.read_text(encoding='utf-8')
        self.assertEqual(page, update_csp.with_hash(page), 'Run: python3 update_csp.py')
        self.assertNotRegex(page, r'<[^>]+\son\w+=|https?://|eval\(|javascript:')

    def test_unread_battery_is_not_called_plugged_in(self):
        page = update_csp.PAGE.read_text(encoding='utf-8')
        self.assertIn("s.from === null || s.to === null ? 'Not measured'", page)

    def test_no_shell_is_ever_used(self):
        for file in Path(update_csp.PAGE).parent.parent.glob('*.py'):
            self.assertNotRegex(file.read_text(encoding='utf-8'), r'shell=True|os\.system|os\.popen')


class CommandTest(unittest.TestCase):
    def test_run(self):
        self.assertEqual(system.run([sys.executable, '-c', 'print(1)'], 10).strip(), '1')
        self.assertIsNone(system.run([sys.executable, '-c', 'exit(1)'], 10))
        self.assertIsNone(system.run(['/no/such/tool'], 1))
        self.assertIsNone(system.run([sys.executable, '-c', 'import time; time.sleep(9)'], .2))

    def test_read_wakes_gives_up_on_a_stuck_log(self):
        real = subprocess.Popen
        with mock.patch.object(sleep_report.subprocess, 'Popen',
                               lambda args, **kw: real([sys.executable, '-c', 'import time; time.sleep(9)'], **kw)):
            started = time.monotonic()
            self.assertIsNone(sleep_report.read_wakes(0, 1, timeout=.3))
            self.assertLess(time.monotonic() - started, 5)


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
            for _ in range(3):
                for radios, drain in (('off', 2), ('on', 8)):
                    self.assertIs(history.compare()['ready'], False)
                    history.add({'start': 0, 'end': 8 * 3600, 'from': 80, 'to': 80 - drain,
                                 'drain': drain, 'radios': radios, 'wakes': None})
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
            {'name': 'A', 'address': MOUSE, 'connected': True},
            {'name': 'B', 'address': HEADPHONES, 'connected': False}]
        with mock.patch.object(bluetooth_manager, 'find_tool', return_value=None):
            bt = bluetooth_manager.BluetoothManager(native=native)
            self.assertTrue(bt.is_available())
            self.assertEqual([d['address'] for d in bt.get_connected_devices()], [MOUSE])

    def test_login_agent_on_older_macos(self):
        with tempfile.TemporaryDirectory() as folder:
            agent = Path(folder) / 'LaunchAgents' / 'x.plist'
            with mock.patch.object(login_item, 'SMAppService', None), \
                 mock.patch.object(login_item, 'AGENT', agent), \
                 mock.patch.object(login_item, 'app_path', return_value='/Applications/SleepWatch.app'):
                self.assertEqual(login_item.status(), 'off')
                self.assertEqual(login_item.set_enabled(True), 'on')
                with mock.patch.object(login_item, 'app_path', return_value='/moved/SleepWatch.app'):
                    self.assertEqual(login_item.status(), 'off')
                self.assertEqual(login_item.set_enabled(False), 'off')
                with mock.patch('builtins.open', side_effect=PermissionError):
                    self.assertEqual(login_item.set_enabled(True), 'off')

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
