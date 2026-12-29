#!/usr/bin/env python3
"""Draw the menu bar icon at 1x and 2x. Needs Pillow: pip install Pillow"""
from PIL import Image, ImageDraw

BOLT = [(11, 2), (13, 10), (9, 10), (11, 20), (9, 12), (13, 12), (11, 2)]

for scale, name in ((1, 'icon.png'), (2, 'icon@2x.png')):
    image = Image.new('RGBA', (22 * scale, 22 * scale), (0, 0, 0, 0))
    ImageDraw.Draw(image).polygon([(x * scale, y * scale) for x, y in BOLT], fill=(0, 0, 0, 255))
    image.save(name)
