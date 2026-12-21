"""Boots, goalkeeper gloves, balls, generic eyes, generic hair, generic beards and kit fonts (f14mod.equipment, f14mod.fontitems): the
game's own (edit name, files, picture; restore) and the user's (create, save, files, picture, hide, delete), and who
wears or plays with each. A player wears one through his fields shoetypecode / gkglovetypecode / eyecolorcode /
hairtypecode (eyes and hair: only a player with a generic head), a team plays with one through balltype (saved with the
player or the team); the fonts of the numbers and names are worn by the teams' kits (team_kits, f14api.kit_prints).
Registered by main (imported before the interface's catch-all route)."""
import base64
import binascii
import datetime
import io
import os
import threading
from typing import Optional

from fastapi.responses import Response
from pydantic import BaseModel

from f14mod import (appearance_thumbs, builder, equipment, fontitems, genericparts, gltf, images, patchlimits, rx3,
                    rx3mesh, t3db)
from f14mod.project import EQUIPMENT_KINDS, EQUIPMENT_NEEDS, EQUIPMENT_PICTURE, equipment_missing

from . import kit_prints, limits, paging, queries
from .main import ApiError, app, db, game, lang, number_inks, number_missing, own_ink, own_missing, project

NAME_MAX = 60
TEXT_MAX = 200
THUMB_WIDTH = 256
BEARD = 'beard'
BEARD_COLOR = 1  # the beard color (facialhaircolorcode) its picture is drawn in: a dark one
_thumbs: dict[tuple, bytes] = {}  # (kind, code, version) -> PNG (drawn pictures take ~0.5 s)
_thumbs_lock = threading.Lock()


def _iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if t else None


def _kind(kind: str) -> str:
    if kind not in EQUIPMENT_KINDS:
        raise ApiError(404, 'not_found')
    return kind


def _game_codes(kind: str) -> list[int]:
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    cache = getattr(game, '_equipment_codes', None)
    if cache is None or cache[0] is not game.files():
        cache = game._equipment_codes = (game.files(), {})  # noqa: SLF001
    if kind not in cache[1]:
        cache[1][kind] = equipment.game_codes(game.files(), kind)
    return cache[1][kind]


_names_cache: dict[tuple, dict[int, str]] = {}


def _game_names(kind: str) -> dict[int, str]:
    """{code: the game's own name} in the shown language (else English): the boots' and gloves' names of the game's
    edit player screen, the balls' of the match settings."""
    if kind == fontitems.NAME:  # the fonts' own names (the originals cache has them: read once per game)
        key = (id(game.files()), kind)
        if key not in _names_cache:
            with db() as con:
                _names_cache[key] = {f['id']: f['name'] for f in queries.kit_fonts(con)['name'] if f['name']}
        return _names_cache[key]
    if kind not in equipment.NAME_STRING:  # the generic eyes and hair have no name in the game
        return {}
    files, code_lang = game.files(), lang()
    key = (id(files), kind, code_lang)
    if key not in _names_cache:
        prefixes = [equipment.NAME_STRING[kind].split('{')[0]]
        if kind == 'glove':
            prefixes += [p.split('{')[0] for p in equipment.GLOVE_NAME_SPELLINGS]
        out: dict[int, str] = {}
        for language in dict.fromkeys(('eng_us', code_lang)):  # the shown language wins
            for name in (language, f'{language}_upd'):
                raw = files.read(f'data/loc/{name}.db')
                if raw is None:
                    continue
                for sid, text in t3db.read_strings(raw, lambda s: s.startswith(tuple(prefixes))).items():
                    number = sid.rsplit('_', 1)[-1]
                    if number.isdigit() and text:
                        out[int(number)] = text
        _names_cache[key] = out
    return _names_cache[key]


def _exists(kind: str, code: int) -> bool:
    return project().is_created(kind, code) or code in _game_codes(kind)


