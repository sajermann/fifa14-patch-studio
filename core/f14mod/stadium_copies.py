"""Stadiums of a package that are the game's own, untouched.

A patch's package brings the stadium of each team with all of its files, also when the patch left it as the game has it.
Imported as a new stadium it takes one of the few free stadium ids and tens of MB of the patch for nothing: its teams can
play in the game's. A stadium is the game's own when what the match draws is the same: the 3D scene, its textures, where
the crowd sits and the lights' effects have the bytes of the game's stadium of the same id. Its id alone says nothing (a
patch may put another scene under an id of the game). Its name, columns, menu pictures and light settings do not count;
`differences` tells which of them are not the game's.

The same rule finds the copies a project already has (`in_project`), and `replace` puts the game's in their place.
"""
import io
import json
import os
import shutil
import sqlite3
import time
import weakref

from PIL import Image

from . import chunk, dressing, images, rendercdb, stadium_files, technical_areas
from .filestore import digest
from .project import STADIUM_ID_MARK, STADIUM_SCENE_NAME
from .stadium_files import LIGHTING, TEXTURES, TIMES_OF_DAY

UI_FOLDER = 'data/ui/'  # the menu pictures: not part of the scene
BACKUPS = 'backups'  # folder beside the project file
_digests: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()  # game files -> {game path: digest or None}
_light: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()  # game files -> {record key: {field: values}}


def _game_path(name: str, sid: int) -> str:
    return name.replace(STADIUM_ID_MARK, str(sid))


def _game_digest(files, path: str) -> str | None:
    """Digest of a file of the game (None: it has no such file, or an unreadable one); each one is read once."""
    known = _digests.setdefault(files, {})
    if path not in known:
        try:
            data = files.read(path)
        except chunk.ChunkError:
            data = None
        known[path] = digest(data) if data is not None else None
    return known[path]


def same_scene(files, sid: int, scene: dict) -> bool:
    """The scene is the one of the game's stadium `sid`. scene: {name with STADIUM_ID_MARK: digest, or a function that
    gives it (a big file is read only when the ones before it are the game's)}."""
    names = [n for n in scene if n.startswith('data/') and not n.startswith(UI_FOLDER)]
    needed = [STADIUM_SCENE_NAME] + [n for t in TIMES_OF_DAY if files.exists(
        _game_path(n := TEXTURES.format(t, id=STADIUM_ID_MARK), sid))]
    if any(n not in names for n in needed):
        return False
    paths = {n: _game_path(n, sid) for n in names}
    if not all(files.exists(p) for p in paths.values()):
        return False  # a file the game does not have (a variant per home team, say)
    for name in sorted(names, key=lambda n: (n != STADIUM_SCENE_NAME, n)):
        own = scene[name]
        if (own() if callable(own) else own) != _game_digest(files, paths[name]):
            return False
    return True


def _pixels(picture: Image.Image) -> tuple:
    rgba = picture.convert('RGBA')
    return rgba.size, rgba.tobytes()


def _game_lighting(files, sid: int) -> dict[str, dict[str, list]]:
    if files not in _light:
        found = {}
        for path in (rendercdb.BASE, rendercdb.PATCH):  # the second goes over the first
            try:
                found.update(rendercdb.records(files.read(path) or b''))
            except (rendercdb.RenderCdbError, chunk.ChunkError):
                pass
        _light[files] = {k: rendercdb.fields(v) for k, v in found.items() if rendercdb.STADIUM.match(k)}
    return {t: _light[files][key] for t in stadium_files.DEFAULT_LIGHTING
            if (key := f'stadiumdb/stad_{sid}_{t}') in _light[files]}


def differences(files, rec: dict, read, game_values: dict) -> list[str]:
    """What the package's stadium has that is not the game's, besides the scene: 'name', 'data', 'pictures', 'lighting',
    'technical' (where the coaches stand).
    rec: its record (f14mod.package); read(file): the bytes of one of its files; game_values: the editor's values of the
    game's row."""
    out, sid, values = [], rec['id'], rec.get('fields') or {}
    if values.get('name') and values['name'] != game_values.get('name'):
        out.append('name')
    if any(v != game_values.get(k) for k, v in values.items() if k not in ('name', 'hometeamid')):
        out.append('data')
    for slot, name in (rec.get('pictures') or {}).items():
        if not slot.startswith('menu_'):
            continue
        variant = int(slot.rsplit('_', 1)[1])
        path = next((p for pattern in (stadium_files.LARGE_PICTURE, stadium_files.SMALL_PICTURE)
                     if files.exists(p := pattern.format(variant, id=sid))), None)
        try:
            same = path is not None and _pixels(images.apt_picture(files.read(path))) == \
                _pixels(Image.open(io.BytesIO(read(name))))
        except (*images.UNREADABLE, OSError):
            same = False
        if not same:
            out.append('pictures')
            break
    light = next((r['data'] for r in (rec.get('tables') or {}).get('stadium_scene', []) if r['name'] == LIGHTING), None)
    if light is not None:
        try:
            theirs = json.loads(read(light))
        except ValueError:
            theirs = None
        if theirs != _game_lighting(files, sid):
            out.append('lighting')
    areas = next((r['data'] for r in (rec.get('tables') or {}).get('stadium_scene', [])
                  if r['name'] == technical_areas.SETTINGS), None)
    if areas is not None:
        try:
            theirs = json.loads(read(areas))
        except ValueError:
            theirs = None
        if theirs != technical_areas.game_areas(files).get(sid):
            out.append('technical')
    return out


