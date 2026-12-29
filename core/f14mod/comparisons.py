"""Animated values for the compact in-match comparison overlays.

Update receives opacity, context, the two subjects, the localized metric and both values.
The exact values supplied by the game are displayed when the count finishes. The context tells the two kinds apart:
  1: two subjects, home first. Teams get the short panel; players come as "NAME (TEAM)" and get their photos.
  0: two numbers of one player, who comes in the metric's field. This panel goes to the side of the player's team.
"""

import struct
from math import ceil

from . import apt, overlays, panels, player_portraits
from .overlays import lifecycle_methods, method, visibility

CLASS = 'overlay_side_numeric_comparison'
FULL = f'game.overlays.{CLASS}'
PATHS = [f'data/ui/game/overlays/overlay_{style * 1000 + 74}.big' for style in (0, *range(2, 9))]
LEFT, TOP = overlays.PILL[0], overlays.PILL[3] + 6
WIDTH, HEIGHT = overlays.DIVIDER_X - LEFT, 35
PAD = 7
FRAME_MS, COUNT_START, COUNT_END = 33, 230, 1360
THIS, DATA, FIELD = 1, 3, 4
SIDES = (('home', 5, overlays.HOME_CREST_CX - LEFT), ('away', 6, overlays.AWAY_CREST_CX - LEFT))
PORTRAIT_EXTRA = 32
SIDE, HOME_ID, AWAY_ID, PLAYER, VIRTUAL, PATH = 7, 8, 9, 10, 11, 12
HOME_X, AWAY_X = (side[2] for side in SIDES)
PHOTO_WIDTH = player_portraits.WIDTH * player_portraits.SCALE / 100
SINGLE_WIDTH, SINGLE_HEIGHT = panels.WIDTH, 66
SINGLE_TOP = panels.BOTTOM - SINGLE_HEIGHT
SINGLE_COLUMNS, SINGLE_COLUMN_WIDTH, SINGLE_NAME_WIDTH = (52, 142), 84, 171
CLIPS = ('shortBg', 'photoBg', 'singleBg', 'heading', 'playerName', 'playerNameMirrored', 'homeCaption', 'awayCaption',
         'homePortrait', 'awayPortrait')
SHOWN = {'teams': ('shortBg', 'heading'), 'photos': ('photoBg', 'heading'),
         'single': ('singleBg', 'playerName', 'homeCaption', 'awayCaption')}
LEGACY_TOP = overlays.AGG_AT[1] + overlays.AGG_H + 8

# Layout of comparison messages with two nonnumeric values.
LEGACY_FIELDS = (
    ('metric', 4, 12, 13, 216, 12, overlays.CLOCK_GREY, True),
    ('nameOne', 2, 12, 31, 153, 14, overlays.WHITE, True),
    ('nameTwo', 3, 12, 48, 153, 14, overlays.WHITE, True),
    ('valueOne', 5, 171, 31, 59, 15, overlays.WHITE, False),
    ('valueTwo', 6, 171, 48, 59, 15, overlays.WHITE, False),
)


def progress_at(ms: int) -> int:
    progress = min(1, max(0, (ms - COUNT_START) / (COUNT_END - COUNT_START)))
    return round(100 * progress ** 2 * (3 - 2 * progress))


class ComparisonMovie(apt.Movie):
    def __init__(self):
        super().__init__()
        self.passing_clip = 0

    def build(self, consts, actions):
        data, movie_offset = super().build(consts, actions)
        table, = struct.unpack_from('<I', data, movie_offset + 32)
        sprite, = struct.unpack_from('<I', data, table + 4 * self.passing_clip)
        frame, = struct.unpack_from('<I', data, sprite + 20)
        size, items_at = struct.unpack_from('<2I', data, frame)
        initial = struct.unpack_from(f'<{size}I', data, items_at)
        blob = apt.Blob(data)

        def label(name, index):
            return blob.u32s(2, blob.string(name), 0x00070000, index)

        idle = blob.u32s(1, blob.put(b'\x07\0', 1))
        frames = [(label('off', 0), idle, *initial)]
        last = ceil(COUNT_END / FRAME_MS)
        previous = None
        for index in range(1, last + 1):
            items = []
            progress = progress_at((index - 1) * FRAME_MS) if index < last else 100
            if index == 1:
                items.append(label('open', 1))
            if progress != previous or index == last:
                frame_code = apt.Code(consts)
                if index == 1:
                    frame_code.op(0x06)  # Play
                frame_code.num(progress).one().op(0x70).member('_parent').call_named_method_pop('RenderCount')
                if index == last:
                    frame_code.op(0x07)  # Stop and leave the exact game values visible
                items.append(blob.u32s(1, frame_code.end().emit(blob)))
            frames.append(tuple(items))
            previous = progress

        rows = [(len(items), blob.u32s(*items) if items else 0) for items in frames]
        timeline = blob.u32s(*(word for row in rows for word in row))
        blob.patch(sprite + 16, len(rows))
        blob.patch(sprite + 20, timeline)
        blob.align()
        return bytes(blob.data), movie_offset