def _wearers(con, kind: str, codes: Optional[list[int]] = None) -> dict[int, list[dict]]:
    """{code: [{id, name, is_new}]} of the players (boot, glove, eyes, hair) or teams (ball) wearing it, as saved or the
    game's."""
    if kind in fontitems.KINDS:  # the teams with a kit that shows it
        return kit_prints.wearers(con, kind, lang(), set(codes) if codes is not None else None)
    sql = limits.wearers_sql(patchlimits.LIMITS[kind])
    out: dict[int, list[dict]] = {}
    wanted = set(codes) if codes is not None else None
    only = f" AND code IN ({','.join(str(int(c)) for c in wanted)})" if wanted else ''
    for r in con.execute(f'SELECT * FROM ({sql}) WHERE code > 0{only} ORDER BY name', {'lang': lang()}):
        if wanted is None or r['code'] in wanted:
            out.setdefault(int(r['code']), []).append({'id': r['id'], 'name': r['name'], 'is_new': bool(r['is_new'])})
    return out


def _detail(kind: str, code: int, wearers: Optional[list[dict]] = None,
            fit: Optional[patchlimits.Fit] = None, names: Optional[dict[int, dict[str, str]]] = None,
            uses: Optional[dict] = None) -> dict:
    """names: {code: {file name: digest}} of the kind's items, when the caller has them (a list); uses: {what is
    worn: how many} (a number font: the kits of each color)."""
    p = project()
    created = p.is_created(kind, code)
    if not created and code not in _game_codes(kind):
        raise ApiError(404, 'not_found')
    saved = p.fields(kind, code)
    files = p.equipment_names(kind).get(code, {}) if names is None else names.get(code, {})
    own_picture = p.picture(kind, code, EQUIPMENT_PICTURE)
    if wearers is None:
        with db() as con:
            wearers = _wearers(con, kind, [code]).get(code, [])
    created_at, updated_at = p.dates(kind, code)
    needs = EQUIPMENT_NEEDS[kind]
    return {
        'kind': kind, 'code': code, 'is_new': created,
        'name': saved.get('name') or '', 'game_name': None if created else _game_names(kind).get(code),
        'credits': saved.get('credits') or '', 'credits_url': saved.get('credits_url'),
        'hidden': created and code in p.hidden(kind),
        'edited': not created and bool(saved or files or own_picture),
        # a beard: hundreds of files (one skin per combination), only counted (`skins`)
        'files': [] if kind == BEARD else sorted(files), 'needs': list(needs),
        'complete': (not created) or not equipment_missing(kind, files),
        'skins': len(files) if kind == BEARD else None,
        # a hair without its hair seen from afar (sent, or the game's of its code): the player is bald from afar
        'lod_missing': kind == 'hair' and 'lod' not in files and (created or not game.files().exists(
            equipment.lod_path(code))),
        # the user's picture (its version), else a picture drawn from the files
        'picture': own_picture[1] if own_picture else None,
        'version': updated_at or 0,
        # a glove the game's edit player screen does not list (a new code: its name does not show there)
        'listed': kind != 'glove' or code in _game_codes('glove'),
        'wearers': wearers, 'wearer_count': len(wearers),
        # a limited kind (f14mod.patchlimits): 'in' = goes in the patch (under `patch_code`), 'over' = left out by
        # the patch's limit (the build asks what to do; `substitute` = the game's closest item its wearers would get, a
        # `nearest` limit: the hair); None = not limited, hidden or without its files
        'patch': _patch_state(fit, code) if created else None,
        'patch_code': fit.codes.get(code) if fit and created else None,
        'substitute': fit.substitute_of(code) if fit and fit.nearest and created and code in fit.over else None,
        # a number font: its color codes, the color the digits of each file show, whose the file is and how many kits
        'colors': _colors(code, files, uses or {}) if kind == fontitems.NUMBER else None,
        'created_at': _iso(created_at), 'updated_at': _iso(updated_at),
        # the edit screen's form, as the other screens (texts: the name, the credits and their page)
        'id': code, 'fields': [], 'values': {'name': '', 'credits': '', 'credits_url': ''},
        'saved': {k: saved[k] for k in ('name', 'credits', 'credits_url') if saved.get(k)},
    }


def _game_fonts() -> dict[int, list[int]]:
    """{font: [color codes]} of the game's number fonts (listed once per game)."""
    cache = getattr(game, '_number_fonts', None)
    if cache is None or cache[0] is not game.files():
        cache = game._number_fonts = (game.files(), fontitems.game_fonts(game.files(), fontitems.NUMBER))  # noqa: SLF001
    return cache[1]


