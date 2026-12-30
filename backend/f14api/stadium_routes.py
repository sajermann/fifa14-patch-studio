"""The stadiums the user creates (f14mod.stadium_files): create (a copy of a game stadium, or from the folder
of a downloaded stadium), its scene files, delete; and the menu pictures of any stadium (one per variant). Editing names and fields is the same route as the
game's stadiums (main.save_stadium). Registered by main (imported before the interface's catch-all route)."""
import base64
import binascii
import json
from typing import Literal, Optional

from pydantic import BaseModel

from f14mod import bench_seats, dressing, fields, fifa14, images, stadium_copies, stadium_files, technical_areas
from f14mod.project import MAX_STADIUM_ID

from . import queries
from .main import ApiError, _clean_names, _png_response, _required_name, _stadium_detail, app, db, game, jobs, lang, project

class NewStadiumBody(BaseModel):
    names: dict[str, dict[str, str]] = {}
    template: Optional[int] = None  # the stadium it copies (the game's or a created one: row, scene, pictures)
    folder: Optional[str] = None  # the folder of a downloaded stadium (its scene)


class FolderBody(BaseModel):
    folder: str


class PictureBody(BaseModel):
    data: str  # the picture's file, base64


def _detail(sid: int) -> dict:
    with db() as con:
        out = _stadium_detail(con, lang(), sid)
    if out is None:
        raise ApiError(404, 'not_found')
    return out


def _created(sid: int) -> None:
    if not project().is_created('stadium', sid):
        raise ApiError(400, 'not_created')


def _read_folder(folder: str) -> tuple[int, dict[str, bytes]]:
    try:
        return stadium_files.read_folder((folder or '').strip().strip('"'))
    except stadium_files.StadiumFolderError as e:
        raise ApiError(400, f'stadium_{e.code}', e.detail)


def _game_stadium(con, sid: Optional[int]) -> bool:
    return sid is not None and con.execute('SELECT 1 FROM stadiums WHERE id = ?', (sid,)).fetchone() is not None


@app.post('/api/stadiums')
def create_stadium(body: NewStadiumBody):
    """A new stadium with the first free id: a copy of a game stadium (its row, scene and pictures) or of a created
    one (everything it has but the names and home team), the scene of a
    downloaded stadium's folder over the row of the stadium it replaced (or the generic stadium), or, with neither,
    from scratch (blank: it stays out of the patch until it gets a folder)."""
    _required_name('stadium', body.names)
    scene = None
    if body.folder:
        replaced, scene = _read_folder(body.folder)
    with db() as con:
        sid = queries.free_stadium_id(con)
        if sid is None:
            raise ApiError(409, 'limit_stadiums', str(MAX_STADIUM_ID))
        names = _clean_names('stadium', body.names, {}, set(queries.languages(con)))
        copied = body.template if body.template is not None and project().is_created('stadium', body.template) else None
        if body.template is not None and copied is None and not _game_stadium(con, body.template):
            raise ApiError(400, 'field_out_of_range', 'template')
        template = None if copied is not None else body.template
        if template is None and copied is None and scene is not None:  # the folder's stadium replaced one of the game's: its row fits
            template = replaced if _game_stadium(con, replaced) else fifa14.TEMPLATE_STADIUM
    p = project()
    p.create('stadium', sid, names)  # the database name comes from the full name (builder.add_created)
    if copied is None:
        p.set_stadium_source(sid, template)
    else:
        p.copy_stadium(copied, sid)
    if scene:
        p.set_stadium_scene(sid, scene)
        p.set_stadium_folder_source(sid, replaced)
    return _detail(sid)


class HiddenBody(BaseModel):
    hidden: bool


@app.put('/api/stadiums/{sid}/hidden')
def set_stadium_hidden(sid: int, body: HiddenBody):
    """Hide: a created stadium is left out of the patch (kept in the project; its teams play in their game stadium
    meanwhile). The game's stadiums are not hidden."""
    _created(sid)
    project().set_hidden('stadium', sid, body.hidden)
    return _detail(sid)


@app.delete('/api/stadiums/{sid}')
def delete_stadium(sid: int):
    """A created stadium leaves the project (its teams play in the game's stadium again)."""
    _created(sid)
    project().delete('stadium', sid)
    return {'deleted': sid}


