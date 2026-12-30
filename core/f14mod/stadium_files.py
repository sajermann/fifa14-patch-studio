"""The files of a stadium the user creates: read from the folder of a downloaded stadium, and written into
the patch under the stadium's own id.

A stadium of the game is (same in the clean game and in the patches):
  data/sceneassets/stadium/stadium_<id>.rx3                    the scene
  data/sceneassets/stadium/stadium_<id>_<tod>_textures.rx3     its textures (1 = day, 3 = night)
  data/sceneassets/crowdplacement/crowd_<id>_<tod>.dat         where the crowd sits
  data/sceneassets/fx/glares_<id>_<n>.lnx / .rx3               the lights' glares (n = 0 1 3 4); the .lnx is text and
                                                               names its effect 'glares_<id>_<n>'
  data/sceneassets/volumefx/volumefx_<id>_<n>.rx3              (only some stadiums)
  data/ui/artassets/stadium/stadium_<id>_<v>.big               menu picture, small (Apt archive, one DDS texture)
  data/ui/artassets/stadiumsbig/st_<id>_<v>.big                menu picture, large (v = 0 1 3 4)
Nothing inside the files names the id but the .lnx effect (the scene's texture names are its own numbering), so a
stadium moves to another id by renaming its files. The light and sky of each time of day are not in a file of the
stadium: they are its records in the game's rendering settings (f14mod.rendercdb), which a stadium with a new id needs
too (lighting_patch); the ones that came with it are kept beside its scene files, as LIGHTING. A downloaded stadium
usually replaces one of the game's (its files carry that id); here it becomes a new stadium.
"""
import io
import json
import math
import os
import re
import struct

from PIL import Image

from . import bench_seats, chunk, fifa14, images, rendercdb, technical_areas
from .filestore import StoredFile
from .project import STADIUM_ID_MARK, STADIUM_PICTURE

# {regex of a file name: game path with {id} and the regex groups}
PATTERNS = [
    (re.compile(r'stadium_(\d+)\.rx3$', re.I), 'data/sceneassets/stadium/stadium_{id}.rx3'),
    (re.compile(r'stadium_(\d+)_(\d+)_textures\.rx3$', re.I), 'data/sceneassets/stadium/stadium_{id}_{0}_textures.rx3'),
    (re.compile(r'crowd_(\d+)_(\d+)\.dat$', re.I), 'data/sceneassets/crowdplacement/crowd_{id}_{0}.dat'),
    (re.compile(r'glares_(\d+)_(\d+)\.lnx$', re.I), 'data/sceneassets/fx/glares_{id}_{0}.lnx'),
    (re.compile(r'glares_(\d+)_(\d+)\.rx3$', re.I), 'data/sceneassets/fx/glares_{id}_{0}.rx3'),
    (re.compile(r'volumefx_(\d+)_(\d+)\.rx3$', re.I), 'data/sceneassets/volumefx/volumefx_{id}_{0}.rx3'),
    (re.compile(r'stadium_(\d+)_(\d+)\.big$', re.I), 'data/ui/artassets/stadium/stadium_{id}_{0}.big'),
    (re.compile(r'st_(\d+)_(\d+)\.big$', re.I), 'data/ui/artassets/stadiumsbig/st_{id}_{0}.big'),
]
SCENE = 'data/sceneassets/stadium/stadium_{id}.rx3'
TEXTURES = 'data/sceneassets/stadium/stadium_{id}_{0}_textures.rx3'
TIMES_OF_DAY = (1, 3)
GLARE_VARIANTS = (0, 1, 3, 4)
GLARES_NAME = re.compile(rb'(Effect name=")glares_[^"]*"')
LIGHTING = 'lighting.json'  # name in stadium_scene of the stadium's light and sky settings: not a file of the game
# the settings of a stadium that brought none: the ones the game has for a common stadium (clear sky at day and night)
# and the known patches give to every stadium they add. env_*: groups of time of the match, sky folder, sky, light
_SKIES = {'1': ([0, 1, 6, 1, .2, 1, 6, 1, .8, 4, 10, 4],
                [0, 0, 1000, 0, .5, 0, 1000, 0, .8, 0, 1000, 0], [0, 0, 1000, 0]),
          '3': ([0, 3, 105, 3, .2, 3, 105, 3, .4, 3, 105, 3, .6, 3, 105, 3],
                [0, 3, 1000, 3, .2, 3, 1000, 3, .4, 3, 1000, 3, .6, 3, 1000, 3], [0, 3, 1000, 3])}