def _colors(font: int, own: dict[str, str], uses: dict) -> list[dict]:
    game_colors, lost = number_inks().get(font, {}), number_missing().get(font, {})
    listed = _game_fonts().get(font, [])
    out = []
    for color in sorted({*listed, *(int(n) for n in own)}):
        mine = own.get(str(color))
        out.append({'color': color, 'rgb': own_ink(font, str(color), mine) if mine else game_colors.get(color),
                    'missing': own_missing(font, str(color), mine) if mine else lost.get(color, []),
                    'own': mine is not None, 'in_game': color in listed, 'kits': uses.get((font, color), 0)})
    return out


def _patch_state(fit: Optional[patchlimits.Fit], code: int) -> Optional[str]:
    if fit is None:
        return None
    return 'in' if code in fit.codes else 'over' if code in fit.over else None


def _fit(con, kind: str, wearers: Optional[dict[int, list]] = None) -> tuple[Optional[patchlimits.Fit], dict]:
    """(the fit of a kind, its uses); (None, {}) for one without a limit. wearers: everyone's (_wearers), when the caller
    has them (the uses are counted from them; the fonts' are counted by kit, not by team)."""
    if kind not in patchlimits.LIMITS:
        return None, {}
    if wearers is not None and patchlimits.LIMITS[kind].owner != patchlimits.KIT:
        counted = {code: len(found) for code, found in wearers.items()}
        return builder.limit_fits(game.files(), project(), {kind: counted}, (kind,))[kind], counted
    found, counted = limits.fits(con, lang(), game.files(), project(), (kind,))
    return found[kind], counted.get(kind, {})


_USES: dict[str, tuple[tuple, tuple]] = {}  # kind: (what it was counted from, (wearers, fit, uses))


def _worn(con, kind: str) -> tuple[dict[int, list[dict]], Optional[patchlimits.Fit], dict]:
    """(_wearers of every item, the kind's fit, its uses), counted again only when the project's database, the game or
    the language changed: the list's pages, its sort by wearers and its patch count without a second of counting each."""
    p = project()
    st = os.stat(p.path)
    key = (p.path, st.st_mtime_ns, st.st_size, game.catalog_path, lang())
    kept = _USES.get(kind)
    if kept is None or kept[0] != key:
        wearers = _wearers(con, kind)
        kept = _USES[kind] = (key, (wearers, *_fit(con, kind, wearers)))
    return kept[1]


FONTS = 'fonts'  # the Fonts screen: the number and the name fonts in one list
NAMES_FROM = 10000  # a name font's key in that list (both kinds have their own codes, 0 to 9999)


