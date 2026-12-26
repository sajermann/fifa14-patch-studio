"""The big substitution panel (X021): up to three changes of one team, or of both side by side.

team ID | label | changes | in 1 | shirt | in 2 | shirt | in 3 | shirt | - | out 1 | shirt | out 2 | shirt | out 3 |
shirt | -, and the same 17 fields for the second team. The bar opens first; then one list grows upwards out of it (who
comes in) and the other downwards (who leaves).
"""
from .. import substitution

from .kit import CENTER, GAP, GREY, Panel, appear, crest, fill, grow, put, translated, upper, value

WIDTH, BAR_H, ROW, INSET = 540, 44, 26, 5
TOP = 543
IMAGE_COLUMN, IMAGE = 56, 36
BOTH_LEFT, BOTH_RIGHT = 80, 660
TEAMS = {'one': 0, 'two': 17}
LISTS = {'in': (3, True), 'out': (10, False)}
ROWS = range(3)
COUNT = 5


class Substitutions(Panel):
    family, name, columns = 21, 'overlay_caption_substitutions', 17

    def build(self, stage):
        lists = {rows: [stage.panel(WIDTH, rows * ROW + 2 * INSET, dy=rows * ROW + 2 * INSET if up else 0) for up in (True, False)]
                 for rows in (1, 2, 3)}
        bar = stage.panel(WIDTH, BAR_H, dx=WIDTH / 2, marks=(IMAGE_COLUMN,))
        block = []
        for i, (name, (_, up)) in enumerate(LISTS.items()):
            edge = -GAP if up else BAR_H + GAP
            for rows, shapes in lists.items():
                stage.put(shapes[i], 0, edge, f'{name}Panel{rows}', into=block)
            arrow = stage.sprite(substitution.arrow_texture(*substitution.ROWS['playerIn' if up else 'playerOut'][1:]), 0, -7)
            shirt, label = stage.text(16, GREY, 'right', 60), stage.text(16)
            items = []
            for row in ROWS:
                line = []
                stage.put(arrow, 16, 0, into=line)
                stage.put(shirt, 66, 0, 'shirt', into=line)
                stage.put(label, 76, 0, 'player', into=line)
                stage.put(stage.movie.sprite(line), 0, INSET + ROW * (row + 0.5), f'row{row}', into=items)
            stage.put(stage.movie.sprite(items), 0, edge, name, into=block)
        stage.put(bar, WIDTH / 2, 0, 'bar', into=block)
        stage.image(IMAGE_COLUMN / 2, BAR_H / 2, IMAGE, 'crest', into=block)
        stage.put(stage.text(20, align='center'), (WIDTH + IMAGE_COLUMN) / 2, BAR_H / 2, 'heading', into=block)
        block = stage.movie.sprite(block)
        for name in TEAMS:
            stage.put(block, 0, TOP, name)

    def texts(self, body):
        put(body, 'two', '_visible', False)
        put(body, 'one', '_x', CENTER - WIDTH // 2)
        for team, first in TEAMS.items():
            if first:
                # a message about one team has 17 fields, or 23 with the colours of the seventh broadcast style
                body.reg(3).member('length').byte(33).less().jump_if('texts_done')
                put(body, 'one', '_x', BOTH_LEFT)
                put(body, 'two', '_x', BOTH_RIGHT)
                put(body, 'two', '_visible', True)
            self.count(body, team, first + 2)
            crest(body, f'{team}.crest', first, IMAGE)
            fill(body, f'{team}.heading', lambda: upper(body, lambda: translated(body, 'SUBSTITUTIONS')), 440)
            for name, (column, up) in LISTS.items():
                if up:  # the list ends at the bar whatever its size
                    put(body, f'{team}.in', '_y', lambda: (body.byte(-GAP - 2 * INSET), body.reg(COUNT).byte(ROW).op(0x0C),
                                                          body.op(0x0B)))
                for rows in (1, 2, 3):
                    put(body, f'{team}.{name}Panel{rows}', '_visible', lambda: body.reg(COUNT).num(rows).eq())
                for row in ROWS:
                    line = f'{team}.{name}.row{row}'
                    put(body, line, '_visible', lambda: body.num(row).reg(COUNT).less())
                    fill(body, f'{line}.player', lambda: upper(body, lambda: value(body, first + column + 2 * row)), 440)
                    fill(body, f'{line}.shirt', lambda: value(body, first + column + 2 * row + 1), 30)
        body.label('texts_done')

    @staticmethod
    def count(body, team, column):
        """Changes of the team, 1 to 3 ('' means one)."""
        value(body, column).to_number().set_reg(COUNT).pop()
        body.one().reg(COUNT).less().jump_if(f'some_{team}')
        body.one().set_reg(COUNT).pop().label(f'some_{team}')
        body.reg(COUNT).byte(4).less().jump_if(f'count_{team}')
        body.byte(3).set_reg(COUNT).pop().label(f'count_{team}')

    def open(self, body):
        for team in TEAMS:
            grow(body, f'{team}.bar', '_xscale')
            appear(body, f'{team}.crest', 7)
            appear(body, f'{team}.heading', 7)
            for name in LISTS:
                for rows in (1, 2, 3):
                    grow(body, f'{team}.{name}Panel{rows}', '_yscale', delay=12)
                for row in ROWS:
                    appear(body, f'{team}.{name}.row{row}', 18 + 3 * row, 6)