def panel_texture(height=HEIGHT, rule=21):
    size = (256, 128 if height + PAD + 6 > 64 else 64)
    texture = overlays.panel_background(size, (PAD, PAD, PAD + WIDTH, PAD + height))
    rule_y = PAD + rule
    texture.alpha_composite(overlays.rounded(size, (PAD + 7, rule_y, PAD + WIDTH - 7, rule_y + 1),
                                             0, (255, 255, 255, 40)))
    return texture


def legacy_sprite(movie, textures, shapes):
    font = movie.font('Arial')
    texture = overlays.panel_background((256, 128), (PAD, PAD, PAD + 242, PAD + 61))
    image = movie.image()
    shape = movie.shape(image, *texture.size)
    textures[image] = texture
    shapes[shape] = (image, *texture.size)
    background = movie.sprite([apt.Place(1, shape, -PAD, -PAD)])
    placements = [apt.Place(1, background, name='background')]
    for name, _, x, y, width, size, color, fit_text in LEGACY_FIELDS:
        char = movie.text(font, width * 3 if fit_text else width, size + 12, size, color, align=0 if fit_text else 1)
        placements.append(apt.Place(len(placements) + 1, char, x + 2, overlays.text_top(y, size), name=name))
    return movie.sprite(placements)


def build_movie():
    movie = ComparisonMovie()
    textures, shapes = {}, {}
    legacy = legacy_sprite(movie, textures, shapes)
    package = movie.sprite(frames=0)
    font = movie.font('Arial')

    def background(texture):
        image = movie.image()
        shape = movie.shape(image, *texture.size)
        textures[image] = texture
        shapes[shape] = (image, *texture.size)
        return movie.sprite([apt.Place(1, shape, -PAD, -PAD)])

    def text_clip(size, color, align=2):
        width = 216 if align == 2 else SINGLE_NAME_WIDTH * 3
        char = movie.text(font, width, size + 12, size, color, align=align)
        x = {0: 2, 1: 2 - width, 2: overlays.text_left(0, width)}[align]
        return movie.sprite([apt.Place(1, char, x, overlays.text_top(0, size), name='label')])

    number, caption = text_clip(18, overlays.WHITE), text_clip(9, overlays.CLOCK_GREY)
    loader = movie.imported(player_portraits.LOADER, 'ImageLoader')
    scale = player_portraits.SCALE / 100
    pad = PAD
    single = overlays.panel_background((256, 128), (pad, pad, pad + SINGLE_WIDTH, pad + SINGLE_HEIGHT))
    items = [(background(panel_texture()), 0, 0, 1, 'shortBg'),
             (background(panel_texture(HEIGHT + PORTRAIT_EXTRA, 21 + PORTRAIT_EXTRA)), 0, 0, 1,
              'photoBg'),
             (background(single), 0, 0, 1, 'singleBg'),
             (number, HOME_X, 11, 1, 'home'), (number, AWAY_X, 11, 1, 'away'),
             (text_clip(10, apt.rgba(233, 213, 160)), WIDTH / 2, 28, 1, 'heading'),
             (text_clip(15, overlays.WHITE, align=0), 14, 16, 1, 'playerName'),
             (text_clip(15, overlays.WHITE, align=1), SINGLE_WIDTH - 14, 16, 1, 'playerNameMirrored'),
             (caption, SINGLE_COLUMNS[0], 54, 1, 'homeCaption'), (caption, SINGLE_COLUMNS[1], 54, 1, 'awayCaption'),
             (loader, HOME_X - PHOTO_WIDTH / 2, 3, scale, 'homePortrait'),
             (loader, AWAY_X - PHOTO_WIDTH / 2, 3, scale, 'awayPortrait')]
    movie.passing_clip = movie.sprite([apt.Place(depth, char, x, y, size, name=name)
                                       for depth, (char, x, y, size, name) in enumerate(items, start=1)])
    board = movie.sprite([apt.Place(1, legacy, 0, LEGACY_TOP - TOP, name='legacy'),
                          apt.Place(2, movie.passing_clip, name='passing')])
    movie.root_items = [apt.Place(1, board, LEFT, TOP, name='mcClassOverlay')]
    movie.exports = [(FULL, board), (FULL, board), (f'__Packages.{FULL}', package)]
    return movie, board, package, textures, shapes


