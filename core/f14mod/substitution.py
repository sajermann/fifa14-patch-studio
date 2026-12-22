"""The animated substitution panel (X073) with the players' photos.

The photo of the player leaving fades out and the one of the player coming in fades in while the names change places.
Fields: opacity, team ID, team label, player in, player out and two numbers (in, out) taken as the shirts.
"""
import struct
from math import ceil, pi, sin

from PIL import Image, ImageDraw

from . import apt, overlays, panels, player_portraits
from .overlays import lifecycle_methods

CLASS = 'overlay_side_substitution_photos'
FULL = f'game.overlays.{CLASS}'
PATHS = [f'data/ui/game/overlays/overlay_{style * 1000 + 73}.big' for style in (0, *range(2, 9))]
WIDTH, HEIGHT = panels.WIDTH, 44
TOP = panels.BOTTOM - HEIGHT
TOP_ROW, BOTTOM_ROW = HEIGHT // 2 - 8, HEIGHT // 2 + 8
FONT_SIZE, NAME_WIDTH = 15, 138
SWAP_START_MS, SWAP_END_MS = 1080, 1900
FRAME_MS = 33
ROWS = {'playerOut': (1, -1, (242, 127, 127)), 'playerIn': (2, 1, (114, 217, 161))}
PHOTOS = {'photoOut': 3, 'photoIn': 4}
THIS, DATA, FIELD, TEAM, PLAYER, VIRTUAL = 1, 3, 4, 5, 6, 7


def bezier(progress, points):
    inv = 1 - progress
    a, b, c, d = points
    return inv ** 3 * a + 3 * inv ** 2 * progress * b + 3 * inv * progress ** 2 * c + progress ** 3 * d


def animation_track() -> list[tuple[float, ...]]:
    """Translations of both rows and opacity of the outgoing row, sampled at Apt's frame interval."""
    row = BOTTOM_ROW - TOP_ROW
    frames = []
    for index in range(ceil(SWAP_END_MS / FRAME_MS) + 1):
        elapsed = min(index * FRAME_MS, SWAP_END_MS)
        progress = max(0, (elapsed - SWAP_START_MS) / (SWAP_END_MS - SWAP_START_MS))
        progress = progress ** 3 * (progress * (progress * 6 - 15) + 10)
        frames.append((
            bezier(progress, (0, -6, -7, 0)),
            TOP_ROW + row * bezier(progress, (1, 0.96, 0.07, 0)),
            bezier(progress, (0, 20, 19, 0)),
            TOP_ROW + row * bezier(progress, (0, 0.06, 0.96, 1)),
            100 * (1 - sin(pi * progress) * 0.72),
        ))
    return frames


def arrow_texture(sign: int, color: tuple[int, int, int]) -> Image.Image:
    scale = overlays.SS
    canvas = Image.new('RGBA', (16 * scale, 14 * scale))
    draw = ImageDraw.Draw(canvas)
    y = 7
    points = [(2, y), (8, y - 5 * sign), (14, y), (11, y), (11, y + 4 * sign), (5, y + 4 * sign), (5, y)]
    draw.polygon([(x * scale, yy * scale) for x, yy in points], fill=(*color, 255))
    return canvas.resize((16, 14), Image.Resampling.LANCZOS)


def placements(index, mirrored):
    """(depth, x, y, opacity) of the two rows and the two photos in one frame."""
    track = animation_track()
    x_in, y_in, x_out, y_out, alpha_out = track[index]
    elapsed = min(index * FRAME_MS, SWAP_END_MS)
    progress = min(1, max(0, (elapsed - SWAP_START_MS) / (SWAP_END_MS - SWAP_START_MS)))
    side = (lambda x: WIDTH - x) if mirrored else (lambda x: x)
    return ((1, side(x_out), y_out, alpha_out / 100), (2, side(x_in), y_in, 1),
            (3, 0, 0, max(0, 1 - 2 * progress)), (4, 0, 0, max(0, 2 * progress - 1)))


def tint(opacity):
    return apt.rgba(255, 255, 255, round(255 * opacity))


