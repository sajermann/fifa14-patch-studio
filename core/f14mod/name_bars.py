"""The controlled player's name bars (overlays 1 = left, 9 = right) in the custom panel style, with the team crest.

What the game sends, fields split on '|':
  17/18 fields (new player): 0 stamina, 1 short-term drain, 4 shot power, 5 booked, 6 injury, 8 name, 11 shirt number,
        12 team ID, 13 voice chat, 14 power target, 15 power opacity, 16 kit name
  10: 0, 1, 4, 5, 6 as above, 7 voice chat, 8 power target, 9 power opacity
   8: 0, 1, 4 as above, 5 voice chat, 6 power target, 7 power opacity
   3: rating shown, rating, previous rating   2: power opacity   1: opacity, which the original bar also overrides

Each bar publishes the team it shows, because the game swaps the bars with the attacking direction.
"""
from PIL import Image, ImageDraw

from . import apt, overlays, panels, player_portraits
from .overlays import lifecycle_methods, visibility

WIDTH, HEIGHT, PAD = panels.WIDTH, 44, 7
TOP = 634
PATHS = {False: 'data/ui/game/overlays/overlay_1.big', True: 'data/ui/game/overlays/overlay_9.big'}
CREST_SCALE = 0.12
COLUMN = 174  # the stamina and power bars and the name line
NAME_Y, STAMINA_Y, POWER_Y, POWER_H = 15, 28, 34, 4
NUMBER_WIDTH, INJURY_WIDTH = 23, 17
YELLOW = apt.rgba(250, 210, 60)
POWER_COLORS = (('powerLow', (106, 200, 120)), ('powerMid', (240, 200, 70)), ('powerHigh', (226, 74, 66)))
THIS, DATA, FIELD, LENGTH = 1, 3, 4, 5
PLAYER_LENGTHS = (17, 18)


def class_name(right):
    return f"overlay_custom_name_bar_{'right' if right else 'left'}"


def drawn(size, paint):
    scale = overlays.SS
    canvas = Image.new('RGBA', (size[0] * scale, size[1] * scale))
    paint(ImageDraw.Draw(canvas), scale)
    return canvas.resize(size, Image.Resampling.LANCZOS)


def strip(height, color, width=COLUMN):
    """A bar whose left edge is its origin, so that _xscale fills it."""
    texture = Image.new('RGBA', (256, 8))
    texture.paste(color, (0, 0, width, height))
    return texture


def polygon(size, *shapes, color=(237, 239, 242, 255)):
    return drawn(size, lambda draw, s: [draw.polygon([(x * s, y * s) for x, y in points], fill=color)
                                        for points in shapes])


def injury_texture():
    def paint(draw, s):
        draw.rounded_rectangle([1 * s, 1 * s, 13 * s, 13 * s], radius=3 * s, fill=(237, 239, 242, 255))
        for box in ((5.6, 2.8, 8.4, 11.2), (2.8, 5.6, 11.2, 8.4)):
            draw.rectangle([v * s for v in box], fill=(222, 55, 60, 255))
    return drawn((16, 16), paint)


