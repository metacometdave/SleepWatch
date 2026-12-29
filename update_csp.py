#!/usr/bin/env python3
"""Allow only the panel's own script to run. Run this after editing the script in ui/index.html."""
import base64
import hashlib
import re
from pathlib import Path

PAGE = Path(__file__).resolve().parent / 'ui' / 'index.html'


def with_hash(page):
    script = re.search(r'<script>(.*?)</script>', page, re.S).group(1)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return re.sub(r"script-src '[^']*'", f"script-src 'sha256-{digest}'", page, count=1)


if __name__ == '__main__':
    PAGE.write_text(with_hash(PAGE.read_text(encoding='utf-8')), encoding='utf-8')
