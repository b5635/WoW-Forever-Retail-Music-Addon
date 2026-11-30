#!/usr/bin/env python3
"""Draws setup/setup.ico, the setup wizard's icon: a white music note on a blue tile. Needs Pillow."""
import pathlib
from PIL import Image, ImageDraw

OUT = pathlib.Path(__file__).resolve().parent.parent / "setup" / "setup.ico"
N = 512
img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((16, 16, N - 16, N - 16), radius=96, fill=(0, 95, 184))
white = (255, 255, 255)
# Two beamed eighth notes.
d.ellipse((96, 330, 216, 420), fill=white)
d.ellipse((276, 290, 396, 380), fill=white)
d.rectangle((186, 130, 216, 378), fill=white)
d.rectangle((366, 90, 396, 338), fill=white)
d.polygon([(186, 130), (396, 90), (396, 150), (186, 190)], fill=white)
img.save(OUT, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("Wrote", OUT)
