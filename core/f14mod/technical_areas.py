"""Where the coaches stand in each stadium (f14mod.attribdb), and what the patch writes for them.

The game has measured areas for its own stadiums only: in any other one the coaches stand on the sideline. A stadium takes
the first of these it has:
  1. the ones the user set (the stadium's field `technical_areas`, FIELD: [x1, y1, x2, y2] of home, then of away; cm);
  2. 'package': the ones that came with it (kept beside its scene files, as SETTINGS);
  3. 'copy': the ones of the game's stadium whose scene it has (the template of a copy, or the very same 3D file);
  4. 'game', a stadium of the game: the game's own, or its default ones (GAME_DEFAULT) when it has none;
  5. 'default': DEFAULT, off the sideline and near the middle.
"""
import json
import math
import weakref

from . import attribdb, chunk
from .filestore import digest

FIELD = 'technical_areas'
SETTINGS = 'technical_areas.json'  # name in stadium_scene: not a file of the game
SCENE, OWN_SCENE = 'data/sceneassets/stadium/stadium_{}.rx3', 'data/sceneassets/stadium/stadium_#.rx3'
GAME_STADIUMS = range(266)  # the ids the clean game uses (project.FIRST_OWN_STADIUM is the next one)
COACHES = ('home', 'away')
DEFAULT = {'home': [700, -3560, 500, -3700], 'away': [-500, -3560, -700, -3700],
           'warmup_home': [4200, -3560, 2200, -3700], 'warmup_away': [-2200, -3600, -4200, -3700]}
GAME_DEFAULT = {'home': [-300, -3400, -500, -3600], 'away': [300, -3400, 100, -3600],
                'warmup_home': [-600, -3400, -800, -3600], 'warmup_away': [600, -3400, 400, -3600]}
SIDELINE, MAX_X, MAX_Y, MIN_SIZE = 3400, 5250, 6400, 50  # cm; an area is at least half a meter each way
_scenes: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()  # game files -> {digest of a scene: stadium}


def check(value) -> list[int]:
    """The field, checked: 8 whole numbers, each area with its bigger x and y first, outside the pitch and on one side of
    it. ValueError when it is not."""
    if not isinstance(value, (list, tuple)) or len(value) != 8 or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in value):
        raise ValueError(FIELD)
    out = []
    for x1, y1, x2, y2 in (value[:4], value[4:]):
        x1, x2 = sorted((round(x1), round(x2)), reverse=True)
        y1, y2 = sorted((round(y1), round(y2)), reverse=True)
        near, far = sorted((abs(y1), abs(y2)))
        if y1 * y2 <= 0 or near < SIDELINE or far > MAX_Y or max(abs(x1), abs(x2)) > MAX_X or \
                x1 - x2 < MIN_SIZE or y1 - y2 < MIN_SIZE:
            raise ValueError(FIELD)
        out += [x1, y1, x2, y2]
    return out


def as_field(areas: dict) -> list[int]:
    return [round(v) for area in COACHES for v in areas[area]]


def game_areas(files) -> dict[int, dict[str, list[float]]]:
    """{stadium: areas} of the game's stadiums that have their own ({} = a game without the file)."""
    try:
        return attribdb.stadium_areas(files.read(attribdb.VLT) or b'', files.read(attribdb.BIN) or b'',
                                      GAME_STADIUMS)
    except (attribdb.AttribDbError, chunk.ChunkError):
        return {}


def _of_package(project, sid: int) -> dict | None:
    raw = project.stadium_scene_file(sid, SETTINGS)
    try:
        found = json.loads(raw) if raw else None
        if not isinstance(found, dict):
            return None
        out = {}
        for area, default in DEFAULT.items():
            rect = found.get(area, default if area not in COACHES else None)
            if not isinstance(rect, list) or len(rect) != 4 or any(
                    isinstance(v, bool) or not isinstance(v, (int, float)) or not abs(v) < 1e5 for v in rect):
                return None
            out[area] = rect
        return out
    except ValueError:
        return None


def _same_scene(files, project, sid: int) -> int | None:
    """The game's stadium with the very same 3D file as the stadium's own (None: it has none, or no other has it)."""
    own = project.stadium_scene_stored(sid, OWN_SCENE)
    if own is None:
        return None
    if files not in _scenes:
        found = {}
        for i in GAME_STADIUMS:
            try:
                data = files.read(SCENE.format(i))
            except chunk.ChunkError:
                continue
            if data is not None:
                found.setdefault(digest(data), i)
        _scenes[files] = found
    return _scenes[files].get(own.digest)


def automatic(files, project, sid: int, game: dict | None = None) -> tuple[dict, str, int | None]:
    """(areas, where they are from, the game's stadium of a 'copy') of a stadium without the user's own.
    game: game_areas, when many are asked."""
    game = game_areas(files) if game is None else game
    found = _of_package(project, sid)
    if found:
        return found, 'package', None
    created = project.is_created('stadium', sid)
    model = _same_scene(files, project, sid)
    if model is None and created and not project.stadium_scene_list(sid):
        model = project.stadium_source(sid)
    if model is not None and model != sid and model in game:
        return game[model], 'copy', model
    if not created:
        return game.get(sid, GAME_DEFAULT), 'game', None
    return DEFAULT, 'default', None


def patch(files, project) -> dict[str, bytes]:
    """{game path: bytes} of the game's attribute database with the areas of the stadiums the patch adds and of the
    game's ones that are not the game's any more ({} = nothing to write)."""
    own = {sid: values[FIELD] for sid, values in project.all_fields('stadium').items() if values.get(FIELD)}
    created = set(project.created('stadium'))
    stadiums = sorted(created | set(project.with_stadium_scene()) | set(own))
    if not stadiums:
        return {}
    game, areas = game_areas(files), {}
    if not game:
        return {}
    for sid in stadiums:
        found, source, _ = automatic(files, project, sid, game)
        if sid in own:
            if source == 'game' and sid not in game:
                found = DEFAULT  # its other two areas
            areas[sid] = {**found, 'home': own[sid][:4], 'away': own[sid][4:]}
        elif sid in created or source in ('package', 'copy'):
            areas[sid] = found
    if not areas:
        return {}
    try:
        vlt, binary = attribdb.with_areas(files.read(attribdb.VLT), files.read(attribdb.BIN), areas)
    except attribdb.AttribDbError:
        return {}  # a database this writer does not know: the game's stays
    return {attribdb.VLT: vlt, attribdb.BIN: binary}
