"""What SleepWatch does when the Mac sleeps and wakes. No UI code, so it can be tested."""
import threading
import time
from datetime import datetime, timedelta

import sleep_report
from config import DATA_DIR, is_address, read_json, write_json

PENDING_FILE = DATA_DIR / 'pending.json'


def is_comparison_night(now):
    """True on alternate nights. Noon to noon counts as one night."""
    return (now - timedelta(hours=12)).toordinal() % 2 == 1


def attempt(work, *args, fallback=None):
    """Call work, turning an unexpected error into the fallback.

    One radio failing must never stop the other from being switched or restored.
    """
    try:
        return work(*args)
    except Exception as e:
        print(f'{getattr(work, "__qualname__", work)} failed: {e}')
        return fallback


def is_valid_pending(pending):
    """Check the saved sleep, which may be from an older version or a damaged file."""
    try:
        battery = pending['battery']
        return (
            sleep_report.is_number(pending['time'], 0, 1e11)
            and all(type(pending[k]) is bool for k in ('recorded', 'keep_on'))
            and all(pending[k] in (True, False, None) for k in ('wifi', 'bluetooth'))
            and all(name in ('wifi', 'bluetooth') for name in pending['turned_off'])
            and all(is_address(a) for a in pending['devices'])
            and (battery is None or (sleep_report.is_number(battery['percent'], 0, 100)
                                     and type(battery['plugged']) is bool)))
    except (KeyError, TypeError):
        return False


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
        pending = read_json(self.pending_file, {})
        self.pending = pending if is_valid_pending(pending) else {}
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
                    failed |= not attempt(radio.set_power, False)
            pending['radios'] = 'mixed' if failed else self._radio_label(pending)
            pending['compared'] = None if failed else self._comparison(pending)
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
                sleep = sleep_report.make_sleep(pending, self.clock(), attempt(self.read_battery))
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
            if not self.pending:
                return
            # If a radio won't come back yet, the next sleep retries it but starts its own report.
            self.pending['recorded'] = True
            self._save_pending(self.pending)
            if self._restore(self.pending, self._cycle):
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
        bluetooth_on = attempt(self.bluetooth.get_power_state)
        return {
            'time': now,
            'recorded': False,
            'battery': attempt(self.read_battery),
            'wifi': attempt(self.wifi.get_power_state),
            'bluetooth': bluetooth_on,
            'devices': [d['address'] for d in
                        attempt(self.bluetooth.get_connected_devices, fallback=[])
                        if is_address(d['address'])] if bluetooth_on else [],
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

    def _comparison(self, pending):
        """Which side of Compare nights this sleep belongs to, or None if it can't count.

        Only radios SleepWatch controls matter: the switch is on in Settings and the
        user hadn't already turned the radio off. One left alone is the same on every
        night, so it doesn't affect the comparison.
        """
        radios = [n for n in ('wifi', 'bluetooth')
                  if self.config.get(f'{n}_enabled')
                  and (n in pending['turned_off'] or pending[n] is not False)]
        if pending['bluetooth'] is None and not attempt(self.bluetooth.is_available, fallback=True):
            radios = [n for n in radios if n != 'bluetooth']  # this Mac has none we can reach
        turned_off = [n in pending['turned_off'] for n in radios]
        unknown = any(pending[n] is None for n in radios)
        if not radios or unknown or len(set(turned_off)) > 1:
            return None
        return {'side': 'off' if turned_off[0] else 'on', 'radios': radios}

    def _restore(self, pending, cycle):
        """Turn back on only what we turned off. Radios can be slow to answer after wake."""
        waiting = [(n, r) for n, r in self._radios() if n in pending['turned_off']]
        for tries in range(6):
            if tries:
                self.wait(1)
            still_off = []
            for name, radio in waiting:
                if cycle != self._cycle:
                    return False  # going back to sleep
                if not attempt(radio.set_power, True):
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
            attempt(self.bluetooth.connect_device, address)

    def _save_pending(self, pending):
        self.pending = pending
        write_json(self.pending_file, pending)
