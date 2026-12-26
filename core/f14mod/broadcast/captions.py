"""Centred captions: match opening (X042), commentary team (X044), referee (X020), goal (X012) and big card (X013).

A bar with an image at its end, a tab above it and another below it. The bar opens from the middle, then the tabs grow
away from it, as in the game's own panels.
"""
from .. import cards

from .kit import (BAR_H, BAR_TOP, CENTER, GAP, GREY, TAB_H, WHITE, Panel, appear, crest, fill, grow, league_logo, put,
                  translated, upper, value)

MIDDLE = BAR_TOP + BAR_H / 2
IMAGE_COLUMN, IMAGE = 60, 41
ABOVE, BELOW = BAR_TOP - GAP, BAR_TOP + BAR_H + GAP


class Caption(Panel):
    width, above, below = 500, None, None  # above / below: (width, height)
    right_image = False

    def build(self, stage):
        w = self.width
        marks = (IMAGE_COLUMN, w - IMAGE_COLUMN) if self.right_image else (IMAGE_COLUMN,)
        for name, size, up in (('above', self.above, True), ('below', self.below, False)):
            if size:
                stage.put(stage.panel(*size, dx=size[0] / 2, dy=size[1] if up else 0), CENTER, ABOVE if up else BELOW, name)
        stage.put(stage.panel(w, BAR_H, dx=w / 2, marks=marks), CENTER, BAR_TOP, 'bar')
        self.left, self.right = CENTER - w / 2, CENTER + w / 2
        self.title_x = CENTER if self.right_image else CENTER + IMAGE_COLUMN / 2
        self.title_width = w - len(marks) * IMAGE_COLUMN - 24

    def image_at(self, stage, name, right=False):
        x = self.right - IMAGE_COLUMN / 2 if right else self.left + IMAGE_COLUMN / 2
        stage.image(x, MIDDLE, IMAGE, name)

    def hide_if_blank(self, body, column, *clips):
        for clip in clips:
            put(body, clip, '_visible', lambda: value(body, column).const('').eq().not_())

    def open_frame(self, body):
        grow(body, 'bar', '_xscale', frames=10)
        for name, size in (('above', self.above), ('below', self.below)):
            if size:
                grow(body, name, '_yscale', delay=10, frames=10)


class Opening(Caption):
    """league or match type | round | stadium | home | home ID | away | away ID"""
    family, name, columns = 42, 'overlay_caption_opening', 7
    width, above, below, right_image = 680, (300, TAB_H), (300, TAB_H), True
    names = 235

    def build(self, stage):
        super().build(stage)
        self.image_at(stage, 'homeCrest')
        self.image_at(stage, 'awayCrest', right=True)
        stage.put(stage.text(22, align='right'), CENTER - 24, MIDDLE, 'home')
        stage.put(stage.text(18, GREY, 'center'), CENTER, MIDDLE, 'versus')
        stage.put(stage.text(22), CENTER + 24, MIDDLE, 'away')
        stage.put(stage.text(16, align='center'), CENTER, ABOVE - TAB_H / 2, 'league')
        stage.put(stage.text(16, GREY, 'center'), CENTER, BELOW + TAB_H / 2, 'stadium')

    def texts(self, body):
        fill(body, 'league', lambda: upper(body, lambda: value(body, 0)), 276)
        fill(body, 'stadium', lambda: upper(body, lambda: value(body, 2)), 276)
        fill(body, 'home', lambda: upper(body, lambda: value(body, 3)), self.names)
        fill(body, 'away', lambda: upper(body, lambda: value(body, 5)), self.names)
        fill(body, 'versus', lambda: upper(body, lambda: translated(body, 'Versus_abbr')), 40)
        crest(body, 'homeCrest', 4, IMAGE)
        crest(body, 'awayCrest', 6, IMAGE)
        self.hide_if_blank(body, 0, 'above', 'league')
        self.hide_if_blank(body, 2, 'below', 'stadium')

    def open(self, body):
        self.open_frame(body)
        for clip, delay in (('homeCrest', 6), ('awayCrest', 6), ('home', 8), ('away', 8), ('versus', 12),
                            ('league', 18), ('stadium', 18)):
            appear(body, clip, delay)


