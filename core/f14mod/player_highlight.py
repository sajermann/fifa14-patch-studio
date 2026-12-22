"""Player highlight (X094) on the side of the player's team, above the name plate.

Fields: opacity, player ID, name, role, position, team asset ID, team name, special crest flag.
A message about a coach comes without the player ID, role and position: the crest takes the photo's place.
"""
from . import apt, overlays, panels, player_portraits
from .overlays import lifecycle_methods


CLASS = 'overlay_side_player_highlight'
FULL = f'game.overlays.{CLASS}'
PATHS = [f'data/ui/game/overlays/overlay_{style * 1000 + 94}.big' for style in (0, *range(2, 9))]
WIDTH, HEIGHT, PAD = panels.WIDTH, 48, 7
TOP = panels.BOTTOM - HEIGHT
TEXTS = (('player', 18, 15, overlays.WHITE), ('detail', 35, 12, overlays.CLOCK_GREY))
TEXT_X, TEXT_WIDTH = 14, WIDTH - 43 - 14 - 6
CREST_SCALE = 12
THIS, DATA, FIELD, PLAYER, ASSET, VIRTUAL, PATH = 1, 3, 4, 5, 6, 7, 8


def build_movie():
    movie = apt.Movie()
    package = movie.sprite(frames=0)
    builder = panels.Builder(movie, WIDTH)
    texture = overlays.panel_background((256, 128), (PAD, PAD, WIDTH + PAD, HEIGHT + PAD))
    board = [apt.Place(1, builder.shape(texture), -PAD, -PAD)]
    for layout, mirrored in panels.LAYOUTS.items():
        content = [apt.Place(depth, builder.label(size, color, mirrored), builder.x(TEXT_X, mirrored), y, name=name)
                   for depth, (name, y, size, color) in enumerate(TEXTS, start=1)]
        content.append(builder.photo((HEIGHT - panels.PHOTO) / 2, mirrored, len(content) + 1))
        board.append(apt.Place(len(board) + 1, movie.sprite(content), name=layout))
    board = movie.sprite(board)
    movie.root_items = [apt.Place(1, board, panels.LEFT, TOP, name='mcClassOverlay')]
    movie.exports = [(FULL, board), (FULL, board), (f'__Packages.{FULL}', package)]
    return movie, board, package, builder.textures, builder.shapes


def value(body, column):
    return body.reg(DATA).num(column).get()


def class_code(consts):
    code = overlays.start_overlay_class(consts, CLASS)
    lifecycle_methods(code)
    player_portraits.add_side_method(code)
    panels.add_mirror_method(code)
    update = code.body()
    update.reg(THIS).const('m_needsToShutdown').false().set()
    update.reg(THIS).member('mcClassOverlay').null().eq().not_().jump_if('has_clip')
    update.reg(THIS).const('mcClassOverlay').reg(THIS).set().label('has_clip')
    update.const('|').one().reg(2).const('split').call_method().set_reg(DATA).pop()
    update.reg(THIS).const('_alpha')
    value(update, 0).set()
    update.reg(DATA).member('length').byte(7).less().jump_if('done')
    value(update, 1)
    for column in (2, 4, 5, 6):
        update.const('|').op(0x47)
        value(update, column).op(0x47)
    update.set_reg(FIELD).pop()
    update.reg(FIELD).reg(THIS).member('signature').eq().jump_if('done')
    update.reg(THIS).const('signature').reg(FIELD).set()

    value(update, 6).set_reg(FIELD).pop()
    value(update, 4).const('').eq().jump_if('team_only')
    value(update, 4).const('  ').op(0x47)
    value(update, 6).op(0x47).set_reg(FIELD).pop().label('team_only')
    panels.set_text(update, ('player',), lambda: value(update, 2), TEXT_WIDTH)
    panels.set_text(update, ('detail',), lambda: update.reg(FIELD), TEXT_WIDTH)

    value(update, 5).to_number().set_reg(ASSET).pop()
    update.zero().set_reg(PLAYER).pop()
    overlays.blank_checks(update, lambda: value(update, 1), 'player_ready')
    value(update, 1).to_number().set_reg(PLAYER).pop().label('player_ready')
    panels.setting(update.reg(THIS), '_x', panels.LEFT)
    update.reg(ASSET).reg(PLAYER).byte(2).reg(THIS).const('IsAwaySide').call_method().not_().jump_if('placed')
    panels.setting(update.reg(THIS), '_x', panels.RIGHT)
    update.label('placed')
    panels.set_visible(update, 'portrait', update.false)
    update.zero().reg(PLAYER).less().not_().jump_if('coach')
    panels.load_photo(update, ('portrait',), PLAYER, VIRTUAL, PATH)
    update.jump('done').label('coach')
    update.zero().reg(ASSET).less().not_().jump_if('done')
    for layout in panels.LAYOUTS:
        for prop in ('_xscale', '_yscale'):
            panels.member(update, layout, 'portrait').const(prop).byte(CREST_SCALE).set()
        update.reg(ASSET).const('crest').byte(2).global_().const('getArtAssetPath').call_method().one()
        panels.member(update, layout, 'portrait').call_named_method_pop('setImage')
    panels.set_visible(update, 'portrait', update.true)
    update.label('done')
    overlays.method(code, 'Update', update, args=((2, 'sData'),), regs=9)
    return panels.follow_side(overlays.finish_overlay_class(code, CLASS))


def overlay() -> bytes:
    movie, board, package, textures, shapes = build_movie()
    consts = apt.Constants()
    actions = [(package, class_code(consts)), (board, overlays.register_code(consts, FULL))]
    return apt.movie_archive(movie, consts, actions, textures, shapes)
