"""The score panel of half-time and full-time (X015) and the league table (X045)."""
from .. import cards, substitution

from .kit import (BAR_H, CENTER, GAP, GREY, TAB_H, WHITE, Panel, appear, ball_texture, crest, fill, grow,
                  league_logo, number, put, size_panel, translated, upper, value)

EVENTS = ('injury', 'yellow', 'red', 'secondYellow', 'goal', 'in', 'out')
WHITE_RGB, GREY_RGB = 0xEDEFF2, 0x969CA6


def icon(stage):
    arts = [cards.injury_texture(), *(cards.card_texture(k) for k in ('yellow', 'red', 'secondYellow')), ball_texture(),
            *(substitution.arrow_texture(*substitution.ROWS[k][1:]) for k in ('playerIn', 'playerOut'))]
    items = []
    for name, art in zip(EVENTS, arts):
        stage.put(stage.sprite(art, -art.width / 2, -art.height / 2), 0, 0, name, into=items)
    return stage.movie.sprite(items)


class Result(Panel):
    """crest | home | crest | away | score | score | message | six fields of the aggregate | stadium | events

    Aggregate: caption, home, score, away, score, who goes through (0 home, 1 away). An event is side | type | text; the
    colours of the seventh broadcast style ('0x...') may follow the last one.
    """
    family, name, columns = 15, 'overlay_caption_result', 14
    WIDTH, TOP, IMAGE_COLUMN, IMAGE = 760, 566, 60, 41
    ROWS, ROW, INSET = 12, 24, 8
    SIDE, KIND, INDEX, CLIP, HOME_ROWS, AWAY_ROWS, ROWS_SHOWN, HEIGHT = range(5, 13)

    def build(self, stage):
        w, middle = self.WIDTH, self.TOP + BAR_H / 2
        self.left = CENTER - w // 2
        stage.put(stage.stretch(w, True), self.left, self.TOP - GAP, 'body')
        art, texts = icon(stage), {'home': stage.text(15), 'away': stage.text(15, align='right')}
        for side in ('home', 'away'):
            for i in range(self.ROWS):
                line = []
                stage.put(art, 22 if side == 'home' else -22, 0, 'icon', into=line)
                stage.put(texts[side], 42 if side == 'home' else -42, 0, 'event', into=line)
                stage.put(stage.movie.sprite(line), self.left if side == 'home' else self.left + w, self.TOP, f'{side}{i}')
        bottom = self.TOP + BAR_H + GAP
        stage.put(stage.panel(300, TAB_H, dx=150), CENTER, bottom, 'message')
        stage.put(stage.panel(640, TAB_H, dx=320), CENTER, bottom, 'aggregate')
        line = bottom + TAB_H / 2
        stage.put(stage.text(16, align='center'), CENTER, line, 'messageText')
        aggregate = []
        for name, size, color, align, x in (('caption', 13, GREY, 'left', -308), ('home', 15, WHITE, 'right', -34),
                                            ('score', 15, WHITE, 'center', 0), ('away', 15, WHITE, 'left', 34)):
            stage.put(stage.text(size, color, align), x, 0, name, into=aggregate)
        stage.put(stage.movie.sprite(aggregate), CENTER, line, 'aggregateText')
        stage.put(stage.panel(w, BAR_H, dx=w / 2, marks=(self.IMAGE_COLUMN, w - self.IMAGE_COLUMN)), CENTER, self.TOP, 'bar')
        stage.image(self.left + self.IMAGE_COLUMN / 2, middle, self.IMAGE, 'homeCrest')
        stage.image(self.left + w - self.IMAGE_COLUMN / 2, middle, self.IMAGE, 'awayCrest')
        stage.put(stage.text(21, align='right'), CENTER - 52, middle, 'home')
        stage.put(stage.text(26, align='center'), CENTER, middle, 'score')
        stage.put(stage.text(21), CENTER + 52, middle, 'away')

    def texts(self, body):
        dash = lambda: (body.const(' ').op(0x47), translated(body, 'ScoreDash').op(0x47), body.const(' ').op(0x47))
        fill(body, 'home', lambda: upper(body, lambda: value(body, 1)), 250)
        fill(body, 'away', lambda: upper(body, lambda: value(body, 3)), 250)
        fill(body, 'score', lambda: (value(body, 4), dash(), value(body, 5).op(0x47)), 88)
        crest(body, 'homeCrest', 0, self.IMAGE)
        crest(body, 'awayCrest', 2, self.IMAGE)
        fill(body, 'messageText', lambda: upper(body, lambda: value(body, 6)), 276)
        no_aggregate = lambda: value(body, 7).const('').eq()
        for clip in ('message', 'messageText'):
            put(body, clip, '_visible', lambda: no_aggregate())
        for clip in ('aggregate', 'aggregateText'):
            put(body, clip, '_visible', lambda: no_aggregate().not_())
        no_aggregate().jump_if('aggregate_done')
        fill(body, 'aggregateText.caption', lambda: upper(body, lambda: value(body, 7)), 100)
        for clip, column, other in (('home', 8, '1'), ('away', 10, '0')):
            fill(body, f'aggregateText.{clip}', lambda: upper(body, lambda: value(body, column)), 160 if clip == 'home' else 270)
            number(body.reg(1).member('aggregateText').member(clip).member('label').const('textColor'), WHITE_RGB).set()
            value(body, 12).const(other).eq().not_().jump_if(f'through_{clip}')  # the other team goes through
            number(body.reg(1).member('aggregateText').member(clip).member('label').const('textColor'), GREY_RGB).set()
            body.label(f'through_{clip}')
        fill(body, 'aggregateText.score', lambda: (value(body, 9), dash(), value(body, 11).op(0x47)), 60)
        body.label('aggregate_done')
        self.events(body)

    def events(self, body):
        rows = {'home': self.HOME_ROWS, 'away': self.AWAY_ROWS}
        for side, count in rows.items():
            body.zero().set_reg(count).pop()
            for i in range(self.ROWS):
                put(body, f'{side}{i}', '_visible', False)
        body.byte(14).set_reg(self.INDEX).pop()
        body.label('next_event').reg(self.INDEX).byte(2).op(0x47).reg(3).member('length').less().not_().jump_if('events_done')
        field = lambda offset: body.reg(3).reg(self.INDEX).num(offset).op(0x47).get()
        field(0).set_reg(self.SIDE).pop()
        body.reg(self.SIDE).const('0').eq().jump_if('event_home')
        body.reg(self.SIDE).const('1').eq().not_().jump_if('events_done').jump('event_away')
        for side, count in rows.items():
            body.label(f'event_{side}').reg(count).byte(self.ROWS).less().not_().jump_if('event_next')
            body.reg(1).const(side).reg(count).op(0x47).get().set_reg(self.CLIP).pop()
            body.reg(count).op(0x50).set_reg(count).pop()
            if side == 'home':
                body.jump('event_text')
        body.label('event_text').reg(self.CLIP).const('_visible').true().set()
        fill(body, lambda: body.reg(self.CLIP).member('event'), lambda: field(2), 320)
        for kind, name in enumerate(EVENTS):
            body.reg(self.CLIP).member('icon').member(name).const('_visible')
            field(1).const(str(kind)).eq().set()
        body.label('event_next').reg(self.INDEX).byte(3).op(0x47).set_reg(self.INDEX).pop().jump('next_event')
        body.label('events_done')

        body.reg(self.HOME_ROWS).set_reg(self.ROWS_SHOWN).pop()
        body.reg(self.HOME_ROWS).reg(self.AWAY_ROWS).less().not_().jump_if('rows_ready')
        body.reg(self.AWAY_ROWS).set_reg(self.ROWS_SHOWN).pop().label('rows_ready')
        put(body, 'body', '_visible', lambda: body.zero().reg(self.ROWS_SHOWN).less())
        body.reg(self.ROWS_SHOWN).byte(self.ROW).op(0x0C).byte(2 * self.INSET).op(0x47).set_reg(self.HEIGHT).pop()
        size_panel(body, 'body', lambda: body.reg(self.HEIGHT), up=True)
        # each side ends at the bar: the first event is the highest
        for side, count in rows.items():
            for i in range(self.ROWS):
                put(body, f'{side}{i}', '_y', lambda: (number(body, self.TOP - GAP - self.INSET + self.ROW * i + self.ROW // 2),
                                                       body.reg(count).byte(self.ROW).op(0x0C).op(0x0B)))

    def open(self, body):
        grow(body, 'bar', '_xscale', frames=10)
        grow(body, 'body', '_yscale', 12, 12)
        for clip in ('message', 'aggregate'):
            grow(body, clip, '_yscale', 12, 10)
        for clip, delay in (('homeCrest', 6), ('awayCrest', 6), ('home', 8), ('away', 8), ('score', 10), ('messageText', 20),
                            ('aggregateText', 20)):
            appear(body, clip, delay)
        for side in ('home', 'away'):
            for i in range(self.ROWS):
                appear(body, f'{side}{i}', 20 + 2 * i, 6)


class Table(Panel):
    """league | league ID | not a league | note | teams | group, then eight fields per team: place, name, played, won,
    drawn, lost, goal difference and points."""
    family, name, columns = 45, 'overlay_caption_table', 6
    WIDTH, TOP, HEADER_H, IMAGE_COLUMN, IMAGE = 700, 130, 46, 60, 38
    ROWS, ROW, HEADINGS = 10, 32, 34
    NUMBERS = ((400, 'GamesPlayed_abbr2', 3), (450, 'Wins_abbr1', 4), (500, 'Draws_abbr1', 5), (550, 'Losses_abbr1', 6),
               (605, 'GoalDifference_abbr2', 7), (662, 'Points_abbr3', 8))
    COUNT, HEIGHT = 5, 6

    def build(self, stage):
        w, left = self.WIDTH, CENTER - self.WIDTH // 2
        self.body_top = self.TOP + self.HEADER_H + GAP
        stage.put(stage.stretch(w, False), left, self.body_top, 'body')
        stage.put(stage.panel(w, self.HEADER_H, dx=w / 2, marks=(self.IMAGE_COLUMN,)), CENTER, self.TOP, 'bar')
        middle = self.TOP + self.HEADER_H / 2
        stage.image(left + self.IMAGE_COLUMN / 2, middle, self.IMAGE, 'logo')
        stage.put(stage.text(20), left + self.IMAGE_COLUMN + 16, middle, 'league')
        headings, grey = [], stage.text(13, GREY, 'center')
        stage.put(stage.text(13, GREY), 58, 0, 'group', into=headings)
        for x, _, column in self.NUMBERS:
            stage.put(grey, x, 0, f'n{column}', into=headings)
        stage.put(stage.movie.sprite(headings), left, self.body_top + 20, 'headings')
        place, team, cell, points = (stage.text(16, GREY, 'right', 60), stage.text(17), stage.text(16, GREY, 'center'),
                                     stage.text(17, align='center'))
        for i in range(self.ROWS):
            line = []
            stage.put(place, 44, 0, 'n1', into=line)
            stage.put(team, 58, 0, 'n2', into=line)
            for x, _, column in self.NUMBERS:
                stage.put(points if column == 8 else cell, x, 0, f'n{column}', into=line)
            stage.put(stage.movie.sprite(line), left, self.body_top + self.HEADINGS + self.ROW * (i + 0.5), f'row{i}')
        stage.put(stage.panel(420, TAB_H, dx=210), CENTER, 0, 'below')
        stage.put(stage.text(15, GREY, 'center'), CENTER, 0, 'note')

    def texts(self, body):
        value(body, 4).to_number().set_reg(self.COUNT).pop()
        body.reg(self.COUNT).byte(self.ROWS + 1).less().jump_if('count_ready')
        body.byte(self.ROWS).set_reg(self.COUNT).pop().label('count_ready')
        fill(body, 'league', lambda: value(body, 0), 560)
        fill(body, 'note', lambda: value(body, 3), 396)
        fill(body, 'headings.group', lambda: value(body, 5), 300)
        for _, key, column in self.NUMBERS:
            fill(body, f'headings.n{column}', lambda: upper(body, lambda: translated(body, key)), 48)
        league_logo(body, 'logo', 1, 2, self.IMAGE)
        for i in range(self.ROWS):
            put(body, f'row{i}', '_visible', lambda: body.num(i).reg(self.COUNT).less())
        for i in range(self.ROWS):
            body.num(i).reg(self.COUNT).less().not_().jump_if('rows_done')
            for column, width in ((1, 30), (2, 300), *((c, 46) for _, _, c in self.NUMBERS)):
                fill(body, f'row{i}.n{column}', lambda: value(body, 5 + 8 * i + column), width)
        body.label('rows_done')
        body.reg(self.COUNT).byte(self.ROW).op(0x0C).byte(self.HEADINGS + 8).op(0x47).set_reg(self.HEIGHT).pop()
        size_panel(body, 'body', lambda: body.reg(self.HEIGHT), up=False)
        for clip, offset in (('below', GAP), ('note', GAP + TAB_H // 2)):
            put(body, clip, '_y', lambda: (number(body, self.body_top + offset), body.reg(self.HEIGHT).op(0x47)))
            put(body, clip, '_visible', lambda: value(body, 3).const('').eq().not_())

    def open(self, body):
        grow(body, 'bar', '_xscale', frames=10)
        grow(body, 'body', '_yscale', 10, 16)
        grow(body, 'below', '_yscale', 24, 8)
        for clip, delay in (('logo', 6), ('league', 8), ('headings', 22), ('note', 30)):
            appear(body, clip, delay)
        for i in range(self.ROWS):
            appear(body, f'row{i}', 24 + 3 * i, 6)