def value(body, index):
    return body.reg(DATA).num(index).get()


def set_legacy(body):
    for name, column, _, _, max_width, _, _, fit_text in LEGACY_FIELDS:
        body.reg(THIS).member('legacy').member(name).set_reg(FIELD).pop()
        body.reg(FIELD).const('text')
        value(body, column).set()
        if fit_text:
            width = str(max_width)
            body.reg(FIELD).const('_xscale').byte(100).set()
            body.const(width).to_number().reg(FIELD).member('textWidth').less().not_().jump_if(f'fit_{name}')
            body.reg(FIELD).const('_xscale').const(width).to_number().byte(100).op(0x0C)
            body.reg(FIELD).member('textWidth').op(0x0D).set().label(f'fit_{name}')


def passing_clip(body, name):
    return body.reg(THIS).member('passing').member(name)


def add_parse_count(code):
    """Extract the first numeric token and the surrounding source text.

    A ratio keeps its denominator in the suffix. A localized decimal keeps its separator and precision.
    Return [scaled integer, prefix, suffix, separator, decimals] or null when there is no digit.
    """
    raw, start, end, mark, char, digits, separator, decimals = range(2, 10)
    body = code.body()

    def advance(label):
        body.reg(end).one().op(0x47).set_reg(end).pop().jump(label)

    def read_char(offset=0):
        body.reg(end)
        if offset:
            body.one().op(0x47)
        body.one().reg(raw).const('charCodeAt').call_method().set_reg(char).pop()

    def require_digit(failure):
        body.byte(47).reg(char).less().not_().jump_if(failure)
        body.reg(char).byte(58).less().not_().jump_if(failure)

    body.zero().set_reg(end).pop()
    body.label('find').reg(end).reg(raw).member('length').less().not_().jump_if('missing')
    read_char()
    require_digit('next')
    body.reg(end).set_reg(start).pop()
    body.byte(-1).set_reg(mark).pop().jump('scan')
    body.label('next')
    advance('find')

    body.label('scan').reg(end).reg(raw).member('length').less().not_().jump_if('finish')
    read_char()
    require_digit('possible_decimal')
    body.jump('digit')
    body.label('possible_decimal').reg(mark).byte(-1).eq().not_().jump_if('finish')
    body.reg(char).byte(44).eq().jump_if('decimal')
    body.reg(char).byte(46).eq().not_().jump_if('finish')
    body.label('decimal')
    read_char(1)
    require_digit('finish')
    body.reg(end).set_reg(mark).pop()
    body.label('digit')
    advance('scan')

    body.label('finish').reg(mark).byte(-1).eq().jump_if('integer')
    body.reg(end).reg(mark).op(0x0B).one().op(0x0B).set_reg(decimals).pop()
    body.reg(mark).one().reg(raw).const('charAt').call_method().set_reg(separator).pop()
    body.reg(mark).reg(start).byte(2).reg(raw).const('substring').call_method()
    body.reg(end).reg(mark).one().op(0x47).byte(2).reg(raw).const('substring').call_method()
    body.op(0x47).set_reg(digits).pop().jump('pack')
    body.label('integer').zero().set_reg(decimals).pop()
    body.const('').set_reg(separator).pop()
    body.reg(end).reg(start).byte(2).reg(raw).const('substring').call_method().set_reg(digits).pop()
    body.label('pack').reg(decimals).reg(separator)
    body.reg(end).one().reg(raw).const('substring').call_method()
    body.reg(start).zero().byte(2).reg(raw).const('substring').call_method()
    body.reg(digits).to_number().byte(5).init_array().op(0x3E)
    body.label('missing').null().op(0x3E)
    method(code, 'ParseCount', body, args=((raw, 'raw'),), regs=10)