_LIGHTS = {'1': ('stad_dynamic_day_1', 'stad_overcast_1', 'stad_rain_1', 'stad_snow_1'),
           '3': ('stad_night_1', 'stad_night_1', 'stad_rain_night_1', 'stad_snow_night_1')}
DEFAULT_LIGHTING = {t: {'env_dry': dry, 'env_overcast': overcast, 'env_rain': wet, 'env_snow': wet,
                        **{f'weather_{w}': [s] for w, s in zip(('dry', 'overcast', 'rain', 'snow'), _LIGHTS[t])}}
                    for t, (dry, overcast, wet) in _SKIES.items()}
SETTINGS = (LIGHTING, technical_areas.SETTINGS)  # what stadium_scene keeps that is not a file of the game
PICTURE_VARIANTS = (0, 1, 3, 4)
SMALL_PICTURE, LARGE_PICTURE = PATTERNS[6][1], PATTERNS[7][1]
MAX_FOLDER_FILES = 5000  # a folder with more files than this is not a stadium's


class StadiumFolderError(ValueError):
    """The folder is not one stadium: `code` names the message (no_stadium, several_stadiums, no_scene, no_textures,
    folder_missing, too_many_files)."""

    def __init__(self, code: str, detail: str = ''):
        super().__init__(f'{code}: {detail}')
        self.code, self.detail = code, detail


def _path(pattern: str, sid, groups) -> str:
    return pattern.format(*groups, id=sid)


def game_paths(sid: int) -> list[str]:
    """Every file a stadium can have (the scene's and the menu pictures)."""
    out = [SCENE.format(id=sid)]
    out += [TEXTURES.format(t, id=sid) for t in TIMES_OF_DAY]
    out += [_path(PATTERNS[2][1], sid, (t,)) for t in TIMES_OF_DAY]
    for n in GLARE_VARIANTS:
        out += [_path(PATTERNS[3][1], sid, (n,)), _path(PATTERNS[4][1], sid, (n,))]
    out += [_path(PATTERNS[5][1], sid, (n,)) for n in (0, 1, 3)]
    for v in PICTURE_VARIANTS:
        out += [_path(SMALL_PICTURE, sid, (v,)), _path(LARGE_PICTURE, sid, (v,))]
    return out


def _glares_renamed(data: bytes, path: str, sid) -> bytes:
    """The .lnx with its effect named after the stadium and its own file (`path`): 'glares_<sid>_<n>', whatever it was
    named (a patch's file may keep the name of the stadium it was copied from). A packed file comes out unpacked."""
    variant = re.search(r'_(\d+)\.lnx$', path, re.I).group(1)
    return GLARES_NAME.sub(rf'\g<1>glares_{sid}_{variant}"'.encode(), chunk.decode(data))


