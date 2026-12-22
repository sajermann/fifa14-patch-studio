"""What the bottom panels of the broadcast share: their place, their two mirrored layouts and the side they go to.

Each panel is drawn twice, one the mirror image of the other, so that the photo is always on the outer side: 'normal'
(photo on the right) for the right of the screen and 'mirrored' (photo on the left) for the left.

The game swaps the name bars with the attacking direction. The bars publish the team they show (name_bars.py) and the
panels, written for home = left and away = right, are moved to that side. Without a bar in this match, or when a team
plays itself, the panels stay on home = left and away = right.
"""
from . import apt, overlays, player_portraits

# Bounds of the game's name plates (overlays 1 and 9) in the 1280 x 720 Apt movie.
LEFT, RIGHT = 65.55, 983.25
WIDTH, BOTTOM = 234, 615
OFF_SCREEN = 5000
THIS = 1
LAYOUTS = {'normal': False, 'mirrored': True}
PHOTO_SCALE = player_portraits.SCALE / 100
PHOTO = player_portraits.WIDTH * PHOTO_SCALE
BAR_TEAM, BAR_ON_RIGHT = 'customNameBarTeam', 'customNameBarOnRight'


def setting(body, property_name, value):
    body.const(property_name)
    if isinstance(value, int) and -128 <= value <= 127:
        body.num(value)
    else:
        body.const(str(value)).to_number()
    body.set()


class Builder:
    """A movie with its textures; positions are given for the normal layout."""

    def __init__(self, movie, width):
        self.movie, self.width = movie, width
        self.textures, self.shapes = {}, {}
        self.font = movie.font('Arial')
        self.loader = movie.imported(player_portraits.LOADER, 'ImageLoader')

    def shape(self, texture):
        image = self.movie.image()
        shape = self.movie.shape(image, *texture.size)
        self.textures[image] = texture
        self.shapes[shape] = (image, *texture.size)
        return shape

    def sprite(self, texture, x=0, y=0):
        return self.movie.sprite([apt.Place(1, self.shape(texture), x, y)])

    def label(self, size, color, mirrored, width=520):
        """Text growing from the origin of its sprite: rightwards, or leftwards when mirrored."""
        char = self.movie.text(self.font, width, size + 12, size, color, align=1 if mirrored else 0)
        x = 2 - width if mirrored else 2
        return self.movie.sprite([apt.Place(1, char, x, overlays.text_top(0, size), name='label')])

    def x(self, x, mirrored, width=0):
        return self.width - x - width if mirrored else x

    def photo(self, y, mirrored, depth, name='portrait'):
        return apt.Place(depth, self.loader, self.x(self.width - 43, mirrored, PHOTO), y, scale=PHOTO_SCALE, name=name)


def member(body, *path):
    body.reg(THIS)
    for name in path:
        body.member(name)
    return body


def set_text(body, path, push_value, width):
    """Fill a label in both layouts and squeeze it into the width."""
    for layout in LAYOUTS:
        key = '_'.join((layout, *path))
        member(body, layout, *path, 'label').const('text')
        push_value()
        body.set()
        member(body, layout, *path).const('_xscale').byte(100).set()
        body.const(str(width)).to_number()
        member(body, layout, *path, 'label').member('textWidth').less().not_().jump_if(f'fit_{key}')
        member(body, layout, *path).const('_xscale').const(str(width * 100)).to_number()
        member(body, layout, *path, 'label').member('textWidth').op(0x0D).set().label(f'fit_{key}')


def set_visible(body, name, push_condition):
    for layout in LAYOUTS:
        member(body, layout, name).const('_visible')
        push_condition()
        body.set()


def load_photo(body, path, player, virtual, image):
    """The photo of the player whose ID is in a register, or the silhouette, in both layouts."""
    key = '_'.join(path)
    player_portraits.silhouette_if_missing(body, player, f'known_{key}')
    for layout in LAYOUTS:
        member(body, layout, *path).const('_visible').false().set()
        done = f'photo_{layout}_{key}'
        player_portraits.load(body, lambda: member(body, layout, *path), player, virtual, image, done)
        body.label(done)


