"""The line-up (X018): first the list of the starting eleven and the substitutes, then the formation on a pitch with
each player's photo in place of the shirt.

team ID | team | team ID | note | side | formation ID | formation name | featured player ID (-1: none) | name | shirt |
- | fact. The players come from the live line-up and their places from the game's own collision-free formation.
"""
from PIL import Image, ImageDraw

from .. import apt, cards, overlays, player_portraits

from .kit import CENTER, GAP, GREY, WHITE, Panel, animate, appear, crest, fill, grow, number, path, put, translated, value

HEADER_TOP, HEADER_H = 104, 46
BODY_TOP = HEADER_TOP + HEADER_H + GAP
LIST_W, LIST_H, FIELD_W, FIELD_H = 630, 446, 750, 470
LIST_LEFT, FIELD_LEFT = CENTER - LIST_W // 2, CENTER - FIELD_W // 2
IMAGE_COLUMN, IMAGE = 60, 38
STARTERS, USUAL, SHOWN = 11, 18, 23  # the usual bench has 7; a longer list (up to 12) gets closer rows
DISC, FACE, FACE_SCALE = 60, 62, 48  # the photos (128 px) are cut by the disc
PITCH_W, PITCH_H = 540, 350  # where the centres of the photos can be
PITCH_LEFT, PITCH_TOP = CENTER - PITCH_W // 2, BODY_TOP + 38
SPACING, HEIGHT = 17, 22  # room of a player in the game's search for free places, in % of the pitch
NAME_W = 94
SWITCH = 260  # frames the list stays, as in the game's panel
SIDE, TEAM, LINEUP, FIELDS, PLACES, INDEX, PLAYER, INFO, CLIP, VIRTUAL, IMAGE_PATH = range(5, 16)


def pitch_texture():
    """Half a pitch seen from behind the goalkeeper's line, faint enough to stay behind the photos."""
    s = overlays.SS
    layer = Image.new('RGBA', (1024 * s, 512 * s))
    draw = ImageDraw.Draw(layer)
    color, line = (255, 255, 255, 46), 2 * s
    top, bottom = 12, FIELD_H - 12

    def point(x, y):  # x from -1 to 1 across, y from 0 to 1 down
        half = (FIELD_W / 2 - 62) + 42 * y
        return ((FIELD_W / 2 + x * half) * s, (top + (bottom - top) * y) * s)

    def lines(*points, closed=False):
        points = [point(*p) for p in points]
        draw.line(points + points[:1] if closed else points, fill=color, width=line, joint='curve')

    lines((-1, 0), (1, 0), (1, 1), (-1, 1), closed=True)
    lines((-0.56, 0), (-0.56, 0.34), (0.56, 0.34), (0.56, 0))
    lines((-0.26, 0), (-0.26, 0.12), (0.26, 0.12), (0.26, 0))
    x, y = point(0, 1)
    draw.arc([x - 95 * s, y - 70 * s, x + 95 * s, y + 70 * s], 180, 360, fill=color, width=line)
    return layer.resize((1024, 512), Image.LANCZOS)


def disc_texture(ring):
    """The disc behind a photo, or the ring over it, which also covers the hard edge of the cut."""
    s, edge = overlays.SS, 32 - DISC // 2
    layer = Image.new('RGBA', (64 * s, 64 * s))
    look = {'outline': (150, 156, 160, 255), 'width': 2 * s} if ring else {'fill': (255, 255, 255, 30)}
    ImageDraw.Draw(layer).ellipse([edge * s, edge * s, (64 - edge) * s, (64 - edge) * s], **look)
    return layer.resize((64, 64), Image.LANCZOS)


