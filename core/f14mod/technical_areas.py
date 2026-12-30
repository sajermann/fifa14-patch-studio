"""Where the coaches stand in each stadium (f14mod.attribdb), and what the patch writes for them.

The game has measured areas for its own stadiums only: in any other one the coaches stand on the sideline. It is optional:
a stadium without areas stays without them. It has (`current`):
  1. the ones the user set (the stadium's field `technical_areas`, FIELD: [x1, y1, x2, y2] of 'home', then of 'away'; cm);
  2. 'package': the ones that came with it, as they came (kept beside its scene files, as SETTINGS);
  3. 'copy': the ones of the game's stadium it is a copy of;
  4. 'game': the game's own.
`automatic` proposes areas only when the user asks for them.

The x is the one of the 3D scene (not mirrored: the areas of the game's stadiums are on the paint of their scenes, also
where it is not symmetric). 'home' is only the first of the two in the file, in nearly all at the bigger x; the bench of
the home team is at the smaller x when the benches are at negative y, so there the first area is in front of the away one.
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
GAME_DEFAULT = {'home': [300, -3400, 100, -3600], 'away': [-300, -3400, -500, -3600]}  # to start from by hand
LIMIT = 1e5  # cm: no stadium is bigger
_scenes: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()  # game files -> {digest of a scene: stadium}


def check(value) -> list[int]:
    """The field, checked: 8 whole numbers, each area with its bigger x and y first. ValueError when it is not. Where it is
    does not matter: a stadium may have come with an odd area, and the game takes any."""
    if not isinstance(value, (list, tuple)) or len(value) != 8 or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) >= LIMIT
            for v in value):
        raise ValueError(FIELD)
    out = []
    for x1, y1, x2, y2 in (value[:4], value[4:]):
        x1, x2 = sorted((round(x1), round(x2)), reverse=True)
        y1, y2 = sorted((round(y1), round(y2)), reverse=True)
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
                    isinstance(v, bool) or not isinstance(v, (int, float)) or not abs(v) < LIMIT for v in rect):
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


def current(files, project, sid: int, game: dict | None = None) -> tuple[dict | None, str | None, int | None]:
    """(areas, where they are from, the game's stadium of a 'copy') a stadium has without the user's own; (None, None,
    None) = it has none. game: game_areas, when many are asked."""
    game = game_areas(files) if game is None else game
    found = _of_package(project, sid)
    if found:
        return found, 'package', None
    if not project.is_created('stadium', sid):
        return (game[sid], 'game', None) if sid in game else (None, None, None)
    if not project.stadium_scene_list(sid):  # a copy of a stadium of the game, with its scene
        model = project.stadium_source(sid)
        if model in game:
            return game[model], 'copy', model
    return None, None, None


def _default(near: bool) -> dict:
    """DEFAULT, on the near side of the pitch (positive y) when `near`."""
    return {a: [x1, -y2, x2, -y1] for a, (x1, y1, x2, y2) in DEFAULT.items()} if near else DEFAULT


def _painted(files, project, sid: int, benches: list[int] | None) -> dict | None:
    """The areas painted on the ground of the stadium's 3D; the warm-up ones are DEFAULT's."""
    from . import coach_lines, stadium3d, stadium_files
    own = stadium_files.CreatedStadiumFiles(files, project, sid)
    try:
        scene, textures = own.read(stadium3d.SCENE.format(sid)), own.read(stadium3d.TEXTURES.format(sid, stadium3d.TIMES[0]))
        found = scene and textures and coach_lines.find(scene, textures, benches and min(benches[3], benches[8], key=abs))
    except (ValueError, chunk.ChunkError):
        return None
    return {**_default(found[0][1] > 0), 'home': found[0], 'away': found[1]} if found else None


def automatic(files, project, sid: int, benches: list[int] | None = None) -> tuple[dict, str]:
    """(areas, where they are from) proposed to the user who asks for them: 'game', the game's for the stadium's scene
    (what it uses there, whatever is painted); 'paint', the ones painted on its ground (f14mod.coach_lines); 'default',
    DEFAULT on the side of the pitch of its benches (f14mod.bench_seats)."""
    game = game_areas(files)
    created, scene = project.is_created('stadium', sid), project.stadium_scene_list(sid)
    model = _same_scene(files, project, sid) if scene else project.stadium_source(sid) if created else sid
    if model in game:
        return game[model], 'game'
    painted = _painted(files, project, sid, benches)
    return (painted, 'paint') if painted else (_default(bool(benches) and benches[3] > 0), 'default')


def patch(files, project) -> dict[str, bytes]:
    """{game path: bytes} of the game's attribute database with the areas of the stadiums that have ones the game does not
    ({} = nothing to write). A stadium without areas gets none: its coaches stand where the game puts them."""
    own = {sid: values[FIELD] for sid, values in project.all_fields('stadium').items() if values.get(FIELD)}
    stadiums = sorted(set(project.created('stadium')) | set(project.with_stadium_scene()) | set(own))
    if not stadiums:
        return {}
    game, areas = game_areas(files), {}
    if not game:
        return {}
    for sid in stadiums:
        found, source, _ = current(files, project, sid, game)
        if sid in own:
            areas[sid] = {**(found or _default(own[sid][1] > 0)), 'home': own[sid][:4], 'away': own[sid][4:]}
        elif source in ('package', 'copy'):
            areas[sid] = found
    if not areas:
        return {}
    try:
        vlt, binary = attribdb.with_areas(files.read(attribdb.VLT), files.read(attribdb.BIN), areas)
    except attribdb.AttribDbError:
        return {}  # a database this writer does not know: the game's stays
    return {attribdb.VLT: vlt, attribdb.BIN: binary}