def read_folder(folder: str) -> tuple[int, dict[str, bytes]]:
    """(the id the folder's stadium had, {name with STADIUM_ID_MARK: bytes}) of a downloaded stadium's folder (any
    layout: only the file names count). Raises StadiumFolderError."""
    if not folder or not os.path.isdir(folder):
        raise StadiumFolderError('folder_missing', folder or '')
    found: dict[int, dict[str, str]] = {}
    count = 0
    for root, _dirs, names in os.walk(folder):
        for name in names:
            count += 1
            if count > MAX_FOLDER_FILES:
                raise StadiumFolderError('too_many_files', str(MAX_FOLDER_FILES))
            if name.lower().startswith('specificstadium'):
                continue  # a patch's variant per home team: not part of a stadium
            for regex, pattern in PATTERNS:
                m = regex.fullmatch(name)
                if m:
                    sid, groups = int(m.group(1)), m.groups()[1:]
                    found.setdefault(sid, {})[_path(pattern, STADIUM_ID_MARK, groups)] = os.path.join(root, name)
                    break
    stadiums = {sid: files for sid, files in found.items() if SCENE.format(id=STADIUM_ID_MARK) in files}
    if not found:
        raise StadiumFolderError('no_stadium')
    if not stadiums:
        raise StadiumFolderError('no_scene')
    if len(stadiums) > 1:
        raise StadiumFolderError('several_stadiums', ', '.join(str(s) for s in sorted(stadiums)))
    sid, paths = next(iter(stadiums.items()))
    if not any(TEXTURES.format(t, id=STADIUM_ID_MARK) in paths for t in TIMES_OF_DAY):
        raise StadiumFolderError('no_textures')
    out = {}
    for name, path in sorted(paths.items()):
        with open(path, 'rb') as f:
            data = f.read()
        if name.endswith('.lnx'):
            data = _glares_renamed(data, name, STADIUM_ID_MARK)
        out[name] = data
    return sid, out


# ---- the patch -------------------------------------------------------------------------------------------------

def _shown_size(archive: bytes) -> tuple[tuple[int, int], tuple[int, int], bytes] | None:
    """((texture width, height), (drawn width, height), the texture) of a menu picture archive."""
    try:
        entries = images._big_entries(archive)  # noqa: SLF001
    except images.UNREADABLE:
        return None
    texture = next((d for d in entries.values() if d[:4] == b'DDS '), None)
    data = next((d for d in entries.values() if d.startswith(images.APT_DATA)), b'')
    if texture is None or len(texture) < 128:
        return None
    height, width = struct.unpack('<II', texture[12:20])
    shown = (width, height)
    if len(data) >= images.APT_SHAPE_SIZE + 8:
        w, h = struct.unpack('<ff', data[images.APT_SHAPE_SIZE:images.APT_SHAPE_SIZE + 8])
        if 0 < w <= width and 0 < h <= height:
            shown = (round(w), round(h))
    return (width, height), shown, texture


def picture_archive(archive: bytes, picture: Image.Image) -> bytes | None:
    """The menu picture archive with our picture in its texture (covering the part the screen draws); None when the
    archive cannot take it (then the original stays)."""
    found = _shown_size(archive)
    if found is None:
        return None
    (width, height), shown, texture = found
    canvas = Image.new('RGBA', (width, height), (0, 0, 0, 255))
    canvas.paste(images.cover(picture, shown), (0, 0))
    buf = io.BytesIO()
    canvas.save(buf, 'DDS', pixel_format='DXT5')
    ours = buf.getvalue()
    if len(ours) != len(texture):  # a texture with mipmaps or another format: the archive's sizes would change
        return None
    at = archive.index(texture)
    return archive[:at] + ours + archive[at + len(texture):]


def _moved(path: str, old, new) -> str:
    """A stadium's game path under another id (only the file name holds it)."""
    folder, _, name = path.rpartition('/')
    return f'{folder}/' + name.replace(f'_{old}_', f'_{new}_', 1).replace(f'_{old}.', f'_{new}.', 1)


def _marked(path: str, sid: int) -> str:
    return _moved(path, sid, STADIUM_ID_MARK)


def own_name(name: str, sid: int) -> str:
    """The game path of a stadium_scene name under the stadium's id."""
    return _moved(name, STADIUM_ID_MARK, sid)


def _template(project, sid: int) -> int | None:
    """Whose files a stadium uses where it has none of its own: a created stadium's template (None from scratch),
    a game stadium's own."""
    return project.stadium_source(sid) if project.is_created('stadium', sid) else sid


def stadium_file(files, project, sid: int, path: str, stored: bool = False):
    """A file of a stadium (`path` = its game path under `sid`): its own (the folder the user gave), else the one of
    the stadium it starts from (a game stadium: its own in the game; the menu pictures only, once it has a folder).
    stored: an own file that goes as it is comes as a filestore.StoredFile (the build links it, without reading)."""
    mark = _marked(path, sid)
    if stored and not path.endswith('.lnx'):
        found = project.stadium_scene_stored(sid, mark)
        if found is not None:
            return found
    own = project.stadium_scene_file(sid, mark)
    if own is not None:
        return _glares_renamed(own, path, sid) if path.endswith('.lnx') else own
    if project.stadium_scene_list(sid) and not mark.startswith('data/ui/'):
        return None  # a stadium of its own takes nothing of the template's scene
    template = _template(project, sid)
    if template is None:
        return None
    data = files.read(_moved(path, sid, template))
    if data is not None and path.endswith('.lnx'):
        data = _glares_renamed(data, path, sid)
    return data