# ---- the copies of the game's stadiums a package brought (f14mod.stadium_copies) ------------------------------------

class CopiesBody(BaseModel):
    ids: list[int]


@app.get('/api/stadium-copies')
def list_stadium_copies():
    """The stadiums that came in from a package and are the game's own, untouched: {id, name, game_id, game_name, teams,
    size, changed (the user edited it since, or it has a dressing)}. Compared by their files' content (the game's are
    read once per game)."""
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    files = game.files()
    with db() as con:
        rows = queries.stadium_copies(con, lang())
    return {'items': [{'id': r['id'], 'name': r['name'], 'game_id': r['source_id'], 'game_name': r['game_name'],
                       'teams': r['teams'], 'size': r['size'], 'changed': bool(r['changed'] or r['dressing'])}
                      for r in rows if stadium_copies.is_copy(files, r)]}


@app.post('/api/stadium-copies/replace')
def replace_stadium_copies(body: CopiesBody):
    """The game's stadiums in place of these copies ({replaced, teams, backup}); the project is backed up first. Not
    while a build, an install, an import or a bulk delete runs."""
    from .main import _bulk_lock  # noqa: PLC0415
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    view = jobs.view()
    if (view and view['state'] == 'running') or not _bulk_lock.acquire(blocking=False):
        raise ApiError(409, 'busy')
    try:
        return stadium_copies.replace(game.files(), project(), body.ids)
    finally:
        _bulk_lock.release()


def _stadium(sid: int) -> None:
    """A stadium of the game or one the user created."""
    with db() as con:
        if con.execute('SELECT 1 FROM v_stadiums WHERE id = ?', (sid,)).fetchone() is None:
            raise ApiError(404, 'not_found')


@app.put('/api/stadiums/{sid}/scene')
def set_stadium_scene(sid: int, body: FolderBody):
    """The scene of a downloaded stadium's folder (replaces the one it had; a game stadium's goes into the patch
    under its id)."""
    _stadium(sid)
    replaced, scene = _read_folder(body.folder)
    project().set_stadium_scene(sid, scene)
    project().set_stadium_folder_source(sid, replaced)
    return _detail(sid)


def _scene_benches(sid: int, read) -> list[int] | None:
    data = stadium_files.stadium_file(game.files(), project(), sid, stadium_files.SCENE.format(id=sid))
    return read(data) if data else None


@app.get('/api/stadiums/{sid}/sideline')
def stadium_sideline(sid: int):
    """Where the coaches stand and the substitutes sit when the user sets nothing (null = the stadium has none), and
    where the coaches' areas are from. Read from the files: asked only when their tab is opened."""
    _stadium(sid)
    areas, source, model = technical_areas.current(game.files(), project(), sid)
    name = None
    if model is not None:
        with db() as con:
            found = con.execute(f'SELECT {queries._stadium_name()} FROM v_stadiums s WHERE s.id = :id',  # noqa: SLF001
                                {'lang': lang(), 'id': model}).fetchone()
        name = found[0] if found else None
    return {'technical_areas': areas and technical_areas.as_field(areas), 'source': source, 'stadium': model,
            'stadium_name': name, 'bench_seats': _scene_benches(sid, bench_seats.read),
            'game_areas': technical_areas.as_field(technical_areas.GAME_DEFAULT)}


@app.get('/api/stadiums/{sid}/sideline/automatic')
def automatic_sideline(sid: int, field: Literal['technical_areas', 'bench_seats']):
    """The places proposed for the coaches or the substitutes (the button of their tab; nothing is saved). null = no
    bench stands out in the scene. source: where the coaches' areas are from (technical_areas.automatic)."""
    _stadium(sid)
    if field == bench_seats.FIELD:
        return {'value': _scene_benches(sid, bench_seats.find)}
    benches = project().fields('stadium', sid).get(bench_seats.FIELD) or _scene_benches(sid, bench_seats.read)
    areas, source = technical_areas.automatic(game.files(), project(), sid, benches)
    return {'value': technical_areas.as_field(areas), 'source': source}


