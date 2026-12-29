"""Configuration management for SleepWatch."""
import copy
import json
import os
import re
from pathlib import Path

CONFIG_FILE = Path.home() / '.sleepwatch.json'
DATA_DIR = Path.home() / 'Library' / 'Application Support' / 'SleepWatch'

DEFAULT_CONFIG = {
    'wifi_enabled': True,
    'bluetooth_enabled': True,
    'auto_reconnect_bluetooth': True,
    'favorite_devices': [],
    'reconnect_mode': 'favorites',  # 'favorites' or 'last'
    'compare_nights': False,        # leave radios on every other night
    'appearance': 'auto',           # 'auto' follows the Mac, or 'light' or 'dark'
    'hide_icon': False,
    'check_updates_on_startup': True,
}


CHOICES = {
    'reconnect_mode': ('favorites', 'last'),
    'appearance': ('auto', 'light', 'dark'),
}

ADDRESS = re.compile(r'[0-9A-Fa-f]{2}([-:][0-9A-Fa-f]{2}){5}')


def is_address(value):
    """True for a Bluetooth address such as 00-11-22-aa-bb-cc."""
    return isinstance(value, str) and ADDRESS.fullmatch(value) is not None


def read_json(path, default):
    """Read a JSON file, or return default if it is missing or damaged."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError, RecursionError):
        return default
    return data if isinstance(data, type(default)) else default


def write_json(path, data):
    """Write a JSON file in one step, so a crash can't leave half a file.

    Only the user can read it: device addresses and sleep times are private.
    """
    path = Path(path)
    temp = path.with_name(path.name + '.tmp')
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temp.unlink(missing_ok=True)
        # O_EXCL: never write through a link someone left at this name.
        handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with open(handle, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
        return True
    except OSError as e:
        print(f"Failed to save {path}: {e}")
        return False


def valid_settings(saved):
    """The saved settings that are known and have the right type. The rest use defaults."""
    settings = {k: v for k, v in saved.items()
                if k in DEFAULT_CONFIG and type(v) is type(DEFAULT_CONFIG[k])}
    for key, choices in CHOICES.items():
        if settings.get(key) not in choices:
            settings.pop(key, None)
    if 'favorite_devices' in settings:
        settings['favorite_devices'] = [a for a in settings['favorite_devices'] if is_address(a)]
    return settings


class Config:
    """App preferences, saved on every change."""

    def __init__(self, path=None):
        self.path = path or CONFIG_FILE
        self.config = copy.deepcopy(DEFAULT_CONFIG)
        self.config.update(valid_settings(read_json(self.path, {})))

    def get(self, key, default=None):
        return self.config.get(key, default)

    def set(self, key, value):
        self.config[key] = value
        write_json(self.path, self.config)

    def is_favorite(self, address):
        return address in self.config['favorite_devices']

    def toggle_favorite(self, address):
        if not is_address(address):
            return
        favorites = [a for a in self.config['favorite_devices'] if a != address]
        if not self.is_favorite(address):
            favorites.append(address)
        self.set('favorite_devices', favorites)