def add_render_count(code):
    body = code.body()
    progress, count, digits, cut = range(2, 6)
    for name, _, _ in SIDES:
        passing_clip(body, name).member('label').const('text')
        body.reg(progress).byte(100).eq().jump_if(f'{name}_raw')
        body.reg(THIS).member(name + 'Count').set_reg(count).pop()
        body.reg(count).null().eq().jump_if(f'{name}_raw')
        body.reg(count).zero().get().reg(progress).op(0x0C).byte(100).op(0x0D)
        body.one().var('Math').const('round').call_method().op(0x4B).set_reg(digits).pop()
        body.reg(count).byte(4).get().zero().eq().jump_if(f'{name}_format')
        body.label(f'{name}_pad').reg(count).byte(4).get().reg(digits).member('length').less().jump_if(f'{name}_cut')
        body.const('0').reg(digits).op(0x47).set_reg(digits).pop().jump(f'{name}_pad')
        body.label(f'{name}_cut').reg(digits).member('length').reg(count).byte(4).get().op(0x0B).set_reg(cut).pop()
        body.reg(cut).zero().byte(2).reg(digits).const('substring').call_method()
        body.reg(count).byte(3).get().op(0x47)
        body.reg(cut).one().reg(digits).const('substring').call_method().op(0x47).set_reg(digits).pop()
        body.label(f'{name}_format').reg(count).one().get().reg(digits).op(0x47)
        body.reg(count).byte(2).get().op(0x47).jump(f'{name}_set')
        body.label(f'{name}_raw').reg(THIS).member(name + 'Raw')
        body.label(f'{name}_set').set()
    method(code, 'RenderCount', body, args=((progress, 'progress'),), regs=6)


def set_clip(body, clip, **values):
    for prop, number in values.items():
        panels.setting(passing_clip(body, clip), f'_{prop}', number)


def set_board(body, x, y):
    for prop, number in (('_x', x), ('_y', y)):
        panels.setting(body.reg(THIS), prop, number)


def fit(body, clip, width, key):
    target = f'fit_{key}_{clip}'
    set_clip(body, clip, xscale=100)
    body.const(str(width)).to_number()
    passing_clip(body, clip).member('label').member('textWidth').less().not_().jump_if(target)
    passing_clip(body, clip).const('_xscale').const(str(width * 100)).to_number()
    passing_clip(body, clip).member('label').member('textWidth').op(0x0D).set().label(target)


def set_text(body, clip, column, width, key, *, upper=False):
    passing_clip(body, clip).member('label').const('text')
    value(body, column)
    if upper:
        player_portraits.capitalize(body)
    body.set()
    fit(body, clip, width, key)


def show(body, layout):
    for clip in CLIPS:
        passing_clip(body, clip).const('_visible')
        (body.true() if clip in SHOWN[layout] else body.false()).set()


def find_player(body, column, side, register):
    player_portraits.side_value(body, side).set_reg(SIDE).pop()
    body.reg(SIDE)
    value(body, column).byte(2).reg(THIS).const('FindPlayerByName').call_method().set_reg(register).pop()


def load(body, clip, register, done):
    body.reg(register).set_reg(PLAYER).pop()
    player_portraits.silhouette_if_missing(body, PLAYER, f'{done}_known')
    player_portraits.load(body, lambda: passing_clip(body, clip), PLAYER, VIRTUAL, PATH, done)
    body.label(done)


def choose_layout(body):
    value(body, 1).const('0').eq().jump_if('single')
    for column in (2, 3):
        body.zero().const(' (').one()
        value(body, column).const('indexOf').call_method().less().not_().jump_if('teams')
    body.jump('photos')

    for layout, lower in (('teams', 0), ('photos', PORTRAIT_EXTRA)):
        body.label(layout)
        show(body, layout)
        set_board(body, LEFT, TOP)
        for clip, x in (('home', HOME_X), ('away', AWAY_X)):
            set_clip(body, clip, x=x, y=11 + lower)
            fit(body, clip, 47, layout)
        set_clip(body, 'heading', y=28 + lower)
        if layout == 'photos':
            for column, side, register in ((2, 'HOME', HOME_ID), (3, 'AWAY', AWAY_ID)):
                find_player(body, column, side, register)
            for clip, x, register in (('homePortrait', HOME_X, HOME_ID), ('awayPortrait', AWAY_X, AWAY_ID)):
                set_clip(body, clip, x=x - PHOTO_WIDTH / 2, y=3)
                load(body, clip, register, f'photo_{clip}')
        body.jump('ready')

    body.label('single')
    show(body, 'single')
    for clip in ('playerName', 'playerNameMirrored'):
        set_text(body, clip, 4, SINGLE_NAME_WIDTH, 'single')
    for clip, column, x in (('home', 2, SINGLE_COLUMNS[0]), ('away', 3, SINGLE_COLUMNS[1])):
        set_clip(body, clip, x=x, y=37)
        fit(body, clip, SINGLE_COLUMN_WIDTH, 'single')
        set_text(body, clip + 'Caption', column, SINGLE_COLUMN_WIDTH, 'single', upper=True)
    set_board(body, panels.LEFT, SINGLE_TOP)
    find_player(body, 4, 'HOME', HOME_ID)
    body.zero().reg(HOME_ID).less().jump_if('single_photo')
    find_player(body, 4, 'AWAY', HOME_ID)
    body.zero().reg(HOME_ID).less().not_().jump_if('single_photo')
    set_board(body, panels.RIGHT, SINGLE_TOP)
    body.label('single_photo')
    set_clip(body, 'homePortrait', x=SINGLE_WIDTH - 43, y=(SINGLE_HEIGHT - PHOTO_WIDTH) / 2)
    load(body, 'homePortrait', HOME_ID, 'single_loaded')
    body.label('ready')