def build_movie(right):
    movie = apt.Movie()
    textures, shapes = {}, {}
    package = movie.sprite(frames=0)
    font = movie.font('Arial')

    def sprite(texture, x=0, y=0):
        image = movie.image()
        shape = movie.shape(image, *texture.size)
        textures[image] = texture
        shapes[shape] = (image, *texture.size)
        return movie.sprite([apt.Place(1, shape, x, y)])

    def label(size, color, width, align):
        """Text growing from the sprite's origin: rightwards (0), leftwards (1) or centred on it (2)."""
        char = movie.text(font, width, size + 12, size, color, align=align)
        x = {0: 2, 1: 2 - width, 2: overlays.text_left(0, width)}[align]
        return movie.sprite([apt.Place(1, char, x, overlays.text_top(0, size), name='label')])

    column = 10 if right else WIDTH - 10 - COLUMN
    edge = column + COLUMN if right else column  # the end of the column beside the crest
    inward = -1 if right else 1
    align = 1 if right else 0
    items = []

    def place(into, char, x, y, name=None, scale=1.0):
        into.append(apt.Place(len(into) + 1, char, x, y, scale=scale, name=name))

    background = overlays.panel_background((256, 64), (PAD, PAD, PAD + WIDTH, PAD + HEIGHT))
    place(items, sprite(background), -PAD, -PAD)
    crest = 256 * CREST_SCALE
    place(items, movie.imported(player_portraits.LOADER, 'ImageLoader'), WIDTH - 8 - crest if right else 8,
          (HEIGHT - crest) / 2, 'crest', CREST_SCALE)
    place(items, label(14, overlays.CLOCK_GREY, 60, align), edge, NAME_Y, 'number')
    for name, color in (('player', overlays.WHITE), ('bookedPlayer', YELLOW)):
        place(items, label(16, color, 500, align), edge + inward * NUMBER_WIDTH, NAME_Y, name)
    place(items, sprite(injury_texture()), column - 1 if right else column + COLUMN - 13, NAME_Y - 7, 'injury')

    place(items, sprite(strip(2, (255, 255, 255, 45))), column, STAMINA_Y)
    for name, color in (('staminaTotal', (150, 156, 166, 255)), ('stamina', (92, 178, 236, 255)),
                        ('staminaLow', (226, 74, 66, 255))):
        place(items, sprite(strip(2, color)), column, STAMINA_Y, name)

    power = []
    place(power, sprite(strip(POWER_H, (255, 255, 255, 45))), 0, 0)
    for name, color in POWER_COLORS:
        place(power, sprite(strip(POWER_H, (*color, 255))), 0, 0, name)
    marks = Image.new('RGBA', (256, 8))
    for quarter in (1, 2, 3):
        marks.paste((16, 19, 25, 190), (round(COLUMN * quarter / 4), 0, round(COLUMN * quarter / 4) + 1, POWER_H))
    place(power, sprite(marks), 0, 0)
    target = polygon((8, 16), ((0, 0), (8, 0), (4, 4)), ((0, 10), (8, 10), (4, 6)))
    place(power, sprite(target, -4, -3), 0, 0, 'target')
    place(items, movie.sprite(power), column, POWER_Y, 'power')

    speaker = polygon((16, 16), ((1, 5), (4, 5), (8, 1), (8, 13), (4, 9), (1, 9)), ((10, 4), (12, 3), (12, 11), (10, 10)))
    place(items, sprite(speaker), 2 if right else WIDTH - 16, -16, 'voice')

    rating = []
    place(rating, sprite(overlays.panel_background((64, 64), (PAD, PAD, PAD + 44, PAD + HEIGHT))), -PAD, -PAD)
    place(rating, label(16, overlays.WHITE, 60, 2), 22, 24, 'value')
    for name, points, color in (('up', ((4, 0), (8, 6), (0, 6)), (106, 200, 120, 255)),
                                ('down', ((0, 0), (8, 0), (4, 6)), (226, 74, 66, 255))):
        place(rating, sprite(polygon((8, 8), points, color=color)), 18, 6 if name == 'up' else 34, name)
    place(items, movie.sprite(rating), -50 if right else WIDTH + 6, 0, 'rating')

    board = movie.sprite(items)
    full = f'game.overlays.{class_name(right)}'
    movie.root_items = [apt.Place(1, board, panels.RIGHT if right else panels.LEFT, TOP,
                                  name='mcClassOverlay')]
    movie.exports = [(full, board), (full, board), (f'__Packages.{full}', package)]
    return movie, board, package, textures, shapes


def value(body, column):
    return body.reg(DATA).num(column).get()


def clip(body, *path):
    body.reg(THIS)
    for name in path:
        body.member(name)
    return body


def show_if(body, condition, *path):
    clip(body, *path).const('_visible')
    condition()
    body.set()


def nonzero(body, column):
    """True for any number except 0, which is how the original icons read the field."""
    value(body, column).to_number().zero().eq().not_()


