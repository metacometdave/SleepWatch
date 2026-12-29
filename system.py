"""Small helpers for calling macOS command-line tools safely."""
import subprocess


def run(args, timeout):
    """Run a command and return its stdout, or None if it failed or took too long."""
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout
