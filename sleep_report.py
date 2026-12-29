"""Sleep Report: how much battery each sleep used, and what woke the Mac.

Battery level comes from `pmset -g batt` at sleep and wake. Wake reasons come
from `pmset -g log`. Neither needs admin rights.
"""
import re
import subprocess
import threading
from collections import Counter
from datetime import datetime

from config import DATA_DIR, read_json, write_json
from system import run

PMSET = '/usr/bin/pmset'
HISTORY_FILE = DATA_DIR / 'sleeps.json'

HOUR = 3600
MIN_STORED = 10 * 60      # ignore quick lid closes
MIN_REPORTED = HOUR       # battery % is too coarse for anything shorter
KEEP = 400
NIGHTS_NEEDED = 3         # per side, before showing a comparison

# First match wins, so specific reasons come before general ones.
WAKE_REASONS = (
    # Intel Macs name the source ("EC.LidOpen", "ARPT"); Apple Silicon adds words ("lid", "wifibt").
    ('Power adapter', r'acattach|acdetach|charger|adapter'),
    ('Lid or keyboard', r'\blid|clamshell|user ?activity|\bhid\b|pwrb|power ?button|trackpad|keyboard'),
    ('Wi-Fi or Bluetooth', r'wifi|wlan|arpt|airport|bluetooth|\bbt\b|bt[._-]|tcpkeepalive'),
    ('Wired network', r'\bgige|enet|ethernet|\ben\d'),
    ('USB device', r'usb|\b[xeuo]hc'),
    ('Scheduled by macOS', r'rtc|maintenance|sleepservice|alarm|timer'),
)

LOG_LINE = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4})\s+(.*)$')
# The event name, then its message. This skips "Wake Requests" lines and a
# DarkWake turning into a full wake, which is the same wake logged twice.
WAKE_EVENT = re.compile(r'^(?:DarkWake|Wake)\s+((?:DarkWake|Wake) from\b.*)$')
DUE_TO = re.compile(r'due to\s+(.*?)(?:\s+using\s+(?:batt|ac)|$)', re.I)


def read_battery(timeout=2):
    """{'percent': int, 'plugged': bool}, or None on a Mac without a battery."""
    output = run([PMSET, '-g', 'batt'], timeout) or ''
    percent = re.search(r'InternalBattery.*?(\d+)%', output)
    if not percent:
        return None
    return {'percent': int(percent.group(1)), 'plugged': "'AC Power'" in output}


def classify_wake(reason):
    for label, pattern in WAKE_REASONS:
        if re.search(pattern, reason, re.I):
            return label
    return 'Other'


def parse_wakes(lines, start, end):
    """Find wakes between two timestamps in pmset log lines.

    The wake that ends the sleep is the user coming back, so the last 30
    seconds don't count.
    """
    times, reasons = [], Counter()
    for line in lines:
        if 'Wake from' not in line:  # skips over 99% of a log that can be huge
            continue
        entry = LOG_LINE.match(line)
        if not entry:
            continue
        event = WAKE_EVENT.match(entry.group(2))
        if not event:
            continue
        try:
            when = datetime.strptime(entry.group(1), '%Y-%m-%d %H:%M:%S %z').timestamp()
        except ValueError:
            continue
        if not start < when < end - 30:
            continue
        due = DUE_TO.search(event.group(1))
        times.append(int(when))
        reasons[classify_wake(due.group(1) if due else '')] += 1
    return {
        'times': times,
        'reasons': [{'label': k, 'count': n} for k, n in reasons.most_common()],
    }