def add_mirror_method(code):
    mirrored = 2
    body = code.body()
    member(body, 'mirrored').const('_visible').reg(mirrored).set()
    member(body, 'normal').const('_visible').reg(mirrored).not_().set()
    overlays.method(code, 'Mirror', body, args=((mirrored, 'mirrored'),), regs=3)


def on_right_method(code):
    away, side, home_team, away_team, bar_team = range(2, 7)
    body = code.body()
    for name, register in (('HOME', home_team), ('AWAY', away_team)):
        player_portraits.side_value(body, name).set_reg(side).pop()
        player_portraits.team_of(body, side).set_reg(register).pop()
    body.reg(home_team).reg(away_team).eq().jump_if('fixed')
    body.global_().member(BAR_TEAM).to_number().set_reg(bar_team).pop()
    for name, register in (('home', home_team), ('away', away_team)):
        body.reg(bar_team).reg(register).eq().jump_if(f'bar_{name}')
    body.label('fixed').reg(away).op(0x3E)
    body.label('bar_home').reg(away).jump_if('other_side').jump('same_side')
    body.label('bar_away').reg(away).jump_if('same_side').jump('other_side')
    body.label('same_side').global_().member(BAR_ON_RIGHT).op(0x3E)
    body.label('other_side').global_().member(BAR_ON_RIGHT).not_().op(0x3E)
    overlays.method(code, 'OnRight', body, args=((away, 'away'),), regs=7)


def place_by_team(body, team):
    """Home on the left and away on the right; the wrapper of follow_side() moves the panel from there."""
    setting(body.reg(THIS), '_x', LEFT)
    player_portraits.side_value(body, 'AWAY').one().global_().member('ION_GameSetup').const('GetTeam').call_method()
    body.to_number()
    body.reg(team).eq().not_().jump_if('placed_by_team')
    setting(body.reg(THIS), '_x', RIGHT)
    body.label('placed_by_team')


def follow_side(code):
    """Wrap a finished overlay class: its Update becomes RenderPanel, and the new Update corrects the side.

    The class needs a Mirror(mirrored) method, called with true on the left and false on the right.
    """
    update = (0xA2, (('i', code.idx('Update')),))
    code.ops[code.ops.index(update)] = (0xA2, (('i', code.idx('RenderPanel')),))
    flag = (0xA2, (('i', code.idx('m_needsToShutdown')),))
    end = max(i for i, op in enumerate(code.ops) if op == flag) - 1
    tail = code.ops[end:]
    del code.ops[end:]
    on_right_method(code)

    message, before, x = 2, 3, 4
    body = code.body()
    body.reg(THIS).member('_x').set_reg(before).pop()
    setting(body.reg(THIS), '_x', OFF_SCREEN)
    body.reg(message).one().reg(THIS).call_named_method_pop('RenderPanel')
    body.reg(THIS).member('_x').set_reg(x).pop()
    body.const('4000').to_number().reg(x).less().not_().jump_if('placed')
    body.reg(before).set_reg(x).pop().jump('move')  # only the opacity changed: same team as before
    body.label('placed').reg(THIS).const('panelSide').zero().set()
    body.reg(x).byte(60).less().jump_if('move')  # under the scoreboard
    body.reg(THIS).const('panelSide').one().set()
    body.reg(x).const('500').to_number().less().jump_if('move')
    body.reg(THIS).const('panelSide').byte(2).set()
    body.label('move').zero().reg(THIS).member('panelSide').less().jump_if('team')
    body.reg(THIS).const('_x').reg(x).set().jump('done')
    body.label('team').reg(THIS).member('panelSide').byte(2).eq().one().reg(THIS).const('OnRight').call_method()
    body.jump_if('right')
    for x, mirrored in ((LEFT, True), (RIGHT, False)):
        setting(body.reg(THIS), '_x', x)
        (body.true() if mirrored else body.false()).one().reg(THIS).call_named_method_pop('Mirror')
        if mirrored:
            body.jump('done').label('right')
    body.label('done')
    overlays.method(code, 'Update', body, args=((message, 'sData'),), regs=5)
    code.ops += tail
    return code