@app.get('/api/picker/equipment/{kind}')
def pick_equipment(kind: str, q: str = '', visible: bool = False, origin: Optional[str] = None,
                   status: Optional[str] = None, type: Optional[str] = None, sort: Optional[str] = None,
                   dir: Optional[str] = None, page: int = 1, size: int = paging.DEFAULT_PAGE_SIZE):
    """The items of a kind, a page at a time (its screen and the picker dialogs): the user's, then the game's edited
    ones, then the untouched, by name, credits or code. `kind` = fonts: both kinds of font (`type` = one of them; the
    lines' keys in `own_ids`: a name font's code + NAMES_FROM). `visible` = without the user's hidden items (what a
    player or team can wear); `origin` = project, original or edited; `status` = in (the patch) or hidden. Each line is
    the item's whole (who wears it, how it fits the patch); also the kind's `limit` and `free` codes (one kind)."""
    every = list(fontitems.KINDS) if kind == FONTS else [kind]
    for k in every:
        _kind(k)
    kinds = [type] if type in every else every
    p = project()
    with db() as con:  # who wears each item and how each kind fits the patch (the lines, the sort, the screen's count)
        worn = {k: _worn(con, k) for k in every}
    fits = {k: (fit, counted) for k, (_, fit, counted) in worn.items()}
    wanted = paging.words(q)
    rows = []
    for k in kinds:
        created = p.created(k)
        hidden = set(p.hidden(k))
        names = p.equipment_names(k)
        game_names = _game_names(k)
        dates = p.all_dates(k)
        for code in created + _game_codes(k):
            new = code in created
            is_hidden = new and code in hidden
            if (visible or status == 'in') and is_hidden or status == 'hidden' and not is_hidden:
                continue
            saved = p.fields(k, code)
            game_name = None if new else game_names.get(code)
            if not paging.found(wanted, saved.get('name'), game_name, saved.get('credits') or ('' if new else 'EA'),
                                code):
                continue
            edited = not new and bool(saved or names.get(code) or p.picture(k, code, EQUIPMENT_PICTURE))
            if origin == 'project' and not new or origin == 'original' and new or origin == 'edited' and not edited:
                continue
            created_at, updated_at = dates.get(code, (None, None))
            rows.append({'kind': k, 'code': code, 'is_new': new, 'edited': edited,
                         # what the screen shows: its name, else the game's, else "Original <code>"
                         'name': (saved.get('name') or '').strip() or (None if new else game_name or f'Original {code}'),
                         'credits': saved.get('credits') or (None if new else 'EA'),
                         'created_at': _iso(created_at), 'updated_at': _iso(updated_at)})
    def whole(page_rows: list[dict]) -> list[dict]:
        out = []
        for k in kinds:
            mine = [r['code'] for r in page_rows if r['kind'] == k]
            if not mine:
                continue
            wearers, fit, counted = worn[k]
            names = p.equipment_names(k)
            out += [_detail(k, c, wearers.get(c, []), fit, names, counted) for c in mine]
        order = {(r['kind'], r['code']): i for i, r in enumerate(page_rows)}
        return sorted(out, key=lambda e: order[(e['kind'], e['code'])])
    sorts = {'name': lambda r: r['name'], 'type': lambda r: r['kind'] == fontitems.NAME, 'credits': lambda r: r['credits'],
             'wearers': lambda r: len(worn[r['kind']][0].get(r['code'], ())), 'id': lambda r: r['code'],
             'created_at': lambda r: r['created_at'], 'updated_at': lambda r: r['updated_at']}
    out = paging.sorted_page(rows, sorts, sort, dir, page, size, expand=whole,
                             key_of=lambda r: r['code'] + (NAMES_FROM if r['kind'] == fontitems.NAME else 0))
    out['limits'] = {k: f.as_dict(c) if f else None for k, (f, c) in fits.items()}
    if kind != FONTS:
        out.update(limit=out['limits'][kind], free=len(equipment.free_codes(game.files(), kind, p.created(kind))))
    return out


@app.get('/api/equipment/{kind}')
def list_equipment(kind: str):
    """The user's items, then the game's (original or edited). A limited kind (f14mod.patchlimits) also says how its
    items fit in the patch (`limit`)."""
    _kind(kind)
    p = project()
    ids = p.created(kind) + _game_codes(kind)
    with db() as con:
        wearers = _wearers(con, kind)
        fit, counted = _fit(con, kind, wearers)
    names = p.equipment_names(kind)
    items = [_detail(kind, c, wearers.get(c, []), fit, names, counted) for c in ids]
    free = equipment.free_codes(game.files(), kind, p.created(kind))
    return {'items': items, 'free': len(free), 'limit': fit.as_dict(counted) if fit else None}


@app.get('/api/equipment/{kind}/{code}')
def equipment_detail(kind: str, code: int):
    _kind(kind)
    with db() as con:
        fit, counted = _fit(con, kind)
    return _detail(kind, code, fit=fit, uses=counted)


class EquipmentBody(BaseModel):
    name: str = ''
    credits: str = ''
    credits_url: Optional[str] = None
    copy_of: Optional[int] = None  # creating: a copy of this item (its files, picture and credits); None = blank


def _clean(kind: str, body: EquipmentBody, required: bool) -> dict:
    name = (body.name or '').strip()[:NAME_MAX]
    if required and not name:
        raise ApiError(400, 'name_required', 'name')
    out = {'name': name or None, 'credits': (body.credits or '').strip()[:TEXT_MAX] or None}
    url = (body.credits_url or '').strip()[:TEXT_MAX]
    if url and not url.lower().startswith(('http://', 'https://')):
        raise ApiError(400, 'bad_url', 'credits_url')
    out['credits_url'] = url or None
    return {k: v for k, v in out.items() if v is not None}


