#!/usr/bin/env python3
"""Check that every binary in an app runs on both Intel and Apple Silicon, and on old macOS.

Usage: python3 check_bundle.py dist/SleepWatch.app
"""
import os
import struct
import sys

CPUS = {0x01000007: 'x86_64', 0x0100000C: 'arm64'}
OLDEST = {'x86_64': (10, 13), 'arm64': (11, 0)}  # the first Apple Silicon Macs shipped with 11
LC_VERSION_MIN_MACOSX, LC_BUILD_VERSION = 0x24, 0x32


def slices(data):
    """Yield (cpu, minimum macOS) for each architecture in a Mach-O file."""
    if data[:4] == b'\xca\xfe\xba\xbe':
        count = struct.unpack_from('>I', data, 4)[0]
        offsets = [struct.unpack_from('>5I', data, 8 + 20 * i)[2] for i in range(count)]
    elif data[:4] == b'\xcf\xfa\xed\xfe':
        offsets = [0]
    else:
        return
    for start in offsets:
        _, cpu, _, _, commands = struct.unpack_from('<5I', data, start)
        position, minimum = start + 32, None
        for _ in range(commands):
            command, size = struct.unpack_from('<2I', data, position)
            if command in (LC_VERSION_MIN_MACOSX, LC_BUILD_VERSION):
                value = struct.unpack_from('<I', data, position + (8 if command == LC_VERSION_MIN_MACOSX else 12))[0]
                minimum = (value >> 16, value >> 8 & 0xFF)
            position += size
        yield CPUS.get(cpu, hex(cpu)), minimum


def problems(root):
    found, checked = [], 0
    for folder, _, files in os.walk(root):
        for name in files:
            path = os.path.join(folder, name)
            if os.path.islink(path):
                continue
            with open(path, 'rb') as f:
                data = f.read() if f.read(4) in (b'\xca\xfe\xba\xbe', b'\xcf\xfa\xed\xfe') and not f.seek(0) else b''
            built = dict(slices(data))
            if not built:
                continue
            checked += 1
            label = os.path.relpath(path, root)
            for cpu, oldest in OLDEST.items():
                if cpu not in built:
                    found.append(f'{label}: no {cpu} version')
                elif built[cpu] and built[cpu] > oldest:
                    found.append(f'{label}: {cpu} needs macOS {built[cpu][0]}.{built[cpu][1]}')
    return found, checked


if __name__ == '__main__':
    issues, total = problems(sys.argv[1])
    print('\n'.join(issues))
    if issues or not total:
        sys.exit(f'{len(issues)} problems in {total} binaries')
    print(f'All {total} binaries run on Intel (macOS 10.13+) and Apple Silicon (macOS 11+)')