def bar_methods(code):
    # SetScale(clip, percent): a scale of 0 may not come back, so an empty bar is hidden instead.
    target, percent = 2, 3
    scale = code.body()
    scale.zero().reg(percent).less().jump_if('some')
    scale.reg(target).const('_visible').false().set().jump('done')
    scale.label('some').byte(100).reg(percent).less().not_().jump_if('in_range')
    scale.byte(100).set_reg(percent).pop().label('in_range')
    scale.reg(target).const('_xscale').reg(percent).set()
    scale.reg(target).const('_visible').true().set().label('done')
    overlays.method(code, 'SetScale', scale, args=((target, 'target'), (percent, 'percent')), regs=4)

    total, short = 2, 3
    stamina = code.body()
    stamina.reg(total).reg(short).op(0x0B).set_reg(short).pop()
    stamina.reg(total)
    clip(stamina, 'staminaTotal').byte(2).reg(THIS).call_named_method_pop('SetScale')
    for name in ('stamina', 'staminaLow'):
        stamina.reg(short)
        clip(stamina, name).byte(2).reg(THIS).call_named_method_pop('SetScale')
    # The game's own rule: red at 20% or less of what the player still has.
    stamina.reg(total).const('0.2').to_number().op(0x0C).reg(short).less().not_().jump_if('done')
    clip(stamina, 'staminaLow').const('_visible').false().set().label('done')
    overlays.method(code, 'SetStamina', stamina, args=((total, 'total'), (short, 'drain')), regs=4)

    amount = 2
    power = code.body()
    power.zero().reg(amount).less().jump_if('show')
    visibility(power, 'power', False)
    power.jump('done').label('show')
    for name, _ in POWER_COLORS:
        clip(power, 'power', name).const('_visible').false().set()
    for (name, _), limit in zip(POWER_COLORS, (60, 85, None)):
        if limit:
            power.num(limit).reg(amount).less().jump_if(f'over_{name}')
        power.reg(amount)
        clip(power, 'power', name).byte(2).reg(THIS).call_named_method_pop('SetScale')
        power.jump('scaled').label(f'over_{name}')
    power.label('scaled')
    visibility(power, 'power', True)
    power.label('done')
    overlays.method(code, 'SetPower', power, args=((amount, 'amount'),), regs=3)

    position = 2
    aim = code.body()
    clip(aim, 'power', 'target').const('_visible').reg(position).zero().less().not_().set()
    clip(aim, 'power', 'target').const('_x').reg(position).const(str(COLUMN / 100)).to_number().op(0x0C).set()
    overlays.method(code, 'SetTarget', aim, args=((position, 'position'),), regs=3)

    # The name, or the shorter kit name when it does not fit, squeezed into the line if it is still too long.
    text, kit, space = range(2, 5)
    fit = code.body()
    for field in ('player', 'bookedPlayer'):
        clip(fit, field).const('_xscale').byte(100).set()
        clip(fit, field, 'label').const('text').reg(text).set()
        fit.reg(space)
        clip(fit, field, 'label').member('textWidth').less().not_().jump_if(f'done_{field}')
        overlays.blank_checks(fit, lambda: fit.reg(kit), f'squeeze_{field}')
        clip(fit, field, 'label').const('text').reg(kit).set()
        fit.reg(space)
        clip(fit, field, 'label').member('textWidth').less().not_().jump_if(f'done_{field}')
        fit.label(f'squeeze_{field}')
        clip(fit, field).const('_xscale').reg(space).byte(100).op(0x0C)
        clip(fit, field, 'label').member('textWidth').op(0x0D).set().label(f'done_{field}')
    overlays.method(code, 'SetName', fit, args=((text, 'text'), (kit, 'kit'), (space, 'space')), regs=5)

    team = 2
    crest = code.body()
    crest.reg(team).reg(THIS).member('team').eq().jump_if('done')
    crest.reg(THIS).const('team').reg(team).set()
    visibility(crest, 'crest', False)
    crest.zero().reg(team).less().not_().jump_if('done')
    crest.global_().member('Team').member('eAttribute').member('ASSET_ID').one().init_array()
    crest.reg(team).byte(2).global_().member('ION_Team').const('GetAttributes').call_method().member('ASSET_ID')
    crest.const('crest').byte(2).global_().const('getArtAssetPath').call_method()
    crest.one().reg(THIS).member('crest').call_named_method_pop('setImage')
    visibility(crest, 'crest', True)
    crest.label('done')
    overlays.method(code, 'SetTeam', crest, args=((team, 'team'),), regs=3)


def upper(body, column):
    value(body, column).one().global_().member('ION_Localization').const('ToUpperCase').call_method()


