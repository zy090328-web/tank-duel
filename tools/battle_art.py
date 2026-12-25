# Packs the pictures of a match from art/ into three small WebP sheets in assets/battle, each with the first ten digits of
# its SHA-256 in the name. After a change, put the new names in BATTLE_PICS in index.html.
#   python3 tools/battle_art.py        (needs Pillow)
import glob, hashlib, io, os
from PIL import Image, ImageOps
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); OUT = os.path.join(ROOT, 'assets/battle')
art = lambda f: Image.open(os.path.join(ROOT, 'art', f)).convert('RGBA')
def small(im, n):                                            # with the alpha multiplied in, so that no dark or light fringe appears
  return im.convert('RGBa').resize((n, n), Image.LANCZOS).convert('RGBA')

# The gun is cut from the hull, so that it can kick back or be swapped for a gatling. Boxes in the 512-pixel picture:
# the gun, the widest part first; what was under it is filled with the hull beside it, mirrored.
GUN = {'heavy': [(241, 96, 275, 134), (244, 134, 272, 193)], 'stealth': [(247, 0, 266, 196)], 'frost': [(208, 20, 304, 119), (240, 119, 274, 201)]}
def tank(name):
  im = art(f'heroes/{name}.png'); hull = im.copy(); gun = Image.new('RGBA', im.size)
  for x0, y0, x1, y1 in GUN[name]:
    w = x1 - x0; gun.paste(im.crop((x0, y0, x1, y1)), (x0, y0)); hull.paste(ImageOps.mirror(im.crop((x0 - w, y0, x0, y1))), (x0, y0))
  return [small(hull, 256), small(gun, 256)]
def sheet(rows, n):
  s = Image.new('RGBA', (len(rows[0]) * n, len(rows) * n))
  for r, row in enumerate(rows):
    for c, im in enumerate(row): s.paste(im, (c * n, r * n))
  return s
PICKUPS = ['laser', 'homing', 'guided', 'shield', 'spread', 'mine', 'pierce', 'bomb', 'gatling']
COLOURS = ['red', 'blue', 'green', 'orange', 'violet']
sheets = {
  'tanks': sheet([tank(n) for n in GUN], 256),
  'pickups': sheet([[small(art(f'pickups/pickup_{n}.png'), 128) for n in PICKUPS[k:k + 3]] for k in (0, 3, 6)], 128),
  'weapons': sheet([[small(art(f'weapons/{w}_{c}_rim.png'), 128) for c in COLOURS] for w in ('bomb', 'guided', 'homing', 'mine')], 128)}
os.makedirs(OUT, exist_ok=True)
for name, im in sheets.items():
  b = io.BytesIO(); im.save(b, 'WEBP', quality=88, alpha_quality=95, method=6); b = b.getvalue(); h = hashlib.sha256(b).hexdigest()[:10]
  for old in glob.glob(os.path.join(OUT, name + '.*.webp')): os.remove(old)
  with open(os.path.join(OUT, f'{name}.{h}.webp'), 'wb') as f: f.write(b)
  print(f"{name}: '{h}'   {im.size[0]}x{im.size[1]}, {len(b) / 1024:.0f} KB")