class CreatedStadiumFiles:
    """The game's files with a stadium's own files under its id (the 3D preview reads it like the game): a created
    stadium's, or a game stadium's folder (then nothing of the game's own scene)."""

    def __init__(self, files, project, sid: int):
        self.files, self.project, self.sid = files, project, sid

    def read(self, path: str) -> bytes | None:
        if f'_{self.sid}' in path and ('/stadium/' in path or '/stadiumsbig/' in path):
            return stadium_file(self.files, self.project, self.sid, path)
        return self.files.read(path)

    def exists(self, path: str) -> bool:
        """Without reading the file (a stadium's textures are hundreds of MB)."""
        if f'_{self.sid}' in path and ('/stadium/' in path or '/stadiumsbig/' in path):
            own = self.project.stadium_scene_list(self.sid)
            mark = _marked(path, self.sid)
            if own and not mark.startswith('data/ui/'):
                return mark in own
            template = _template(self.project, self.sid)
            return mark in own or (template is not None and self.files.exists(_moved(path, self.sid, template)))
        return self.files.exists(path)


class SceneList:
    """Which of its files a stadium has, knowing its own already ({name: size}, as in stadium_scene) and the stadium whose
    files it starts from (None = from scratch): nothing is read or asked of the project."""

    def __init__(self, files, sid: int, own: dict[str, int], template: int | None):
        self.files, self.sid, self.own, self.template = files, sid, own, template

    def exists(self, path: str) -> bool:
        """A file of the scene (not a menu picture)."""
        if self.own:
            return _marked(path, self.sid) in self.own
        return self.template is not None and self.files.exists(_moved(path, self.sid, self.template))


def picture_slot(variant: int) -> str:
    """The project's picture slot of a stadium's menu picture."""
    return STADIUM_PICTURE.format(variant)


def own_pictures(project, sid: int) -> list[int]:
    """The variants the user gave a picture of their own."""
    return [v for v in PICTURE_VARIANTS if project.picture('stadium', sid, picture_slot(v)) is not None]


def _draw_pictures(project, sid: int, read) -> dict[str, bytes]:
    """{game path: archive} of the menu pictures the user gave the stadium, drawn into its archives (`read(path)` =
    the archive it has, bytes or a StoredFile; one that cannot take the picture keeps its own)."""
    def read_bytes(path):
        data = read(path)
        return data.read() if isinstance(data, StoredFile) else data
    out = {}
    for v in PICTURE_VARIANTS:
        picture = project.picture('stadium', sid, picture_slot(v))
        if picture is None:
            continue
        img = images.decode_png(picture[0])
        for pattern in (SMALL_PICTURE, LARGE_PICTURE):
            path = pattern.format(v, id=sid)
            archive = read_bytes(path)
            made = picture_archive(archive, img) if archive is not None else None
            if made is not None:
                out[path] = made
    return out


def _seat_substitutes(project, sid: int, out: dict, files=None) -> None:
    """The user's places for the substitutes (f14mod.bench_seats) go in the scene of `out`, else in the game's (`files`)."""
    value = (project.fields('stadium', sid) or {}).get(bench_seats.FIELD)
    if not value:
        return
    path = SCENE.format(id=sid)
    data = out.get(path)
    if data is None and files is not None:
        data = files.read(path)
    if data is None:
        return
    try:
        out[path] = bench_seats.write(data.read() if isinstance(data, StoredFile) else data, value)
    except ValueError:
        pass  # a scene this writer cannot read goes as it is


