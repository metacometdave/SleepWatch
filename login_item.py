"""Launch at login, through SMAppService (macOS 13 and later)."""
import subprocess
import sys

try:
    from ServiceManagement import SMAppService
except ImportError:
    SMAppService = None

ENABLED, NEEDS_APPROVAL = 1, 2


def status():
    """'on', 'off', 'approval' or 'unavailable'."""
    if SMAppService is None or not getattr(sys, 'frozen', False):
        return 'unavailable'
    value = SMAppService.mainAppService().status()
    return {ENABLED: 'on', NEEDS_APPROVAL: 'approval'}.get(value, 'off')


def set_enabled(on):
    """Returns the new status."""
    if status() != 'unavailable':
        service = SMAppService.mainAppService()
        if on:
            service.registerAndReturnError_(None)
        else:
            service.unregisterAndReturnError_(None)
    return status()


def open_settings():
    subprocess.Popen(['/usr/bin/open', 'x-apple.systempreferences:com.apple.LoginItems-Settings.extension'])