def of_package(files, bundle, rec: dict, game_values: dict) -> list[str] | None:
    """None: the package's stadium is not the game's of its id (it comes in as a new one). A list: it is, with what
    still differs (`differences`). A dressing of its own shows in the match, so a stadium with one is not the game's.
    The bundle is open (Bundle.opened)."""
    if rec.get('own_dressing'):
        return None
    scene = {r['name']: r['data'] for r in (rec.get('tables') or {}).get('stadium_scene', [])}
    if not same_scene(files, rec['id'], {n: (lambda f=f: digest(bundle.read_file(f))) for n, f in scene.items()}):
        return None
    return differences(files, rec, bundle.read_file, game_values)


# ---------------------------------------------------------------- the copies the project already has

# every stadium a package brought, with the digests of its scene
PACKAGE_STADIUMS = """
    SELECT c.id, o.source_id,
           COALESCE(d.updated_at > o.imported_at, 0) AS changed,
           EXISTS (SELECT 1 FROM {p}pictures x WHERE x.kind = 'stadium' AND x.id = c.id AND x.slot = :dressing) AS dressing,
           (SELECT json_group_object(name, digest) FROM {p}stadium_scene x WHERE x.stadium_id = c.id) AS scene,
           (SELECT COALESCE(SUM(size), 0) FROM {p}stadium_scene x WHERE x.stadium_id = c.id) AS size
    FROM {p}created c JOIN {p}origins o ON o.kind = c.kind AND o.id = c.id
         LEFT JOIN {p}dates d ON d.kind = c.kind AND d.id = c.id
    WHERE c.kind = 'stadium' AND o.source LIKE 'pkg:%'"""
PARAMS = {'dressing': dressing.SLOT}


def is_copy(files, row) -> bool:
    """A row of PACKAGE_STADIUMS is the game's stadium, untouched."""
    return same_scene(files, row['source_id'], json.loads(row['scene'] or '{}'))


def in_project(files, project) -> dict[int, int]:
    """{created stadium: the game's stadium it is a copy of}."""
    con = project.connect()
    try:
        rows = con.execute(PACKAGE_STADIUMS.format(p=''), PARAMS).fetchall()
    finally:
        con.close()
    return {r['id']: r['source_id'] for r in rows if is_copy(files, r)}


def _backup(project, stadiums: list[int]) -> str:
    """The project file and every file of the stadiums, laid out as in the project folder, in a new folder of BACKUPS
    (its path). A file is linked when the disk allows it: it takes no more space, until the project lets it go."""
    folder = os.path.join(os.path.dirname(project.path), BACKUPS)
    base = target = os.path.join(folder, time.strftime('stadium-copies-%Y%m%d-%H%M%S'))
    n = 1
    while os.path.exists(target):
        n += 1
        target = f'{base}-{n}'
    os.makedirs(target)
    con = project.connect()
    try:
        out = sqlite3.connect(os.path.join(target, os.path.basename(project.path)))
        try:
            con.backup(out)
        finally:
            out.close()
        marks = ','.join('?' * len(stadiums))
        names = {r[0] for r in con.execute(
            f"SELECT file FROM stadium_scene WHERE stadium_id IN ({marks}) UNION "
            f"SELECT file FROM pictures WHERE kind = 'stadium' AND id IN ({marks})", (*stadiums, *stadiums)) if r[0]}
    finally:
        con.close()
    root = os.path.relpath(project.files.root, os.path.dirname(project.path))
    for name in names:
        source = project.files.path(name)
        copy = os.path.join(target, root, *name.split('/'))
        if not os.path.isfile(source):
            continue
        os.makedirs(os.path.dirname(copy), exist_ok=True)
        try:
            os.link(source, copy)
        except OSError:
            shutil.copy2(source, copy)
    return target


def replace(files, project, stadiums) -> dict:
    """The game's stadiums in place of these copies: their teams play in the game's one and the copies leave the
    project. What is not a copy (any more) is left alone. {'replaced': [ids], 'teams': how many, 'backup': folder}."""
    copies = in_project(files, project)
    chosen = sorted({s for s in stadiums if s in copies})
    if not chosen:
        return {'replaced': [], 'teams': 0, 'backup': None}
    backup = _backup(project, chosen)
    con = project.connect()
    try:
        con.execute('BEGIN IMMEDIATE')
        teams = 0
        for sid in chosen:
            teams += con.execute('UPDATE team_stadiums SET stadium_id = ? WHERE stadium_id = ?',
                                 (copies[sid], sid)).rowcount
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()
    for sid in chosen:
        project.delete('stadium', sid)
    return {'replaced': chosen, 'teams': teams, 'backup': backup}