def read_wakes(start, end, timeout=90):
    """Read wakes from the system power log. Slow, so call it off the main thread.

    Returns None if the log couldn't be read in full.
    """
    try:
        process = subprocess.Popen(
            [PMSET, '-g', 'log'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding='utf-8', errors='replace')
    except OSError:
        return None
    timer = threading.Timer(timeout, process.kill)
    timer.start()
    try:
        with process.stdout:
            wakes = parse_wakes(process.stdout, start, end)
        return wakes if process.wait() == 0 else None
    finally:
        timer.cancel()


def make_sleep(pending, end, battery):
    """Build a finished record from what was saved when the Mac went to sleep."""
    before = pending.get('battery')
    # Any charging, seen at either end or implied by a higher level, hides the drain.
    measurable = bool(
        before and battery
        and not before['plugged'] and not battery['plugged']
        and battery['percent'] <= before['percent'])
    return {
        'start': int(pending['time']),
        'end': int(end),
        'from': before['percent'] if before else None,
        'to': battery['percent'] if battery else None,
        'drain': before['percent'] - battery['percent'] if measurable else None,
        'radios': pending.get('radios', 'mixed'),
        'compared': pending.get('compared'),
        'wakes': None,
    }


def is_number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def is_valid_comparison(compared):
    return compared is None or (
        compared['side'] in ('off', 'on')
        and compared['radios'] in (['wifi', 'bluetooth'], ['wifi'], ['bluetooth']))


def comparison_of(sleep):
    """How a sleep counts in Compare nights. Version 1.1 previews only noted both radios together."""
    if 'compared' in sleep:
        return sleep['compared']
    if sleep['radios'] in ('off', 'on'):
        return {'side': sleep['radios'], 'radios': ['wifi', 'bluetooth']}
    return None


def is_valid_sleep(sleep):
    """Check a saved record, so a damaged file can't break the panel or put markup in it."""
    try:
        start, end, wakes = sleep['start'], sleep['end'], sleep['wakes']
        return (
            is_number(start, 0, 1e11) and is_number(end, start, 1e11)
            and all(sleep[k] is None or is_number(sleep[k], 0, 100) for k in ('from', 'to', 'drain'))
            and sleep['radios'] in ('off', 'on', 'mixed')
            and is_valid_comparison(sleep.get('compared'))
            and (wakes is None or (
                all(is_number(t, start, end) for t in wakes['times'])
                and all(isinstance(r['label'], str) and is_number(r['count'], 1, 1e6)
                        for r in wakes['reasons'])
                and bool(wakes['times']) == bool(wakes['reasons']))))
    except (KeyError, TypeError):
        return False


class SleepHistory:
    """Finished sleeps, oldest first."""

    def __init__(self, path=None):
        self.path = path or HISTORY_FILE
        self.sleeps = [s for s in read_json(self.path, []) if is_valid_sleep(s)]
        self._lock = threading.Lock()

    def add(self, sleep):
        if sleep['end'] - sleep['start'] < MIN_STORED or not is_valid_sleep(sleep):
            return False
        with self._lock:
            self.sleeps = [*self.sleeps, sleep][-KEEP:]
            write_json(self.path, self.sleeps)
        return True

    def set_wakes(self, start, wakes):
        with self._lock:
            for sleep in self.sleeps:
                if sleep['start'] == start:
                    sleep['wakes'] = wakes
            write_json(self.path, self.sleeps)

    def recent(self, limit=7):
        return [s for s in self.sleeps if s['end'] - s['start'] >= MIN_REPORTED][-limit:]

    def compare(self):
        """Battery used per hour with radios off and on, weighted by time asleep.

        Sleeps only compare fairly with others where SleepWatch controlled the same
        radios, so this uses the combination most common lately.
        """
        long_enough = [s for s in self.sleeps if s['end'] - s['start'] >= MIN_REPORTED]
        usable = [(comparison_of(s), s) for s in long_enough
                  if comparison_of(s) and s['drain'] is not None]
        lately = Counter(tuple(c['radios']) for c, _ in reversed(usable[-2 * NIGHTS_NEEDED:]))
        radios = list(lately.most_common(1)[0][0]) if lately else ['wifi', 'bluetooth']
        result = {'needed': NIGHTS_NEEDED, 'radios': radios, 'skipped': None}
        for side in ('off', 'on'):
            sleeps = [s for c, s in usable if c == {'side': side, 'radios': radios}]
            hours = sum(s['end'] - s['start'] for s in sleeps) / HOUR
            drain = sum(s['drain'] for s in sleeps)
            result[side] = {'count': len(sleeps),
                            'rate': round(drain / hours, 2) if hours else None}
        result['ready'] = all(result[s]['count'] >= NIGHTS_NEEDED for s in ('off', 'on'))
        if long_enough:  # say why the latest sleep didn't count
            latest = long_enough[-1]
            if latest['drain'] is None:
                result['skipped'] = 'power'
            elif not comparison_of(latest):
                result['skipped'] = 'radios'
        return result
