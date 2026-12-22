"""The app's own in-match scoreboard (game patch "custom_scoreboard"): crest, score, crest | clock, with the aggregate
of a two-legged tie under it and the added time beside it, in place of the game's scoreboards.

Everything is written here (f14mod.apt): the movie, its ActionScript class and the textures; nothing comes from the
game's files. What the game sends to a scoreboard - Update(sData), fields split on '|':
  11+ fields (initialisation): 0 clock, 1/4 away/home name, 2/5 away/home score, 3/6 away/home aggregate ('-1' or
          '' when there is none), 8 added time, 9/10 away/home team id
  1 field: clock   2: away, home score   3: added time in 1 or 2   4: alpha (the game fades it near the ball)
Crests: _global.ION_Team.GetAttributes(team, [Team.eAttribute.ASSET_ID]).ASSET_ID, then
_global.getArtAssetPath("crest", id) into an ImageLoader (imported from the game's shared controls), so the game
draws each team's own crest.

The same file replaces overlay_2002 .. overlay_8002, the scoreboards of the game's seven broadcast styles.
The setting also enables the panels in the same style: cards, substitution, comparisons, player highlight and the
controlled player's name bars (see panels.py).
"""
from PIL import Image, ImageDraw, ImageFilter

from .apt import (Code, Constants, Movie, Place, PRELOAD_GLOBAL, PRELOAD_SUPER, PRELOAD_THIS, SUPPRESS_ARGUMENTS,
                  SUPPRESS_SUPER, SUPPRESS_THIS, movie_archive, rgba)

CLASS = 'overlay_minimal'
FULL = f'game.overlays.{CLASS}'
SCOREBOARD_PATHS = [f'data/ui/game/overlays/overlay_{p}002.big' for p in range(2, 9)]
SS = 4  # supersampling for the textures

# ------------------------------------------------------------------ layout (1280 x 720 movie, screen pixels)
PILL = (40, 30, 282, 70)
MID = (PILL[1] + PILL[3]) / 2
BAR_AT = (32, 22)  # where the 512 x 64 bar texture is drawn
HOME_CREST_CX, AWAY_CREST_CX = 65, 169
HOME_SCORE_CX, AWAY_SCORE_CX = 101, 133
DASH_CX = (HOME_SCORE_CX + AWAY_SCORE_CX) / 2
DIVIDER_X = 194
CLOCK_CX = 238
CREST = 25.6  # the 256 px crest at 0.1
CREST_SHIFT = (-3.0, -0.3)  # measured in the game: the loader draws the crest this much off its box
ET_AT = (288, 34)  # added-time badge (32 x 32), right of the bar
AGG_AT = (64, 74)  # aggregate pill (106 x 24) under the scores
AGG_W, AGG_H = 106, 24
FILL = (16, 19, 25, 200)  # bar colour, a little transparent

WHITE = rgba(237, 239, 242)
CLOCK_GREY = rgba(201, 206, 214)
DARK = rgba(26, 29, 34)
LABEL_GREY = rgba(150, 156, 166)


def text_left(center_x, width):
    """Left of a text box centred on center_x (the box spans x - 2 .. x + width - 2)."""
    return center_x - width / 2 + 2


def text_top(center_y, size):
    """Top of a text box whose digits are centred on center_y (measured: centre = top + 0.52 x size)."""
    return center_y - 0.52 * size


# ------------------------------------------------------------------ textures