@app.post('/api/equipment/{kind}')
def create_equipment(kind: str, body: EquipmentBody):
    """A new item with the first free code of the project (any number of them: only the patch is limited): blank (just its name: out of the patch until it gets its
    files) or a copy of an item (a created one: its files, picture and credits; one of the game's: its files)."""
    _kind(kind)
    if kind == BEARD:  # only packages bring beards (hundreds of files each)
        raise ApiError(400, 'beard_import_only')
    p = project()
    if body.copy_of is not None and not _exists(kind, body.copy_of):
        raise ApiError(404, 'not_found')
    free = equipment.free_codes(game.files(), kind, p.created(kind))
    if not free:
        raise ApiError(409, 'equipment_no_free_code')
    code, values = free[0], _clean(kind, body, True)
    files, picture = {}, None
    if body.copy_of is not None:
        source = body.copy_of
        if p.is_created(kind, source):
            files = p.equipment_files(kind, source)
            values = {**{k: v for k, v in p.fields(kind, source).items() if k in ('credits', 'credits_url')}, **values}
        elif kind in fontitems.KINDS:  # every file of the game's font
            for color in fontitems.game_fonts(game.files(), kind)[source] or [fontitems.NAME_FILE]:
                data = game.files().read(fontitems.path(kind, source, color))
                if data is not None:
                    files[str(color)] = fontitems.plain(data)
            files = {**files, **p.equipment_files(kind, source)}  # and the new ones the user gave it
        else:  # the game's files, checked as a pack's (the game's formats are kept as they are)
            game_files = game.files()
            wanted = [('texture', equipment.texture_path(kind, source), equipment.check_texture)]
            if kind not in equipment.NO_MESH:
                wanted.insert(0, ('mesh', equipment.mesh_path(kind, source), equipment.check_mesh))
            if kind == 'hair':
                wanted.append(('lod', equipment.lod_path(source), equipment.check_mesh))
            for name, path, check in wanted:
                data = game_files.read(path)
                if data is None:
                    continue
                try:
                    files[name] = check(kind, data)
                except equipment.EquipmentError:
                    pass  # the copy goes without it (the screen asks for it)
        own = p.picture(kind, source, EQUIPMENT_PICTURE)
        picture = own[0] if own else None
    p.create(kind, code, fields=values)
    if files:
        p.set_equipment_files(kind, code, files)
    if picture:
        p.set_picture(kind, code, EQUIPMENT_PICTURE, picture)
    return _detail(kind, code)


@app.put('/api/equipment/{kind}/{code}')
def save_equipment(kind: str, code: int, body: EquipmentBody):
    _kind(kind)
    if not _exists(kind, code):
        raise ApiError(404, 'not_found')
    p = project()
    kept = {k: v for k, v in p.fields(kind, code).items() if k == fontitems.MARKS}  # where a font's files came from
    p.save(kind, code, fields={**kept, **_clean(kind, body, p.is_created(kind, code))})
    return _detail(kind, code)


class FilesBody(BaseModel):
    mesh: Optional[str] = None  # base64 of the pack's mesh file (boots, balls)
    texture: Optional[str] = None  # base64 of the pack's texture file
    lod: Optional[str] = None  # base64 of the hair seen from afar (hair only)
    font: Optional[str] = None  # base64 of the .ttf of a name font
    colors: dict[int, str] = {}  # {color code: base64 of its file} of a number font
    remove: list[str] = []  # names of files to drop (back to the game's, or none yet)


def _decoded(data: str) -> bytes:
    try:
        return base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as e:
        raise ApiError(400, 'bad_file', str(e))


@app.post('/api/equipment/{kind}/{code}/files')
def set_equipment_files(kind: str, code: int, body: FilesBody):
    """The pack's files of an item, checked (a file the game could not use is refused with its reason)."""
    _kind(kind)
    if not _exists(kind, code):
        raise ApiError(404, 'not_found')
    if kind in fontitems.KINDS:
        return _set_font_files(kind, code, body)
    if kind == BEARD:
        raise ApiError(400, 'beard_import_only')
    out: dict[str, Optional[bytes]] = {n: None for n in body.remove if n in equipment.HAIR_FILES}
    try:
        if body.mesh is not None:
            if kind in equipment.NO_MESH:
                raise ApiError(400, 'bad_request', 'mesh')
            out['mesh'] = equipment.check_mesh(kind, _decoded(body.mesh))
        if body.texture is not None:
            out['texture'] = equipment.check_texture(kind, _decoded(body.texture))
        if body.lod is not None:
            if kind != 'hair':
                raise ApiError(400, 'bad_request', 'lod')
            out['lod'] = equipment.check_mesh(kind, _decoded(body.lod))
    except equipment.EquipmentError as e:
        raise ApiError(400, e.code, e.detail)
    project().set_equipment_files(kind, code, out)
    return _detail(kind, code)


