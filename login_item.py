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


def agent_target():
    """The app the LaunchAgent opens, or None. It goes stale if the app is moved."""
    try:
        with open(AGENT, 'rb') as f:
            return plistlib.load(f)['ProgramArguments'][1]
    except Exception:  # missing, unreadable or not ours
        return None


def status():
    """'on', 'off', 'approval' or 'unavailable'."""
    if not app_path():
        return 'unavailable'
    if agent_target() == app_path():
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
    try:
        # Also clears an agent left over from before a macOS upgrade.
        AGENT.unlink(missing_ok=True)
        if SMAppService is None and on:
            AGENT.parent.mkdir(parents=True, exist_ok=True)
            with open(AGENT, 'xb') as f:
                plistlib.dump({
                    'Label': 'com.sleepwatch.login',
                    'ProgramArguments': ['/usr/bin/open', path],
                    'RunAtLoad': True,
                }, f)
    except OSError as e:  # some Macs have a LaunchAgents folder owned by root
        print(f'Could not change the login item: {e}')
    if SMAppService is not None:
        service = SMAppService.mainAppService()
        if on:
            service.registerAndReturnError_(None)
        else:
            service.unregisterAndReturnError_(None)
    return status()


def open_settings():
    subprocess.Popen(['/usr/bin/open', 'x-apple.systempreferences:com.apple.LoginItems-Settings.extension'])