def class_code(consts, right):
    name = class_name(right)
    code = overlays.start_overlay_class(consts, name)
    lifecycle_methods(code)
    bar_methods(code)
    update = code.body()
    update.reg(THIS).const('m_needsToShutdown').false().set()
    update.reg(THIS).member('mcClassOverlay').null().eq().not_().jump_if('has_clip')
    update.reg(THIS).const('mcClassOverlay').reg(THIS).set()
    for hidden in ('voice', 'injury', 'power', 'rating', 'crest', 'bookedPlayer'):
        visibility(update, hidden, False)
    update.label('has_clip')
    update.const('|').one().reg(2).const('split').call_method().set_reg(DATA).pop()
    update.reg(DATA).member('length').set_reg(LENGTH).pop()
    update.reg(THIS).const('_alpha').byte(100).set()
    update.reg(LENGTH).byte(2).eq().not_().jump_if('not_opacity')
    clip(update, 'power').const('_alpha')
    value(update, 0).set().jump('done').label('not_opacity')
    update.reg(LENGTH).byte(3).eq().jump_if('rating')
    for length in (8, 10, 17, 18):
        update.reg(LENGTH).byte(length).eq().jump_if('bars')
    update.jump('done')

    update.label('rating')
    show_if(update, lambda: nonzero(update, 0), 'rating')
    clip(update, 'rating', 'value', 'label').const('text')
    value(update, 1).set()
    show_if(update, lambda: (value(update, 2).to_number(), value(update, 1).to_number().less()), 'rating', 'up')
    show_if(update, lambda: (value(update, 1).to_number(), value(update, 2).to_number().less()), 'rating', 'down')
    update.jump('done')

    update.label('bars')
    value(update, 1).to_number()
    value(update, 0).to_number().byte(2).reg(THIS).call_named_method_pop('SetStamina')
    value(update, 4).to_number().one().reg(THIS).call_named_method_pop('SetPower')
    for lengths, voice in (((8,), 5), ((10,), 7), (PLAYER_LENGTHS, 13)):
        for length in lengths:
            update.reg(LENGTH).byte(length).eq().jump_if(f'extras_{voice}')
    for voice in (5, 7, 13):
        update.label(f'extras_{voice}')
        show_if(update, lambda: value(update, voice).const('1').eq(), 'voice')
        value(update, voice + 1).to_number().one().reg(THIS).call_named_method_pop('SetTarget')
        clip(update, 'power').const('_alpha')
        value(update, voice + 2).set()
        update.jump('extras_done')
    update.label('extras_done').reg(LENGTH).byte(8).eq().jump_if('done')

    show_if(update, lambda: nonzero(update, 6), 'injury')
    show_if(update, lambda: value(update, 5).const('1').eq(), 'bookedPlayer')
    show_if(update, lambda: value(update, 5).const('1').eq().not_(), 'player')
    # Keep the current player for the messages that only change the status.
    update.reg(LENGTH).byte(10).eq().jump_if('fit')
    visibility(update, 'rating', False)
    clip(update, 'number', 'label').const('text')
    value(update, 11).set()
    for prop, column in (('playerText', 8), ('kitText', 16)):
        update.reg(THIS).const(prop)
        upper(update, column)
        update.set()
    value(update, 12).to_number().set_reg(FIELD).pop()
    update.reg(FIELD).one().reg(THIS).call_named_method_pop('SetTeam')
    update.global_().const(panels.BAR_TEAM).reg(FIELD).set()
    update.global_().const(panels.BAR_ON_RIGHT)
    (update.true() if right else update.false()).set()
    update.label('fit').const(str(COLUMN - NUMBER_WIDTH - 2)).to_number().set_reg(FIELD).pop()
    nonzero(update, 6)
    update.not_().jump_if('uninjured')
    update.const(str(COLUMN - NUMBER_WIDTH - 2 - INJURY_WIDTH)).to_number().set_reg(FIELD).pop()
    update.label('uninjured')
    update.reg(FIELD).reg(THIS).member('kitText').reg(THIS).member('playerText').byte(3)
    update.reg(THIS).call_named_method_pop('SetName')
    update.label('done')
    overlays.method(code, 'Update', update, args=((2, 'sData'),), regs=6)
    return overlays.finish_overlay_class(code, name)


def overlay(right) -> bytes:
    movie, board, package, textures, shapes = build_movie(right)
    consts = apt.Constants()
    register = overlays.register_code(consts, f'game.overlays.{class_name(right)}')
    return apt.movie_archive(movie, consts, [(package, class_code(consts, right)), (board, register)], textures, shapes)
