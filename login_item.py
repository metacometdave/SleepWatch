"""Launch at login, on every macOS SleepWatch supports.

macOS 13 and later has SMAppService. Older versions get a LaunchAgent, a small
file in the user's Library that macOS reads at login.
"""
import os
import plistlib
import subprocess
import sys
from pathlib import Path

try:
    from ServiceManagement import SMAppService
except ImportError:
    SMAppService = None  # macOS 12 and earlier

ENABLED, NEEDS_APPROVAL = 1, 2
AGENT = Path.home() / 'Library' / 'LaunchAgents' / 'com.sleepwatch.login.plist'


def app_path():
    """The .app's path, or None if running from source or from a temporary copy."""
    resources = os.environ.get('RESOURCEPATH')
    if not resources or not getattr(sys, 'frozen', False):
        return None
    path = os.path.dirname(os.path.dirname(resources))
    # macOS runs a freshly downloaded app from a random folder until it's moved.
    return None if '/AppTranslocation/' in path else path


def status():
    """'on', 'off', 'approval' or 'unavailable'."""
    if not app_path():
        return 'unavailable'
    if AGENT.exists():
        return 'on'
    if SMAppService is None:
        return 'off'
    value = SMAppService.mainAppService().status()
    return {ENABLED: 'on', NEEDS_APPROVAL: 'approval'}.get(value, 'off')


def set_enabled(on):
    """Returns the new status."""
    path = app_path()
    if not path:
        return 'unavailable'
    if SMAppService is None and on:
        AGENT.parent.mkdir(parents=True, exist_ok=True)
        with open(AGENT, 'wb') as f:
            plistlib.dump({
                'Label': 'com.sleepwatch.login',
                'ProgramArguments': ['/usr/bin/open', path],
                'RunAtLoad': True,
            }, f)
        return status()
    # Also clears an agent left over from before a macOS upgrade.
    if AGENT.exists():
        AGENT.unlink()
    if SMAppService is not None:
        service = SMAppService.mainAppService()
        if on:
            service.registerAndReturnError_(None)
        else:
            service.unregisterAndReturnError_(None)
    return status()


def open_settings():
    subprocess.Popen(['/usr/bin/open', 'x-apple.systempreferences:com.apple.LoginItems-Settings.extension'])