class PhotoMovie(apt.Movie):
    """Give both layouts the native timeline of the panel, with the photos in it."""

    def __init__(self):
        super().__init__()
        self.timelines = {}  # character: mirrored

    def build(self, constants, actions):
        data, movie_offset = super().build(constants, actions)
        table = struct.unpack_from('<I', data, movie_offset + 32)[0]
        blob = apt.Blob(data)
        for char, mirrored in self.timelines.items():
            self.animate(blob, struct.unpack_from('<I', data, table + 4 * char)[0], mirrored)
        blob.align()
        return bytes(blob.data), movie_offset

    @staticmethod
    def animate(blob, offset, mirrored):
        first = struct.unpack_from('<I', blob.data, offset + 20)[0]
        count, item_table = struct.unpack_from('<2I', blob.data, first)
        initial = struct.unpack_from(f'<{count}I', blob.data, item_table)

        def move(depth, x, y, opacity):
            return blob.put(struct.pack('<4I6f6I', 3, 0x1 | apt.HAS_MATRIX | apt.HAS_COLOR, depth, 0xFFFFFFFF,
                                        1, 0, 0, 1, x, y, tint(opacity), 0, 0, 0, 0xFFFFFFFF, 0))

        def action(opcode):
            return blob.u32s(1, blob.put(bytes((opcode, 0)), 1))

        def label(name, index):
            return blob.u32s(2, blob.string(name), 0x00070000, index)

        frames = [(label('off', 0), action(0x07), *initial)]
        total = len(animation_track())
        previous = None
        for index in range(1, total):
            current = placements(index, mirrored)
            items = [label('open', 1), action(0x06)] if index == 1 else []
            if current != previous:
                items.extend(move(*point) for point in current)
            if index == total - 1:
                items.append(action(0x07))
            frames.append(tuple(items))
            previous = current
        rows = [(len(items), blob.u32s(*items) if items else 0) for items in frames]
        timeline = blob.u32s(*(value for row in rows for value in row))
        blob.patch(offset + 16, len(rows))
        blob.patch(offset + 20, timeline)


def build_movie(index=0):
    """index: the frame drawn before the animation starts (another one only for the preview)."""
    movie = PhotoMovie()
    package = movie.sprite(frames=0)
    builder = panels.Builder(movie, WIDTH)
    background = builder.shape(overlays.panel_background((256, 128), (7, 7, 7 + WIDTH, 7 + HEIGHT)))
    board = [apt.Place(1, background, -7, -7)]
    arrows = {name: builder.shape(arrow_texture(direction, color)) for name, (_, direction, color) in ROWS.items()}
    for layout, mirrored in panels.LAYOUTS.items():
        clips = {}
        for name, (depth, _, _) in ROWS.items():
            text = builder.label(FONT_SIZE, overlays.WHITE, mirrored)
            clips[depth] = name, movie.sprite([apt.Place(1, arrows[name], -28 if mirrored else 12, -7),
                                               apt.Place(2, text, -36 if mirrored else 36, 0, name='name')])
        for name, depth in PHOTOS.items():
            clips[depth] = name, movie.sprite([builder.photo((HEIGHT - panels.PHOTO) / 2, mirrored, 1, 'image')])
        content = [apt.Place(depth, clips[depth][1], x, y, name=clips[depth][0], tint=tint(opacity))
                   for depth, x, y, opacity in placements(index, mirrored)]
        clip = movie.sprite(content)
        movie.timelines[clip] = mirrored
        board.append(apt.Place(len(board) + 1, clip, name=layout))
    board = movie.sprite(board)
    movie.root_items = [apt.Place(1, board, panels.LEFT, TOP, name='mcClassOverlay')]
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
    update.reg(DATA).member('length').byte(5).less().jump_if('done')
    # Opacity refreshes reuse the same payload. Restart only for a new panels.
    value(update, 1)
    for column in (3, 4):
        update.const('|').op(0x47)
        value(update, column).op(0x47)
    update.set_reg(FIELD).pop()
    update.reg(FIELD).reg(THIS).member('signature').eq().jump_if('done')
    update.reg(THIS).const('signature').reg(FIELD).set()
    for layout in panels.LAYOUTS:
        update.const('off').one().reg(THIS).member(layout).call_named_method_pop('gotoAndStop')
    panels.set_text(update, ('playerIn', 'name'), lambda: value(update, 3), NAME_WIDTH)
    panels.set_text(update, ('playerOut', 'name'), lambda: value(update, 4), NAME_WIDTH)
    value(update, 1).to_number().set_reg(TEAM).pop()
    panels.place_by_team(update, TEAM)
    for photo, name, shirt in (('photoOut', 4, 6), ('photoIn', 3, 5)):
        value(update, shirt).to_number()
        value(update, name).reg(TEAM).byte(3).reg(THIS).const('FindTeamPlayer').call_method().set_reg(PLAYER).pop()
        panels.load_photo(update, (photo, 'image'), PLAYER, VIRTUAL, FIELD)
    for layout in panels.LAYOUTS:
        update.const('open').one().reg(THIS).member(layout).call_named_method_pop('gotoAndPlay')
    update.label('done')
    overlays.method(code, 'Update', update, args=((2, 'sData'),), regs=8)
    return panels.follow_side(overlays.finish_overlay_class(code, CLASS))


def overlay() -> bytes:
    movie, board, package, textures, shapes = build_movie()
    consts = apt.Constants()
    actions = [(package, class_code(consts)), (board, overlays.register_code(consts, FULL))]
    return apt.movie_archive(movie, consts, actions, textures, shapes)
