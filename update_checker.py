"""Checks GitHub for a newer release. It never downloads or installs anything."""
import json
import re

from system import run
from version import GITHUB_API_URL, __version__

VERSION = re.compile(r'v?(\d{1,5}(?:\.\d{1,5}){1,3})')


def parse_version(text):
    """'v1.2.0' becomes (1, 2, 0). None for anything else, including pre-releases."""
    match = VERSION.fullmatch(text) if isinstance(text, str) else None
    if not match:
        return None
    parts = [int(n) for n in match.group(1).split('.')]
    return tuple(parts + [0] * (4 - len(parts)))


def check_for_updates():
    """Returns (has_update, latest_version), or (False, None) if the check failed.

    curl uses the certificates macOS trusts. A bundled Python doesn't reliably
    have any. -q ignores ~/.curlrc, which could turn certificate checks off.
    """
    output = run(['/usr/bin/curl', '-q', '--fail', '--silent', '--proto', '=https', '--tlsv1.2',
                  '--max-time', '8', '--max-filesize', '1000000',
                  '--user-agent', 'SleepWatch', GITHUB_API_URL], timeout=10)
    try:
        tag = json.loads(output or '')['tag_name']
    except (ValueError, KeyError, TypeError, RecursionError):
        return False, None
    latest = parse_version(tag)
    if latest is None:
        return False, None
    return latest > parse_version(__version__), tag.lstrip('v')