def _set_font_files(kind: str, code: int, body: FilesBody):
    names = {fontitems.NAME_FILE} if kind == fontitems.NAME else {str(c) for c in fontitems.COLORS}
    out: dict[str, Optional[bytes]] = {n: None for n in body.remove if n in names}
    given = {fontitems.NAME_FILE: body.font} if body.font is not None else {}
    given.update({str(c): data for c, data in body.colors.items()})
    if body.mesh is not None or body.texture is not None or body.lod is not None or not set(given) <= names:
        raise ApiError(400, 'bad_request', 'files')
    try:
        for name, data in given.items():
            out[name] = equipment.check_font(kind, _decoded(data))
    except equipment.EquipmentError as e:
        raise ApiError(400, e.code, e.detail)
    project().set_equipment_files(kind, code, out)
    return _detail(kind, code)


def _font_file(kind: str, code: int, name: str) -> Optional[bytes]:
    """A file of a font: the project's, else the game's."""
    own = project().equipment_file(kind, code, name)
    if own is not None:
        return own
    data = game.files().read(fontitems.path(kind, code, name if kind == fontitems.NUMBER else 0))
    return fontitems.plain(data) if data else None


@app.get('/api/equipment/{kind}/{code}/sample.png')
def font_sample(kind: str, code: int, color: Optional[int] = None, text: Optional[str] = None, v: int = 0):
    """How a kit font looks: the ten digits of a number font in a color code, or a text in a name font."""
    if kind not in fontitems.KINDS or not _exists(kind, code):
        raise ApiError(404, 'not_found')
    name = str(color or 0) if kind == fontitems.NUMBER else fontitems.NAME_FILE
    data = _font_file(kind, code, name)
    img = None
    if data is not None:
        img = fontitems.digits_sample(data) if kind == fontitems.NUMBER else fontitems.name_sample(
            data, (text or '').strip()[:40] or fontitems.SAMPLE_TEXT)
    if img is None:
        raise ApiError(404, 'not_found')
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return Response(buf.getvalue(), media_type='image/png', headers={'Cache-Control': 'max-age=31536000'})


class PictureBody(BaseModel):
    data: str  # base64 of an image


@app.put('/api/equipment/{kind}/{code}/picture')
def set_equipment_picture(kind: str, code: int, body: PictureBody):
    _kind(kind)
    if not _exists(kind, code):
        raise ApiError(404, 'not_found')
    try:
        png = images.normalize_picture(_decoded(body.data))
    except images.PictureError as e:
        raise ApiError(400, 'bad_picture', str(e))
    project().set_picture(kind, code, EQUIPMENT_PICTURE, png)
    return _detail(kind, code)


@app.delete('/api/equipment/{kind}/{code}/picture')
def remove_equipment_picture(kind: str, code: int):
    _kind(kind)
    project().set_picture(kind, code, EQUIPMENT_PICTURE, None)
    return _detail(kind, code)