def patch_files(files, project, sid: int) -> dict:
    """{game path: bytes or StoredFile} of a created stadium: its scene (own or the template's) and its menu pictures (with the
    user's pictures drawn into them)."""
    out = {}
    for path in game_paths(sid):
        data = stadium_file(files, project, sid, path, stored=True)
        if data is not None:
            out[path] = data
    _seat_substitutes(project, sid, out)
    # a stadium without menu archives (made from scratch) draws the user's pictures into the generic stadium's
    out.update(_draw_pictures(project, sid, lambda p: out.get(p) or files.read(_moved(p, sid, fifa14.TEMPLATE_STADIUM))))
    return out


def game_stadium_files(files, project, sid: int) -> dict:
    """{game path: bytes or StoredFile} of a game stadium the user changed: the files of the folder the user gave it (under its id)
    and the menu pictures the user replaced (drawn into the folder's archives, else the game's); its scene too when the
    user moved the substitutes."""
    out = {}
    for name in project.stadium_scene_list(sid):
        if name in SETTINGS:
            continue
        if name.endswith('.lnx'):
            out[own_name(name, sid)] = _glares_renamed(project.stadium_scene_file(sid, name), name, sid)
        else:  # as it is: linked into the patch, not read
            out[own_name(name, sid)] = project.stadium_scene_stored(sid, name)
    _seat_substitutes(project, sid, out, files)
    out.update(_draw_pictures(project, sid, lambda p: out.get(p) or files.read(p)))
    return out


# ---- light and sky ---------------------------------------------------------------------------------------------

def _own_lighting(project, sid: int, sets: set[str]) -> dict[str, dict[str, list]]:
    """The settings that came with the stadium's scene ({time of day: {field: values}}); a time of day the game cannot
    use (a light set it does not have, or a value that is not one) is left out."""
    raw = project.stadium_scene_file(sid, LIGHTING)
    try:
        found = json.loads(raw) if raw else {}
    except ValueError:
        return {}

    def usable(values) -> bool:
        if not isinstance(values, dict) or not values:
            return False
        for name, items in values.items():
            if not name.isascii() or not 0 < len(name) < 256 or not isinstance(items, list) or not items:
                return False
            if name.startswith('weather_'):
                if not all(isinstance(v, str) and v in sets for v in items):
                    return False
            elif not all(isinstance(v, (int, float)) and math.isfinite(v) and abs(v) < 1e9 for v in items):
                return False
        return True
    return {t: v for t, v in found.items() if usable(v)} if isinstance(found, dict) else {}


def lighting_patch(files, project) -> bytes | None:
    """The game's `rendering_patch.cdb` with the settings of the stadiums the patch adds or gives another scene; None
    = nothing to add. A created stadium takes the ones that came with its scene, else (a copy of a game stadium, which
    uses that stadium's scene) the game stadium's, else the default ones; a game stadium only the ones that came with
    its new scene (it has its own in the game)."""
    def read(path):
        try:
            return rendercdb.records(files.read(path) or b'')
        except rendercdb.RenderCdbError:
            return []  # no such file in this game
    created = set(project.created('stadium'))
    stadiums = sorted(created | set(project.with_stadium_scene()))
    if not stadiums:
        return None
    base, patch = read(rendercdb.BASE), dict(read(rendercdb.PATCH))
    game = {**dict(base), **patch}
    sets = {key.split('/')[0] for key in game} | {s for names in _LIGHTS.values() for s in names}
    added = {}
    for sid in stadiums:
        own = _own_lighting(project, sid, sets)
        template = project.stadium_source(sid) if sid in created and not has_own_files(project, sid) else None
        for t in DEFAULT_LIGHTING:
            record = rendercdb.record(own[t]) if t in own else None
            if record is None and sid in created:
                record = game.get(f'stadiumdb/stad_{template}_{t}') or rendercdb.record(DEFAULT_LIGHTING[t])
            if record is not None:
                added[f'stadiumdb/stad_{sid}_{t}'] = record
    return rendercdb.build(list({**patch, **added}.items())) if added else None


def has_own_files(project, sid: int) -> bool:
    """The stadium (the game's) reads its files through StadiumFiles: it has a folder of its own."""
    return bool(project.stadium_scene_list(sid))