class Lineup(Panel):
    family, name, columns = 18, 'overlay_caption_lineup', 7

    def build(self, stage):
        movie = stage.movie
        for name, left, width, height in (('list', LIST_LEFT, LIST_W, LIST_H), ('field', FIELD_LEFT, FIELD_W, FIELD_H)):
            items = []
            put_in = lambda *a, **kw: stage.put(*a, **kw, into=items)
            put_in(stage.panel(width, height), left, BODY_TOP, 'body')
            put_in(stage.panel(width, HEADER_H, dx=width / 2, marks=(IMAGE_COLUMN,)), CENTER, HEADER_TOP, 'bar')
            middle = HEADER_TOP + HEADER_H / 2
            stage.image(left + IMAGE_COLUMN / 2, middle, IMAGE, 'crest', into=items)
            put_in(stage.text(20), left + IMAGE_COLUMN + 16, middle, 'team')
            put_in(stage.text(20, GREY, 'right'), left + width - 20, middle, 'formation')
            (self.build_list if name == 'list' else self.build_field)(stage, items, put_in)
            stage.put(movie.sprite(items), 0, 0, name)

    @staticmethod
    def build_list(stage, items, put_in):
        booked = stage.sprite(cards.card_texture('yellow'), -8, -16)
        rows = {size: (stage.text(size, GREY, 'right', 60), stage.text(size)) for size in (18, 16)}
        put_in(stage.text(15, GREY), LIST_LEFT + 24, BODY_TOP + 24, 'startersTitle')
        put_in(stage.text(15, GREY), LIST_LEFT + 344, BODY_TOP + 24, 'subsTitle')
        for i in range(SHOWN):
            starter = i < STARTERS
            shirt, label = rows[18 if starter else 16]
            line = []
            stage.put(booked, 12, 0, 'booked', into=line)
            stage.put(shirt, 48, 0, 'shirt', into=line)
            stage.put(label, 58, 0, 'player', into=line)
            x, y = (LIST_LEFT, 60 + 36 * i) if starter else (LIST_LEFT + 320, 60 + 28 * (i - STARTERS))
            put_in(stage.movie.sprite(line), x, BODY_TOP + y, f'row{i}')
        feature = []
        stage.put(stage.loader, 0, 0, 'face', 0.55, into=feature)
        stage.put(stage.text(16), 82, 12, 'player', into=feature)
        fact = stage.movie.text(stage.font, 200, 66, 14, GREY, align=0)
        stage.movie.wrapped.append(fact)
        stage.put(stage.movie.sprite([apt.Place(1, fact, 2, 0, name='label')]), 82, 26, 'fact', into=feature)
        put_in(stage.movie.sprite(feature), LIST_LEFT + 336, BODY_TOP + 284, 'feature')

    @staticmethod
    def build_field(stage, items, put_in):
        put_in(stage.sprite(pitch_texture()), FIELD_LEFT, BODY_TOP, 'pitch')
        player = []
        stage.put(stage.sprite(disc_texture(False), -32, -32), 0, 0, into=player)
        stage.mask_disc(0, 0, DISC - 2, 1, into=player)
        stage.image(0, 0, FACE, 'face', into=player, art=player_portraits.WIDTH)
        stage.put(stage.sprite(disc_texture(True), -32, -32), 0, 0, into=player)
        stage.put(stage.text(14, align='center'), 0, DISC / 2 + 11, 'player', into=player)
        player = stage.movie.sprite(player)
        for i in range(STARTERS):
            put_in(player, CENTER, PITCH_TOP, f'spot{i}')

    # ---- code
    def methods(self, code):
        """Portrait(clip, player): the photo of a player, scaled in place (Virtual Pro photos are twice as big)."""
        clip, player, scale, virtual, image = range(2, 7)
        body = code.body()
        body.reg(player).one().global_().const('gIsThisPlayerTheVirtualPro').call_method().set_reg(virtual).pop()
        body.reg(virtual).not_().jump_if('size_ready')
        body.reg(scale).byte(2).op(0x0D).set_reg(scale).pop().label('size_ready')
        for prop in ('_xscale', '_yscale'):
            body.reg(clip).const(prop).reg(scale).set()
        body.reg(virtual).reg(player).const('heads').byte(3).global_().const('getArtAssetPath').call_method()
        body.set_reg(image).pop()
        overlays.blank_checks(body, lambda: body.reg(image), 'done')
        body.reg(image).one().reg(clip).call_named_method_pop('setImage')
        body.label('done')
        overlays.method(code, 'Portrait', body, args=((clip, 'clip'), (player, 'player'), (scale, 'scale')), regs=7)

    def texts(self, body):
        value(body, 4).to_number().set_reg(SIDE).pop()
        player_portraits.team_of(body, SIDE).set_reg(TEAM).pop()
        for name, width in (('list', LIST_W), ('field', FIELD_W)):
            fill(body, f'{name}.team', lambda: value(body, 1), width - 270)
            fill(body, f'{name}.formation', lambda: value(body, 6), 150)
            crest(body, f'{name}.crest', 2, IMAGE)
        fill(body, 'list.startersTitle', lambda: translated(body, 'CM_First_Eleven'), 260)
        fill(body, 'list.subsTitle', lambda: translated(body, 'Substitutes'), 260)

        player_portraits.push_lineup(body, SIDE, TEAM).set_reg(LINEUP).pop()
        attributes = ('ONE_YELLOW_CARD_FROM_SUSPENSION', 'NUMBER', 'DISPLAY_NAME')
        for name in attributes:
            body.global_().member('Player').member('eAttribute').member(name)
        body.byte(len(attributes)).init_array().set_reg(FIELDS).pop()
        # GetFormationPositionsCollisionFree(side, formation, width, height): X1.. from goal to goal, Y1.. across
        body.byte(HEIGHT).byte(SPACING)
        value(body, 5).to_number().reg(SIDE).byte(4).global_().member('ION_Tactics')
        body.const('GetFormationPositionsCollisionFree').call_method().set_reg(PLACES).pop()

        for i in range(SHOWN):
            put(body, f'list.row{i}', '_visible', False)
        for i in range(STARTERS):
            put(body, f'field.spot{i}', '_visible', False)
        body.reg(LINEUP).not_().jump_if('players_done')
        body.zero().set_reg(INDEX).pop()
        body.label('next_player').reg(INDEX).byte(SHOWN).less().not_().jump_if('players_done')
        body.reg(INDEX).reg(LINEUP).member('length').less().not_().jump_if('players_done')
        body.reg(LINEUP).reg(INDEX).get().to_number().set_reg(PLAYER).pop()
        body.zero().reg(PLAYER).less().not_().jump_if('advance')
        player_portraits.in_game_attributes(body, SIDE, PLAYER, FIELDS).set_reg(INFO).pop()
        body.reg(INFO).not_().jump_if('advance')
        clip = lambda *path_: self.member(body, *path_)
        body.reg(THIS_).member('list').const('row').reg(INDEX).op(0x47).get().set_reg(CLIP).pop()
        put(body, lambda: clip(), '_visible', True)
        put(body, lambda: clip('booked'), '_visible', lambda: body.reg(INFO).member('ONE_YELLOW_CARD_FROM_SUSPENSION').one().eq())
        fill(body, lambda: clip('shirt'), lambda: body.reg(INFO).member('NUMBER'), 32)
        fill(body, lambda: clip('player'), lambda: body.reg(INFO).member('DISPLAY_NAME'), 240)
        body.reg(INDEX).byte(STARTERS).less().not_().jump_if('advance')
        body.reg(PLACES).not_().jump_if('advance')
        body.reg(THIS_).member('field').const('spot').reg(INDEX).op(0x47).get().set_reg(CLIP).pop()
        put(body, lambda: clip(), '_visible', True)
        put(body, lambda: clip(), '_x', lambda: self.place(body, PITCH_LEFT, PITCH_W, 'Y', True))
        put(body, lambda: clip(), '_y', lambda: self.place(body, PITCH_TOP, PITCH_H, 'X', False))
        fill(body, lambda: clip('player'), lambda: body.reg(INFO).member('DISPLAY_NAME'), NAME_W)
        body.byte(FACE_SCALE).reg(PLAYER)
        clip('face').byte(3).reg(THIS_).call_named_method_pop('Portrait')
        body.label('advance').reg(INDEX).op(0x50).set_reg(INDEX).pop().jump('next_player')
        body.label('players_done')
        self.long_bench(body)
        self.feature(body)

    @staticmethod
    def member(body, *names):
        body.reg(CLIP)
        for name in names:
            body.member(name)
        return body

    @staticmethod
    def place(body, start, size, axis, flipped):
        """start + place / 100 * size; the game's panel mirrors the places across the pitch."""
        number(body, start)
        if flipped:
            body.byte(100)
        body.reg(PLACES).const(axis).reg(INDEX).op(0x50).op(0x47).get().to_number()
        if flipped:
            body.op(0x0B)
        number(body, size).op(0x0C).byte(100).op(0x0D).op(0x47)

    @staticmethod
    def long_bench(body):
        """More than 7 substitutes in this match: their rows come closer and the featured player goes down."""
        body.reg(LINEUP).not_().jump_if('usual_bench')
        body.byte(USUAL).reg(LINEUP).member('length').less().not_().jump_if('usual_bench')
        for i in range(STARTERS, SHOWN):
            put(body, f'list.row{i}', '_y', BODY_TOP + 60 + 22 * (i - STARTERS))
        put(body, 'list.feature', '_y', BODY_TOP + 332)
        body.label('usual_bench')

    @staticmethod
    def feature(body):
        """The player with a fact worth telling, when the message brings one."""
        put(body, 'list.feature', '_visible', False)
        body.reg(3).member('length').byte(12).less().jump_if('no_feature')
        value(body, 7).to_number().set_reg(PLAYER).pop()
        body.zero().reg(PLAYER).less().not_().jump_if('no_feature')
        value(body, 11).const('').eq().jump_if('no_feature')
        put(body, 'list.feature', '_visible', True)
        fill(body, 'list.feature.player', lambda: (value(body, 9).const('  ').op(0x47), value(body, 8).op(0x47)), 200)
        put(body, 'list.feature.fact.label', 'text', lambda: value(body, 11))
        body.byte(55).reg(PLAYER)
        path(body, 'list.feature.face').byte(3).reg(THIS_).call_named_method_pop('Portrait')
        body.label('no_feature')

    def open(self, body):
        self.header(body, 'list', 0)
        for title, delay in (('startersTitle', 14), ('subsTitle', 51)):
            appear(body, f'list.{title}', delay, 4)
        for i in range(SHOWN):
            appear(body, f'list.row{i}', (18 if i < STARTERS else 21) + 3 * i, 4)
        appear(body, 'list.feature', 76)
        animate(body, 'list', '_alpha', 0, 8, SWITCH)
        self.header(body, 'field', SWITCH + 4)
        appear(body, 'field.pitch', SWITCH + 16)
        for i in range(STARTERS):
            appear(body, f'field.spot{i}', SWITCH + 20 + 4 * i, 8)

    @staticmethod
    def header(body, name, delay):
        grow(body, f'{name}.bar', '_xscale', delay, 10)
        grow(body, f'{name}.body', '_yscale', delay + 6, 12)
        for clip in ('crest', 'team', 'formation'):
            appear(body, f'{name}.{clip}', delay + 8)


THIS_ = 1
