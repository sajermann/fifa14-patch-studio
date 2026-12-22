"""The compact in-match card and injury notices (X072), with the player's photo, on the side of the player's team."""
from PIL import Image, ImageDraw

from . import apt, overlays, panels, player_portraits
from .overlays import lifecycle_methods, visibility

CLASS = 'overlay_side_card_portrait'
FULL = f'game.overlays.{CLASS}'
PATHS = [f'data/ui/game/overlays/overlay_{style * 1000 + 72}.big' for style in (0, *range(2, 9))]
WIDTH, HEIGHT, NOTE_HEIGHT = panels.WIDTH, 40, 54
PAD = 7
ROW_CENTER = HEIGHT / 2
CARD_TEXTURE_SIZE = (16, 32)
ICONS = {'0': 'injury', '1': 'yellow', '2': 'red', '3': 'secondYellow'}
TEXTS = (('number', 22, 14, overlays.CLOCK_GREY, 34, ROW_CENTER),
         ('player', 128, 15, overlays.WHITE, 58, ROW_CENTER), ('note', 173, 12, overlays.CLOCK_GREY, 14, 41))
THIS, DATA, FIELD, TEAM, PLAYER, VIRTUAL = 1, 3, 4, 5, 6, 7


def card_texture(kind):
    scale = overlays.SS
    size = (16, 20)
    canvas = Image.new('RGBA', (size[0] * scale, size[1] * scale))
    draw = ImageDraw.Draw(canvas)
    yellow, red = (248, 209, 57, 255), (239, 75, 78, 255)

    def draw_card(box, color):
        draw.rounded_rectangle(tuple(v * scale for v in box), radius=scale, fill=color,
                               outline=(255, 255, 255, 155), width=scale)

    if kind == 'secondYellow':
        draw_card((2, 2, 9, 14), yellow)
        draw_card((6, 5, 13, 17), red)
    else:
        draw_card((4, 3, 12, 17), yellow if kind == 'yellow' else red)
    # Pad the finished artwork so the DDS axes are both power-of-two.
    texture = Image.new('RGBA', CARD_TEXTURE_SIZE)
    texture.paste(canvas.resize(size, Image.Resampling.LANCZOS), (0, (CARD_TEXTURE_SIZE[1] - size[1]) // 2))
    return texture


def injury_texture():
    scale = overlays.SS
    canvas = Image.new('RGBA', (16 * scale, 32 * scale))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([v * scale for v in (1, 9, 15, 23)], radius=3 * scale, fill=(237, 239, 242, 255))
    for box in ((6.5, 11, 9.5, 21), (3, 14.5, 13, 17.5)):
        draw.rectangle([v * scale for v in box], fill=(222, 55, 60, 255))
    return canvas.resize(CARD_TEXTURE_SIZE, Image.Resampling.LANCZOS)


def build_movie():
    movie = apt.Movie()
    package = movie.sprite(frames=0)
    builder = panels.Builder(movie, WIDTH)
    backgrounds = [builder.sprite(overlays.panel_background((256, 128), (PAD, PAD, WIDTH + PAD, height + PAD)))
                   for height in (HEIGHT, NOTE_HEIGHT)]
    icons = {name: injury_texture() if name == 'injury' else card_texture(name) for name in ICONS.values()}
    icon_clips = {name: builder.sprite(texture) for name, texture in icons.items()}
    board = [apt.Place(1, backgrounds[0], -PAD, -PAD, name='background'),
             apt.Place(2, backgrounds[1], -PAD, -PAD, name='extendedBackground')]
    for layout, mirrored in panels.LAYOUTS.items():
        content = []
        for name, clip in icon_clips.items():
            width, height = icons[name].size
            content.append(apt.Place(len(content) + 1, clip, builder.x(10, mirrored, width),
                                     ROW_CENTER - height / 2, name=name))
        for name, _, size, color, x, y in TEXTS:
            content.append(apt.Place(len(content) + 1, builder.label(size, color, mirrored), builder.x(x, mirrored), y,
                                     name=name))
        content.append(builder.photo(ROW_CENTER - panels.PHOTO / 2, mirrored, len(content) + 1))
        board.append(apt.Place(len(board) + 1, movie.sprite(content), name=layout))
    board = movie.sprite(board)
    movie.root_items = [apt.Place(1, board, panels.LEFT, panels.BOTTOM - HEIGHT, name='mcClassOverlay')]
    movie.exports = [(FULL, board), (FULL, board), (f'__Packages.{FULL}', package)]
    return movie, board, package, builder.textures, builder.shapes


def value(body, column):
    return body.reg(DATA).num(column).get()


def class_code(consts):
    code = overlays.start_overlay_class(consts, CLASS)
    lifecycle_methods(code)
    player_portraits.add_name_methods(code)
    player_portraits.add_shirt_methods(code)
    player_portraits.add_team_player_method(code)
    panels.add_mirror_method(code)
    update = code.body()
    update.reg(THIS).const('m_needsToShutdown').false().set()
    update.reg(THIS).member('mcClassOverlay').null().eq().not_().jump_if('has_clip')
    update.reg(THIS).const('mcClassOverlay').reg(THIS).set().label('has_clip')
    update.const('|').one().reg(2).const('split').call_method().set_reg(DATA).pop()
    update.reg(THIS).const('_alpha')
    value(update, 0).set()
    update.reg(DATA).member('length').byte(6).less().jump_if('done')
    value(update, 1)
    for column in (3, 4, 5):
        update.const('|').op(0x47)
        value(update, column).op(0x47)
    update.reg(DATA).member('length').byte(7).less().jump_if('card_signature')
    update.const('|').op(0x47)
    value(update, 6).op(0x47)
    update.label('card_signature').set_reg(FIELD).pop()
    update.reg(FIELD).reg(THIS).member('signature').eq().jump_if('done')
    update.reg(THIS).const('signature').reg(FIELD).set()

    update.const('').set_reg(FIELD).pop()
    update.reg(DATA).member('length').byte(7).less().jump_if('no_note')
    value(update, 6).set_reg(FIELD).pop().label('no_note')
    visibility(update, 'background', True)
    visibility(update, 'extendedBackground', False)
    panels.setting(update.reg(THIS), '_y', panels.BOTTOM - HEIGHT)
    overlays.blank_checks(update, lambda: update.reg(FIELD), 'single_line')
    visibility(update, 'background', False)
    visibility(update, 'extendedBackground', True)
    panels.setting(update.reg(THIS), '_y', panels.BOTTOM - NOTE_HEIGHT)
    update.label('single_line')
    for (name, width, *_), push in zip(TEXTS, (lambda: value(update, 4), lambda: value(update, 5),
                                               lambda: update.reg(FIELD))):
        panels.set_text(update, (name,), push, width)
    for event, name in ICONS.items():
        panels.set_visible(update, name, lambda: value(update, 3).const(event).eq())

    value(update, 1).to_number().set_reg(TEAM).pop()
    panels.place_by_team(update, TEAM)
    value(update, 4).to_number()
    value(update, 5).reg(TEAM).byte(3).reg(THIS).const('FindTeamPlayer').call_method().set_reg(PLAYER).pop()
    panels.load_photo(update, ('portrait',), PLAYER, VIRTUAL, FIELD)
    update.label('done')
    overlays.method(code, 'Update', update, args=((2, 'sData'),), regs=8)
    return panels.follow_side(overlays.finish_overlay_class(code, CLASS))


def overlay() -> bytes:
    movie, board, package, textures, shapes = build_movie()
    consts = apt.Constants()
    actions = [(package, class_code(consts)), (board, overlays.register_code(consts, FULL))]
    return apt.movie_archive(movie, consts, actions, textures, shapes)
