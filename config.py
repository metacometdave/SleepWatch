"""Configuration management for SleepWatch."""
import copy
import json
import os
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
    'hide_icon': False,
    'check_updates_on_startup': True,
}


def read_json(path, default):
    """Read a JSON file, or return default if it is missing or damaged."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def write_json(path, data):
    """Write a JSON file in one step, so a crash can't leave half a file."""
    path = Path(path)
    temp = path.with_name(path.name + '.tmp')
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(temp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
        return True
    except OSError as e:
        print(f"Failed to save {path}: {e}")
        return False


class Config:
    """App preferences, saved on every change."""

    def __init__(self, path=None):
        self.path = path or CONFIG_FILE
        self.config = copy.deepcopy(DEFAULT_CONFIG)
        self.config.update(read_json(self.path, {}))

    def get(self, key, default=None):
        return self.config.get(key, default)

    def set(self, key, value):
        self.config[key] = value
        write_json(self.path, self.config)

    def is_favorite(self, address):
        return address in self.config['favorite_devices']

    def toggle_favorite(self, address):
        favorites = [a for a in self.config['favorite_devices'] if a != address]
        if not self.is_favorite(address):
            favorites.append(address)
        self.set('favorite_devices', favorites)