def rounded(size, box, radius, fill):
    w, h = size
    layer = Image.new('RGBA', (w * SS, h * SS), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle([v * SS for v in box], radius * SS, fill=fill)
    return layer.resize(size, Image.LANCZOS)


def panel_background(size, box) -> Image.Image:
    """The rounded fill and shadow shared by the custom broadcast panels."""
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    shadow = rounded(size, (box[0], box[1] + 2, box[2], box[3] + 2), 10, (0, 0, 0, 60)).filter(
        ImageFilter.GaussianBlur(3))
    img.alpha_composite(shadow)
    img.alpha_composite(rounded(size, box, 10, FILL))
    return img


def bar_texture() -> Image.Image:
    size = (512, 64)
    ox, oy = BAR_AT
    box = (PILL[0] - ox, PILL[1] - oy, PILL[2] - ox, PILL[3] - oy)
    img = panel_background(size, box)
    mid = MID - oy
    img.alpha_composite(rounded(size, (DIVIDER_X - ox, box[1] + 10, DIVIDER_X - ox + 1, box[3] - 10), 0,
                                (255, 255, 255, 40)))
    cx = DASH_CX - ox
    img.alpha_composite(rounded(size, (cx - 3, mid - 1, cx + 3, mid + 1), 1, (255, 255, 255, 120)))
    return img


def badge_texture() -> Image.Image:
    return rounded((32, 32), (1, 1, 31, 31), 6, (237, 239, 242, 255))


def agg_texture() -> Image.Image:
    img = Image.new('RGBA', (128, 32), (0, 0, 0, 0))
    img.alpha_composite(rounded((128, 32), (0, 0, AGG_W, AGG_H), 7, FILL))
    cx, cy = 76, AGG_H / 2
    img.alpha_composite(rounded((128, 32), (cx - 2.5, cy - 0.75, cx + 2.5, cy + 0.75), 0.75, (255, 255, 255, 110)))
    return img


# ------------------------------------------------------------------ movie

def build_movie():
    m = Movie()
    bar_img = m.image(); bar = m.shape(bar_img, 512, 64)
    badge_img = m.image(); badge = m.shape(badge_img, 32, 32)
    agg_img = m.image(); agg_bg = m.shape(agg_img, 128, 32)
    font = m.font('Arial')
    score = m.text(font, 70, 33, 22, WHITE, align=2)
    clock = m.text(font, 70, 30, 18, CLOCK_GREY, align=2)
    et_txt = m.text(font, 32, 24, 16, DARK, align=2)
    agg_num = m.text(font, 24, 22, 15, WHITE, align=2)
    agg_label = m.text(font, 36, 18, 11, LABEL_GREY, align=2)
    loader = m.imported('external/ion_sports07/components/stdControls', 'ImageLoader')

    et = m.sprite([Place(1, badge), Place(2, et_txt, text_left(16, 32), text_top(16, 16), name='txt')])
    agg = m.sprite([
        Place(1, agg_bg),
        Place(2, agg_label, text_left(22, 36), text_top(AGG_H / 2, 11), name='label'),
        Place(3, agg_num, text_left(62, 24), text_top(AGG_H / 2, 15), name='homeAgg'),
        Place(4, agg_num, text_left(90, 24), text_top(AGG_H / 2, 15), name='awayAgg'),
    ])
    crest_y = MID - CREST / 2 + CREST_SHIFT[1]
    board = m.sprite([
        Place(1, bar, *BAR_AT),
        Place(2, loader, HOME_CREST_CX - CREST / 2 + CREST_SHIFT[0], crest_y, 0.1, name='homeCrest'),
        Place(3, loader, AWAY_CREST_CX - CREST / 2 + CREST_SHIFT[0], crest_y, 0.1, name='awayCrest'),
        Place(4, score, text_left(HOME_SCORE_CX, 70), text_top(MID, 22), name='homeScore'),
        Place(5, score, text_left(AWAY_SCORE_CX, 70), text_top(MID, 22), name='awayScore'),
        Place(6, clock, text_left(CLOCK_CX, 70), text_top(MID, 18), name='clock'),
        Place(7, et, *ET_AT, name='et'),
        Place(8, agg, *AGG_AT, name='agg'),
    ])
    package = m.sprite(frames=0)
    m.root_items.append(Place(1, board, name='mcClassOverlay'))
    m.exports += [(FULL, board), (FULL, board), (f'__Packages.{FULL}', package)]
    textures = {bar_img: bar_texture(), badge_img: badge_texture(), agg_img: agg_texture()}
    shapes = {bar: (bar_img, 512, 64), badge: (badge_img, 32, 32), agg_bg: (agg_img, 128, 32)}
    return m, board, package, textures, shapes


# ------------------------------------------------------------------ ActionScript

THIS, SECOND = 1, 2  # registers: r1 = this, r2 = _global / super / first argument (see each function)
METHOD = PRELOAD_THIS | SUPPRESS_ARGUMENTS | SUPPRESS_SUPER  # r1 = this


def method(code, name, body, *, args=(), regs=2, flags=METHOD):
    code.reg(2).const(name).function(body, args=args, regs=regs, flags=flags).set()


def lifecycle_methods(code):
    remove = code.body()
    remove.reg(THIS).const('signature').const('').set()
    remove.reg(THIS).const('m_needsToShutdown').true().set()
    remove.zero().reg(THIS).call_named_method_pop('Shutdown')
    method(code, 'Remove', remove)
    shutdown = code.body()
    shutdown.reg(THIS).member('m_needsToShutdown').not_().jump_if('keep')
    shutdown.zero().reg(2).call_named_method_pop('Shutdown').jump('done')
    shutdown.label('keep').reg(THIS).const('_alpha').zero().set().label('done')
    method(code, 'Shutdown', shutdown, regs=3, flags=PRELOAD_THIS | SUPPRESS_ARGUMENTS | PRELOAD_SUPER)


def visibility(body, panel, visible):
    body.reg(THIS).member(panel).const('_visible')
    (body.true() if visible else body.false()).set()


def blank_checks(c: Code, push_value, target: str):
    """Jump to target when the value is '', ' ', '  ' or undefined."""
    for blank in ('', ' ', '  '):
        push_value(); c.const(blank).eq().jump_if(target)
    push_value(); c.undefined().eq().jump_if(target)


def start_overlay_class(consts: Constants, class_name: str) -> Code:
    """Declare a BaseOverlay subclass with its prototype in register 2. Skip existing classes via 'done'."""
    c = Code(consts)
    # _global.game.overlays exists
    for parent, name in ((None, 'game'), ('game', 'overlays')):
        skip = f'has_{name}'
        c.global_()
        if parent:
            c.member(parent)
        c.member(name).not_().not_().jump_if(skip)
        c.global_()
        if parent:
            c.member(parent)
        c.const(name).zero().const('Object').new_object().set()
        c.label(skip)
    c.global_().member('game').member('overlays').member(class_name).not_().not_().jump_if('done')

    # constructor: super(); super.Initialize(name, true, true)
    ctor = c.body()
    ctor.zero().reg(1).undefined().call_method_pop()
    ctor.true().true().const(f'game.overlays.{class_name}').byte(3).reg(1).call_named_method_pop('Initialize')
    c.var('game').member('overlays').const(class_name)
    c.function(ctor, regs=2, flags=SUPPRESS_THIS | SUPPRESS_ARGUMENTS | PRELOAD_SUPER)
    c.set_reg(1).set()
    c.var('game').member('overlays').member(class_name).var('game').member('overlays').member('BaseOverlay').extends()
    c.reg(1).member('prototype').set_reg(2).pop()
    return c


def finish_overlay_class(code: Code, name: str) -> Code:
    code.reg(2).const('m_needsToShutdown').false().set()
    code.one().null().var('game').member('overlays').member(name).member('prototype').byte(3)
    code.const('ASSetPropFlags').call_function().pop()
    return code.label('done').end()


def class_code(consts: Constants) -> Code:
    c = start_overlay_class(consts, CLASS)

    def method(name, body, **kw):
        c.reg(2).const(name)
        c.function(body, **kw)
        c.set()

    # Update(sData): r1 this, r2 sData
    u = c.body()
    u.reg(THIS).const('m_needsToShutdown').false().set()
    u.reg(THIS).member('mcClassOverlay').undefined().eq().not_().jump_if('has_mc')
    u.reg(THIS).const('mcClassOverlay').reg(THIS).set()
    u.label('has_mc')
    u.reg(THIS).const('arrData').const('|').one().reg(2).const('split').call_method().set()
    u.reg(THIS).const('updateType').reg(THIS).member('arrData').member('length').set()
    u.reg(THIS).member('updateType').byte(11).less().jump_if('update')
    u.zero().reg(THIS).call_named_method_pop('SetText').jump('end')
    u.label('update')
    for n, fn in ((1, 'SetTime'), (2, 'SetScore'), (3, 'SetET'), (4, 'SetAlpha')):
        u.reg(THIS).member('updateType').num(n).eq().not_().jump_if(f'not_{n}')
        u.zero().reg(THIS).call_named_method_pop(fn).jump('end')
        u.label(f'not_{n}')
    u.label('end')
    method('Update', u, args=((2, 'sData'),), regs=3, flags=METHOD)

    # SetText (initialisation): r1 this, r2 _global, r3 arrData
    t = c.body()
    t.reg(THIS).member('arrData').set_reg(3).pop()
    t.reg(THIS).member('homeScore').const('text').reg(3).byte(5).get().set()
    t.reg(THIS).member('awayScore').const('text').reg(3).byte(2).get().set()
    t.reg(THIS).member('clock').const('text').reg(3).zero().get().set()
    # aggregate: shown when field 3 is a number >= 0
    t.reg(3).byte(3).get().const('').eq().jump_if('no_agg')
    t.reg(3).byte(3).get().to_number().zero().less().jump_if('no_agg')
    t.reg(THIS).member('agg').member('label').const('text').const('AGG').one().reg(2).const('ltxt').call_method().set()
    t.reg(THIS).member('agg').member('homeAgg').const('text').reg(3).byte(6).get().set()
    t.reg(THIS).member('agg').member('awayAgg').const('text').reg(3).byte(3).get().set()
    t.reg(THIS).member('agg').const('_visible').true().set().jump('agg_done')
    t.label('no_agg')
    t.reg(THIS).member('agg').const('_visible').false().set()
    t.label('agg_done')
    t.reg(3).byte(8).get().one().reg(THIS).call_named_method_pop('ShowET')
    for field, name in ((10, 'homeCrest'), (9, 'awayCrest')):
        t.reg(2).member('Team').member('eAttribute').member('ASSET_ID').one().init_array()
        t.reg(3).byte(field).get().byte(2).reg(2).const('ION_Team').get()
        t.const('GetAttributes').call_method().member('ASSET_ID')
        t.const('crest').byte(2).reg(2).const('getArtAssetPath').call_method()
        t.one().reg(THIS).member(name).call_named_method_pop('setImage')
    method('SetText', t, regs=4, flags=METHOD | PRELOAD_GLOBAL)

    # ShowET(value): r1 this, r2 value
    e = c.body()
    blank_checks(e, lambda: e.reg(2), 'hide')
    e.reg(THIS).member('et').member('txt').const('text').reg(2).set()
    e.reg(THIS).member('et').const('_visible').true().set().jump('end')
    e.label('hide')
    e.reg(THIS).member('et').const('_visible').false().set()
    e.label('end')
    method('ShowET', e, args=((2, 'value'),), regs=3, flags=METHOD)

    s = c.body()
    s.reg(THIS).member('clock').const('text').reg(THIS).member('arrData').zero().get().set()
    method('SetTime', s, regs=2, flags=METHOD)

    s = c.body()
    s.reg(THIS).member('homeScore').const('text').reg(THIS).member('arrData').one().get().set()
    s.reg(THIS).member('awayScore').const('text').reg(THIS).member('arrData').zero().get().set()
    method('SetScore', s, regs=2, flags=METHOD)

    s = c.body()  # added time: field 2, else field 1
    blank_checks(s, lambda: s.reg(THIS).member('arrData').byte(2).get(), 'first')
    s.reg(THIS).member('arrData').byte(2).get().one().reg(THIS).call_named_method_pop('ShowET').jump('end')
    s.label('first')
    s.reg(THIS).member('arrData').one().get().one().reg(THIS).call_named_method_pop('ShowET')
    s.label('end')
    method('SetET', s, regs=2, flags=METHOD)

    s = c.body()
    s.reg(THIS).const('_alpha').reg(THIS).member('arrData').zero().get().set()
    method('SetAlpha', s, regs=2, flags=METHOD)

    s = c.body()
    s.reg(THIS).const('m_needsToShutdown').true().set()
    s.zero().reg(THIS).call_named_method_pop('Shutdown')
    method('Remove', s, regs=2, flags=METHOD)

    s = c.body()  # r1 this, r2 super
    s.reg(THIS).member('m_needsToShutdown').not_().jump_if('keep')
    s.zero().reg(2).call_named_method_pop('Shutdown').jump('end')
    s.label('keep')
    s.reg(THIS).const('_alpha').byte(100).set()
    s.label('end')
    method('Shutdown', s, regs=3, flags=PRELOAD_THIS | SUPPRESS_ARGUMENTS | PRELOAD_SUPER)

    for name, value in (('INITIALIZE_ID', 11), ('SET_TIME', 1), ('SET_SCORE', 2), ('SET_ET', 3), ('SET_ALPHA', 4)):
        c.reg(1).const(name).num(value).set()
    c.reg(2).const('m_needsToShutdown').false().set()
    c.one().null().var('game').member('overlays').member(CLASS).member('prototype').byte(3)
    c.const('ASSetPropFlags').call_function().pop()
    c.label('done')
    c.end()
    return c


def register_code(consts: Constants, full_name: str = FULL) -> Code:
    c = Code(consts)
    c.var(full_name).const(full_name).byte(2).var('Object').call_named_method_pop('registerClass').end()
    return c


def scoreboard() -> bytes:
    """The scoreboard file (a BIG4 archive), the same for the seven broadcast styles."""
    m, board, package, textures, shapes = build_movie()
    consts = Constants()
    actions = [(package, class_code(consts)), (board, register_code(consts))]
    return movie_archive(m, consts, actions, textures, shapes)
