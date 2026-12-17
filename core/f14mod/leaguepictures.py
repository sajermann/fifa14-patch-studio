"""The eight pictures of a league (fifa14.LEAGUE_PICTURE_SLOTS) from the project's league pictures.

Each slot has a picture of its own (uploaded on the league's Images tab, or brought by a package) or is made from
another one:
  - a picture of its own goes as it was uploaded: the whole picture fitted in the file's size, never cropped nor
    stretched (its empty border is the choice of whoever made it: a logo that looks too big is fixed in the picture);
  - a dark version without one of its own is its light version;
  - the banner, small and tiny logos without one of their own are the whole logo fitted where the game draws them in
    its own files (LOGO_BOXES, measured on the game's pictures);
  - nothing to make it from: None (a game league keeps the game's file; a created league gets a plain tile with its
    short name, images.league_picture).
The files are cleaned before DXT5 (images.clean), as the Street Studio does: no jagged edge.
"""
from PIL import Image

from . import fifa14, images

SLOTS = tuple(fifa14.LEAGUE_PICTURE_SLOTS)
LOGO = 'logo'
# where the game draws a league picture in its canvas, in its own files: (left, top, right, bottom), alignment
LOGO_BOXES = {
    'banner': ((0, 0, 512, 128), 'center'),  # as high as the banner, in the middle
    'small': ((25, 0, 175, 150), 'center'),  # leaguelogos_sm: about 130 px, centred near (100, 75)
    'tiny': ((0, 0, 200, 64), 'right'),  # leaguelogos_tiny: as high as the strip, right side near x = 200
}


def own_pictures(project, lid: int) -> dict[str, bytes]:
    """{slot: PNG bytes} of the league's own pictures in the project."""
    out = {}
    for slot in SLOTS:
        found = project.picture('league', lid, slot)
        if found is not None:
            out[slot] = found[0]
    return out


def with_pictures(project) -> set[int]:
    """The leagues with at least one picture of their own."""
    return set().union(*(project.with_picture('league', slot) for slot in SLOTS))


def size(slot: str) -> tuple[int, int]:
    return fifa14.LEAGUE_PICTURES[fifa14.LEAGUE_PICTURE_SLOTS[slot]][0]


def is_dark(slot: str) -> bool:
    return slot.endswith(fifa14.DARK)


def source(slot: str, own) -> str | None:
    """The slot whose own picture makes this one (itself, its light version or the logo), or None."""
    if slot in own:
        return slot
    if is_dark(slot):
        return source(slot[:-len(fifa14.DARK)], own)
    if slot != LOGO and LOGO in own:
        return LOGO
    return None


def picture(slot: str, own: dict[str, bytes]) -> Image.Image | None:
    """The picture of one slot as it goes to the game (own: {slot: PNG bytes} of the league's own pictures), or None
    when there is nothing to make it from."""
    found = source(slot, own)
    if found is None:
        return None
    img = images.decode_png(own[found])
    light = slot[:-len(fifa14.DARK)] if is_dark(slot) else slot
    if found == LOGO and light != LOGO:
        box, align = LOGO_BOXES[light]
        return images.place(img, size(slot), box, align)
    return images.place(img, size(slot))


def files(lid: int, own: dict[str, bytes], tile_text: str | None = None) -> dict[str, bytes]:
    """{game path: DDS} of the league's pictures: the ones made from its own pictures; the others a plain tile with
    tile_text (a created league), or left out (None: the game keeps its own)."""
    out = {}
    for slot, pattern in fifa14.LEAGUE_PICTURE_SLOTS.items():
        img = picture(slot, own)
        if img is not None:
            out[pattern.format(lid)] = images.dds(images.clean(img))
        elif tile_text is not None:
            out[pattern.format(lid)] = images.league_picture(size(slot), is_dark(slot), tile_text)
    return out