def _drawn(kind: str, code: int) -> bytes:
    """The item's picture drawn from its files (the project's, else the game's)."""
    if kind in fontitems.KINDS:
        if kind == fontitems.NUMBER:
            colors = [c['color'] for c in _colors(code, project().equipment_names(kind).get(code, {}), {})]
            name = str(colors[0]) if colors else '0'
        else:
            name = fontitems.NAME_FILE
        data = _font_file(kind, code, name)
        img = fontitems.thumbnail(kind, data, THUMB_WIDTH) if data else None
        buf = io.BytesIO()
        (img or equipment.placeholder(THUMB_WIDTH)).save(buf, 'PNG')
        return buf.getvalue()
    if kind == BEARD:  # the model head with it (as the player's Look tab draws the game's beards)
        own = project().equipment_files(kind, code)
        files = genericparts.Overlay(game.files(), genericparts.game_paths({BEARD: {code: own}}) if own else {},
                                     f'beard:{code}')
        try:
            img = appearance_thumbs.thumbnail(files, 'facialhairtypecode', code, BEARD_COLOR)
        except Exception:  # noqa: BLE001 (a file the drawing cannot read: the plain picture)
            img = equipment.placeholder(THUMB_WIDTH)
        buf = io.BytesIO()
        img.save(buf, 'PNG')
        return buf.getvalue()
    own = project().equipment_files(kind, code)
    files = game.files()
    if kind == 'eyes':
        texture = own.get('texture') or files.read(equipment.texture_path(kind, code))
        try:
            img = equipment.eyes_thumbnail(texture, THUMB_WIDTH) if texture else equipment.placeholder(THUMB_WIDTH)
        except Exception:  # noqa: BLE001 (a file the drawing cannot read: the plain picture)
            img = equipment.placeholder(THUMB_WIDTH)
        buf = io.BytesIO()
        img.save(buf, 'PNG')
        return buf.getvalue()
    if kind == 'hair':  # the model head wearing it (as the player's Look tab draws the game's hair)
        mesh = own.get('mesh') or files.read(equipment.mesh_path(kind, code))
        texture = own.get('texture') or files.read(equipment.texture_path(kind, code))
        try:
            img = appearance_thumbs.hair(files, mesh, texture) if mesh and texture else \
                equipment.placeholder(THUMB_WIDTH)
        except Exception:  # noqa: BLE001 (a file the drawing cannot read: the plain picture)
            img = equipment.placeholder(THUMB_WIDTH)
        buf = io.BytesIO()
        img.save(buf, 'PNG')
        return buf.getvalue()
    mesh = own.get('mesh')
    if mesh is None:
        mesh = files.read(equipment.GLOVE_MESH if kind == 'glove' else equipment.mesh_path(kind, code))
    texture = own.get('texture') or files.read(equipment.texture_path(kind, code))
    if mesh is None or texture is None:
        img = equipment.placeholder(THUMB_WIDTH)
    else:
        try:
            img = equipment.thumbnail(kind, rx3.unpack(mesh), texture, THUMB_WIDTH)
        except Exception:  # noqa: BLE001 (a file the drawing cannot read: the plain picture)
            img = equipment.placeholder(THUMB_WIDTH)
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue()


@app.get('/api/equipment/{kind}/{code}/picture.png')
def equipment_picture(kind: str, code: int, v: int = 0):
    """The user's picture, else one drawn from the files (cached per version: `v`)."""
    _kind(kind)
    if not _exists(kind, code):
        raise ApiError(404, 'not_found')
    own = project().picture(kind, code, EQUIPMENT_PICTURE)
    if own:
        data = own[0]
    else:
        key = (kind, code, project().dates(kind, code)[1] or 0, project().path)
        with _thumbs_lock:
            data = _thumbs.get(key)
        if data is None:
            data = _drawn(kind, code)
            with _thumbs_lock:
                if len(_thumbs) > 2000:
                    _thumbs.clear()
                _thumbs[key] = data
    return Response(data, media_type='image/png', headers={'Cache-Control': 'max-age=31536000'})


def _clear_wearers(kind: str, code: int) -> None:
    """A deleted item: the players or teams that wore it go back to the game's own value (a real face filled with it,
    f14mod.facefill: the fill drops it, the face goes as its pack has it)."""
    p = project()
    if kind in fontitems.KINDS:  # the kits that showed it: the team's own font (and its color code) again
        keys = fontitems.NUMBER_KEYS if kind == fontitems.NUMBER else ((fontitems.NAME_KEY, None),)
        for team, configs in p.all_kits().items():
            for kit, config in configs.items():
                shown = config.get('print') or {}
                gone = {k for font, color in keys if shown.get(font) == code for k in (font, color)}
                if gone:
                    p.set_kit(team, kit, {**config, 'print': {k: v for k, v in shown.items() if k not in gone}})
        return
    table, field = equipment.FIELDS[kind]
    owner = 'player' if table == 'players' else 'team'
    fill_keys = patchlimits.LIMITS[kind].fill_keys if kind in patchlimits.LIMITS else ()
    for oid, values in p.all_fields(owner).items():
        rest = values
        if values.get(field) == code:
            rest = {k: v for k, v in rest.items() if k != field}
        face = rest.get('face')
        if isinstance(face, dict) and any((face.get('fill') or {}).get(k) == code for k in fill_keys):
            fill = {k: v for k, v in face['fill'].items() if k not in fill_keys or v != code}
            rest = {**rest, 'face': {**{k: v for k, v in face.items() if k != 'fill'}, **({'fill': fill} if fill else {})}}
        if rest is not values:
            p.save(owner, oid, names=p.names(owner, oid), fields=rest)


