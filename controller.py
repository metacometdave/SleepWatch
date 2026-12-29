"""What SleepWatch does when the Mac sleeps and wakes. No UI code, so it can be tested."""
import threading
import time
from datetime import datetime, timedelta

import sleep_report
from config import DATA_DIR, read_json, write_json

PENDING_FILE = DATA_DIR / 'pending.json'


def is_comparison_night(now):
    """True on alternate nights. Noon to noon counts as one night."""
    return (now - timedelta(hours=12)).toordinal() % 2 == 1


class SleepController:
    """Turns radios off for sleep, then puts back exactly what it changed."""

    def __init__(self, config, wifi, bluetooth, history,
                 pending_file=None, clock=time.time, wait=time.sleep,
                 read_battery=sleep_report.read_battery,
                 read_wakes=sleep_report.read_wakes):
        self.config = config
        self.wifi = wifi
        self.bluetooth = bluetooth
        self.history = history
        self.pending_file = pending_file or PENDING_FILE
        self.clock = clock
        self.wait = wait
        self.read_battery = read_battery
        self.read_wakes = read_wakes
        # Survives a crash or a flat battery, so radios are never left off.
        self.pending = read_json(self.pending_file, {})
        self._lock = threading.Lock()
        self._cycle = 0  # goes up on every sleep, to cancel leftover wake work

    @property
    def cycle(self):
        """Read this when the Mac wakes, and pass it to on_wake()."""
        return self._cycle

    def on_sleep(self):
        """Runs while macOS waits for us, so every call inside has a short timeout.

        macOS allows 30 seconds. The worst case here is under that.
        """
        self._cycle += 1
        with self._lock:
            pending = self.pending
            if not pending or pending['recorded']:
                unrestored = pending.get('turned_off', [])
                pending = self._snapshot()
                # A radio we couldn't turn back on last time is still ours to restore.
                pending['turned_off'] = list(unrestored)
            failed = False
            if not pending['keep_on']:
                for name, radio in self._radios():
                    if not (self.config.get(f'{name}_enabled') and pending[name]):
                        continue
                    if name not in pending['turned_off']:
                        # Saved first: if we stop halfway, the radio still comes back.
                        pending['turned_off'].append(name)
                        self._save_pending(pending)
                    failed |= not radio.set_power(False)
            pending['radios'] = 'mixed' if failed else self._radio_label(pending)
            self._save_pending(pending)

    def on_wake(self, cycle):
        """Record the sleep, restore radios, reconnect devices. Call off the main thread.

        Returns the new history record, or None if the sleep was too short.
        """
        with self._lock:
            pending = self.pending
            if not pending or cycle != self._cycle:
                return None
            sleep = None
            if not pending['recorded']:
                sleep = sleep_report.make_sleep(pending, self.clock(), self.read_battery())
                if not self.history.add(sleep):
                    sleep = None
                pending['recorded'] = True
                self._save_pending(pending)
            restored = self._restore(pending, cycle)
            if restored:
                self._save_pending({})

        if restored and 'bluetooth' in pending['turned_off']:
            self._reconnect(pending, cycle)
        return sleep

    def recover(self):
        """At launch: undo a sleep that never got its wake. It isn't reported."""
        with self._lock:
            if self.pending and self._restore(self.pending, self._cycle):
                self._save_pending({})

    def add_wake_reasons(self, sleep):
        """Fill in what woke the Mac. Slow."""
        wakes = self.read_wakes(sleep['start'], sleep['end'])
        if wakes is not None:
            self.history.set_wakes(sleep['start'], wakes)

    def _radios(self):
        return (('wifi', self.wifi), ('bluetooth', self.bluetooth))

    def _snapshot(self):
        now = self.clock()
        bluetooth_on = self.bluetooth.get_power_state()
        return {
            'time': now,
            'recorded': False,
            'battery': self.read_battery(),
            'wifi': self.wifi.get_power_state(),
            'bluetooth': bluetooth_on,
            'devices': [d['address'] for d in self.bluetooth.get_connected_devices()]
                       if bluetooth_on else [],
            'keep_on': bool(self.config.get('compare_nights')
                            and is_comparison_night(datetime.fromtimestamp(now))),
            'turned_off': [],
        }

    @staticmethod
    def _radio_label(pending):
        """'off', 'on' or 'mixed', for comparing sleeps. Unknown counts as mixed."""
        states = {False if n in pending['turned_off'] else pending[n]
                  for n in ('wifi', 'bluetooth')}
        return {(False,): 'off', (True,): 'on'}.get(tuple(states), 'mixed')

    def _restore(self, pending, cycle):
        """Turn back on only what we turned off. Radios can be slow to answer after wake."""
        waiting = [(n, r) for n, r in self._radios() if n in pending['turned_off']]
        for attempt in range(6):
            if attempt:
                self.wait(1)
            still_off = []
            for name, radio in waiting:
                if cycle != self._cycle:
                    return False  # going back to sleep
                if not radio.set_power(True):
                    still_off.append((name, radio))
            waiting = still_off
            if not waiting:
                return True
        return False

    def _reconnect(self, pending, cycle):
        if not self.config.get('auto_reconnect_bluetooth'):
            return
        if self.config.get('reconnect_mode') == 'last':
            addresses = pending['devices']
        else:
            addresses = self.config.get('favorite_devices', [])
        if addresses:
            self.wait(2)  # let Bluetooth settle
        for address in addresses:
            if cycle != self._cycle:
                return
            self.bluetooth.connect_device(address)

    def _save_pending(self, pending):
        self.pending = pending
        write_json(self.pending_file, pending)
