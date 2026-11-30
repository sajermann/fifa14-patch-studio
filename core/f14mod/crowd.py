"""A team's crowd: the big flags its fans wave and the big banner of the stands.

  - `sceneassets/flag/flag_<team>.rx3`: 4 textures 128x128, the crest on 4 stripe designs in the team's colors. The game
    asks for it by team id with no fallback: a team without one shows its flags checkered. The clean game has one for
    every team.
  - `sceneassets/banner/banner_<team>.rx3`: one texture 1024x512. stadium.lua asks for
    `banner_<id>.rx3;banner_0.rx3`: a team without one shows the game's generic banner.

Each flag / the banner of a team is (picture slots of the project, FLAG_SLOTS / BANNER_SLOT):
  - the user's picture (also the one a package brought);
  - else the team's own file (a game team; a copy takes its model's file, renamed);
  - else (a team made from scratch or imported without them) the flags are drawn from its crest and colors (draw_flag)
    and the banner is left to the game's generic one.
The files keep the layout of a game file (the model team's, MODEL_TEAM when the team has none): same texture sizes and
formats, written by teamkits.write_texture.
"""
from PIL import Image, ImageDraw

from . import rx3, teamkits

FLAG = 'data/sceneassets/flag/flag_{}.rx3'
BANNER = 'data/sceneassets/banner/banner_{}.rx3'
FLAG_COUNT = 4
FLAG_SLOTS = tuple(f'crowd_flag{i}' for i in range(FLAG_COUNT))  # picture slots of the project (kind 'team')
BANNER_SLOT = 'crowd_banner'
SLOTS = (*FLAG_SLOTS, BANNER_SLOT)
FLAG_SIZE = 128
BANNER_SIZE = (1024, 512)


def textures(data: bytes | None) -> list[Image.Image]:
    """Every texture of a crowd file in order (the 4 flags; the banner's one picture); [] when it cannot be read."""
    if not data:
        return []
    try:
        d = rx3.unpack(data)
        return [rx3.to_image(d, t).convert('RGBA') for t in rx3.textures(d)]
    except (KeyError, IndexError, ValueError, OSError, TypeError):
        return []


def draw_flag(index: int, crest: Image.Image | None, c1, c2) -> Image.Image:
    """One of the 4 flags of a team without its own, like the game's: stripes of its two colors and the crest in the
    middle (0: a band across, 1: three bands up, 2: seven thin stripes, 3: two halves)."""
    s = FLAG_SIZE
    c1, c2 = tuple(int(v) for v in c1), tuple(int(v) for v in c2)
    img = Image.new('RGBA', (s, s), c2 + (255,))
    d = ImageDraw.Draw(img)
    if index == 0:
        d.rectangle([0, s // 3, s, 2 * s // 3], fill=c1)
    elif index == 1:
        d.rectangle([0, 0, s // 3, s], fill=c1)
        d.rectangle([2 * s // 3, 0, s, s], fill=c1)
    elif index == 2:
        for i in range(0, 7, 2):
            d.rectangle([0, i * s // 7, s, (i + 1) * s // 7], fill=c1)
    else:
        d.rectangle([0, 0, s, s // 2], fill=c1)
    if crest is not None:
        mark = crest.convert('RGBA')
        mark.thumbnail((int(s * 0.62), int(s * 0.62)), Image.LANCZOS)
        img.alpha_composite(mark, ((s - mark.width) // 2, (s - mark.height) // 2))
    return img


def team_flags(files, team: int, template: int) -> list[Image.Image]:
    """The flags of a team as the game files have them: its own file, else its model's ([] when neither has one)."""
    for t in (team, template):
        found = textures(files.read(FLAG.format(t)))
        if found:
            return found
    return []


def flag_file(files, team: int, template: int, pictures: list[Image.Image]) -> bytes | None:
    """flag_<team>.rx3 with these 4 pictures, in the layout of the team's file (else its model's, else MODEL_TEAM's);
    None when the game has none of them."""
    model = next((d for t in (team, template, teamkits.MODEL_TEAM) if (d := files.read(FLAG.format(t))) is not None),
                 None)
    try:
        d = bytearray(rx3.unpack(model)) if model is not None else None
    except ValueError:  # not an RX3 file
        d = None
    if d is None:
        return None
    for t, pic in zip(rx3.textures(bytes(d)), pictures):  # in the file's order (named flag_<team>_<n> in the game)
        teamkits.write_texture(d, t, pic)
    return bytes(d)


def banner_file(files, team: int, template: int, picture: Image.Image) -> bytes | None:
    """banner_<team>.rx3 with this picture, in the layout of a game banner (the team's, its model's, MODEL_TEAM's or
    the generic banner_0); None when the game has none of them."""
    model = next((d for t in (team, template, teamkits.MODEL_TEAM, 0)
                  if (d := files.read(BANNER.format(t))) is not None), None)
    try:
        d = bytearray(rx3.unpack(model)) if model is not None else None
    except ValueError:  # not an RX3 file
        d = None
    if d is None or not rx3.textures(bytes(d)):
        return None
    teamkits.write_texture(d, rx3.textures(bytes(d))[0], picture)
    return bytes(d)