@app.get('/api/stadiums/{sid}/defaults')
def stadium_defaults(sid: int):
    """The values a stadium can be filled with: those of the game stadium its folder was made for (they fit its 3D:
    e.g. where the boards stand), else the generic stadium's."""
    _stadium(sid)
    folder = project().stadium_folder_source(sid)
    with db() as con:
        source = folder if _game_stadium(con, folder) else fifa14.TEMPLATE_STADIUM
        row = con.execute('SELECT raw FROM stadiums WHERE id = ?', (source,)).fetchone()
        name = con.execute(f'SELECT {queries._stadium_name()} FROM v_stadiums s WHERE s.id = :id',  # noqa: SLF001
                           {'lang': lang(), 'id': source}).fetchone()
    raw = json.loads(row[0]) if row and row[0] else {}
    return {'id': source, 'name': name[0] if name else None,
            'values': {f: raw.get(f) for f in fields.STADIUM_REQUIRED if raw.get(f) is not None}}


@app.delete('/api/stadiums/{sid}/scene')
def remove_stadium_scene(sid: int):
    """Back to the game's 3D (a game stadium) or the one of the stadium it starts from."""
    _stadium(sid)
    project().set_stadium_scene(sid, None)
    project().set_stadium_folder_source(sid, None)
    return _detail(sid)


def _picture_variant(sid: int, variant: int) -> None:
    """A stadium (the game's or a created one) and one of its menu picture variants."""
    if variant not in stadium_files.PICTURE_VARIANTS:
        raise ApiError(404, 'not_found')
    _stadium(sid)


@app.put('/api/stadiums/{sid}/picture/{variant}')
def set_stadium_picture(sid: int, variant: int, body: PictureBody):
    """A menu picture of the stadium (game's or created): the patch draws it into that variant's archives (both
    sizes)."""
    _picture_variant(sid, variant)
    try:
        png = images.normalize_picture(base64.b64decode(body.data, validate=True))
    except (images.PictureError, binascii.Error) as e:
        raise ApiError(400, 'bad_picture', str(e))
    project().set_picture('stadium', sid, stadium_files.picture_slot(variant), png)
    return _detail(sid)


@app.delete('/api/stadiums/{sid}/picture/{variant}')
def remove_stadium_picture(sid: int, variant: int):
    """Back to the picture the stadium had (the game's, the folder's or the copied stadium's)."""
    _picture_variant(sid, variant)
    project().set_picture('stadium', sid, stadium_files.picture_slot(variant), None)
    return _detail(sid)


@app.put('/api/stadiums/{sid}/dressing')
def set_stadium_dressing(sid: int, body: PictureBody):
    """The picture of the stadium's "tournament" part (f14mod.dressing), shown in the matches whose competition has
    no dressing of the game's."""
    _stadium(sid)
    try:
        png = images.normalize_picture(base64.b64decode(body.data, validate=True))
    except (images.PictureError, binascii.Error) as e:
        raise ApiError(400, 'bad_picture', str(e))
    project().set_picture('stadium', sid, dressing.SLOT, png)
    return _detail(sid)


@app.delete('/api/stadiums/{sid}/dressing')
def remove_stadium_dressing(sid: int):
    """No dressing of the user's: the part shows nothing in those matches."""
    _stadium(sid)
    project().set_picture('stadium', sid, dressing.SLOT, None)
    return _detail(sid)


@app.get('/api/image/stadium-dressing/{sid}')
def stadium_dressing_image(sid: int, size: Optional[int] = None):
    """The stadium's dressing the user gave it."""
    own = project().picture('stadium', sid, dressing.SLOT)
    if own is None:
        raise ApiError(404, 'not_found')
    return _png_response(images.decode_png(own[0]), size)


def own_image(sid: int, variant: int, size: Optional[int]):
    """The menu picture the user gave the stadium's variant, or None (called by main.stadium_image)."""
    own = project().picture('stadium', sid, stadium_files.picture_slot(variant))
    return _png_response(images.decode_png(own[0]), size) if own is not None else None


def created_image(sid: int, variant: int, size: Optional[int]):
    """The menu picture of a created stadium: its folder's, else the one of the stadium it starts from (called by
    main.stadium_image)."""
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    files = game.files()
    for pattern in (stadium_files.LARGE_PICTURE, stadium_files.SMALL_PICTURE):
        data = stadium_files.stadium_file(files, project(), sid, pattern.format(variant, id=sid))
        if data is not None:
            try:
                return _png_response(images.apt_picture(data), size)
            except images.UNREADABLE as e:
                raise ApiError(422, 'unreadable_file', str(e))
    raise ApiError(404, 'not_found')