@app.delete('/api/equipment/{kind}/{code}')
def delete_equipment(kind: str, code: int):
    """A created item leaves the project (who wore it gets the game's own again); a game item is restored."""
    _kind(kind)
    p = project()
    if p.is_created(kind, code):
        _clear_wearers(kind, code)
        p.delete(kind, code)
        return {'deleted': True}
    if code not in _game_codes(kind):
        raise ApiError(404, 'not_found')
    p.reset(kind, code)
    return _detail(kind, code)


class HiddenBody(BaseModel):
    hidden: bool


@app.put('/api/equipment/{kind}/{code}/hidden')
def set_equipment_hidden(kind: str, code: int, body: HiddenBody):
    """Hide: a created item is left out of the patch (kept in the project)."""
    _kind(kind)
    if not project().is_created(kind, code):
        raise ApiError(400, 'bad_request', 'hidden')
    project().set_hidden(kind, code, body.hidden)
    return _detail(kind, code)


def _preview_files(kind: str, code: int) -> tuple[bytes | None, bytes | None]:
    """(mesh, textures) the item is drawn from: the project's files, else the game's."""
    if kind in fontitems.KINDS or kind == BEARD:  # their preview is sample.png / picture.png
        return None, None
    own = project().equipment_files(kind, code)
    files = game.files()
    texture = own.get('texture') or files.read(equipment.texture_path(kind, code))
    if kind == 'eyes':  # no model: the preview shows the texture
        return None, texture
    mesh = own.get('mesh')
    if mesh is None:
        mesh = files.read(equipment.GLOVE_MESH if kind == 'glove' else equipment.mesh_path(kind, code))
    return (rx3.unpack(mesh) if mesh else None), texture


@app.get('/api/equipment/{kind}/{code}/preview.glb')
def equipment_preview_mesh(kind: str, code: int, v: int = 0):
    """The item's 3D model for the preview (geometry only: the color comes from preview.png)."""
    _kind(kind)
    if not _exists(kind, code):
        raise ApiError(404, 'not_found')
    mesh, _ = _preview_files(kind, code)
    if mesh is None:
        raise ApiError(404, 'not_found')
    try:
        found = rx3mesh.meshes(mesh)
    except Exception as e:  # noqa: BLE001
        raise ApiError(400, 'equipment_mesh_invalid', str(e))
    out = []
    for i, m in enumerate(found):
        a = m['attrs']
        out.append({'name': f'part{i}', 'positions': [p[:3] for p in a['p0']],
                    'normals': [n[:3] for n in a['n0']] if 'n0' in a else None,
                    'uvs': [t[:2] for t in a['t0']] if 't0' in a else None,
                    'indices': [int(x) for x in equipment.triangles(m['indices']).reshape(-1)]})
    return Response(gltf.write_glb(out), media_type='model/gltf-binary', headers={'Cache-Control': 'max-age=31536000'})


@app.get('/api/equipment/{kind}/{code}/preview.png')
def equipment_preview_texture(kind: str, code: int, v: int = 0):
    """The item's color texture for the preview."""
    _kind(kind)
    if not _exists(kind, code):
        raise ApiError(404, 'not_found')
    _, texture = _preview_files(kind, code)
    if texture is None:
        raise ApiError(404, 'not_found')
    img = equipment.color_texture(kind, texture).convert('RGB')
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return Response(buf.getvalue(), media_type='image/png', headers={'Cache-Control': 'max-age=31536000'})