class People(Caption):
    """league | round | first line | second line | ... | league ID | not a league: names above the title."""
    title, logo_columns, second = '', (6, 7), WHITE
    width, above, below = 620, (366, 58), (300, TAB_H)

    def build(self, stage):
        super().build(stage)
        self.image_at(stage, 'logo')
        stage.put(stage.text(20, align='center'), self.title_x, MIDDLE, 'heading')
        stage.put(stage.text(18, align='center'), CENTER, ABOVE - 41, 'first')
        stage.put(stage.text(self.second_size, self.second, 'center'), CENTER, ABOVE - 17, 'other')
        stage.put(stage.text(16, GREY, 'center'), CENTER, BELOW + TAB_H / 2, 'league')

    def texts(self, body):
        fill(body, 'heading', lambda: upper(body, lambda: translated(body, self.title)), self.title_width)
        for clip, column, width in (('first', 2, 342), ('other', 3, 342), ('league', 0, 276)):
            fill(body, clip, lambda: upper(body, lambda: value(body, column)), width)
        league_logo(body, 'logo', *self.logo_columns, IMAGE)
        self.hide_if_blank(body, 0, 'below', 'league')

    def open(self, body):
        self.open_frame(body)
        for clip, delay in (('logo', 6), ('heading', 8), ('first', 18), ('other', 22), ('league', 18)):
            appear(body, clip, delay)


class Commentary(People):
    family, name, columns = 44, 'overlay_caption_commentary', 8
    title, second_size = 'MatchCommentary', 18


class Referee(People):
    family, name, columns = 20, 'overlay_caption_referee', 8
    title, logo_columns, second, second_size = 'cMatchOfficials', (4, 7), GREY, 14


class Goal(Caption):
    """team ID | shirt | name | position | minute | minute | note"""
    family, name, columns = 12, 'overlay_caption_goal', 7
    width, above, below = 500, (150, TAB_H), (360, TAB_H)

    def build(self, stage):
        super().build(stage)
        self.image_at(stage, 'crest')
        stage.put(stage.text(22, align='center'), self.title_x, MIDDLE, 'player')
        stage.put(stage.text(17, align='center'), CENTER, ABOVE - TAB_H / 2, 'minute')
        stage.put(stage.text(15, GREY, 'center'), CENTER, BELOW + TAB_H / 2, 'note')

    def texts(self, body):
        player(body, self.title_width)
        fill(body, 'minute', lambda: self.minute(body), 130)
        fill(body, 'note', lambda: upper(body, lambda: value(body, 6)), 336)
        self.hide_if_blank(body, 6, 'below', 'note')
        crest(body, 'crest', 0, IMAGE)

    @staticmethod
    def minute(body):
        # two parts; the first one is empty for a goal in regular time
        value(body, 4).const('').eq().jump_if('one_part')
        value(body, 4).const(' ').op(0x47)
        value(body, 5).op(0x47).jump('minute_ready').label('one_part')
        value(body, 5).label('minute_ready')

    def open(self, body):
        self.open_frame(body)
        for clip, delay in (('crest', 6), ('player', 8), ('minute', 16), ('note', 18)):
            appear(body, clip, delay)


class Card(Caption):
    """team ID | shirt | name | ... | event in column 6"""
    family, name, columns = 13, 'overlay_caption_card', 7
    width, right_image = 500, True

    def build(self, stage):
        super().build(stage)
        self.image_at(stage, 'crest')
        stage.put(stage.text(22, align='center'), self.title_x, MIDDLE, 'player')
        icons = []
        for name in cards.ICONS.values():
            art = cards.injury_texture() if name == 'injury' else cards.card_texture(name)
            stage.put(stage.sprite(art, -art.width / 2, -art.height / 2), 0, 0, name, into=icons)
        stage.put(stage.movie.sprite(icons), self.right - IMAGE_COLUMN / 2, MIDDLE, 'icon', scale=1.6)

    def texts(self, body):
        player(body, self.title_width)
        crest(body, 'crest', 0, IMAGE)
        for event, name in cards.ICONS.items():
            put(body, f'icon.{name}', '_visible', lambda: value(body, 6).const(event).eq())

    def open(self, body):
        self.open_frame(body)
        for clip, delay in (('crest', 6), ('player', 8), ('icon', 14)):
            appear(body, clip, delay)


def player(body, width):
    fill(body, 'player', lambda: (value(body, 1).const('  ').op(0x47),
                                  upper(body, lambda: value(body, 2)).op(0x47)), width)
