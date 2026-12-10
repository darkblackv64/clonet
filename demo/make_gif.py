"""Turn the frames from record_gif.mjs into docs/screenshots/walkthrough.gif.

    uv run --no-project --with pillow python make_gif.py

Pillow is only needed for this one-off step, so it is not a project dependency.
"""

from pathlib import Path

from PIL import Image

HERE = Path(__file__).parent
FRAMES = sorted((HERE / '.gif-frames').glob('*.png'))
OUT = HERE.parent / 'docs' / 'screenshots' / 'walkthrough.gif'
WIDTH = 960  # README column width; keeps the file small

if not FRAMES:
    raise SystemExit('no frames: run `node record_gif.mjs` first')

images, durations = [], []
for f in FRAMES:
    img = Image.open(f).convert('RGB')
    img = img.resize((WIDTH, round(img.height * WIDTH / img.width)), Image.LANCZOS)
    # One adaptive palette per frame: UI screenshots are mostly flat colour.
    images.append(img.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
    durations.append(int(Path(f'{f}.ms').read_text()))

OUT.parent.mkdir(parents=True, exist_ok=True)
images[0].save(OUT, save_all=True, append_images=images[1:], duration=durations, loop=0, optimize=True)
print(f'{OUT} ({OUT.stat().st_size // 1024} KB, {len(images)} frames)')