def add_mirror_method(code):
    """Only the panel of one player is ever above a name bar."""
    mirrored = 2
    body = code.body()
    passing_clip(body, 'playerNameMirrored').const('_visible').reg(mirrored).set()
    passing_clip(body, 'playerName').const('_visible').reg(mirrored).not_().set()
    body.reg(mirrored).jump_if('mirrored')
    for flipped in (False, True):
        if flipped:
            body.jump('done').label('mirrored')
        columns = [SINGLE_WIDTH - x for x in reversed(SINGLE_COLUMNS)] if flipped else SINGLE_COLUMNS
        for clip, x in zip(('home', 'away'), columns):
            set_clip(body, clip, x=x)
            set_clip(body, clip + 'Caption', x=x)
        set_clip(body, 'homePortrait', x=43 - PHOTO_WIDTH if flipped else SINGLE_WIDTH - 43)
    body.label('done')
    overlays.method(code, 'Mirror', body, args=((mirrored, 'mirrored'),), regs=3)


def class_code(consts):
    code = overlays.start_overlay_class(consts, CLASS)
    add_parse_count(code)
    add_render_count(code)
    player_portraits.add_name_methods(code)
    add_mirror_method(code)
    lifecycle_methods(code)
    update = code.body()
    update.reg(THIS).const('m_needsToShutdown').false().set()
    update.reg(THIS).member('mcClassOverlay').null().eq().not_().jump_if('has_clip')
    update.reg(THIS).const('mcClassOverlay').reg(THIS).set().label('has_clip')
    update.const('|').one().reg(2).const('split').call_method().set_reg(DATA).pop()
    update.reg(THIS).const('_alpha')
    value(update, 0).set()
    update.reg(DATA).member('length').byte(7).less().jump_if('done')
    value(update, 1)
    for column in range(2, 7):
        update.const('|').op(0x47)
        value(update, column).op(0x47)
    update.set_reg(6).pop()
    update.reg(6).reg(THIS).member('signature').eq().jump_if('done')
    update.reg(THIS).const('signature').reg(6).set()
    update.const('off').one().reg(THIS).member('passing').call_named_method_pop('gotoAndStop')
    for name, column, _ in SIDES:
        update.reg(THIS).const(name + 'Raw')
        value(update, column).set()
        update.reg(THIS).const(name + 'Count')
        value(update, column).one().reg(THIS).const('ParseCount').call_method().set()
        passing_clip(update, name).member('label').const('text')
        value(update, column).set()
    for name in ('homeCount', 'awayCount'):
        update.reg(THIS).member(name).null().eq().not_().jump_if('numeric')
    visibility(update, 'passing', False)
    visibility(update, 'legacy', True)
    set_board(update, LEFT, TOP)
    set_legacy(update)
    update.jump('done')

    update.label('numeric')
    visibility(update, 'legacy', False)
    visibility(update, 'passing', True)
    value(update, 4).set_reg(5).pop()
    for prefix in ('cmp_ovr_', 'cmp_over'):
        update.byte(8).zero().byte(2).reg(5).const('substring').call_method().const(prefix).eq().jump_if('localize')
    update.jump('title').label('localize')
    update.reg(5).one().global_().const('ltxt').call_method().set_reg(5).pop().label('title')
    passing_clip(update, 'heading').member('label').const('text').reg(5)
    player_portraits.capitalize(update).set()
    fit(update, 'heading', WIDTH - 16, 'title')
    choose_layout(update)
    update.const('open').one().reg(THIS).member('passing').call_named_method_pop('gotoAndPlay').label('done')
    overlays.method(code, 'Update', update, args=((2, 'sData'),), regs=13)
    return panels.follow_side(overlays.finish_overlay_class(code, CLASS))


def overlay() -> bytes:
    movie, board, package, textures, shapes = build_movie()
    consts = apt.Constants()
    actions = [(package, class_code(consts)), (board, overlays.register_code(consts, FULL))]
    return apt.movie_archive(movie, consts, actions, textures, shapes)
