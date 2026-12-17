"""The eight league pictures (f14mod.leaguepictures): each one as uploaded, the missing ones made from the others."""
from PIL import Image

from f14mod import fifa14, images, leaguepictures

LID = 400


def _png(size, box, color=(10, 200, 30)):
    """A picture of `size` with a solid `box` (left, top, right, bottom) and a transparent border."""
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    img.paste(Image.new('RGBA', (box[2] - box[0], box[3] - box[1]), color + (255,)), box[:2])
    return images.png(img)


def _made(own, tile=None):
    return {path: images.decode_dds(data) for path, data in leaguepictures.files(LID, own, tile).items()}


def _bbox(img):
    return img.getchannel('A').point(lambda a: 255 if a > 128 else 0).getbbox()


def _path(slot):
    return fifa14.LEAGUE_PICTURE_SLOTS[slot].format(LID)


def test_the_logo_goes_as_uploaded_with_its_border():
    made = _made({'logo': _png((256, 256), (40, 26, 216, 230))})
    assert _bbox(made[_path('logo')]) == (40, 26, 216, 230)  # neither cropped nor enlarged
    assert _bbox(made[_path('logo_dark')]) == (40, 26, 216, 230)  # the dark version is the light one


def test_a_bigger_picture_is_reduced_whole():
    made = _made({'logo': _png((512, 512), (80, 52, 432, 460))})
    assert _bbox(made[_path('logo')]) == (40, 26, 216, 230)


def test_the_other_pictures_come_from_the_logo_where_the_game_draws_them():
    made = _made({'logo': _png((256, 256), (0, 0, 256, 256))})
    assert set(made) == {_path(slot) for slot in leaguepictures.SLOTS}
    assert _bbox(made[_path('small')]) == (25, 0, 175, 150)
    assert _bbox(made[_path('tiny')]) == (136, 0, 200, 64)  # against the right side of the strip
    assert _bbox(made[_path('banner')]) == (192, 0, 320, 128)


def test_a_picture_of_its_own_wins_and_its_dark_version_follows_it():
    own = {'logo': _png((256, 256), (0, 0, 256, 256)), 'small': _png((256, 256), (10, 10, 50, 50), (200, 0, 0)),
           'tiny_dark': _png((256, 64), (0, 0, 20, 20), (0, 0, 200))}
    made = _made(own)
    assert _bbox(made[_path('small')]) == _bbox(made[_path('small_dark')]) == (10, 10, 50, 50)
    assert made[_path('small')].getpixel((30, 30))[0] > 150  # red: its own picture
    assert _bbox(made[_path('tiny_dark')]) == (0, 0, 20, 20)
    assert _bbox(made[_path('tiny')]) == (136, 0, 200, 64)  # the light one still comes from the logo


def test_without_a_logo_a_game_league_writes_only_its_own_pictures_and_a_created_one_a_tile():
    own = {'small': _png((256, 256), (10, 10, 50, 50))}
    assert set(_made(own)) == {_path('small'), _path('small_dark')}
    assert set(_made(own, tile='NEW')) == {_path(slot) for slot in leaguepictures.SLOTS}


def test_the_transparent_pixels_take_the_nearby_color():
    """images.clean: the encoder no longer mixes black into the edge blocks (the jagged edge)."""
    cleaned = images.clean(images.decode_png(_png((64, 64), (16, 16, 48, 48), (250, 250, 0))))
    r, g, b, a = cleaned.getpixel((2, 2))
    assert a == 0 and r > 240 and g > 240 and b < 10  # invisible, with the yellow around it (not black)
